#!/bin/bash
# ============================================================================
# Essai d'intégration de Partitions, avec Docker, sur un FAUX NAS (architecture §11.4).
#
# Lancé par la CI de GitHub à chaque envoi (et possible en local sur une machine Linux avec Docker).
# NE JAMAIS LANCER SUR LE NAS : le script refuse de démarrer si /volume1 existe.
#
# Il refait l'installation comme sur le NAS (préparation à blanc, puis réelle, puis démarrage du projet
# comme Container Manager : « Construire », puis « Démarrer » ; l'interface de DSM n'est pas essayée)
# et vérifie pour de vrai :
#   - l'image ne contient ni docs/, ni android/, ni jeu-essai/, ni e2e/, ni ci/, ni .env ;
#   - l'installation refuse une bibliothèque à la racine d'un dossier partagé, n'écrit rien à blanc,
#     protège le .env (600) et écrit un docker-compose.yml accepté par Docker ;
#   - la santé des deux conteneurs, l'étiquette du Watchtower partagé ;
#   - une écriture de l'app dans /bibliotheque échoue, une écriture du worker sous /nas échoue,
#     l'app ne voit ni /nas ni /sauvegardes ;
#   - un dossier créé par le worker appartient au compte du NAS (PUID:PGID) ;
#   - la sauvegarde du jour (rattrapée au démarrage après 8 h 45), une sauvegarde manuelle, puis la
#     restauration par la ligne exacte de la page Sauvegardes (nouvelle époque, données revenues) ;
#   - la vérification de la bibliothèque et l'index CSV ;
#   - l'explorateur des dossiers du NAS (app -> worker, avec jeton ; refus sans jeton) ;
#   - un PDF déposé dans « À importer » arrive dans « À vérifier », et son original est gardé ;
#   - relancer l'installation garde les secrets ;
#   - le pas à pas « Après une panne de disque » du guide (base perdue, réinstallation sans démarrage,
#     restauration par la ligne exacte : le compte revient, aucune sauvegarde vide).
#
# Variable : IMAGE (image à essayer, par défaut partitions:essai).
# ============================================================================
set -euo pipefail

IMAGE="${IMAGE:-partitions:essai}"
DOSSIER_APPLI=/volume1/docker/partitions
# Bibliothèque au nom piégé : espace, accent, apostrophe, « # » et « $ » doivent passer partout.
BIBLIOTHEQUE="/volume1/musique/Partitions d'été #1 \$x"
PARTAGE=/volume1/musique
PORT=8050
PUID=1026
PGID=100
SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

etape() { echo; echo "=== $* ==="; }
ok() { echo "  OK : $*"; }
echec() { echo "  ÉCHEC : $*" >&2; exit 1; }

if [ -e /volume1 ]; then
  echo "ERREUR : /volume1 existe déjà (vrai NAS ?). Cet essai crée un faux NAS : il refuse de continuer." >&2
  exit 1
fi

compose() { $SUDO docker compose --project-directory "$DOSSIER_APPLI" "$@"; }
dans_app() { compose exec -T app "$@"; }
dans_worker() { compose exec -T worker "$@"; }
shell_app() { dans_app python manage.py shell -c "$1"; }

nettoyer() {
  echo
  echo "=== Nettoyage ==="
  if [ -f "$DOSSIER_APPLI/docker-compose.yml" ]; then
    compose logs --no-color --tail 60 || true
    compose down -v --remove-orphans || true
  fi
  # Seulement le faux NAS créé par ce script (repéré par son fichier témoin).
  if [ -f /volume1/.faux-nas-partitions ]; then
    $SUDO rm -rf /volume1
  fi
}
trap nettoyer EXIT

attendre() {  # attendre <description> <secondes> <commande...>
  local quoi="$1" delai="$2"
  shift 2
  for _ in $(seq 1 "$delai"); do
    if "$@" >/dev/null 2>&1; then ok "$quoi"; return 0; fi
    sleep 1
  done
  echec "$quoi (délai de ${delai} s dépassé)"
}

