"""
Code de création du compte, pour créer le premier compte depuis l'extérieur (repris de triphotos).

Depuis la maison, le premier compte se crée librement. Depuis Internet (à travers le proxy
inversé), il faut en plus recopier ce code : l'appli l'écrit seulement dans son journal, que seul
un administrateur du NAS peut lire (DSM, Container Manager). Ainsi, un inconnu qui tombe sur la
page avant vous ne peut pas créer le compte à votre place.

Le code est tiré de la clé secrète de l'appli (fichier .env) : il est le même pour tous les
processus de l'appli et ne révèle rien de cette clé. Il ne sert plus à rien dès qu'un compte existe.
"""
from django.utils.crypto import constant_time_compare, salted_hmac

LONGUEUR = 16  # 16 chiffres hexadécimaux : 64 bits, impossible à deviner en essayant


def code():
    """Le code, en 4 groupes de 4 caractères (par exemple « 3F9A-0C21-B7E4-58D0 »)."""
    brut = salted_hmac("partitions.creation-compte", "code", algorithm="sha256").hexdigest()[:LONGUEUR].upper()
    return "-".join(brut[debut : debut + 4] for debut in range(0, LONGUEUR, 4))


def est_bon(saisi):
    """Compare sans tenir compte des espaces, tirets, minuscules, ni d'un « O » tapé pour un zéro."""
    propre = "".join(caractere for caractere in (saisi or "").upper() if caractere.isalnum()).replace("O", "0")
    return constant_time_compare(propre, code().replace("-", ""))
