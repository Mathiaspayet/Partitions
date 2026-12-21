"""
Tâches du worker propres aux pages web : livrets et exports annotés (§8.3, §9).

Chaque gestionnaire reçoit la Tache et renvoie un dictionnaire rangé dans Tache.resultat ; une
ExportImpossible (setlist supprimée...) fait échouer la tâche avec un message lisible.
"""
from bibliotheque.taches import gestionnaire

from . import exports


@gestionnaire("livret_setlist")
def livret_setlist(tache):
    parametres = tache.parametres or {}
    utilisateur = exports.compte(parametres.get("utilisateur"))
    annotations = bool(parametres.get("annotations", True))
    if parametres.get("oeuvre"):
        return exports.livret_oeuvre(parametres["oeuvre"], utilisateur, annotations=annotations)
    return exports.livret_setlist(parametres.get("setlist"), utilisateur, annotations=annotations)


@gestionnaire("exporter_annote")
def exporter_annote(tache):
    parametres = tache.parametres or {}
    return exports.exporter_annote(parametres.get("partie"), exports.compte(parametres.get("utilisateur")))
