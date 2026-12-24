"""
Couper en deux les pages doubles des parties DÉJÀ rangées (architecture §5.6.8 et §10.1).

- a_couper(oeuvre) : les parties actuelles de l'œuvre qui ont des feuilles doubles (fiche de l'œuvre,
  Claude). Peu coûteux : l'analyse gardée par l'import dit s'il y a une feuille double ; aucun PDF n'est ouvert
  pour une œuvre qui n'en a pas. Un petit format posé en paysage (carnet de défilé) n'est pas une page double ;
- demander(oeuvre, ...) : côté « app », confie le travail au worker, seul à écrire dans la bibliothèque
  (tâche « couper_pages_doubles ») ;
- executer(tache) : le worker fabrique, pour chaque partie, un PDF où chaque page montre une moitié de
  feuille (decoupe.py), en fait une nouvelle version (bibliotheque.parties.remplacer_partie) et y transpose
  les annotations de chaque compte. L'ancienne version reste, entière, dans « Anciennes versions », avec
  ses annotations ;
- revenir(partie, ...) : l'inverse, si le résultat ne plaît pas.

Rejouable : une partie déjà coupée, remplacée ou mise à la corbeille entre-temps est passée ; après un arrêt
du worker, seules les annotations qui manquent sont recopiées. Le PDF fabriqué est toujours le même, octet
pour octet : un second essai retrouve le fichier du premier.
"""
import functools
import importlib
import logging

from django.contrib.auth import get_user_model
from django.db import OperationalError, transaction
from django.db.models import TextField
from django.db.models.functions import Cast

from bibliotheque import corbeille, droits, fichiers, historique, transposition
from bibliotheque import parties as versions
from bibliotheque.models import Annotation, ChoixPartie, Fichier, Partie, Tache
from bibliotheque.taches import planifier, planifier_rangement, point_de_controle

from . import services
from .models import Import

logger = logging.getLogger(__name__)

TYPE_TACHE = "couper_pages_doubles"
PRIORITE = 7  # quelqu'un attend devant la page : avant les analyses et les miniatures


class DecoupeImpossible(ValueError):
    """La découpe est refusée ; le message, en français, dit pourquoi et quoi faire."""


# ---------------------------------------------------------------------------------------------
# Quelles parties ?
# ---------------------------------------------------------------------------------------------


def _actuelles(oeuvre):
    """Les parties actuelles de l'œuvre dont le PDF est là, pas encore coupées."""
    parties = (
        Partie.objets_actifs.filter(oeuvre=oeuvre, remplacee_par__isnull=True, fichier__etat=Fichier.Etat.OK)
        .select_related("fichier", "instrument", "oeuvre")
        .order_by("ordre", "id")
    )
    return [partie for partie in parties if not transposition.est_coupee(partie.pages)]


def analyses_des_feuilles(parties):
    """
    {pk de partie: [analyse de chaque page]} d'après l'import de leur PDF, seulement pour les imports où
    l'analyse a vu une page double : les autres sont écartés par la base, sans lire leur analyse (longue).
    """
    par_import = {}
    for partie in parties:
        if partie.fichier.import_origine_id:
            par_import.setdefault(partie.fichier.import_origine_id, []).append(partie)
    if not par_import:
        return {}
    imports = (
        Import.objects.filter(pk__in=par_import)
        .annotate(texte=Cast("analyse", TextField()))
        .filter(texte__contains='"page_double": true')
        .only("pk", "parties", "proposition", "analyse")
    )
    resultat = {}
    for imp in imports:
        segments = [s for s in (imp.proposition or {}).get("segments") or [] if not s.get("ecarte")]
        fichier_de = dict(Partie.objects.filter(uuid__in=imp.parties or []).values_list("uuid", "fichier_id"))
        pages = (imp.analyse or {}).get("pages") or []
        segment_du_fichier = {
            fichier_de.get(services.uuid_module.UUID(str(uuid))): segment
            for uuid, segment in zip(imp.parties or [], segments, strict=False)
        }
        for partie in par_import[imp.pk]:
            segment = segment_du_fichier.get(partie.fichier_id)
            if segment is not None:
                resultat[partie.pk] = pages[segment["debut"] : segment["fin"] + 1]
    return resultat


