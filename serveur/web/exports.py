"""
Livrets, exports annotés et feuilles de setlist (architecture §8.3), fabriqués par le worker (tâches
livret_setlist, exporter_annote et feuille_setlist, web/taches.py) : seul le worker écrit dans la
bibliothèque (§11).

Paramètres des tâches :
- livret_setlist : {"setlist": uuid} ou {"oeuvre": uuid}, plus {"utilisateur": pk, "annotations": bool, "par": pk} ;
- exporter_annote : {"partie": uuid, "utilisateur": pk, "par": pk} ;
- feuille_setlist : {"setlist": uuid, "par": pk}.
Résultat : {"chemin": "Exports/Livrets/....pdf", "sha256": "...", "resume": "...", "oeuvres": [uuid...]}.

Un document ne montre que ce que voit le compte pour qui il est fait (§4.7) : les autres morceaux y gardent
leur place, sous le titre « Pas dans vos groupes ». « oeuvres » note les morceaux nommés dedans : le PDF ne
se télécharge que par ceux qui les voient tous (web.vues.exports.peut_ouvrir).

Les exports ne s'empilent pas : quand un document est fabriqué de nouveau (même livret, même export,
même feuille), la version précédente que l'appli avait fabriquée est effacée si personne ne l'a
modifiée (§3.6 g, retirer_exports_remplaces). Sa tâche garde la trace « remplace_par ».
"""
import hashlib
import logging

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.formats import date_format

from bibliotheque import droits, fichiers
from bibliotheque.models import Annotation, Fichier, Oeuvre, Partie, Setlist, Tache

from . import setlists_etat
from .correspondances import TACET, Correspondances
from .ecritures import nom_compte
from .pdf import feuille, livret

DOSSIER_LIVRETS = fichiers.DOSSIER_LIVRETS
DOSSIER_ANNOTES = fichiers.DOSSIER_ANNOTES
DOSSIER_FEUILLES = fichiers.DOSSIER_FEUILLES

journal = logging.getLogger("partitions.exports")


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
    regard = droits.Regard(utilisateur)
    elements = setlists_etat.elements_lisibles(setlist.elements, regard)
    correspondances = Correspondances()
    oeuvres = setlists_etat.oeuvres_des_elements(elements, regard)
    ensemble = setlist.ensemble if setlist.ensemble_id else None
    resultat = []
    for morceau in setlists_etat.morceaux_pour(
        utilisateur, elements, oeuvres=oeuvres, correspondances=correspondances, ensemble=ensemble
    ):
        champs = {"numero": morceau["numero"], "total": morceau["total"] if morceau["numero"] else None}
        partie = morceau.get("objet_partie")
        cachee = morceau["titre"] == setlists_etat.TITRE_CACHEE
        if morceau["etat"] == "partie" and partie is not None:
            resultat.append(
                morceau_partie(partie, utilisateur, titre=morceau["titre"], annotations=annotations, note="", **champs)
            )
        else:
            resultat.append(
                livret.Morceau(titre=morceau["titre"] or "Pause", special=morceau["titre"] if cachee else _texte_special(morceau), note=morceau["note"], **champs)
            )
    return resultat


def oeuvres_nommees(setlist, regard):
    """Les œuvres de la setlist que « regard » voit : celles dont le titre figure dans le document fabriqué pour lui."""
    oeuvres = setlists_etat.oeuvres_des_elements(setlist.elements or [], regard)
    return sorted(uuid for uuid, oeuvre in oeuvres.items() if not setlists_etat.est_cachee(oeuvre))


