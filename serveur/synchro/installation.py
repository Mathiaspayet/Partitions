"""
Le lien du QR code de la page « Installer l'appli » (architecture §8.1).

Un appareil neuf, hors de la maison, n'a pas de session sur le site : le QR code porte un jeton signé,
valable 30 minutes, qui ouvre la page publique d'installation et l'APK, et rien d'autre. Il n'est gardé
nulle part, ne désigne aucun compte et n'est jamais écrit au journal (config/journal.py masque « jeton= »).
"""
from datetime import timedelta

from django.core import signing

DUREE_JETON = timedelta(minutes=30)
LONGUEUR_MAX = 200  # un vrai jeton fait une soixantaine de caractères
_VALEUR = "appli"

# Un sel propre : aucune autre signature de l'appli (session, réinitialisation…) ne sert ici, et ce jeton
# ne sert nulle part ailleurs. Le point ne s'encode pas dans une adresse : le QR code reste petit.
_signataire = signing.TimestampSigner(salt="synchro.installation", sep=".")


def creer_jeton():
    return _signataire.sign(_VALEUR)


def jeton_valable(jeton):
    if not isinstance(jeton, str) or not jeton or len(jeton) > LONGUEUR_MAX:
        return False
    try:
        return _signataire.unsign(jeton, max_age=DUREE_JETON) == _VALEUR
    except signing.BadSignature:  # retouché, inventé, ou périmé (SignatureExpired)
        return False