def _doubles(analyse):
    return [index for index, page in enumerate(analyse or []) if page.get("page_double")]


@functools.lru_cache(maxsize=1000)
def _tailles(sha256, chemin):
    """(largeur, hauteur) de chaque page d'un PDF de la bibliothèque, en points (un PDF rangé ne change jamais)."""
    import pypdfium2 as pdfium

    from bibliotheque.miniatures import _verrou_pdfium

    with _verrou_pdfium:
        document = pdfium.PdfDocument(str(fichiers.chemin_absolu(chemin)))
        try:
            return tuple(document.get_page_size(index) for index in range(len(document)))
        finally:
            document.close()


def tailles(fichier):
    """Les tailles des pages, ou () si le PDF ne s'ouvre pas (absent, abîmé : la page État le dit)."""
    try:
        return _tailles(fichier.sha256, fichier.chemin)
    except Exception:  # noqa: BLE001 - un PDF illisible ne doit pas empêcher d'ouvrir la fiche de l'œuvre
        logger.warning("Tailles des pages de %s illisibles", fichier.chemin, exc_info=True)
        return ()


def pages_en_paysage(imp):
    """
    Pour chaque page d'un import : est-elle plus large que haute, dans son sens de lecture ? La page de
    vérification y propose la découpe, même quand l'analyse n'a pas reconnu de page double. [] si le PDF est illisible.
    """
    try:
        mesures = _tailles("", imp.chemin_pdf)  # un fichier reçu ne change jamais : son chemin suffit
    except Exception:  # noqa: BLE001 - la page dit déjà que le fichier n'a pas pu être lu
        return []
    return [_paysage(taille, services.rotation_page(imp, index)) for index, taille in enumerate(mesures)]


def _paysage(taille, rotation):
    largeur, hauteur = taille if rotation in (0, 180) else (taille[1], taille[0])
    return largeur > hauteur


def _en_paysage(partie, index, taille):
    return _paysage(taille, partie.pages[index].get("rotation") or 0 if index < len(partie.pages or []) else 0)


def _formats_doubles(parties, analyses):
    """Les formats (en points) des feuilles reconnues doubles, sans répétition."""
    formats = []
    for partie in parties:
        doubles = _doubles(analyses.get(partie.pk))
        if doubles:
            mesures = tailles(partie.fichier)
            for index in doubles:
                if index < len(mesures) and not any(transposition.meme_format(mesures[index], f) for f in formats):
                    formats.append(mesures[index])
    return formats


def a_couper(oeuvre, parties=None):
    """
    Les parties actuelles de l'œuvre à proposer à la découpe : celles où l'analyse a reconnu une feuille
    double, et celles qui ont une feuille en paysage du même format (deux pages côte à côte que l'analyse n'a
    pas reconnues). [] s'il n'y a aucune feuille reconnue : rien ne prouve que ce sont des pages doubles.
    « parties » : celles déjà lues par l'appelant.
    """
    actuelles = _actuelles(oeuvre) if parties is None else [
        p for p in parties if p.fichier.etat == Fichier.Etat.OK and not transposition.est_coupee(p.pages)
    ]
    analyses = analyses_des_feuilles(actuelles)
    if not any(_doubles(analyse) for analyse in analyses.values()):
        return []
    autres = [partie for partie in actuelles if not _doubles(analyses.get(partie.pk))]
    formats = _formats_doubles(actuelles, analyses) if autres else []
    proches = {
        partie.pk
        for partie in autres
        if any(
            _en_paysage(partie, index, taille) and any(transposition.meme_format(taille, f) for f in formats)
            for index, taille in enumerate(tailles(partie.fichier))
        )
    }
    return [partie for partie in actuelles if partie.pk in proches or _doubles(analyses.get(partie.pk))]