taches_finies() {
  shell_app "
import sys
from bibliotheque.models import Tache
sys.exit(1 if Tache.objects.filter(etat__in=['attente', 'en_cours']).exists() else 0)
"
}

# ---------------------------------------------------------------------------
etape "Contenu de l'image (publique : aucune donnée personnelle)"
$SUDO docker run --rm --entrypoint sh "$IMAGE" -c '
  for interdit in /app/docs /app/android /app/jeu-essai /app/e2e /app/ci /app/.env /app/.git /app/.local \
                  /app/serveur /docs /android /jeu-essai /e2e /ci; do
    if [ -e "$interdit" ]; then echo "présent : $interdit"; exit 1; fi
  done
  test -f /app/manage.py && test -x /app/docker-entrypoint.sh && test -f /app/sante_app.py \
    && test -f /app/sante_worker.py && test -d /app/contrats && test -d /app/staticfiles
' || echec "l'image contient un dossier interdit, ou il lui manque un fichier"
ok "liste blanche respectée (ni docs/, ni android/, ni jeu-essai/, ni e2e/, ni ci/, ni .env)"
if [ "${APK_ATTENDU:-0}" = "1" ]; then
  $SUDO docker run --rm --entrypoint sh "$IMAGE" -c 'test -s /app/apk/partitions.apk && test -s /app/apk/version.json' \
    || echec "l'APK ou version.json manque dans /app/apk/"
  ok "APK et version.json présents dans /app/apk/"
fi
$SUDO docker run --rm --entrypoint tesseract "$IMAGE" --list-langs 2>&1 | tr -d '\r' > /tmp/langues-tesseract.txt
for langue in fra eng deu ita spa osd; do
  grep -qx "$langue" /tmp/langues-tesseract.txt || echec "langue $langue absente de Tesseract"
done
ok "Tesseract et ses six langues présents"

# ---------------------------------------------------------------------------
etape "Fabrication du faux NAS"
$SUDO mkdir -p "$BIBLIOTHEQUE" "$PARTAGE/Vieux classeurs/Harmonie" /volume1/photo "$DOSSIER_APPLI"
$SUDO touch /volume1/.faux-nas-partitions
echo "%PDF-1.4 essai" | $SUDO tee "$PARTAGE/Vieux classeurs/Harmonie/Marche.pdf" >/dev/null
# La bibliothèque appartient à un compte du NAS (n° 1026, groupe 100 : « users » sur DSM).
$SUDO chown "$PUID:$PGID" "$BIBLIOTHEQUE"
ok "faux NAS prêt"

# Adresses déclarées pour les tablettes seulement (le script parle au serveur par 127.0.0.1) :
# en http, seule une adresse IP privée de la maison est permise (contrats/adresses.json).
installer() {
  $SUDO docker run --rm \
    -v "$DOSSIER_APPLI:/installation" \
    -v /volume1:/hote/volume1:ro \
    "$IMAGE" preparer-installation --image "$IMAGE" \
      --adresses "https://partitions.exemple.fr,http://192.168.1.10:$PORT" "$@"
}

# ---------------------------------------------------------------------------
etape "Refus d'une bibliothèque à la racine d'un dossier partagé"
if sortie="$(installer --bibliotheque "$PARTAGE" 2>&1)"; then
  echec "la racine d'un dossier partagé a été acceptée"
fi
grep -q "dossier partagé entier" <<<"$sortie" || echec "message de refus inattendu : $sortie"
[ -z "$($SUDO ls -A "$DOSSIER_APPLI")" ] || echec "le refus a écrit des fichiers"
ok "refusée, avec une explication"

etape "Installation à blanc"
sortie="$(installer --bibliotheque "$BIBLIOTHEQUE" --partages "$PARTAGE,/volume1/photo")"
echo "$sortie"
grep -q "À BLANC" <<<"$sortie" || echec "le mode à blanc n'est pas annoncé"
[ -z "$($SUDO ls -A "$DOSSIER_APPLI")" ] || echec "l'installation à blanc a écrit des fichiers"
ok "rien n'a été écrit"

