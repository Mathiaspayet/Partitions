"""
Livrets et exports annotés (architecture §8.3), fabriqués par le worker (tâches livret_setlist et
exporter_annote, web/taches.py) : seul le worker écrit dans la bibliothèque (§11).

Paramètres des tâches :
- livret_setlist : {"setlist": uuid} ou {"oeuvre": uuid}, plus {"utilisateur": pk, "annotations": bool, "par": pk} ;
- exporter_annote : {"partie": uuid, "utilisateur": pk, "par": pk}.
Résultat : {"chemin": "Exports/Livrets/....pdf", "pages": n, "resume": "..."}.
"""
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque import fichiers
from bibliotheque.models import Annotation, Fichier, Oeuvre, Partie, Setlist

from . import setlists_etat
from .correspondances import TACET, Correspondances
from .ecritures import nom_compte
from .pdf import livret

DOSSIER_LIVRETS = "Exports/Livrets"
DOSSIER_ANNOTES = "Exports/Annotés"


class ExportImpossible(Exception):
    """L'objet demandé n'existe plus (ou est à la corbeille) : message lisible pour la page."""


def _annotations(partie, utilisateur):
    """Annotations de ce compte sur cette partie, par page (les liens de saut ne sont jamais imprimés)."""
    par_page = {}
    lignes = Annotation.objets_actifs.filter(partie=partie, utilisateur=utilisateur).exclude(type=Annotation.Type.LIEN)
    for annotation in lignes.order_by("cree_le_client", "id"):
        par_page.setdefault(annotation.page, []).append((annotation.type, annotation.donnees))
    return par_page


def _rotations(partie):
    return [int((reglage or {}).get("rotation") or 0) for reglage in (partie.pages or [])]


def morceau_partie(partie, utilisateur, *, titre, annotations=True, **champs):
    """Un Morceau du livret pour une partie (fichier absent : page « Partition manquante »)."""
    morceau = livret.Morceau(titre=titre, libelle=partie.libelle_affiche, **champs)
    if partie.fichier.etat != Fichier.Etat.OK:
        morceau.special = f"Partition manquante : {titre}"
        return morceau
    morceau.chemin = str(partie.fichier.chemin_absolu)
    morceau.rotations = _rotations(partie)
    if annotations:
        morceau.annotations = _annotations(partie, utilisateur)
    return morceau


def _texte_special(morceau):
    """Texte de la page d'un élément sans partie (navigation.preparer_setlist)."""
    etat, titre = morceau["etat"], morceau["titre"]
    if etat == "pause":
        return titre or "Pause"
    if etat == "texte":
        return titre or "Note"
    if etat == "tacet":
        return f"Tacet : {titre}"
    if etat == "fichier_manquant":
        return f"Partition manquante : {titre}"
    if etat == "corbeille":
        return f"À la corbeille : {titre}"
    if etat == "supprimee":
        return titre
    return f"Pas de partie : {titre}"


def morceaux_setlist(setlist, utilisateur, *, annotations=True):
    elements = setlist.elements or []
    correspondances = Correspondances()
    oeuvres = setlists_etat.oeuvres_des_elements(elements)
    ensemble = setlist.ensemble if setlist.ensemble_id else None
    resultat = []
    for morceau in setlists_etat.morceaux_pour(
        utilisateur, elements, oeuvres=oeuvres, correspondances=correspondances, ensemble=ensemble
    ):
        champs = {"numero": morceau["numero"], "total": morceau["total"] if morceau["numero"] else None}
        partie = morceau.get("objet_partie")
        if morceau["etat"] == "partie" and partie is not None:
            resultat.append(
                morceau_partie(partie, utilisateur, titre=morceau["titre"], annotations=annotations, note="", **champs)
            )
        else:
            resultat.append(
                livret.Morceau(titre=morceau["titre"] or "Pause", special=_texte_special(morceau), note=morceau["note"], **champs)
            )
    return resultat


