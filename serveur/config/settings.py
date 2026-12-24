"""
Réglages de Partitions (architecture §2).

Tout ce qui change d'une installation à l'autre (secrets, chemins du NAS, adresses)
vient des variables d'environnement, c'est-à-dire du fichier .env écrit sur le NAS par
l'installation. Le code et l'image Docker ne contiennent aucune donnée personnelle.

En développement et en test, sans variables : tout va dans serveur/.local/ (ignoré par Git).
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _texte(nom, defaut=""):
    return os.environ.get(nom, defaut).strip()


def _booleen(nom, defaut=False):
    valeur = _texte(nom)
    if not valeur:
        return defaut
    return valeur.lower() in ("1", "true", "vrai", "oui", "yes")


def _liste(nom, defaut=""):
    return [element.strip() for element in _texte(nom, defaut).split(",") if element.strip()]


def _entier(nom, defaut=None):
    valeur = _texte(nom)
    return int(valeur) if valeur else defaut


def _dossier(nom, defaut):
    valeur = _texte(nom)
    return Path(valeur) if valeur else defaut


def _premier_existant(*chemins):
    """Le premier dossier qui existe (dépôt de développement ou image Docker)."""
    for chemin in chemins:
        if chemin.is_dir():
            return chemin
    return chemins[0]


LOCAL = BASE_DIR / ".local"

# ---------------------------------------------------------------------------
# Variables d'environnement (§2.1)
# ---------------------------------------------------------------------------

DEBUG = _booleen("PARTITIONS_DEBUG")

# Sans PARTITIONS_DONNEES, on est en développement ou en test (pas de fichier .env).
MODE_DEVELOPPEMENT = not _texte("PARTITIONS_DONNEES")

SECRET_KEY = _texte("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if MODE_DEVELOPPEMENT:
        SECRET_KEY = "cle-de-developpement-non-secrete"
    else:
        raise ImproperlyConfigured(
            "La variable DJANGO_SECRET_KEY manque : elle est normalement dans le fichier .env "
            "écrit par l'installation."
        )

# Données de l'appli : base SQLite, cache, envois en cours, fichiers reçus.
PARTITIONS_DONNEES = _dossier("PARTITIONS_DONNEES", LOCAL / "donnees")
# Racine de la bibliothèque (§3). Lecture seule dans le conteneur « app ».
PARTITIONS_BIBLIOTHEQUE = _dossier("PARTITIONS_BIBLIOTHEQUE", LOCAL / "bibliotheque")
# Sauvegardes de la base (worker seulement).
PARTITIONS_SAUVEGARDES = _dossier("PARTITIONS_SAUVEGARDES", LOCAL / "sauvegardes")
# Chemin réel de la bibliothèque sur le NAS, pour l'affichage et le guide.
PARTITIONS_BIBLIOTHEQUE_NAS = _texte("PARTITIONS_BIBLIOTHEQUE_NAS")
# Dossiers du NAS montés en lecture seule dans le worker sous /nas<chemin> (import d'un dossier, I3).
PARTITIONS_PARTAGES = _liste("PARTITIONS_PARTAGES")
PARTITIONS_RACINE_NAS = _dossier("PARTITIONS_RACINE_NAS", Path("/nas"))
# Propriétaire des fichiers écrits (compte du NAS propriétaire de la bibliothèque).
PARTITIONS_PUID = _entier("PARTITIONS_PUID")
PARTITIONS_PGID = _entier("PARTITIONS_PGID")
# Adresses données aux tablettes, dans l'ordre d'essai : source unique des adresses absolues.
PARTITIONS_ADRESSES = _liste("PARTITIONS_ADRESSES")
# Serveur interne du worker (réseau des conteneurs seulement).
PARTITIONS_JETON_INTERNE = _texte("PARTITIONS_JETON_INTERNE")
PARTITIONS_WORKER_URL = _texte("PARTITIONS_WORKER_URL", "http://worker:8001")
# Taille maximale d'un fichier reçu (500 Mo par défaut).
PARTITIONS_TAILLE_MAX_FICHIER = _entier("PARTITIONS_TAILLE_MAX_FICHIER", 524288000)
# Version installée (numéro du commit, donné par GitHub au moment de construire l'image).
BUILD_VERSION = _texte("BUILD_VERSION", "dev")
# Date et heure de ce commit (ISO 8601), affichées en bas des pages ; vide en développement.
BUILD_DATE = _texte("BUILD_DATE")

# Ressources partagées (§15) et aide intégrée : à côté de serveur/ dans le dépôt,
# dans /app/ dans l'image Docker.
PARTITIONS_CONTRATS = _dossier(
    "PARTITIONS_CONTRATS", _premier_existant(BASE_DIR.parent / "contrats", BASE_DIR / "contrats")
)
PARTITIONS_AIDE = _dossier("PARTITIONS_AIDE", _premier_existant(BASE_DIR.parent / "aide", BASE_DIR / "aide"))

# Le dossier des données doit exister avant d'ouvrir la base (SQLite ne crée pas les dossiers).
for _dossier_requis in (PARTITIONS_DONNEES, PARTITIONS_DONNEES / "tmp"):
    _dossier_requis.mkdir(parents=True, exist_ok=True)
# Sur un poste de développement, la bibliothèque et les sauvegardes sont de simples dossiers de
# serveur/.local/ ; sur le NAS, ce sont des dossiers partagés montés, jamais créés par l'appli.
if MODE_DEVELOPPEMENT:
    for _dossier_requis in (PARTITIONS_BIBLIOTHEQUE, PARTITIONS_SAUVEGARDES):
        _dossier_requis.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Réglages Django imposés (§2.2)
# ---------------------------------------------------------------------------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": PARTITIONS_DONNEES / "base.sqlite3",
        "OPTIONS": {
            # IMMEDIATE : chaque transaction prend le verrou d'écriture dès son début ; les
            # révisions (§4.0.1) sont donc attribuées dans l'ordre où les écritures sont validées.
            "transaction_mode": "IMMEDIATE",
            "timeout": 30,
            # synchronous=FULL : un envoi acquitté à la tablette survit à une coupure de courant.
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;",
        },
    }
}
ATOMIC_REQUESTS = False
# Comme triphotos : aucune adresse absolue n'est tirée de request.get_host().
ALLOWED_HOSTS = ["*"]
CSRF_TRUSTED_ORIGINS = [adresse.rstrip("/") for adresse in PARTITIONS_ADRESSES if adresse.startswith("https://")]
# Derrière le proxy inversé de DSM, l'entête X-Forwarded-Proto dit que la page est en HTTPS.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Connexion en http à la maison ; HTTPS et HSTS sont assurés par DSM.
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False
# Les cookies ne sont pas séparés par port (RFC 6265 §8.5) : à la maison, http://<IP du NAS>:8050
# partage ses cookies avec les autres applis du NAS ouvertes par la même adresse. Des noms propres à
# Partitions évitent qu'une autre appli Django (sessionid, csrftoken par défaut) déconnecte celle-ci.
SESSION_COOKIE_NAME = "partitions_session"
CSRF_COOKIE_NAME = "partitions_csrftoken"
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_TEMP_DIR = PARTITIONS_DONNEES / "tmp"

# ---------------------------------------------------------------------------
# Django
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "bibliotheque",
    "comptes",
    "importation",
    "synchro",
    "web",
    "lecteur",
    "connecteur",
    "exploitation",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # Les pages HTML seulement, jamais un PDF ni l'API des tablettes.
    "web.compression.CompressionPagesMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "comptes.middleware.MotDePasseProvisoireMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Un refus de droit devient une page, un message ou du JSON (§4.7) : après les messages, dont il se sert.
    "web.middleware.RefusMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "web.contexte.partitions",
            ],
            "builtins": ["web.templatetags.partitions"],
        },
    },
]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = _texte("TZ", "Europe/Paris") or "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
# Dans l'image, « collectstatic » les a rassemblés et compressés dans staticfiles/ : ils viennent de là, et de là seulement
# (avec les « finders », WhiteNoise servirait les originaux, jamais les .gz). Sans ce dossier (développement, tests, e2e),
# ils viennent des applications.
WHITENOISE_USE_FINDERS = MODE_DEVELOPPEMENT or not STATIC_ROOT.is_dir()
WHITENOISE_AUTOREFRESH = DEBUG
# La police du site : gardée par le navigateur, elle est là dès le premier trait (une autre version = un autre nom de fichier).
WHITENOISE_IMMUTABLE_FILE_TEST = r"/web/polices/"
if MODE_DEVELOPPEMENT:
    # En développement, « collectstatic » n'a pas été lancé : les fichiers viennent des applications
    # (WHITENOISE_USE_FINDERS). L'avertissement de WhiteNoise sur staticfiles/ est alors sans objet.
    import warnings

    warnings.filterwarnings("ignore", message=r"No directory at: .*staticfiles")

LOGIN_URL = "comptes:connexion"
LOGIN_REDIRECT_URL = "web:accueil"
LOGOUT_REDIRECT_URL = "comptes:connexion"
SESSION_COOKIE_AGE = 30 * 24 * 3600  # 30 jours
SESSION_COOKIE_HTTPONLY = True
# Formulaire refusé (CSRF) : page claire en français, ou JSON « csrf_invalide » pour le lecteur web.
CSRF_FAILURE_VIEW = "comptes.views.formulaire_refuse"
# SAMEORIGIN : le lecteur web peut afficher ses propres pages dans un cadre.
X_FRAME_OPTIONS = "SAMEORIGIN"
SECURE_CONTENT_TYPE_NOSNIFF = True

# Journal : jamais l'en-tête Authorization, un jeton, un code d'appairage, ni les « code » et
# « refresh_token » OAuth (filtre commun, testé : config/journal.py).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"secrets": {"()": "config.journal.FiltreSecrets"}},
    "formatters": {"simple": {"format": "{asctime} {levelname} {name} : {message}", "style": "{"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple", "filters": ["secrets"]},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        # Les requêtes refusées (404, 403) sont normales ; seules les erreurs serveur comptent.
        "django.request": {"level": "ERROR"},
    },
}
