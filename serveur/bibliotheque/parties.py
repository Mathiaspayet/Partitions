"""
Nouvelle version d'une partie et correction de sa fiche (architecture §4.1 et §9).

Le fichier d'une partie ne change jamais. « Remplacer le PDF » (web) ou l'option d'import
« nouvelle version de… » crée donc une NOUVELLE partie avec les mêmes champs :
- pages (rotation, rognage, coupure) et ordre de lecture sont recopiés si le nouveau PDF a le même
  nombre de pages, remis à zéro sinon ;
- l'ancienne reçoit remplacee_par et reste lisible dans « Anciennes versions », avec ses annotations ;
- les choix de partie (« ma partie pour ce morceau ») qui la visaient passent à la nouvelle.

Les annotations ne suivent pas toutes seules : chacun peut « reprendre » les siennes de l'ancienne
version (reprendre_annotations, CDC B2), une fois, tant qu'il n'a pas annoté la nouvelle.

Une version « coupée » (feuilles doubles montrées en deux pages, §5.6.8) est la même partition, page par
page : l'ordre de lecture, les réglages et les annotations y sont transposés (bibliotheque.transposition).

modifier_partie() corrige la fiche d'une partie (web, Claude) sans jamais réécrire ce qu'une tablette
a pu régler entre-temps : seuls les champs changés sont enregistrés (save(update_fields=...)), et avec
« base » seuls ceux que la personne a changés par rapport à ce qu'elle voyait.
"""
import copy
import uuid as uuidlib

from django.db import transaction
from django.utils import timezone

from . import echanges, fichiers, geometrie, historique, identifiants, ordre_lecture, transposition
from .fiches import ChampsModifies, ModificationImpossible, comparable, lisible, tracer_conflit, trier
from .models import Annotation, ChoixPartie, Fichier, Partie

CHAMPS_RECOPIES = (
    "oeuvre_id",
    "type",
    "instrument_id",
    "transposition",
    "cle",
    "pupitre",
    "tonalite",
    "libelle",
    "ordre",
    "rognage_independant",
    "notes",
    # Remplacer le PDF d'un autre ne fait pas de quelqu'un l'auteur de sa partie (droits.py).
    "cree_par_id",
)


class RemplacementImpossible(ValueError):
    """Le remplacement est refusé ; le message, en français, dit pourquoi."""


# Champs de la fiche d'une partie qu'on corrige (web, Claude). Le fichier ne change jamais ; les
# réglages de pages se règlent dans le lecteur ou sur une tablette (bibliotheque.echanges).
CHAMPS_FICHE = (
    "type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "notes", "ordre",
    "ordre_lecture", "rognage_independant",
)  # fmt: skip


def page_vierge():
    """Réglages d'une page sans rotation ni rognage (§5.3)."""
    return {"rotation": 0, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None}