# ---------------------------------------------------------------------------------------------
# Demander (site, Claude, validation d'un import)
# ---------------------------------------------------------------------------------------------


def taches_de(oeuvre):
    """Les tâches de découpe de cette œuvre, la plus récente d'abord."""
    return Tache.objects.filter(type=TYPE_TACHE, parametres__oeuvre=str(oeuvre.uuid)).order_by("-id")


def en_cours(oeuvre):
    """La tâche de découpe qui attend ou tourne pour cette œuvre, ou None."""
    return taches_de(oeuvre).filter(etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS]).first()


def demander(oeuvre, parties, *, par, via, nommees=False):
    """
    Confie la découpe de ces parties au worker et renvoie la Tache. Un second clic ne crée pas une seconde
    tâche ; des parties de plus (une autre partie de la même œuvre) font une tâche de plus. « nommees » : la
    personne a désigné ces parties une à une, elles se coupent même si l'analyse n'y a reconnu aucune page double.
    """
    uuids = [str(partie.uuid) for partie in parties]
    if not uuids:
        raise DecoupeImpossible("Aucune partie de ce morceau n'a de page double à couper.")
    with transaction.atomic():
        for tache in taches_de(oeuvre).filter(etat__in=[Tache.Etat.ATTENTE, Tache.Etat.EN_COURS]):
            deja = tache.parametres or {}
            if set(uuids) <= set(deja.get("parties") or []) and (not nommees or deja.get("nommees")):
                return tache
        parametres = {"oeuvre": str(oeuvre.uuid), "parties": uuids, "par": getattr(par, "pk", None), "via": via}
        if nommees:
            parametres["nommees"] = True
        return planifier(TYPE_TACHE, parametres, priorite=PRIORITE)


# ---------------------------------------------------------------------------------------------
# Couper (worker)
# ---------------------------------------------------------------------------------------------


def _version_coupee(partie):
    """La version coupée qui a remplacé cette partie, ou None."""
    suivante = partie.remplacee_par
    return suivante if suivante is not None and versions.nee_de_la_decoupe(suivante, partie) else None


def _points_annotes(partie):
    """{index de feuille: [(x, y)...]} : là où quelqu'un a écrit (une moitié blanche annotée est gardée)."""
    points = {}
    for page, genre, donnees in Annotation.objets_actifs.filter(partie=partie).values_list("page", "type", "donnees"):
        try:
            lus = [(p[0], p[1]) for p in donnees["points"]] if genre in transposition.TRAITS else [(donnees["x"], donnees["y"])]
        except (KeyError, IndexError, TypeError):
            continue
        points.setdefault(page, []).extend(lus)
    return points


def recopier_annotations(partie):
    """
    Les annotations de chaque compte passent de la feuille entière aux pages coupées, au nom de leur
    auteur. Sans effet pour celles qui y sont déjà. Renvoie {"reprises", "hors_pages"}.
    """
    ancienne = versions.version_precedente(partie)
    bilan = {"reprises": 0, "hors_pages": 0}
    if ancienne is None:
        return bilan
    comptes = Annotation.objets_actifs.filter(partie=ancienne).values_list("utilisateur_id", flat=True).distinct()
    for compte in get_user_model().objects.filter(pk__in=list(comptes)).select_related("profil"):
        fait = versions.reprendre_annotations(partie, par=compte, via="systeme")
        for cle in bilan:
            bilan[cle] += fait[cle]
    return bilan


