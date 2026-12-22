"""Gestionnaires des tâches de l'application « connecteur » (exécutées par le worker, §10.1)."""
from bibliotheque.taches import apres_plantage, gestionnaire

from . import liens
from .models import LienDrive


def _lien_de(tache):
    return (
        LienDrive.objects.select_related("utilisateur", "import_recu").filter(uuid=(tache.parametres or {}).get("lien")).first()
    )


@gestionnaire(liens.TYPE_TACHE)
def importer_lien(tache):
    """Télécharge un fichier de Google Drive demandé par Claude (connecteur/liens.py)."""
    lien = _lien_de(tache)
    return liens.telecharger(lien) if lien is not None else {"introuvable": True}


@apres_plantage(liens.TYPE_TACHE)
def importer_lien_plante(tache, definitif):
    lien = _lien_de(tache)
    if lien is not None:
        liens.telechargement_plante(lien, definitif, nouvel_essai=tache.pas_avant)