def remplacer_partie(ancienne, nouveau_fichier, *, par, via, uuid=None, pages=None, coupee=False, appareil=None):
    """
    Crée la nouvelle version de « ancienne » avec « nouveau_fichier » (un Fichier déjà rangé) et la
    renvoie. Facultatif : « uuid » de la nouvelle partie (import venu d'une tablette, §5.2) et
    « pages » (réglages trouvés par l'analyse du nouveau PDF, §5.3) ; sinon les pages sont recopiées
    ou remises à zéro selon le nombre de pages. « coupee » : « pages » vient de la découpe des feuilles de
    « ancienne » (clé « decoupe » de chaque page) : l'ordre de lecture et les réglages faits par une personne
    sont alors transposés. Lève RemplacementImpossible.
    """
    with transaction.atomic():
        ancienne = Partie.objects.select_related("fichier", "oeuvre").get(pk=ancienne.pk)
        nouveau_fichier = Fichier.objects.get(pk=nouveau_fichier.pk)
        if ancienne.supprime:
            raise RemplacementImpossible("Cette partie est à la corbeille : restaurez-la avant de la remplacer.")
        if ancienne.remplacee_par_id is not None:
            raise RemplacementImpossible(
                "Cette partie a déjà été remplacée : remplacez plutôt sa version la plus récente."
            )
        if nouveau_fichier.pk == ancienne.fichier_id:
            raise RemplacementImpossible("Le nouveau PDF est le même que l'ancien : rien à remplacer.")

        meme_taille = nouveau_fichier.nb_pages == ancienne.fichier.nb_pages
        nouvelle = Partie(fichier=nouveau_fichier)
        for champ in CHAMPS_RECOPIES:
            setattr(nouvelle, champ, getattr(ancienne, champ))
        if pages is not None:
            nouvelle.pages = transposition.transposer_reglages(ancienne.pages, pages) if coupee else copy.deepcopy(pages)
        elif meme_taille and len(ancienne.pages or []) == nouveau_fichier.nb_pages:
            # « decoupe » décrit l'ancien PDF : elle ne se recopie pas.
            nouvelle.pages = [{cle: valeur for cle, valeur in page.items() if cle != "decoupe"} for page in copy.deepcopy(ancienne.pages)]
        else:
            nouvelle.pages = [page_vierge() for _ in range(nouveau_fichier.nb_pages)]
        if coupee:
            nouvelle.ordre_lecture = transposition.transposer_ordre(ancienne.ordre_lecture, nouvelle.pages)
        else:
            nouvelle.ordre_lecture = copy.deepcopy(ancienne.ordre_lecture) if meme_taille else None
        if uuid is not None:
            nouvelle.uuid = uuid
        nouvelle.save()

        ancienne.remplacee_par = nouvelle
        ancienne.save()

        choix_rediriges = 0
        for choix in ChoixPartie.objets_actifs.filter(partie=ancienne):
            choix.partie = nouvelle
            choix.save()
            choix_rediriges += 1

        historique.tracer(
            "remplacer",
            nouvelle,
            par=par,
            via=via,
            appareil=appareil,
            resume=(
                f"Pages doubles de la partie « {ancienne} » coupées en deux : {ancienne.fichier.nb_pages} feuille"
                f"{'s' if ancienne.fichier.nb_pages > 1 else ''}, {nouveau_fichier.nb_pages} pages. "
                "La version d'avant reste dans « Anciennes versions »."
                if coupee
                else f"Nouvelle version de la partie « {ancienne} » : l'ancienne reste dans « Anciennes versions »."
            ),
            details={
                "ancienne": str(ancienne.uuid),
                "fichier_ancien": ancienne.fichier.sha256,
                "fichier_nouveau": nouveau_fichier.sha256,
                "pages_recopiees": pages is None and meme_taille,
                "choix_rediriges": choix_rediriges,
            },
        )
    return nouvelle


# ---------------------------------------------------------------------------------------------
# Reprendre ses annotations de l'ancienne version (CDC B2)
# ---------------------------------------------------------------------------------------------

def version_precedente(partie):
    """La version que « partie » a remplacée (la plus récente), ou None."""
    return Partie.objets_actifs.filter(remplacee_par=partie).select_related("fichier").order_by("-id").first()


def coupee_depuis(partie, ancienne):
    """
    Vrai si « partie » montre, coupées, les feuilles de « ancienne » : ses annotations se transposent. Une
    meilleure copie, elle aussi coupée, d'une partie qui ne l'était pas compte seulement si ce sont les mêmes
    feuilles (même nombre, même format : la MediaBox d'une page coupée est celle de la feuille entière).
    """
    if ancienne is None or not transposition.est_coupee(partie.pages) or transposition.est_coupee(ancienne.pages):
        return False
    if partie.fichier.import_origine_id == ancienne.fichier.import_origine_id:
        return True  # la découpe garde l'import d'origine de la feuille (importation.pages_doubles)
    return memes_feuilles(partie.pages, partie.fichier.chemin, ancienne)