def couper_partie(partie, *, par, via, analyse=None, formats=(), toutes=False):
    """
    Coupe les feuilles doubles d'une partie rangée : nouvelle version, ordre de lecture, réglages et
    annotations transposés. Renvoie {"etat": "coupee" | "deja" | "rien", ...}. « analyse » : celle de ses
    pages (analyses_des_feuilles) ; « formats » : ceux des feuilles doubles de l'œuvre ; « toutes » : toutes
    ses pages en paysage, même sans feuille reconnue double (demandé pour cette partie). Lève
    DecoupeImpossible.
    """
    partie = Partie.objects.select_related("fichier", "oeuvre", "instrument", "remplacee_par__fichier").get(pk=partie.pk)
    if partie.supprime:
        return {"etat": "rien", "raison": "à la corbeille"}
    coupee = _version_coupee(partie)
    if coupee is not None:  # faite, ou commencée puis interrompue : il peut manquer des annotations
        return {"etat": "deja", "partie": str(coupee.uuid), **(recopier_annotations(coupee) if not coupee.supprime else {})}
    if transposition.est_coupee(partie.pages):
        return {"etat": "deja", "partie": str(partie.uuid)}
    if partie.remplacee_par_id is not None:
        return {"etat": "rien", "raison": "remplacée entre-temps par une autre version"}

    nom = f"« {partie.libelle_affiche} »"
    source = fichiers.chemin_absolu(partie.fichier.chemin)
    if not source.is_file():
        raise DecoupeImpossible(f"le PDF de {nom} est introuvable sur le NAS (voyez la page État).")
    decoupe = importlib.import_module("importation.decoupe")  # numpy et scipy : seulement dans le worker
    nb_pages = partie.fichier.nb_pages
    pages = [*(partie.pages or []), *(versions.page_vierge() for _ in range(nb_pages))][:nb_pages]
    doubles = _doubles(analyse)

    def relire(index):
        # Une rotation choisie par quelqu'un est la bonne ; celle de l'analyse d'alors se relit.
        rotation = pages[index].get("rotation") or 0
        lue = (analyse[index].get("rotation") or 0) if analyse and index < len(analyse) else None
        return services.sens_relu(source, index) if lue == rotation else rotation

    try:
        feuilles = decoupe.etudier(
            source, 0, nb_pages - 1,
            rotations={index: page.get("rotation") or 0 for index, page in enumerate(pages)},
            doubles=() if toutes else doubles, formats=() if toutes else formats,
            garder=_points_annotes(partie), relire=relire,
        )  # fmt: skip
    except decoupe.FeuilleIllisible:
        raise DecoupeImpossible(f"le PDF de {nom} ne s'ouvre pas : remplacez-le par une meilleure copie.") from None
    if not feuilles:
        return {"etat": "rien", "raison": _pourquoi_entiere(partie, doubles, formats, toutes)}

    contenu = services.extraire_pages(source, 0, nb_pages - 1, feuilles=feuilles)
    try:
        services.verifier_rendu(contenu, f"la partie {nom}, coupée en deux")
    except services.ValidationImpossible as erreur:
        raise DecoupeImpossible(str(erreur)) from erreur
    nouvelles = decoupe.pages_coupees(pages, feuilles)
    standard = fichiers.chemin_partie(partie.oeuvre.titre, partie.oeuvre.compositeur, partie.libelle_affiche)
    chemin, existant, empreinte = services._ranger_fichier(contenu, standard)
    statistiques = fichiers.chemin_absolu(chemin).stat()
    element = {"chemin": chemin, "taille": statistiques.st_size, "mtime": statistiques.st_mtime}
    with transaction.atomic():
        fichier = existant or Fichier.objects.filter(sha256=empreinte).first()
        if fichier is None:
            fichier = Fichier.objects.create(
                sha256=empreinte, nb_pages=len(nouvelles), import_origine=partie.fichier.import_origine, **element
            )
        elif fichier.etat != Fichier.Etat.OK or fichier.chemin != chemin:
            fichier = services._retablir_fichier(fichier, element, avec="la découpe de ses pages doubles", par=par, via=via)
        try:
            nouvelle = versions.remplacer_partie(partie, fichier, par=par, via=via, pages=nouvelles, coupee=True)
        except versions.RemplacementImpossible as erreur:  # corbeille ou remplacement pendant la fabrication
            raise DecoupeImpossible(f"{nom} a changé pendant la découpe : {erreur}") from erreur
        # La feuille entière laisse le nom standard aux pages coupées et va dans « Anciennes versions/ ».
        planifier_rangement(f"pages doubles de « {partie.libelle_affiche} » coupées ({partie.oeuvre.titre})")
    return {
        "etat": "coupee",
        "partie": str(nouvelle.uuid),
        "feuilles": nb_pages,
        "pages": len(nouvelles),
        "blanches": sum(feuille.blanches for feuille in feuilles.values()),
        **recopier_annotations(nouvelle),
    }


