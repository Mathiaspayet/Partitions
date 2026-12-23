#!/bin/bash
# ============================================================================
# Un vrai serveur Partitions, jetable, pour l'essai d'intégration du noyau Android
# (architecture §12.2 : « testé sur JVM, y compris contre un vrai serveur Django »).
#
# Utilisation :
#   ci/serveur_de_test.sh PORT CODE [CODE...]
#       Prépare une base NEUVE dans un dossier temporaire (migrations, données de démonstration,
#       codes d'appairage connus pour le compte de démonstration), puis lance le serveur Django sur
#       http://127.0.0.1:PORT. Le script est remplacé par le serveur (exec) : arrêter le processus
#       arrête le serveur.
#   ci/serveur_de_test.sh --python 'code Python'
#       Exécute du code dans la même base (manage.py shell -c), par exemple pour révoquer une
#       tablette pendant l'essai. Demande la variable DOSSIER.
#   ci/serveur_de_test.sh --manage COMMANDE [ARGUMENTS...]
#       Lance une commande de manage.py sur la même base (par exemple `sauvegarder_base`, ou
#       `restaurer_sauvegarde <fichier>` une fois le serveur et le worker arrêtés, comme sur le NAS).
#       Demande la variable DOSSIER.
#   ci/serveur_de_test.sh --relancer PORT
#       Relance le serveur Django sur la base EXISTANTE de DOSSIER (après une restauration de
#       sauvegarde, comme `docker compose up -d` sur le NAS) : ni migrations, ni données de
#       démonstration, ni codes. Remplacé par le serveur (exec).
#   ci/serveur_de_test.sh --worker
#       Lance le worker (file des tâches : analyse et validation des imports, dossier « À importer »)
#       sur la même base, comme le conteneur « worker » du NAS. Demande la variable DOSSIER (celui du
#       serveur déjà lancé). Son serveur interne prend un port libre ; son signe de vie est écrit dans
#       DOSSIER. Remplacé par le worker (exec) : arrêter le processus arrête le worker.
#
# Variables :
#   DOSSIER  dossier de travail (base, bibliothèque, sauvegardes) ; par défaut un nouveau dossier
#            temporaire. Rien n'est jamais écrit ailleurs (ni dans serveur/, ni dans le dépôt).
#   PYTHON   l'interpréteur qui a les dépendances du serveur (par défaut python3).
#   SERVEUR  le dossier serveur/ à lancer (par défaut celui de ce dépôt).
#   COMPTE   le compte de démonstration à qui donner les codes (par défaut camille).
#   ADRESSES les adresses du NAS données aux tablettes (PARTITIONS_ADRESSES, séparées par des virgules ;
#            aucune par défaut), par exemple celle d'un proxy en https pour relier une tablette hors de la
#            maison (§6.6). À donner aussi à --python, --manage et --relancer.
#
# Les codes sont donnés en clair sur la ligne de commande : ce sont des codes d'essai, valables une
# heure, dans une base jetable. Ce script n'est jamais lancé sur le NAS.
# ============================================================================
set -euo pipefail

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVEUR="${SERVEUR:-$ICI/../serveur}"
PYTHON="${PYTHON:-python3}"
COMPTE="${COMPTE:-camille}"

if [ -e /volume1 ]; then
  echo "ERREUR : /volume1 existe (vrai NAS ?). Ce serveur d'essai refuse de démarrer ici." >&2
  exit 1
fi

# Tout ce que le serveur écrit va dans DOSSIER ; pas de __pycache__ dans serveur/.
preparer_environnement() {
  export PARTITIONS_DONNEES="$DOSSIER/donnees"
  export PARTITIONS_BIBLIOTHEQUE="$DOSSIER/bibliotheque"
  export PARTITIONS_SAUVEGARDES="$DOSSIER/sauvegardes"
  export PARTITIONS_ADRESSES="${ADRESSES:-}"
  export PYTHONDONTWRITEBYTECODE=1
  # Clé propre à ce dossier jetable (jamais commitée : elle vit dans DOSSIER).
  if [ ! -s "$DOSSIER/cle" ]; then
    "$PYTHON" -I -c "import secrets; print(secrets.token_urlsafe(48))" > "$DOSSIER/cle"
  fi
  DJANGO_SECRET_KEY="$(cat "$DOSSIER/cle")"
  export DJANGO_SECRET_KEY
}