def memes_feuilles(pages, chemin, ancienne):
    """
    Vrai si ces pages coupées (Partie.pages, et le PDF rangé à « chemin ») sont celles des feuilles de « ancienne » :
    même nombre de feuilles, mêmes formats. Lit les deux PDF : hors transaction de préférence.
    """
    feuilles = transposition.pages_par_feuille(pages)
    if not feuilles or transposition.est_coupee(ancienne.pages) or max(feuilles) + 1 != ancienne.fichier.nb_pages:
        return False
    try:
        avant, apres = _formats(ancienne.fichier.chemin), _formats(chemin)
        return all(
            transposition.meme_format(avant[feuille], apres[index])
            for feuille, montrees in feuilles.items()
            for index, _boite in montrees
        )
    except Exception:  # noqa: BLE001 - un des deux PDF est absent ou illisible : rien ne prouve que ce sont les mêmes
        return False


def _formats(chemin):
    """(largeur, hauteur) de la MediaBox de chaque page d'un PDF de la bibliothèque, en points."""
    from pypdf import PdfReader

    with open(fichiers.chemin_absolu(chemin), "rb") as flux:
        boites = [geometrie.normaliser_boite(page.mediabox) for page in PdfReader(flux).pages]
    return [(x1 - x0, y1 - y0) for x0, y0, x1, y1 in boites]


def _transposees(partie, anciennes):
    """
    Pour une version coupée : ([(annotation, uuid de sa copie, page, donnees)] pas encore copiées, nombre
    de celles que la nouvelle version ne montre pas). Une copie que la personne a supprimée n'est pas refaite.
    """
    uuids = {annotation.pk: identifiants.uuid_annotation_coupee(partie.uuid, annotation.uuid) for annotation in anciennes}
    copiees = set()
    for debut in range(0, len(anciennes), 500):
        lot = [uuids[annotation.pk] for annotation in anciennes[debut : debut + 500]]
        copiees.update(Annotation.objects.filter(uuid__in=lot).values_list("uuid", flat=True))
    resultat, hors_pages = [], 0
    for annotation in anciennes:
        if uuids[annotation.pk] in copiees:
            continue
        placee = transposition.transposer_annotation(annotation.type, annotation.page, annotation.donnees, partie.pages)
        if placee is None:
            hors_pages += 1
        else:
            resultat.append((annotation, uuids[annotation.pk], *placee))
    return resultat, hors_pages


def _anciennes_annotations(partie, utilisateur):
    """Toutes les annotations de ce compte sur la version précédente de « partie » ([] s'il n'y en a pas)."""
    ancienne = version_precedente(partie)
    if ancienne is None:
        return []
    return list(Annotation.objets_actifs.filter(partie=ancienne, utilisateur=utilisateur).order_by("revision", "id"))


def _deja_reprises(partie, utilisateur, anciennes):
    """
    « partie » porte déjà une copie de ces annotations : au moins une de ce compte, même page, même type,
    même dessin. Un trait écrit sur la nouvelle version n'en est pas une. Même règle que la tablette
    (ServiceAnnotations.dejaReprises, §4.1).
    """
    miennes = Annotation.objets_actifs.filter(partie=partie, utilisateur=utilisateur)
    return any(
        ancienne.page == mienne.page and ancienne.type == mienne.type and ancienne.donnees == mienne.donnees
        for mienne in miennes
        for ancienne in anciennes
    )


def annotations_a_reprendre(partie, utilisateur):
    """
    Les annotations de ce compte à proposer de reprendre sur « partie » : celles de la version
    précédente dont la page existe encore dans le nouveau PDF. [] si le compte a déjà annoté la
    nouvelle version : la proposition ne sert plus. Sur une version coupée, où la découpe a déjà recopié tout
    ce que le NAS avait : celles qui n'y sont pas encore (envoyées après coup par une tablette restée hors
    ligne), même si le compte y a écrit depuis.
    """
    ancienne = version_precedente(partie)
    if ancienne is None:
        return []
    if coupee_depuis(partie, ancienne):
        return [annotation for annotation, *_copie in _transposees(partie, _anciennes_annotations(partie, utilisateur))[0]]
    if Annotation.objets_actifs.filter(partie=partie, utilisateur=utilisateur).exists():
        return []
    nb_pages = partie.fichier.nb_pages or 0
    return [annotation for annotation in _anciennes_annotations(partie, utilisateur) if annotation.page < nb_pages]


