"""
Gestionnaires des tâches de l'application « importation » (exécutées par le worker, §10.1).

- recevoir_arrivee : un envoi (web, tablette, Claude) passe de <DONNEES>/arrivees/ à Originaux/ ;
- analyser_import : analyse des pages et proposition de découpage ;
- valider_import : rangement dans la bibliothèque après la vérification ;
- importer_dossier : copie d'un dossier du NAS.

Chaque gestionnaire reçoit la Tache et renvoie un dictionnaire (rangé dans tache.resultat). Tous
peuvent être relancés sans dégât (le worker réessaie une tâche en échec).

Si l'analyse fait tomber le worker (page géante rendue en mémoire, plantage de PDFium), son « except »
ne tourne jamais : analyse_plantee() met alors l'import « en erreur » avec un message clair, comme
services.analyser() le fait pour une erreur ordinaire (§10.1). De même, validation_plantee() écrit sur
l'import pourquoi sa validation n'a pas abouti (il reste « à vérifier »).
"""
from bibliotheque.taches import apres_plantage, gestionnaire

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


@apres_plantage("analyser_import")
def analyse_plantee(tache, definitif):
    imp = _import_de(tache)
    if imp is None or imp.etat not in (Import.Etat.ANALYSE, Import.Etat.ERREUR):
        return
    if definitif:
        message = (
            "L'analyse de ce fichier a fait s'arrêter le service d'import à chaque essai (fichier sans doute "
            "trop gros pour la mémoire du NAS, ou abîmé). Vérifiez l'import à la main, ou supprimez-le et "
            "envoyez une version plus légère (par exemple un scan à 300 ppp)."
        )
    else:
        message = (
            "L'analyse de ce fichier a fait s'arrêter le service d'import (fichier sans doute trop gros pour "
            "la mémoire du NAS, ou abîmé). Elle sera réessayée ; si l'erreur revient, vérifiez quand même "
            "l'import à la main."
        )
    services.mettre_en_erreur(imp, message)


@apres_plantage("valider_import")
def validation_plantee(tache, definitif):
    """
    La validation a fait tomber le worker (scan trop gros pour la mémoire du NAS, en général) : son
    « except » n'a jamais tourné. L'import le dit, sans changer d'état (il reste « à vérifier » : on peut
    corriger la proposition, écarter l'import ou attendre le nouvel essai).
    """
    imp = _import_de(tache)
    if imp is None or imp.etat not in (Import.Etat.A_VERIFIER, Import.Etat.ERREUR):
        return
    if definitif:
        message = (
            "La validation a fait s'arrêter le service d'import à chaque essai (fichier sans doute trop gros "
            "pour la mémoire du NAS). Coupez le PDF en plusieurs fichiers plus petits, ou scannez-le à "
            "300 ppp, puis déposez-les ; vous pouvez écarter cet import."
        )
    else:
        message = (
            "La validation a fait s'arrêter le service d'import (fichier sans doute trop gros pour la mémoire "
            "du NAS). Elle sera réessayée dans quelques minutes."
        )
    services.noter_message(imp, message)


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
