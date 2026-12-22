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

modifier_partie() corrige la fiche d'une partie (web, Claude) sans jamais réécrire ce qu'une tablette
a pu régler entre-temps : seuls les champs changés sont enregistrés (save(update_fields=...)), et avec
« base » seuls ceux que la personne a changés par rapport à ce qu'elle voyait.
"""
import copy
import uuid as uuidlib

from django.db import transaction
from django.utils import timezone

from . import echanges, historique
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
)


class RemplacementImpossible(ValueError):
    """Le remplacement est refusé ; le message, en français, dit pourquoi."""


class ModificationImpossible(ValueError):
    """La correction de la fiche est refusée ; le message, en français, dit pourquoi."""


# Champs de la fiche d'une partie qu'on corrige (web, Claude). Le fichier ne change jamais ; les
# réglages de pages se règlent dans le lecteur ou sur une tablette (bibliotheque.echanges).
CHAMPS_FICHE = (
    "type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "notes", "ordre",
    "ordre_lecture", "rognage_independant",
)  # fmt: skip


def page_vierge():
    """Réglages d'une page sans rotation ni rognage (§5.3)."""
    return {"rotation": 0, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None}


def remplacer_partie(ancienne, nouveau_fichier, *, par, via, uuid=None, pages=None, appareil=None):
    """
    Crée la nouvelle version de « ancienne » avec « nouveau_fichier » (un Fichier déjà rangé) et la
    renvoie. Facultatif : « uuid » de la nouvelle partie (import venu d'une tablette, §5.2) et
    « pages » (réglages trouvés par l'analyse du nouveau PDF, §5.3) ; sinon les pages sont recopiées
    ou remises à zéro selon le nombre de pages. Lève RemplacementImpossible.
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
            nouvelle.pages = copy.deepcopy(pages)
        elif meme_taille and len(ancienne.pages or []) == nouveau_fichier.nb_pages:
            nouvelle.pages = copy.deepcopy(ancienne.pages)
        else:
            nouvelle.pages = [page_vierge() for _ in range(nouveau_fichier.nb_pages)]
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
            resume=f"Nouvelle version de la partie « {ancienne} » : l'ancienne reste dans « Anciennes versions ».",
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


def _anciennes_annotations(partie, utilisateur):
    """
    Toutes les annotations de ce compte sur la version précédente de « partie » : [] s'il n'y a pas
    de version précédente, ou si le compte a déjà annoté la nouvelle (pour ne jamais doubler un trait
    déjà repris, ici ou sur une tablette).
    """
    ancienne = version_precedente(partie)
    if ancienne is None:
        return []
    if Annotation.objets_actifs.filter(partie=partie, utilisateur=utilisateur).exists():
        return []
    return list(Annotation.objets_actifs.filter(partie=ancienne, utilisateur=utilisateur).order_by("revision", "id"))


def annotations_a_reprendre(partie, utilisateur):
    """
    Les annotations de ce compte à proposer de reprendre sur « partie » : celles de la version
    précédente dont la page existe encore dans le nouveau PDF (voir _anciennes_annotations).
    """
    nb_pages = partie.fichier.nb_pages or 0
    return [annotation for annotation in _anciennes_annotations(partie, utilisateur) if annotation.page < nb_pages]


def reprendre_annotations(partie, *, par, via="web", appareil=None):
    """
    Copie les annotations du compte « par » de la version précédente sur « partie » (nouvelle
    version) : nouveaux uuid, même page, mêmes coordonnées. Les annotations d'une page qui
    n'existe plus dans le nouveau PDF ne sont pas copiées (elles restent sur l'ancienne version).
    Les copies passent par la même fonction que la synchro (echanges.appliquer_changements), donc
    chacune reçoit sa révision et part vers les tablettes. Renvoie {"reprises", "hors_pages"}.
    """
    a_reprendre = _anciennes_annotations(partie, par)
    nb_pages = partie.fichier.nb_pages or 0
    maintenant = timezone.now()
    horodatage = maintenant.isoformat().replace("+00:00", "Z")
    profil = str(par.profil.uuid)
    changements, hors_pages = [], 0
    for annotation in a_reprendre:
        if annotation.page >= nb_pages:
            hors_pages += 1
            continue
        cree_le = annotation.cree_le_client or annotation.modifie_le or maintenant
        changements.append(
            {
                "type": "annotation",
                "uuid": str(uuidlib.uuid4()),
                "id_changement": str(uuidlib.uuid4()),
                "supprime": False,
                "base_revision": None,
                "modifie_le": horodatage,
                "donnees": {
                    "utilisateur": profil,
                    "partie": str(partie.uuid),
                    "page": annotation.page,
                    "type": annotation.type,
                    "donnees": copy.deepcopy(annotation.donnees),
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


def _affichable(valeur):
    """Valeur d'un champ en JSON (historique, comparaisons)."""
    if valeur is None or isinstance(valeur, (str, int, float, bool, list, dict)):
        return valeur
    if hasattr(valeur, "uuid"):
        return str(valeur.uuid)
    return str(valeur)


def modifier_partie(partie, champs, *, par, via, base=None, appareil=None, resume=None):
    """
    Corrige la fiche d'une partie : « champs » = {nom: valeur du modèle} parmi CHAMPS_FICHE
    (« instrument » : un Instrument ou None ; « ordre_lecture » : liste d'index ou None). Renvoie la
    liste des champs réellement modifiés (vide : rien n'a changé, aucune écriture).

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
        voulus = {}
        conflits = []
        for nom, valeur in champs.items():
            actuelle = getattr(partie, nom)
            if base is not None and nom in base:
                vue = base[nom]
                if _affichable(valeur) == _affichable(vue):
                    continue  # pas touché par la personne : la valeur du NAS reste
                if _affichable(actuelle) not in (_affichable(vue), _affichable(valeur)):
                    conflits.append(nom)
            if _affichable(valeur) != _affichable(actuelle):
                voulus[nom] = valeur
        if not voulus:
            return []
        avant = {nom: _affichable(getattr(partie, nom)) for nom in voulus}
        for nom, valeur in voulus.items():
            setattr(partie, nom, copy.deepcopy(valeur) if isinstance(valeur, (list, dict)) else valeur)
        partie.save(update_fields=list(voulus))
        apres = {nom: _affichable(getattr(partie, nom)) for nom in voulus}
        nom_partie = f"{partie.oeuvre.titre} – {partie.libelle_affiche}"
        if conflits:
            historique.tracer(
                "conflit",
                partie,
                par=par,
                via=via,
                appareil=appareil,
                resume=(
                    f"Conflit sur la partie « {nom_partie} » ({', '.join(conflits)}) : modifiée entre-temps "
                    "ailleurs ; la nouvelle valeur a été gardée, l'ancienne est notée dans le détail."
                ),
                details={
                    "champs": conflits,
                    "gagnant": "recu",
                    "serveur": {nom: avant[nom] for nom in conflits},
                    "recu": {nom: apres[nom] for nom in conflits},
                },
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
    return list(voulus)