def reprendre_annotations(partie, *, par, via="web", appareil=None):
    """
    Copie les annotations du compte « par » de la version précédente sur « partie » (nouvelle
    version) : nouveaux uuid, même page, mêmes coordonnées. Les annotations d'une page qui
    n'existe plus dans le nouveau PDF ne sont pas copiées (elles restent sur l'ancienne version).
    Rien n'est copié si la nouvelle version en porte déjà des copies (reprise faite sur une tablette, ou
    second clic) : jamais de doublon. Un trait écrit entre l'affichage de la fiche et le clic n'empêche rien.
    Sur une version coupée, chaque annotation est transposée sur la bonne moitié de sa feuille, une seule
    fois (uuid déterministe) : relancée, la reprise ne copie que ce qui manque.
    Les copies passent par la même fonction que la synchro (echanges.appliquer_changements), donc
    chacune reçoit sa révision et part vers les tablettes. Renvoie {"reprises", "hors_pages"}.
    """
    a_reprendre = _anciennes_annotations(partie, par)
    if a_reprendre and coupee_depuis(partie, version_precedente(partie)):
        # Lues et recopiées dans la même transaction : la correction d'une tablette arrive avant ou après, jamais entre.
        with transaction.atomic():
            copies, hors_pages = _transposees(partie, _anciennes_annotations(partie, par))
            if not copies:
                return {"reprises": 0, "hors_pages": 0}  # déjà dit la première fois
            return _recopier(partie, copies, hors_pages, par=par, via=via, appareil=appareil, du_nas=True)
    if _deja_reprises(partie, par, a_reprendre):
        return {"reprises": 0, "hors_pages": 0}
    nb_pages = partie.fichier.nb_pages or 0
    copies = [
        (annotation, uuidlib.uuid4(), annotation.page, copy.deepcopy(annotation.donnees))
        for annotation in a_reprendre
        if annotation.page < nb_pages
    ]
    return _recopier(partie, copies, len(a_reprendre) - len(copies), par=par, via=via, appareil=appareil)


def _recopier(partie, copies, hors_pages, *, par, via, appareil, du_nas=False):
    """
    Écrit ces copies [(annotation, uuid, page, donnees)] sur « partie » et le note dans l'historique. « du_nas » :
    copies d'une version coupée, qui suivront encore les corrections venues d'une tablette hors ligne (echanges).
    """
    maintenant = timezone.now()
    horodatage = maintenant.isoformat().replace("+00:00", "Z")
    profil = str(par.profil.uuid)
    changements = []
    for annotation, uuid_copie, page, donnees in copies:
        cree_le = annotation.cree_le_client or annotation.modifie_le or maintenant
        changements.append(
            {
                "type": "annotation",
                "uuid": str(uuid_copie),
                "id_changement": str(identifiants.changement_du_nas() if du_nas else uuidlib.uuid4()),
                "supprime": False,
                "base_revision": None,
                "modifie_le": horodatage,
                "donnees": {
                    "utilisateur": profil,
                    "partie": str(partie.uuid),
                    "page": page,
                    "type": annotation.type,
                    "donnees": donnees,
                    "cree_le_client": cree_le.isoformat().replace("+00:00", "Z"),
                },
            }
        )
    reprises = 0
    for debut in range(0, len(changements), echanges.NOMBRE_MAX_CHANGEMENTS):
        lot = changements[debut : debut + echanges.NOMBRE_MAX_CHANGEMENTS]
        resultat = echanges.appliquer_changements(lot, utilisateur=par, appareil=appareil, via=via, horloge_envoi=horodatage)
        reprises += sum(1 for r in resultat["resultats"] if r.get("statut") == "applique")
    if reprises or hors_pages:
        texte_hors = f" ; {hors_pages} sur des pages absentes du nouveau PDF restent sur l'ancienne" if hors_pages else ""
        historique.tracer(
            "modifier",
            partie,
            par=par,
            via=via,
            appareil=appareil,
            resume=f"{reprises} annotation{'s' if reprises > 1 else ''} reprise{'s' if reprises > 1 else ''} de l'ancienne version de « {partie} »{texte_hors}.",
            details={"reprises": reprises, "hors_pages": hors_pages},
        )
    return {"reprises": reprises, "hors_pages": hors_pages}


