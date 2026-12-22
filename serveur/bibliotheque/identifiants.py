"""
Uuid déterministes (architecture §4.0.4), calculés à l'identique en Python, Kotlin et JavaScript.

Les objets qu'une tablette peut créer hors ligne et qui doivent être uniques (favori, choix de
partie, lecture) ont un uuid version 5 tiré de leurs références : deux appareils qui créent
« le même » favori sans réseau produisent le même uuid, donc une seule ligne sur le NAS.
Constantes et vecteurs de test : contrats/uuid.json.
"""
import uuid

ESPACE_FAVORI = uuid.UUID("8fbeb775-afcd-5c21-86ae-a6909cdb4dc5")
ESPACE_CHOIX = uuid.UUID("c8acbc03-b999-5585-8926-30ff48da4f85")
ESPACE_LECTURE = uuid.UUID("636d3fb0-af70-5243-8ce9-9d728ba69333")


def _texte(valeur):
    """Un uuid en texte : 36 caractères, minuscules, avec tirets ; None donne « - »."""
    if valeur is None:
        return "-"
    return str(uuid.UUID(str(valeur)))


def uuid_favori(utilisateur, oeuvre):
    """utilisateur = uuid du Profil ; oeuvre = uuid de l'œuvre."""
    return uuid.uuid5(ESPACE_FAVORI, f"{_texte(utilisateur)}:{_texte(oeuvre)}")


def uuid_choix_partie(utilisateur, oeuvre, ensemble=None):
    """ensemble = uuid de l'ensemble, ou None pour un choix valable partout."""
    return uuid.uuid5(ESPACE_CHOIX, f"{_texte(utilisateur)}:{_texte(oeuvre)}:{_texte(ensemble)}")


def uuid_lecture(utilisateur, partie):
    return uuid.uuid5(ESPACE_LECTURE, f"{_texte(utilisateur)}:{_texte(partie)}")
