"""
Tâches du worker propres aux pages web : livrets, exports annotés et feuilles de setlist (§8.3, §9).

Chaque gestionnaire reçoit la Tache et renvoie un dictionnaire rangé dans Tache.resultat ; une
ExportImpossible (setlist supprimée...) fait échouer la tâche avec un message lisible. Après une
fabrication réussie, la version précédente du même document est effacée si personne ne l'a
modifiée (§3.6 g) : les exports ne s'empilent pas.
"""
from bibliotheque.taches import gestionnaire

from . import exports


def _ranger(tache, resultat):
    effaces = exports.retirer_exports_remplaces(tache, resultat)
    if effaces:
        resultat["remplaces"] = effaces
        resultat["resume"] += f" {len(effaces)} version(s) précédente(s) effacée(s)."
    return resultat


@gestionnaire("livret_setlist")
def livret_setlist(tache):
    parametres = tache.parametres or {}
    utilisateur = exports.compte(parametres.get("utilisateur"))
    annotations = bool(parametres.get("annotations", True))
    if parametres.get("oeuvre"):
        return _ranger(tache, exports.livret_oeuvre(parametres["oeuvre"], utilisateur, annotations=annotations))
    return _ranger(tache, exports.livret_setlist(parametres.get("setlist"), utilisateur, annotations=annotations))


@gestionnaire("exporter_annote")
def exporter_annote(tache):
    parametres = tache.parametres or {}
    return _ranger(tache, exports.exporter_annote(parametres.get("partie"), exports.compte(parametres.get("utilisateur"))))


@gestionnaire("feuille_setlist")
def feuille_setlist(tache):
    parametres = tache.parametres or {}
    par = exports.compte(parametres["par"]) if parametres.get("par") else None
    return _ranger(tache, exports.feuille_setlist(parametres.get("setlist"), par))