etape "Installation pour de vrai"
sortie="$(installer --bibliotheque "$BIBLIOTHEQUE" --partages "$PARTAGE,/volume1/photo" --appliquer)"
echo "$sortie"
grep -q "ÉTAPE SUIVANTE : créer le projet dans Container Manager" <<<"$sortie" \
  || echec "l'installation ne dit pas de créer le projet"
[ -z "$(compose ps -aq)" ] || echec "l'installation a créé des conteneurs : c'est au projet de le faire"
for f in docker-compose.yml .env donnees sauvegardes; do [ -e "$DOSSIER_APPLI/$f" ] || echec "$f manquant"; done
[ "$($SUDO stat -c %a "$DOSSIER_APPLI/.env")" = "600" ] || echec ".env n'est pas protégé (600)"
$SUDO grep -q "^PARTITIONS_PUID=\"$PUID\"" "$DOSSIER_APPLI/.env" || echec "PUID mal lu sur le dossier de la bibliothèque"
compose config --quiet || echec "docker-compose.yml refusé par Docker"
SECRET_AVANT="$($SUDO grep '^DJANGO_SECRET_KEY=' "$DOSSIER_APPLI/.env")"
ok "fichiers écrits et docker-compose.yml valide"

etape "Démarrage du projet (comme Container Manager : Construire, puis Démarrer)"
# D'après l'aide de Synology : Construire = « docker-compose up --build --no-start », Démarrer = « start ».
compose up --build --no-start
compose start
attendre "l'appli web répond" 180 curl --noproxy '*' -fsS "http://127.0.0.1:$PORT/sante/"
attendre "le worker donne signe de vie" 180 dans_worker python /app/sante_worker.py
attendre "la sonde de santé de l'app répond" 30 dans_app python /app/sante_app.py
for conteneur in partitions-app partitions-worker; do
  etiquette="$($SUDO docker inspect "$conteneur" --format '{{index .Config.Labels "com.centurylinklabs.watchtower.scope"}}')"
  [ "$etiquette" = "gestion-locative" ] || echec "$conteneur n'a pas l'étiquette du Watchtower partagé"
  projet="$($SUDO docker inspect "$conteneur" --format '{{index .Config.Labels "com.docker.compose.project"}}')"
  [ "$projet" = "partitions" ] || echec "$conteneur est dans le projet « $projet », pas dans « partitions »"
done
ports="$($SUDO docker inspect partitions-worker --format '{{json .HostConfig.PortBindings}}')"
[ "$ports" = "{}" ] || [ "$ports" = "null" ] || echec "le worker est joignable depuis l'extérieur : $ports"
ok "un seul projet « partitions », étiquette Watchtower sur les deux conteneurs, aucun port ouvert pour le worker"
# En 4G, pdf.js seul pèse 1,9 Mo au lieu de 0,55 : les fichiers compressés de l'image doivent vraiment servir.
for fichier in web/partitions.css web/polices/instrument-sans.woff2 lecteur/vendor/pdfjs/pdf.min.mjs; do
  entetes="$(curl --noproxy '*' -fsS -H 'Accept-Encoding: gzip' -D - -o /dev/null "http://127.0.0.1:$PORT/static/$fichier")" \
    || echec "fichier du site introuvable : $fichier"
  case "$fichier" in *.woff2) continue ;; esac # déjà compressée
  grep -qi '^content-encoding: gzip' <<<"$entetes" || echec "fichier du site servi sans compression : $fichier"
done
ok "feuille de style, police et pdf.js servis, compressés"

# ---------------------------------------------------------------------------
etape "Règles des dossiers : lecture seule là où il faut"
if sortie="$(dans_app touch /bibliotheque/intrus.txt 2>&1)"; then
  echec "l'app a pu écrire dans la bibliothèque !"