def _pourquoi_entiere(partie, doubles, formats, toutes):
    """Pourquoi aucune feuille de cette partie n'a été coupée, en quelques mots."""
    largeurs = [taille for index, taille in enumerate(tailles(partie.fichier)) if _en_paysage(partie, index, taille)]
    if not largeurs:
        return "aucune de ses pages n'est en largeur"
    if not toutes and not doubles and not any(transposition.meme_format(taille, f) for taille in largeurs for f in formats):
        return "ses feuilles n'ont pas le format des pages doubles de ce morceau"
    return "aucune bande blanche n'y sépare deux pages (la musique traverse le milieu, ou la feuille est blanche)"


def executer(tache):
    """
    Corps de la tâche « couper_pages_doubles ». Une partie qui ne peut pas être coupée est notée et n'arrête
    pas les autres. Disque plein, base occupée : la tâche échoue et sera réessayée (§10.1).
    """
    parametres = tache.parametres or {}
    par = services.utilisateur_par_id(parametres.get("par"))
    via = parametres.get("via") or "web"
    parties = {
        str(partie.uuid): partie
        for partie in Partie.objects.filter(uuid__in=parametres.get("parties") or []).select_related("fichier", "oeuvre")
    }
    demandees = [parties[uuid] for uuid in parametres.get("parties") or [] if uuid in parties]
    analyses = analyses_des_feuilles(demandees)
    formats = _formats_doubles([p for p in demandees if p.fichier.etat == Fichier.Etat.OK], analyses)
    # Tâche reprise après un arrêt du NAS : le bilan continue là où il en était.
    bilan = {"coupees": 0, "feuilles": 0, "pages": 0, "blanches": 0, "annotations": 0}
    bilan.update({cle: valeur for cle, valeur in (tache.resultat or {}).items() if cle in bilan})
    deja, laissees, echecs = 0, [], []
    for rang, partie in enumerate(demandees):
        point_de_controle()
        tache.resultat = {"fait": rang, "total": len(demandees), **bilan}
        tache.save(update_fields=["resultat"])
        try:
            analyse = analyses.get(partie.pk)
            # Rien de reconnu dans cette partie, mais quelqu'un l'a désignée : toutes ses pages en largeur.
            toutes = not formats or (bool(parametres.get("nommees")) and not _doubles(analyse))
            fait = couper_partie(partie, par=par, via=via, analyse=analyse, formats=formats, toutes=toutes)
        except DecoupeImpossible as erreur:
            echecs.append({"partie": str(partie.uuid), "libelle": partie.libelle_affiche, "message": str(erreur)})
            continue
        except Exception as erreur:
            if services.disque_plein(erreur):
                raise RuntimeError(
                    "Le disque du NAS est plein : les pages coupées n'ont pas pu être rangées. L'administrateur doit libérer "
                    "de la place (Corbeille de DSM, fichiers inutiles) ; la découpe reprendra où elle s'est arrêtée."
                ) from erreur
            if isinstance(erreur, OperationalError):
                raise  # base occupée : nouvel essai
            logger.exception("Découpe de la partie %s impossible", partie.uuid)
            echecs.append(
                {
                    "partie": str(partie.uuid),
                    "libelle": partie.libelle_affiche,
                    "message": f"le PDF de « {partie.libelle_affiche} » n'a pas pu être coupé ; il reste tel qu'il était.",
                }
            )
            continue
        bilan["annotations"] += fait.get("reprises", 0)
        if fait["etat"] == "coupee":
            bilan["coupees"] += 1
            bilan["feuilles"] += fait["feuilles"]
            bilan["pages"] += fait["pages"]
            bilan["blanches"] += fait["blanches"]
        elif fait["etat"] == "deja":
            deja += 1
        else:
            laissees.append({"partie": str(partie.uuid), "libelle": partie.libelle_affiche, "message": fait["raison"]})
    return {
        "fait": len(demandees),
        "total": len(demandees),
        **bilan,
        "deja": deja,
        "laissees": laissees,
        "echecs": echecs,
        "resume": _resume(**bilan, deja=deja, laissees=laissees, echecs=echecs),
    }