def _ecrire(dossier, nom, contenu):
    """Écrit le PDF (sans jamais écraser) ; renvoie {"chemin", "sha256"} pour le résultat de la tâche."""
    chemin = fichiers.ecrire_nouveau(f"{dossier}/{fichiers.nom_de_fichier(nom)}.pdf", contenu)
    return {"chemin": chemin, "sha256": hashlib.sha256(contenu).hexdigest()}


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
    regard = droits.Regard(utilisateur)
    if setlist.ensemble_id and regard.est_visible(setlist.ensemble):
        lignes.append(setlist.ensemble.nom)
    lignes.append(f"Parties de {compte}")
    contenu = livret.produire(morceaux, sommaire={"titre": setlist.titre, "lignes": lignes}, titre_document=setlist.titre)
    date = (setlist.date or timezone.localdate()).isoformat()
    ecrit = _ecrire(DOSSIER_LIVRETS, f"{date} {setlist.titre} - {compte}", contenu)
    nb = sum(1 for m in morceaux if m.chemin)
    return ecrit | {
        "resume": f"Livret de « {setlist.titre} » pour {compte} : {len(morceaux)} élément(s), dont {nb} partition(s).",
        "oeuvres": oeuvres_nommees(setlist, regard),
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
    ecrit = _ecrire(DOSSIER_LIVRETS, f"{timezone.localdate().isoformat()} {oeuvre.titre} - {compte}", contenu)
    return ecrit | {"resume": f"Livret de « {oeuvre.titre} » ({trouvee.libelle_affiche}) pour {compte}.", "oeuvres": [str(oeuvre.uuid)]}


def exporter_annote(partie_uuid, utilisateur):
    partie = Partie.objets_actifs.filter(uuid=partie_uuid).select_related("oeuvre", "fichier", "instrument").first()
    if partie is None:
        raise ExportImpossible("Cette partie n'existe plus ou est à la corbeille.")
    compte = nom_compte(utilisateur)
    morceau = morceau_partie(partie, utilisateur, titre=partie.oeuvre.titre)
    if morceau.special:
        raise ExportImpossible(f"Le fichier de cette partie est introuvable ({partie.fichier.chemin}).")
    contenu = livret.produire([morceau], titre_document=f"{partie.oeuvre.titre} - {partie.libelle_affiche}")
    ecrit = _ecrire(DOSSIER_ANNOTES, f"{partie.oeuvre.titre} - {partie.libelle_affiche} - {compte}", contenu)
    nb = sum(len(v) for v in morceau.annotations.values())
    return ecrit | {
        "resume": f"Export annoté de « {partie.oeuvre.titre} » ({partie.libelle_affiche}) : {nb} annotation(s) de {compte}.",
        "oeuvres": [str(partie.oeuvre.uuid)],
    }


def feuille_setlist(setlist_uuid, par=None):
    """La feuille A4 de la setlist, gardée dans Exports/Feuilles/ telle que la voit celui qui l'a demandée."""
    setlist = Setlist.objets_actifs.filter(uuid=setlist_uuid).select_related("ensemble").first()
    if setlist is None:
        raise ExportImpossible("Cette setlist n'existe plus ou est à la corbeille.")
    date = (setlist.date or timezone.localdate()).isoformat()
    regard = droits.Regard(par) if par is not None else None
    ecrit = _ecrire(DOSSIER_FEUILLES, f"{date} {setlist.titre}", feuille.produire(setlist, regard))
    return ecrit | {
        "resume": f"Feuille de « {setlist.titre} » rangée dans {DOSSIER_FEUILLES}/.",
        "oeuvres": oeuvres_nommees(setlist, regard),
    }


# ---------------------------------------------------------------------------
# Les exports ne s'empilent pas (§3.6 g)
# ---------------------------------------------------------------------------


def cle_document(tache):
    """Ce qui fait « le même document » : même type, même objet, même compte (et même choix d'annotations)."""
    parametres = tache.parametres if isinstance(tache.parametres, dict) else {}
    if tache.type == "livret_setlist":
        return (parametres.get("setlist"), parametres.get("oeuvre"), parametres.get("utilisateur"),
                bool(parametres.get("annotations", True)))
    if tache.type == "exporter_annote":
        return (parametres.get("partie"), parametres.get("utilisateur"))
    if tache.type == "feuille_setlist":
        return (parametres.get("setlist"),)
    return None


def retirer_exports_remplaces(tache, resultat):
    """
    Après une fabrication réussie : les versions précédentes du même document, fabriquées par l'appli
    et jamais modifiées depuis (empreinte notée dans leur tâche), sont effacées. Un fichier modifié,
    déplacé ou remplacé à la main reste. Renvoie les chemins effacés.
    """
    cle = cle_document(tache)
    if cle is None or not isinstance(resultat, dict) or not resultat.get("chemin"):
        return []
    effaces = []
    anciennes = Tache.objects.filter(type=tache.type, etat=Tache.Etat.TERMINEE, pk__lt=tache.pk).order_by("id")
    for ancienne in anciennes:
        precedent = ancienne.resultat if isinstance(ancienne.resultat, dict) else {}
        chemin = precedent.get("chemin")
        if cle_document(ancienne) != cle or not chemin or precedent.get("remplace_par") or chemin == resultat["chemin"]:
            continue
        if not precedent.get("sha256"):
            continue  # fabriqué avant que l'empreinte soit notée : on ne sait pas s'il a changé, il reste
        try:
            if fichiers.supprimer_export(chemin, empreinte=precedent["sha256"]):
                effaces.append(chemin)
        except (OSError, fichiers.EcritureInterdite) as refus:
            journal.info("Export précédent gardé (%s) : %s", chemin, refus)
            continue
        precedent["remplace_par"] = tache.pk
        ancienne.resultat = precedent
        ancienne.save(update_fields=["resultat"])
    return effaces


def compte(pk):
    utilisateur = get_user_model().objects.filter(pk=pk, is_active=True).first()
    if utilisateur is None:
        raise ExportImpossible("Ce compte n'existe plus.")
    return utilisateur
