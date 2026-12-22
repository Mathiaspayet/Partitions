"""
Filtre commun du journal (architecture §2.2) : aucun secret n'y est jamais écrit.

Sont masqués : l'en-tête Authorization (jeton d'appareil, jeton OAuth), les jetons (y compris celui du
lien d'installation de l'appli, §8.1), les codes d'appairage et les « code », « refresh_token »,
« access_token » d'OAuth, qu'ils apparaissent dans une adresse (?code=...), un corps de formulaire
(code=...&...), du JSON ("jeton": "...") ou un dictionnaire passé en argument au journal.

Les réglages de Django (LOGGING) posent ce filtre sur la sortie commune. Le journal des accès de gunicorn
a sa propre sortie, qui n'en dépend pas : proteger_journaux_des_acces() l'y ajoute au démarrage.
"""
import logging
import re

MASQUE = "[masqué]"

# Noms des valeurs secrètes (comparés sans tenir compte de la casse).
NOMS_SECRETS = (
    "authorization",
    "http_authorization",
    "jeton",
    "token",
    "access_token",
    "refresh_token",
    "code",
    "code_appairage",
    "code_distant",
    "code_verifier",
    "client_secret",
    "password",
    "mot_de_passe",
    "x-jeton-interne",
    "http_x_jeton_interne",
)

_NOMS = "|".join(re.escape(nom) for nom in sorted(NOMS_SECRETS, key=len, reverse=True))

MOTIFS = [
    # En-tête : « Authorization: Bearer abc » ou « 'HTTP_AUTHORIZATION': 'Bearer abc' ».
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/=]+"),
    re.compile(r"(?i)(basic\s+)[A-Za-z0-9+/=]+"),
    # Adresse ou formulaire : code=abc&... ; jeton=abc
    re.compile(rf"(?i)(\b(?:{_NOMS})=)[^&\s'\"]+"),
    # JSON ou dictionnaire Python : "jeton": "abc" ou 'code': 'abc'
    re.compile(rf"(?i)([\"'](?:{_NOMS})[\"']\s*:\s*[\"'])[^\"']*"),
]


def masquer(texte):
    """Le texte avec chaque secret remplacé par « [masqué] »."""
    if not isinstance(texte, str):
        return texte
    for motif in MOTIFS:
        texte = motif.sub(lambda m: m.group(1) + MASQUE, texte)
    return texte


class FiltreSecrets(logging.Filter):
    """Réécrit le message et ses arguments avant qu'ils n'arrivent au journal."""

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - un message mal formé ne doit pas faire tomber l'appli
            message = str(record.msg)
        record.msg = masquer(message)
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = masquer(record.exc_text)
        return True


# Journaux qui écrivent chaque demande avec son adresse complète : gunicorn (dans l'image) et le serveur
# de développement de Django. Ils ont leur propre sortie, hors de LOGGING.
JOURNAUX_DES_ACCES = ("gunicorn.access", "django.server")


def proteger_journaux_des_acces():
    """Pose FiltreSecrets sur les journaux des accès (une seule fois) ; appelé par config/wsgi.py dans chaque processus."""
    for nom in JOURNAUX_DES_ACCES:
        acces = logging.getLogger(nom)
        if not any(isinstance(filtre, FiltreSecrets) for filtre in acces.filters):
            acces.addFilter(FiltreSecrets())