def _pluriel(nombre, singulier, pluriel=None):
    return f"{nombre} {singulier if nombre < 2 else pluriel or singulier + 's'}"


def _resume(*, coupees, feuilles, pages, blanches, annotations, deja, laissees, echecs):
    """La phrase montrée sur la fiche, à la page État et par Claude."""
    if coupees:
        phrases = [
            f"{_pluriel(coupees, 'partie coupée', 'parties coupées')} en deux : {_pluriel(feuilles, 'feuille')}, "
            f"{_pluriel(pages, 'page')}"
        ]
        if blanches:
            phrases.append(services.phrase_moities_blanches(blanches).rstrip("."))
    elif deja:
        phrases = [f"{_pluriel(deja, 'partie déjà coupée', 'parties déjà coupées')}"]
    else:
        phrases = ["Aucune partie coupée"]
    if annotations:
        phrases.append(f"{_pluriel(annotations, 'annotation recopiée', 'annotations recopiées')} sur les pages coupées")
    phrases += [f"{e['libelle']} : laissée entière, {e['message']}" for e in laissees]
    phrases += [e["message"][:1].upper() + e["message"][1:].rstrip(".") for e in echecs]
    return ". ".join(phrases) + "."


# ---------------------------------------------------------------------------------------------
# Revenir à la feuille entière
# ---------------------------------------------------------------------------------------------


def feuille_entiere_de(partie):
    """La version d'avant la découpe à laquelle on peut revenir, ou None."""
    if partie.supprime or partie.remplacee_par_id is not None or not transposition.est_coupee(partie.pages):
        return None
    ancienne = versions.version_precedente(partie)
    return ancienne if ancienne is not None and versions.nee_de_la_decoupe(partie, ancienne) else None


def revenir(partie, *, par, via):
    """
    Remet la feuille entière à la place de sa version coupée, qui va à la corbeille avec les annotations
    faites depuis. L'ancienne version redevient la version actuelle, avec ses propres annotations et les
    choix « ma partie ». Renvoie l'ancienne version. Lève DecoupeImpossible.

    Même droit que pour remplacer le PDF, et que pour mettre la version coupée à la corbeille (ActionInterdite).
    """
    with transaction.atomic():
        partie = Partie.objects.select_related("fichier", "oeuvre").get(pk=partie.pk)
        ancienne = feuille_entiere_de(partie)
        if ancienne is None:
            raise DecoupeImpossible(
                "Cette partie n'a pas de feuille entière à remettre : elle a été coupée dès son import, ou remplacée depuis."
            )
        if par is not None:
            droits.verifier_remplacement(par, partie)
            droits.verifier_suppression(par, partie)
        ancienne.remplacee_par = None
        ancienne.save()
        for choix in ChoixPartie.objets_actifs.filter(partie=partie):
            choix.partie = ancienne
            choix.save()
        corbeille.mettre_a_la_corbeille(partie, par=par, via=via)
        historique.tracer(
            "modifier",
            ancienne,
            par=par,
            via=via,
            resume=f"Retour à la feuille entière pour « {ancienne} » : les pages coupées sont à la corbeille.",
            details={"coupee": str(partie.uuid)},
        )
        planifier_rangement(f"retour à la feuille entière ({ancienne.libelle_affiche})")
    return ancienne