def _ecrire(dossier, nom, contenu):
    return fichiers.ecrire_nouveau(f"{dossier}/{fichiers.nom_de_fichier(nom)}.pdf", contenu)


def livret_setlist(setlist_uuid, utilisateur, *, annotations=True):
    setlist = Setlist.objets_actifs.filter(uuid=setlist_uuid).select_related("ensemble").first()
    if setlist is None:
        raise ExportImpossible("Cette setlist n'existe plus ou est à la corbeille.")
    compte = nom_compte(utilisateur)
    morceaux = morceaux_setlist(setlist, utilisateur, annotations=annotations)
    lignes = []
    quand = " · ".join(
        v
        for v in (
            date_format(setlist.date, "l j F Y") if setlist.date else "",
            setlist.heure.strftime("%H h %M") if setlist.heure else "",
            setlist.lieu,
        )
        if v
    )
    if quand:
        lignes.append(quand)
    if setlist.ensemble_id:
        lignes.append(setlist.ensemble.nom)
    lignes.append(f"Parties de {compte}")
    contenu = livret.produire(morceaux, sommaire={"titre": setlist.titre, "lignes": lignes}, titre_document=setlist.titre)
    date = (setlist.date or timezone.localdate()).isoformat()
    chemin = _ecrire(DOSSIER_LIVRETS, f"{date} {setlist.titre} - {compte}", contenu)
    nb = sum(1 for m in morceaux if m.chemin)
    return {
        "chemin": chemin,
        "resume": f"Livret de « {setlist.titre} » pour {compte} : {len(morceaux)} élément(s), dont {nb} partition(s).",
    }


def livret_oeuvre(oeuvre_uuid, utilisateur, *, annotations=True):
    oeuvre = Oeuvre.objets_actifs.filter(uuid=oeuvre_uuid).first()
    if oeuvre is None:
        raise ExportImpossible("Cette œuvre n'existe plus ou est à la corbeille.")
    compte = nom_compte(utilisateur)
    trouvee = Correspondances([oeuvre]).partie(utilisateur, oeuvre)
    if trouvee is None or trouvee == TACET:
        raise ExportImpossible(f"Pas de partie de « {oeuvre.titre} » pour {compte} : choisissez-en une sur la fiche de l'œuvre.")
    morceau = morceau_partie(trouvee, utilisateur, titre=oeuvre.titre, annotations=annotations)
    contenu = livret.produire([morceau], titre_document=oeuvre.titre)
    chemin = _ecrire(DOSSIER_LIVRETS, f"{timezone.localdate().isoformat()} {oeuvre.titre} - {compte}", contenu)
    return {"chemin": chemin, "resume": f"Livret de « {oeuvre.titre} » ({trouvee.libelle_affiche}) pour {compte}."}


def exporter_annote(partie_uuid, utilisateur):
    partie = Partie.objets_actifs.filter(uuid=partie_uuid).select_related("oeuvre", "fichier", "instrument").first()
    if partie is None:
        raise ExportImpossible("Cette partie n'existe plus ou est à la corbeille.")
    compte = nom_compte(utilisateur)
    morceau = morceau_partie(partie, utilisateur, titre=partie.oeuvre.titre)
    if morceau.special:
        raise ExportImpossible(f"Le fichier de cette partie est introuvable ({partie.fichier.chemin}).")
    contenu = livret.produire([morceau], titre_document=f"{partie.oeuvre.titre} - {partie.libelle_affiche}")
    chemin = _ecrire(DOSSIER_ANNOTES, f"{partie.oeuvre.titre} - {partie.libelle_affiche} - {compte}", contenu)
    nb = sum(len(v) for v in morceau.annotations.values())
    return {"chemin": chemin, "resume": f"Export annoté de « {partie.oeuvre.titre} » ({partie.libelle_affiche}) : {nb} annotation(s) de {compte}."}


def compte(pk):
    utilisateur = get_user_model().objects.filter(pk=pk, is_active=True).first()
    if utilisateur is None:
        raise ExportImpossible("Ce compte n'existe plus.")
    return utilisateur
