"""
Gestionnaires des tâches de l'application « importation » (exécutées par le worker, §10.1).

- recevoir_arrivee : un envoi (web, tablette, Claude) passe de <DONNEES>/arrivees/ à Originaux/ ;
- analyser_import : analyse des pages et proposition de découpage ;
- valider_import : rangement dans la bibliothèque après la vérification ;
- importer_dossier : copie d'un dossier du NAS.

Chaque gestionnaire reçoit la Tache et renvoie un dictionnaire (rangé dans tache.resultat). Tous
peuvent être relancés sans dégât (le worker réessaie une tâche en échec).
"""
from bibliotheque.taches import gestionnaire

from . import dossier, services
from .models import Import


def _import_de(tache):
    """L'Import nommé par la tâche, ou None s'il n'existe plus."""
    return Import.objects.filter(uuid=(tache.parametres or {}).get("import")).first()


@gestionnaire("recevoir_arrivee")
def recevoir_arrivee(tache):
    imp = _import_de(tache)
    if imp is None:
        return {"introuvable": True}
    return services.traiter_arrivee(imp)


@gestionnaire("analyser_import")
def analyser_import(tache):
    imp = _import_de(tache)
    if imp is None:
        return {"introuvable": True}
    return services.analyser(imp, tache=tache)


@gestionnaire("valider_import")
def valider_import(tache):
    imp = _import_de(tache)
    if imp is None:
        return {"introuvable": True}
    parametres = tache.parametres or {}
    par = services.utilisateur_par_id(parametres.get("par"))
    via = parametres.get("via") or "web"
    return services.executer_validation(imp, par=par, via=via)


@gestionnaire("importer_dossier")
def importer_dossier(tache):
    parametres = tache.parametres or {}
    utilisateur = services.utilisateur_par_id(parametres.get("utilisateur"))
    try:
        return dossier.importer(parametres.get("chemin") or "", utilisateur=utilisateur, tache=tache)
    except dossier.CheminRefuse as erreur:
        # Pas de nouvel essai : le dossier a disparu ou n'est plus partagé.
        return {"erreur": str(erreur)}
