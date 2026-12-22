"""
Un fichier que Claude fait entrer dans Import, par un lien Google Drive (liens.py) ou par une adresse
d'envoi (envois.py) : même porte que les autres, importation.services.recevoir (source « claude »), donc
Originaux/, analyse, puis vérification par la personne. Rien n'est validé d'ici.
"""
import uuid as uuid_module
from pathlib import Path

from importation import services, signatures
from importation.models import Import

# Un même fichier (même empreinte) reçoit le même uuid d'import : redonné avant que le worker l'ait
# rangé, il est reconnu sans seconde copie.
ESPACE_UUID = uuid_module.UUID("6b1c0e0a-7f0d-5c55-9a35-0d9c4b1f6e21")
MESSAGE_FORMAT = (
    "Ce fichier n'est ni un PDF ni une photo (JPEG, PNG, HEIC) : l'appli ne sait pas l'importer. Enregistrez-le en "
    "PDF, puis renvoyez-le."
)


class Recu:
    """Ce qu'est devenu un fichier : etat « recu » ou « deja_recu », message, et l'Import (ou None)."""

    def __init__(self, etat, message, imp):
        self.etat = etat
        self.message = message
        self.imp = imp


def recevoir(contenu, nom, *, empreinte, utilisateur, dossier="", indications=None):
    """
    Fait entrer un fichier complet dans Import. « contenu » : son chemin chez nous (Path), ou le fichier reçu
    par Django ; « empreinte » : son SHA-256. Son type est reconnu à ses premiers octets, et le nom reçoit l'extension qui va avec. Lève
    services.ImportRefuse.
    """
    genre = signatures.reconnaitre(_premiers_octets(contenu))
    if genre is None:
        raise services.ImportRefuse(MESSAGE_FORMAT, statut=415)
    # Seulement le nom : un « a/b » reçu n'est jamais un chemin.
    nom = signatures.avec_la_bonne_extension(Path(nom or "").name or "Fichier envoyé par Claude", genre)
    doublon = services.doublon_par_empreintes([empreinte])
    if doublon is not None and _bien_en_place(doublon):
        return Recu("deja_recu", services.description_doublon(doublon), doublon["import"])
    uuid = uuid_module.uuid5(ESPACE_UUID, empreinte)
    existant = Import.objects.filter(uuid=uuid).first()
    if existant is not None:
        if existant.etat == Import.Etat.RECU:
            return Recu("deja_recu", "Ce fichier vient d'être reçu : il attend son analyse.", existant)
        uuid = None  # import écarté, ou parties effacées depuis : le fichier peut revenir (§4.2)
    imp = services.recevoir(
        contenu, nom, source=Import.Source.CLAUDE, utilisateur=utilisateur, uuid=uuid, dossier=dossier, indications=indications
    )
    if imp.deja_recu:
        return Recu("deja_recu", "Ce fichier vient d'être reçu : il attend son analyse.", imp)
    return Recu("recu", "Reçu : il va être analysé, puis il attendra la vérification dans Import.", imp)


def _premiers_octets(contenu):
    if isinstance(contenu, Path):
        with open(contenu, "rb") as fichier:
            return fichier.read(signatures.OCTETS_A_LIRE)
    contenu.seek(0)
    return contenu.read(signatures.OCTETS_A_LIRE)


def _bien_en_place(doublon):
    """
    Faux quand la copie de la bibliothèque manque ou est abîmée : le fichier passe alors par la réception
    ordinaire, qui la remet à sa place (importation.services.preparer).
    """
    from bibliotheque.models import Fichier

    return doublon["fichier"] is None or doublon["fichier"].etat == Fichier.Etat.OK