manage() { (cd "$SERVEUR" && "$PYTHON" manage.py "$@"); }

if [ "${1:-}" = "--python" ]; then
  [ -n "${DOSSIER:-}" ] || { echo "ERREUR : --python demande la variable DOSSIER." >&2; exit 2; }
  [ $# -eq 2 ] || { echo "Utilisation : DOSSIER=… $0 --python 'code'" >&2; exit 2; }
  preparer_environnement
  manage shell -c "$2"
  exit 0
fi

if [ "${1:-}" = "--manage" ]; then
  [ -n "${DOSSIER:-}" ] || { echo "ERREUR : --manage demande la variable DOSSIER." >&2; exit 2; }
  [ $# -ge 2 ] || { echo "Utilisation : DOSSIER=… $0 --manage commande [arguments…]" >&2; exit 2; }
  shift
  preparer_environnement
  manage "$@"
  exit 0
fi

if [ "${1:-}" = "--relancer" ]; then
  [ -n "${DOSSIER:-}" ] || { echo "ERREUR : --relancer demande la variable DOSSIER." >&2; exit 2; }
  [ $# -eq 2 ] || { echo "Utilisation : DOSSIER=… $0 --relancer PORT" >&2; exit 2; }
  case "$2" in
    ''|*[!0-9]*) echo "ERREUR : le port doit être un nombre." >&2; exit 2 ;;
  esac
  [ -e "$DOSSIER/donnees/base.sqlite3" ] || { echo "ERREUR : pas de base dans $DOSSIER." >&2; exit 1; }
  preparer_environnement
  echo "Serveur de test relancé sur http://127.0.0.1:$2 (dossier $DOSSIER)" >&2
  cd "$SERVEUR"
  exec "$PYTHON" manage.py runserver "127.0.0.1:$2" --noreload
fi

if [ "${1:-}" = "--worker" ]; then
  [ -n "${DOSSIER:-}" ] || { echo "ERREUR : --worker demande la variable DOSSIER." >&2; exit 2; }
  [ -e "$DOSSIER/donnees/base.sqlite3" ] || { echo "ERREUR : pas de base dans $DOSSIER (lancer d'abord le serveur)." >&2; exit 1; }
  preparer_environnement
  export PARTITIONS_FICHIER_SIGNE_DE_VIE="$DOSSIER/signe-de-vie"
  echo "Worker de test : dossier $DOSSIER" >&2
  cd "$SERVEUR"
  exec "$PYTHON" manage.py worker --port-interne 0
fi

if [ $# -lt 2 ]; then
  echo "Utilisation : $0 PORT CODE [CODE...]   ou   DOSSIER=… $0 --python 'code'" >&2
  exit 2
fi
PORT="$1"
shift
case "$PORT" in
  ''|*[!0-9]*) echo "ERREUR : le port doit être un nombre." >&2; exit 2 ;;
esac

DOSSIER="${DOSSIER:-$(mktemp -d "${TMPDIR:-/tmp}/partitions-essai.XXXXXX")}"
mkdir -p "$DOSSIER/donnees" "$DOSSIER/bibliotheque" "$DOSSIER/sauvegardes"
if [ -e "$DOSSIER/donnees/base.sqlite3" ]; then
  echo "ERREUR : $DOSSIER contient déjà une base ; il faut un dossier neuf." >&2
  exit 1
fi
preparer_environnement

echo "Serveur de test : dossier $DOSSIER" >&2
manage migrate --noinput -v 0
manage donnees_demo --forcer -v 0

# Codes d'appairage connus, valables une heure (seule leur empreinte est gardée, §6.6).
CODES="$(printf '%s\n' "$@")" COMPTE="$COMPTE" manage shell -c "
import os
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from bibliotheque import appairage
from synchro.models import CodeAppairage

compte = get_user_model().objects.get(username=os.environ['COMPTE'])
for texte in os.environ['CODES'].split():
    code = appairage.normaliser_code(texte)
    if code is None:
        raise SystemExit('Code d’appairage mal formé : ' + texte)
    CodeAppairage.objects.create(
        code_empreinte=appairage.empreinte(code), utilisateur=compte, expire_le=timezone.now() + timedelta(hours=1)
    )
"

echo "Serveur de test prêt sur http://127.0.0.1:$PORT (dossier $DOSSIER)" >&2
cd "$SERVEUR"
exec "$PYTHON" manage.py runserver "127.0.0.1:$PORT" --noreload
