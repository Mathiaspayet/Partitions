"""
« Remplacer le PDF » d'une partie (web:partie_remplacer, architecture §4.1 et §5.2).

Le conteneur « app » voit la bibliothèque en lecture seule : le nouveau PDF suit donc le chemin
habituel d'un import, sans aucun raccourci :

1. demander(partie, fichier) : importation.services.recevoir() garde le fichier (Originaux/ par le
   worker), crée l'Import et une DemandeRemplacement (état « attente ») ;
2. quand l'analyse a fini (l'Import passe « à vérifier », dans le worker), le signal post_save
   déclenche avancer() : la proposition devient « une partie, toutes les pages, nouvelle version de
   <partie> » (œuvre existante, mêmes instrument, transposition, clé, pupitre...) ; elle est contrôlée et
   confiée au worker par importation.services.demander_validation() (tâche valider_import) ;
3. la validation crée la nouvelle Partie par bibliotheque.parties.remplacer_partie() : l'ancienne reste
   dans « Anciennes versions » avec ses annotations, les choix de partie suivent.

Un doublon (fichier déjà dans la bibliothèque) ou une erreur d'analyse laisse la demande « à reprendre »
avec un message ; l'import reste visible dans la page Import comme tout autre.
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save

from bibliotheque import droits
from bibliotheque.models import Oeuvre, Partie

from .models import DemandeRemplacement

journal = logging.getLogger("partitions.web")


class RemplacementRefuse(ValueError):
    """Le remplacement ne peut pas être demandé ; le message dit pourquoi."""


def demander(partie, flux, nom, *, par, horodatage=None):
    """
    Reçoit le nouveau PDF (ou la photo) d'une partie et prépare son remplacement. Renvoie la demande.
    « horodatage » : date du fichier chez la personne, si le navigateur l'a dite.
    Lève RemplacementRefuse, importation.services.ImportRefuse (fichier refusé : type, taille), ou
    droits.ActionInterdite (la partition d'un autre).
    """
    from importation import services

    droits.verifier_remplacement(par, partie)
    if partie.supprime:
        raise RemplacementRefuse("Cette partie est à la corbeille : restaurez-la avant de la remplacer.")
    if partie.remplacee_par_id:
        raise RemplacementRefuse("Cette partie a déjà une nouvelle version : remplacez plutôt la plus récente.")
    imp = services.recevoir(flux, nom, source="web", utilisateur=par, horodatage=horodatage)
    with transaction.atomic():
        demande, _cree = DemandeRemplacement.objects.get_or_create(
            import_uuid=imp.uuid,
            defaults={"partie_uuid": partie.uuid, "oeuvre_uuid": partie.oeuvre.uuid, "par": par},
        )
    # L'analyse a pu finir avant que la demande existe (worker très rapide) : on regarde tout de suite.
    imp.refresh_from_db()
    avancer(imp)
    demande.refresh_from_db()
    return demande


def proposition_remplacement(imp, partie):
    """Proposition §5.2 : une seule partie (toutes les pages), nouvelle version de « partie »."""
    nb_pages = imp.nb_pages or 1
    return {
        "oeuvres": [{"cle": "o1", "existante": str(partie.oeuvre.uuid), "titre": partie.oeuvre.titre}],
        "segments": [
            {
                "debut": 0,
                "fin": nb_pages - 1,
                "oeuvre": "o1",
                "type": partie.type,
                "instrument": partie.instrument.nom if partie.instrument_id else None,
                "transposition": partie.transposition,
                "cle": partie.cle,
                "pupitre": partie.pupitre,
                "tonalite": partie.tonalite,
                "libelle": partie.libelle,
                "copie_de": None,
                "ecarte": False,
                "remplace": str(partie.uuid),
                "confiance": 1.0,
            }
        ],
        "ensembles": [],
    }


def _noter(demande, etat, message=""):
    demande.etat = etat
    demande.message = message
    demande.save(update_fields=["etat", "message", "modifie_le"])


def avancer(imp):
    """Fait avancer la demande liée à cet import selon l'état de l'import (appelé après chaque enregistrement)."""
    from importation import services
    from importation.models import Import

    demande = DemandeRemplacement.objects.filter(import_uuid=imp.uuid).first()
    if demande is None or demande.etat == DemandeRemplacement.Etat.TERMINEE:
        return demande
    if imp.etat == Import.Etat.VALIDE:
        _noter(demande, DemandeRemplacement.Etat.TERMINEE, "La nouvelle version est rangée dans la bibliothèque.")
    elif imp.etat == Import.Etat.ECARTE:
        message = imp.message or "L'import a été écarté : rien n'a été remplacé."
        _noter(demande, DemandeRemplacement.Etat.ECHEC, message)
    elif imp.etat == Import.Etat.ERREUR and demande.etat == DemandeRemplacement.Etat.ATTENTE:
        # L'analyse est réessayée par le worker : la demande attend, avec le message de l'import.
        _noter(
            demande,
            DemandeRemplacement.Etat.ATTENTE,
            imp.message or "Le fichier n'a pas pu être lu. Ouvrez l'import pour voir ce qui s'est passé.",
        )
    elif (
        imp.etat == Import.Etat.A_VERIFIER
        and demande.etat == DemandeRemplacement.Etat.VALIDATION
        and imp.message
        and not services.validation_en_cours(imp)
    ):
        # La validation a échoué dans le worker (page illisible...) : l'import attend une vérification.
        _noter(demande, DemandeRemplacement.Etat.ECHEC, f"{imp.message} Vérifiez l'import à la main.")
    elif imp.etat == Import.Etat.A_VERIFIER and demande.etat == DemandeRemplacement.Etat.ATTENTE:
        # Une seule fois : ensuite (échec), la personne garde la main dans la page de vérification.
        partie = Partie.objets_actifs.filter(uuid=demande.partie_uuid).select_related("oeuvre", "instrument").first()
        if partie is None or partie.remplacee_par_id or not Oeuvre.objets_actifs.filter(pk=partie.oeuvre_id).exists():
            _noter(
                demande,
                DemandeRemplacement.Etat.ECHEC,
                "La partie à remplacer n'existe plus ou a déjà une nouvelle version : vérifiez l'import à la main.",
            )
            return demande
        try:
            services.demander_validation(imp, proposition_remplacement(imp, partie), par=demande.par, via="web")
        except services.PropositionInvalide as erreur:
            _noter(demande, DemandeRemplacement.Etat.ECHEC, f"{erreur} Vérifiez l'import à la main.")
        else:
            _noter(demande, DemandeRemplacement.Etat.VALIDATION, "Le nouveau PDF est en train d'être rangé.")
    return demande


def _import_enregistre(sender, instance, **kwargs):
    """Signal post_save d'un Import : après la transaction, la demande liée (s'il y en a une) avance."""
    if instance.etat not in ("a_verifier", "valide", "ecarte", "erreur"):
        return
    identifiant = instance.pk

    def plus_tard():
        from importation.models import Import

        imp = Import.objects.filter(pk=identifiant).first()
        if imp is None:
            return
        try:
            avancer(imp)
        except Exception:  # noqa: BLE001 - un remplacement raté ne doit jamais casser l'import
            journal.exception("Remplacement de partie : impossible d'avancer la demande de l'import %s", imp.uuid)

    transaction.on_commit(plus_tard)


def brancher():
    """Appelé par WebConfig.ready()."""
    from importation.models import Import

    post_save.connect(_import_enregistre, sender=Import, dispatch_uid="web.remplacements")


def demandes_en_cours(oeuvre):
    """Les demandes de remplacement récentes d'une œuvre (pour la fiche), avec leur partie."""
    demandes = list(DemandeRemplacement.objects.filter(oeuvre_uuid=oeuvre.uuid).exclude(etat=DemandeRemplacement.Etat.TERMINEE)[:10])
    parties = {p.uuid: p for p in Partie.objects.filter(uuid__in=[d.partie_uuid for d in demandes])}
    for demande in demandes:
        demande.partie = parties.get(demande.partie_uuid)
    return demandes
