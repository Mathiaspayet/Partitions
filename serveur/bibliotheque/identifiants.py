"""
Uuid déterministes (architecture §4.0.4), calculés à l'identique en Python, Kotlin et JavaScript.

Les objets qu'une tablette peut créer hors ligne et qui doivent être uniques (favori, choix de
partie, lecture, morceau archivé) ont un uuid version 5 tiré de leurs références : deux appareils qui créent
« le même » favori sans réseau produisent le même uuid, donc une seule ligne sur le NAS.
Constantes et vecteurs de test : contrats/uuid.json.
"""
import uuid

ESPACE_FAVORI = uuid.UUID("8fbeb775-afcd-5c21-86ae-a6909cdb4dc5")
ESPACE_CHOIX = uuid.UUID("c8acbc03-b999-5585-8926-30ff48da4f85")
ESPACE_LECTURE = uuid.UUID("636d3fb0-af70-5243-8ce9-9d728ba69333")
ESPACE_MORCEAU_ARCHIVE = uuid.UUID("a7c104e4-3c50-5ccb-956a-4202a3274acd")
# Sur le NAS seulement (les tablettes reçoivent ces copies, elles n'en créent pas).
ESPACE_ANNOTATION_COUPEE = uuid.UUID("5d1c0a5e-6f0b-5a0f-9c2e-0d6f3b8a7e41")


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


def uuid_morceau_archive(utilisateur, ensemble, oeuvre):
    """« Archivé pour moi dans cette formation » : la formation d'abord, puis l'œuvre."""
    return uuid.uuid5(ESPACE_MORCEAU_ARCHIVE, f"{_texte(utilisateur)}:{_texte(ensemble)}:{_texte(oeuvre)}")


def uuid_annotation_coupee(partie, annotation):
    """
    La copie d'une annotation sur la version coupée de sa partie (transposition.py) : toujours le même
    uuid, donc jamais deux copies, même si le worker est arrêté au milieu puis recommence.
    """
    return uuid.uuid5(ESPACE_ANNOTATION_COUPEE, f"{_texte(partie)}:{_texte(annotation)}")


# Début des « id_changement » écrits par le NAS sur ces copies (version 8 : contenu libre, RFC 9562).
_MARQUES_DU_NAS = {False: "5d1c0a5e-6f0b-8a00", True: "5d1c0a5e-6f0b-8a01"}


def changement_du_nas(supprime=False):
    """Un « id_changement » pour une copie que le NAS écrit ou efface lui-même : copie_intacte() le reconnaît."""
    return uuid.UUID(_MARQUES_DU_NAS[bool(supprime)] + str(uuid.uuid4())[18:])


def copie_intacte(copie):
    """
    Vrai si personne n'a touché à cette copie d'annotation : la dernière écriture vient du NAS, et si elle est
    effacée, c'est lui qui l'a fait. Une copie corrigée ou effacée par quelqu'un n'est plus réécrite.
    """
    return _texte(copie.dernier_changement or "").startswith(_MARQUES_DU_NAS[copie.suppression_directe])