def modifier_partie(partie, champs, *, par, via, base=None, appareil=None, resume=None):
    """
    Corrige la fiche d'une partie : « champs » = {nom: valeur du modèle} parmi CHAMPS_FICHE
    (« instrument » : un Instrument ou None ; « ordre_lecture » : liste d'index ou None). Renvoie la
    liste des champs réellement modifiés (vide : rien n'a changé, aucune écriture), avec « conflits »
    (fiches.ChampsModifies).

    base (facultatif) : les valeurs que la personne avait sous les yeux (une page web : celles du
    formulaire à son chargement). Un champ envoyé avec sa valeur de base n'a pas été touché : il n'est
    pas écrit, même si une tablette l'a changé entre-temps (ordre de lecture d'une reprise...). Un champ
    changé des deux côtés prend la valeur de la personne, la plus récente, et l'ancienne est notée dans
    l'historique (« conflit », les deux valeurs dans le détail, §6.4.3).
    Seuls les champs modifiés sont enregistrés : les réglages de pages qu'une tablette a envoyés
    pendant ce temps ne sont jamais remis à l'ancienne valeur. Lève ModificationImpossible.
    resume (facultatif) : la phrase de l'historique (« Ordre des parties de … changé. ») ; par défaut
    « Partie « … » modifiée (champs). ».
    """
    if "fichier" in champs or "fichier_id" in champs:
        raise ModificationImpossible("Le fichier d'une partie ne change jamais : utilisez « Remplacer le PDF ».")
    inconnus = set(champs) - set(CHAMPS_FICHE)
    if inconnus:
        raise ModificationImpossible(f"Champ « {sorted(inconnus)[0]} » inconnu pour une partie.")
    with transaction.atomic():
        partie = Partie.objects.select_related("oeuvre", "instrument").get(pk=partie.pk)  # relue : l'état du NAS
        if partie.supprime:
            raise ModificationImpossible("Cette partie est à la corbeille : restaurez-la avant de la modifier.")
        # Mêmes règles que toute fiche ouverte depuis un moment (bibliotheque.fiches, §8.2).
        voulus, conflits = trier(champs, {nom: getattr(partie, nom) for nom in champs}, base)
        if not voulus:
            return ChampsModifies()
        avant = {nom: comparable(getattr(partie, nom)) for nom in voulus}
        anciennes = {
            nom: (ordre_lecture.ecrire(partie.ordre_lecture) or "ordre naturel") if nom == "ordre_lecture" else lisible(getattr(partie, nom))
            for nom in conflits
        }
        for nom, valeur in voulus.items():
            setattr(partie, nom, copy.deepcopy(valeur) if isinstance(valeur, (list, dict)) else valeur)
        partie.save(update_fields=list(voulus))
        apres = {nom: comparable(getattr(partie, nom)) for nom in voulus}
        nom_partie = f"{partie.oeuvre.titre} – {partie.libelle_affiche}"
        if conflits:
            tracer_conflit(
                partie, conflits, avant, apres, par=par, via=via, appareil=appareil, quoi=f"la partie « {nom_partie} »",
                anciennes=anciennes,
            )
        historique.tracer(
            "modifier",
            partie,
            par=par,
            via=via,
            appareil=appareil,
            resume=resume or f"Partie « {nom_partie} » modifiée ({', '.join(voulus)}).",
            details={"avant": avant, "apres": apres},
        )
    return ChampsModifies(voulus, conflits)