fi
echo "$sortie" | grep -qi "read-only" || echec "l'écriture a échoué, mais pas à cause de la lecture seule : $sortie"
ok "l'app ne peut pas écrire dans /bibliotheque (Read-only file system)"
if sortie="$(dans_worker touch "/nas$PARTAGE/intrus.txt" 2>&1)"; then
  echec "le worker a pu écrire dans un dossier partagé !"
fi
echo "$sortie" | grep -qi "read-only" || echec "l'écriture a échoué, mais pas à cause de la lecture seule : $sortie"
[ ! -e "$PARTAGE/intrus.txt" ] || echec "un fichier est apparu dans le dossier partagé"
ok "le worker ne peut pas écrire sous /nas"
dans_app sh -c 'test ! -e /nas && test ! -e /sauvegardes' || echec "l'app voit /nas ou /sauvegardes"
ok "l'app ne voit ni /nas ni /sauvegardes"
for dossier in "À importer" "À importer/_erreurs" "Bibliothèque" "Originaux"; do
  [ -d "$BIBLIOTHEQUE/$dossier" ] || echec "dossier « $dossier » non créé par le worker"
  [ "$($SUDO stat -c %u:%g "$BIBLIOTHEQUE/$dossier")" = "$PUID:$PGID" ] || echec "« $dossier » n'appartient pas à $PUID:$PGID"
done
ok "dossiers créés par le worker au nom du compte $PUID:$PGID"

# ---------------------------------------------------------------------------
etape "Explorateur des dossiers du NAS (app -> worker)"
shell_app "
from exploitation import client_worker
racine = client_worker.explorer('')
assert [d['chemin'] for d in racine['dossiers']] == ['$PARTAGE', '/volume1/photo'], racine
noms = [d['nom'] for d in client_worker.explorer('$PARTAGE/Vieux classeurs')['dossiers']]
assert noms == ['Harmonie'], noms
try:
    client_worker.explorer('/volume1/docker/partitions')
except client_worker.RefusDuWorker:
    pass
else:
    raise SystemExit('un dossier hors des partages a été exploré')
" || echec "l'explorateur ne répond pas comme prévu"
dans_app python -c "
import urllib.request, urllib.error
try:
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://worker:8001/explorer?chemin=', timeout=5)
except urllib.error.HTTPError as e:
    raise SystemExit(0 if e.code == 403 else 1)
raise SystemExit(1)
" || echec "le worker répond sans jeton"
ok "explorateur fonctionnel, refus sans jeton"

# ---------------------------------------------------------------------------
etape "Tâches du jour : rattrapage au démarrage"
attendre "le worker a fini ses tâches automatiques" 300 taches_finies
apres_l_heure="$(shell_app "
from django.utils import timezone
maintenant = timezone.localtime()
print('oui' if (maintenant.hour, maintenant.minute) >= (8, 45) else 'non')
" | tail -n 1)"
if [ "$apres_l_heure" = "oui" ]; then
  shell_app "
from bibliotheque.models import Tache
tache = Tache.objects.filter(type='sauvegarde', parametres__has_key='planifiee').first()
assert tache and tache.etat == 'terminee', (tache and tache.etat, tache and tache.message)
" || echec "la sauvegarde du jour n'a pas été rattrapée"
  ok "sauvegarde du jour rattrapée au démarrage"
else
  ok "avant 8 h 45 (heure de Paris) : pas encore de sauvegarde du jour, c'est normal"
fi

