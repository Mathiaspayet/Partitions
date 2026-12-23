"""
Gestionnaires des tâches de l'application « importation » (exécutées par le worker, §10.1).

- recevoir_arrivee : un envoi (web, tablette, Claude) passe de <DONNEES>/arrivees/ à Originaux/ ;
- analyser_import : analyse des pages et proposition de découpage ;
- valider_import : rangement dans la bibliothèque après la vérification ;
- importer_dossier : copie d'un dossier du NAS ;
- couper_pages_doubles : les feuilles doubles de parties déjà rangées deviennent deux pages (pages_doubles.py).

Chaque gestionnaire reçoit la Tache et renvoie un dictionnaire (rangé dans tache.resultat). Tous
peuvent être relancés sans dégât (le worker réessaie une tâche en échec).

Si l'analyse fait tomber le worker (page géante rendue en mémoire, plantage de PDFium), son « except »
ne tourne jamais : analyse_plantee() met alors l'import « en erreur » avec un message clair, comme
services.analyser() le fait pour une erreur ordinaire (§10.1). De même, reception_plantee() dit pourquoi un
fichier reçu n'avance pas, et validation_plantee() écrit sur l'import pourquoi sa validation n'a pas abouti
(il reste « à vérifier »).
"""
from bibliotheque.taches import apres_plantage, gestionnaire

from . import dossier, pages_doubles, services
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


@apres_plantage("recevoir_arrivee")
def reception_plantee(tache, definitif):
    """
    La réception a fait tomber le worker (photo géante à convertir, le plus souvent). L'import reste « reçu »
    tant que la tâche sera réessayée (traiter_arrivee ne reprend que cet état), puis passe « en erreur ».
    """
    imp = _import_de(tache)
    if imp is None or imp.etat != Import.Etat.RECU:
        return
    if definitif:
        services.mettre_en_erreur(
            imp,
            "La préparation de ce fichier a fait s'arrêter le service d'import à chaque essai (fichier sans doute "
            "trop gros pour la mémoire du NAS, ou abîmé). Écartez cet import, puis envoyez une version plus légère "
            "(par exemple un scan à 300 ppp). Le fichier reçu est gardé.",
        )
    else:
        services.noter_message(
            imp,
            "La préparation de ce fichier a fait s'arrêter le service d'import (fichier sans doute trop gros pour la "
            "mémoire du NAS, ou abîmé). Elle sera réessayée dans quelques minutes.",
        )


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


@gestionnaire("couper_pages_doubles")
def couper_pages_doubles(tache):
    return pages_doubles.executer(tache)