etape "Sauvegarde manuelle (au nom du compte $PUID)"
sleep 1  # deux sauvegardes dans la même seconde prendraient deux noms voisins : sans risque, mais plus clair
dans_worker python manage.py sauvegarder_base
for fichier in "$DOSSIER_APPLI"/sauvegardes/*; do
  [ "$($SUDO stat -c %u "$fichier")" = "$PUID" ] || echec "$fichier n'appartient pas au compte $PUID"
done
$SUDO find "$DOSSIER_APPLI/sauvegardes" -name '*partitions-partiel*' | grep -q . && echec "un fichier partiel est resté"
dans_worker python manage.py verifier_sauvegarde || echec "la sauvegarde ne se restaure pas à l'essai"
ok "sauvegarde écrite, vérifiée, au nom du compte $PUID"

etape "Restauration par la ligne exacte de la page Sauvegardes"
shell_app "
from bibliotheque.models import Reglage
Reglage.ecrire('essai_integration', 'avant')
print(Reglage.lire('epoque'))
" > /dev/null
EPOQUE_AVANT="$(shell_app "from bibliotheque.models import Reglage; print(Reglage.lire('epoque'))" | tail -n 1)"
sleep 1
dans_worker python manage.py sauvegarder_base
SAUVEGARDE="$($SUDO ls "$DOSSIER_APPLI/sauvegardes" | grep '\.sqlite3$' | sort | tail -n 1)"
shell_app "from bibliotheque.models import Reglage; Reglage.ecrire('essai_integration', 'après')"
COMMANDE="$(shell_app "from exploitation.sauvegardes import commande_restauration; print(commande_restauration('$SAUVEGARDE'))" | tail -n 1)"
echo "  $COMMANDE"
$SUDO bash -c "$COMMANDE" || echec "la commande de restauration a échoué"
$SUDO cat "$DOSSIER_APPLI/restauration.log"
$SUDO grep -q "RESTAURATION TERMINÉE" "$DOSSIER_APPLI/restauration.log" || echec "restauration non terminée"
attendre "l'appli web répond après la restauration" 180 curl --noproxy '*' -fsS "http://127.0.0.1:$PORT/sante/"
attendre "le worker donne signe de vie après la restauration" 180 dans_worker python /app/sante_worker.py
shell_app "
from bibliotheque.models import Reglage
assert Reglage.lire('essai_integration') == 'avant', Reglage.lire('essai_integration')
assert Reglage.lire('epoque') != '$EPOQUE_AVANT', 'époque inchangée'
" || echec "la base n'est pas revenue à l'état de la sauvegarde, ou l'époque n'a pas changé"
ok "données revenues à l'état de la sauvegarde, nouvelle époque tirée"

# ---------------------------------------------------------------------------
etape "Vérification de la bibliothèque et index CSV"
dans_worker python manage.py verifier_bibliotheque || echec "la vérification a échoué"
[ -f "$BIBLIOTHEQUE/index-bibliotheque.csv" ] || echec "index CSV absent"
[ "$($SUDO stat -c %u "$BIBLIOTHEQUE/index-bibliotheque.csv")" = "$PUID" ] || echec "l'index n'appartient pas au compte $PUID"
ok "index CSV régénéré à la racine de la bibliothèque"

# ---------------------------------------------------------------------------
etape "Un PDF déposé dans « À importer » arrive dans « À vérifier »"
$SUDO docker run --rm --entrypoint python -v "$BIBLIOTHEQUE/À importer:/sortie" "$IMAGE" -c "
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
page = canvas.Canvas('/sortie/Scan essai.pdf', pagesize=A4)
page.setFont('Helvetica-Bold', 28)
page.drawCentredString(A4[0] / 2, A4[1] - 90, 'Marche de essai')
page.setFont('Helvetica', 16)
page.drawString(60, A4[1] - 60, 'Trompette en Sib 1')
for portee in range(8):
    y = A4[1] - 160 - portee * 80
    for ligne in range(5):
        page.line(50, y - ligne * 7, A4[0] - 50, y - ligne * 7)
page.showPage()
page.save()
" || echec "impossible de fabriquer un PDF d'essai"
EMPREINTE_DEPOT="$($SUDO sha256sum "$BIBLIOTHEQUE/À importer/Scan essai.pdf" | cut -d' ' -f1)"
import_pret() {
  shell_app "
import sys
from importation.models import Import
sys.exit(0 if Import.objects.filter(source='depot', etat='a_verifier').exists() else 1)
"
}
attendre "l'import est prêt à vérifier" 420 import_pret
[ ! -e "$BIBLIOTHEQUE/À importer/Scan essai.pdf" ] || echec "le fichier déposé est resté dans « À importer »"
$SUDO find "$BIBLIOTHEQUE/Originaux" -type f -print0 | $SUDO xargs -0 sha256sum | grep -q "^$EMPREINTE_DEPOT " \
  || echec "l'original n'est pas gardé tel quel dans Originaux/"
ok "PDF reçu, original gardé à l'octet près, import « À vérifier »"

# ---------------------------------------------------------------------------
etape "Relancer l'installation garde les secrets (étape 5f du guide)"
sortie="$(installer --bibliotheque "$BIBLIOTHEQUE" --partages "$PARTAGE,/volume1/photo" --appliquer)"
echo "$sortie"
grep -q "ÉTAPE SUIVANTE : recréer les conteneurs" <<<"$sortie" || echec "la suite à donner n'est pas la bonne"
[ "$($SUDO grep '^DJANGO_SECRET_KEY=' "$DOSSIER_APPLI/.env")" = "$SECRET_AVANT" ] || echec "la clé secrète a changé"
compose up -d
attendre "l'appli web répond toujours" 120 curl --noproxy '*' -fsS "http://127.0.0.1:$PORT/sante/"
ok "installation relancée sans perte"

# ---------------------------------------------------------------------------
etape "Panne de disque : le pas à pas du guide (docs/installation-nas.md)"
# Une base avec un compte, sauvegardée ; puis le disque « meurt » : donnees/ n'est pas dans Hyper Backup,
# seuls .env, docker-compose.yml et sauvegardes/ reviennent.
shell_app "
from django.contrib.auth import get_user_model
get_user_model().objects.create_user('essai-panne', password='essai-panne-0123456789')
"
sleep 1
dans_worker python manage.py sauvegarder_base
BONNE="$($SUDO ls "$DOSSIER_APPLI/sauvegardes" | grep '\.sqlite3$' | sort | tail -n 1)"
COMMANDE="$(shell_app "from exploitation.sauvegardes import commande_restauration; print(commande_restauration('$BONNE'))" | tail -n 1)"
compose down
$SUDO mv "$DOSSIER_APPLI/donnees" /volume1/donnees-perdues
# Étape 3 du guide : l'installation relancée avec --appliquer, SANS « docker compose up -d ».
sortie="$(installer --bibliotheque "$BIBLIOTHEQUE" --partages "$PARTAGE,/volume1/photo" --appliquer)"
echo "$sortie"
grep -q "AVANT de créer" <<<"$sortie" || echec "l'installation ne dit pas de restaurer d'abord"
[ -z "$(compose ps -q)" ] || echec "l'installation a démarré les conteneurs"
# Étape 5 du guide : la ligne exacte de la page Sauvegardes, conteneurs absents.
$SUDO bash -c "$COMMANDE" || echec "la commande de restauration a échoué"
$SUDO cat "$DOSSIER_APPLI/restauration.log"
$SUDO grep -q "RESTAURATION TERMINÉE" "$DOSSIER_APPLI/restauration.log" || echec "restauration non terminée"
attendre "l'appli web répond après la panne" 180 curl --noproxy '*' -fsS "http://127.0.0.1:$PORT/sante/"
attendre "le worker donne signe de vie après la panne" 180 dans_worker python /app/sante_worker.py
shell_app "
from django.contrib.auth import get_user_model
assert get_user_model().objects.filter(username='essai-panne').exists(), 'compte perdu'
" || echec "le compte n'est pas revenu"
attendre "le worker a fini ses tâches automatiques" 300 taches_finies
dans_worker python manage.py shell -c "
from exploitation import sauvegardes
for chemin in sauvegardes.lister_sauvegardes():
    manifeste = sauvegardes.lire_manifeste(chemin)
    if chemin.name > '$BONNE':
        assert manifeste and not sauvegardes.sans_contenu(manifeste['lignes']), f'sauvegarde vide : {chemin.name}'
" || echec "une sauvegarde de la base vide a été écrite"
ok "base restaurée après la panne, compte revenu, aucune sauvegarde vide"

echo
echo "TOUT EST BON."
