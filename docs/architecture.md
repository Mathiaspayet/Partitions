# Architecture technique – Partitions

Ce document est **le contrat** entre les modules. Tout agent qui code un module le suit à la lettre ;
s'il doit s'en écarter, il le modifie ici dans le même commit et le signale. Les mots « jamais »,
« toujours », « exactement » sont à prendre au pied de la lettre : ce sont des règles testées.

## 1. Arborescence du dépôt

```
Partitions/
  CLAUDE.md
  docs/                      cahier des charges, architecture, installation, guide (hors image)
  aide/                      aide intégrée (Markdown, un fichier par sujet) : copiée dans l'image et l'APK
  contrats/                  vecteurs de test et ressources partagés Python ↔ Kotlin ↔ JavaScript (§15)
  jeu-essai/                 jeu d'essai de la reconnaissance (§13) : générateur, PDF, vérité (hors image)
  serveur/                   projet Django (copié dans l'image sous /app)
    manage.py
    config/                  settings.py, urls.py, wsgi.py
    bibliotheque/            modèles partagés, révisions, échanges (synchro), corbeille, historique,
                             fichiers (écritures sur le NAS), miniatures, correspondance « ma partie »,
                             setlists, file de tâches ; implémentations de référence des contrats du
                             lecteur : geometrie.py, navigation.py, appairage.py (§15)
    comptes/                 connexion, comptes, verrouillage, adresse réelle derrière le proxy
    importation/             modèle Import, réception, analyse (texte, OCR, portées, en-têtes),
                             étiquettes, découpage, validation, dossier de dépôt, pages web d'import
    synchro/                 Appareil, appairage, API v1 des tablettes, service des fichiers et de l'APK,
                             pages web « Tablettes »
    web/                     tableau de bord, bibliothèque, œuvres, formations, setlists, livrets,
                             « il me manque », réglages, corbeille, historique, aide ; gabarit de base
    lecteur/                 lecteur web (pdf.js) et son API JSON (session), service des PDF au web
    connecteur/              OAuth 2.1 et serveur MCP (§14)
    exploitation/            worker, tâches planifiées, sauvegardes, vérification, index CSV, santé,
                             serveur interne du worker, commande preparer-installation
  android/                   projet Gradle
    gradle/libs.versions.toml   SEULE source des versions (écrite et modifiée par le socle uniquement)
    noyau/                   Kotlin pur (JVM) : modèles, client API, moteur de synchro, règles
    app/                     appli Android (Compose, Room, WorkManager, PdfRenderer…)
    app/schemas/             schémas Room exportés (versionnés)
    certificat-attendu.txt   empreinte SHA-256 du certificat de signature (non secrète, §12.1)
  docker/                    docker-entrypoint.sh, sante_app.py, sante_worker.py
  ci/                        essais d'intégration (faux NAS), serveur de test, generer_rendus.py,
                             essai de l'appli publiée sur émulateur (§12.12)
  e2e/                       tests Playwright de l'interface web (§8.4) : serveur d'essai jetable
                             serveur_essai.py, données de chaque module dans <module>_donnees.py
  Dockerfile, .dockerignore, requirements.txt, .github/workflows/ci.yml (ne jamais renommer ce fichier) et documentation.yml
  .gitignore, .env.exemple   modèle du .env (aucune vraie valeur)
```

Développement : `cd serveur && python manage.py migrate && python manage.py donnees_demo` remplit
`serveur/.local/` (ignoré par Git) avec deux comptes (`camille`, `sacha`, mot de passe
`partitions-demo`), trois formations, 16 œuvres du domaine public, leurs parties en PDF et trois
setlists. La commande refuse de tourner hors développement sans `--forcer`, ne fait rien si les données
sont déjà là et refuse si d'autres comptes existent.

Chaque application Django possède **ses** modèles, migrations, vues, `urls.py` (avec `app_name`),
gabarits (`<app>/templates/<app>/…`), statiques (`<app>/static/<app>/…`) et tests
(`<app>/tests/`). Le socle (`config/`, `bibliotheque/`, `comptes/`, gabarit de base,
`android/gradle/libs.versions.toml`, wrapper Gradle, `contrats/` de base) est écrit en premier ; les
autres modules ne modifient pas les fichiers des autres, sauf pour brancher une URL déjà prévue ici.
Toute écriture métier passe par les fonctions partagées du §9 : aucun module ne réécrit sa propre
« mise à la corbeille » ou sa propre « validation d'import ».

**Image Docker** : `.dockerignore` est une liste blanche : `serveur/`, `docker/`, `aide/`,
`contrats/`, `requirements.txt` et l'APK produit par la CI (`/app/apk/`). `docs/`, `android/`,
`jeu-essai/`, `e2e/` et `ci/` n'y entrent jamais. Base : `python:3.11-slim-trixie` (comme triphotos),
avec `apt-get install --no-install-recommends tzdata tesseract-ocr tesseract-ocr-fra
tesseract-ocr-deu tesseract-ocr-ita tesseract-ocr-spa` (les modèles `eng` et `osd` viennent avec
`tesseract-ocr`). Le `Dockerfile` a deux étages : `sources` range le contexte (déjà filtré par la liste
blanche) dans `/app` (contenu de `serveur/`, les trois scripts de `docker/` à la racine de `/app`,
`contrats/`, `aide/` et `apk/` s'ils existent ; sans `.local`, `staticfiles` ni `__pycache__`), puis
l'image finale le copie et lance `collectstatic` : WhiteNoise sert alors ce seul dossier, `staticfiles/`, avec ses `.gz`
(`WHITENOISE_USE_FINDERS` ne vaut que sans lui : développement, tests, e2e). Aucun nom de propriétaire dans le `Dockerfile` :
l'étiquette `org.opencontainers.image.source` est ajoutée par la CI (`github.repository`).

## 2. Réglages

### 2.1 Variables d'environnement (`.env`, écrit par l'installation)

| Variable | Exemple | Rôle |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | (aléatoire) | Obligatoire. Tirée par l'installation, gardée ensuite. |
| `PARTITIONS_DONNEES` | `/donnees` | `base.sqlite3`, `cache/`, `tmp/` (envois en cours), `arrivees/` (fichiers reçus par l'app). |
| `PARTITIONS_BIBLIOTHEQUE` | `/bibliotheque` | Racine de la bibliothèque (§3). Lecture seule dans `app`. |
| `PARTITIONS_SAUVEGARDES` | `/sauvegardes` | Sauvegardes de la base (worker seulement). |
| `PARTITIONS_BIBLIOTHEQUE_NAS` | `/volume1/<partage>/Partitions` | Chemin réel sur le NAS, pour l'affichage et le guide. |
| `PARTITIONS_PARTAGES` | `/volume1/<partage1>,/volume1/<partage2>` | Dossiers du NAS montés en lecture seule dans le worker sous `/nas<chemin>` (import d'un dossier, I3). |
| `PARTITIONS_PUID`, `PARTITIONS_PGID` | `1026`, `100` | Propriétaire des fichiers écrits (lus par l'installation sur le dossier de la bibliothèque). |
| `PARTITIONS_ADRESSES` | `https://partitions.exemple.fr,http://192.168.1.10:8050` | Adresses données aux tablettes, dans l'ordre d'essai ; source unique des adresses absolues (OAuth, QR). |
| `PARTITIONS_JETON_INTERNE` | (aléatoire) | Jeton entre `app` et le serveur interne du worker. |
| `PARTITIONS_WORKER_URL` | `http://worker:8001` | Serveur interne du worker (réseau des conteneurs). |
| `PARTITIONS_TAILLE_MAX_FICHIER` | `524288000` | Taille maximale d'un fichier reçu (500 Mo) ; au-delà, 413 `fichier_trop_gros`. |
| `PARTITIONS_DEBUG` | `0` | `1` seulement en développement. |
| `TZ` | `Europe/Paris` | |

En développement et en test, sans variables : tout va dans `serveur/.local/` (ignoré par Git).
Le rôle du conteneur est le **premier argument** de l'entrée Docker (`app`, `worker`,
`preparer-installation`), comme dans triphotos ; il n'y a pas de variable de rôle.

### 2.2 Réglages Django imposés (`config/settings.py`)

```python
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": DONNEES / "base.sqlite3",
    "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 30,
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;"},
}}
ATOMIC_REQUESTS = False
ALLOWED_HOSTS = ["*"]            # comme triphotos : aucune adresse absolue n'est tirée de request.get_host()
CSRF_TRUSTED_ORIGINS = [adresses https de PARTITIONS_ADRESSES]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False   # connexion en http à la maison ; HTTPS et HSTS = DSM
SESSION_COOKIE_NAME = "partitions_session"         # jamais les noms par défaut de Django (voir ci-dessous)
CSRF_COOKIE_NAME = "partitions_csrftoken"
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_TEMP_DIR = DONNEES / "tmp"
```

- `synchronous=FULL` : un envoi acquitté à la tablette survit à une coupure de courant.
- Pas de `SECURE_SSL_REDIRECT` ni de HSTS dans Django.
- Les pages HTML partent compressées (`web.compression.CompressionPagesMiddleware`), pour la 4G ; jamais un PDF, une
  image, l'APK (servis par morceaux) ni l'API des tablettes.
- Noms de cookies propres à Partitions : les cookies ne sont pas séparés par port (RFC 6265 §8.5), et
  à la maison `http://<IP du NAS>:8050` partage ses cookies avec les autres applis du NAS ouvertes par
  la même adresse ; avec `sessionid` et `csrftoken`, se connecter à une autre appli Django du NAS
  déconnecterait Partitions. Le JavaScript lit le jeton CSRF dans `<meta name="csrf-token">`, et à
  défaut dans le cookie `partitions_csrftoken`. Le changement de nom (décembre 2026) déconnecte chacun
  une fois, à la mise à jour.
- Journalisation : jamais l'en-tête `Authorization`, un jeton (y compris celui du lien d'installation,
  §8.1), un code d'appairage (court ou à distance), ni les `code` et `refresh_token` OAuth (filtre de
  journal commun, testé). Le journal des accès de gunicorn (adresse complète et page d'origine de chaque
  demande) a sa propre sortie, hors de `LOGGING` : `config/wsgi.py` y pose le même filtre
  (`journal.proteger_journaux_des_acces()`).
- Autres réglages du socle : `MODE_DEVELOPPEMENT` (vrai sans `PARTITIONS_DONNEES` : tout va dans
  `serveur/.local/`, dont les dossiers bibliothèque et sauvegardes sont créés au démarrage) ;
  `PARTITIONS_CONTRATS` et `PARTITIONS_AIDE` (dossiers `contrats/` et `aide/`, cherchés à côté de
  `serveur/` puis dedans, comme dans l'image) ; `PARTITIONS_RACINE_NAS` (`/nas`) ; `BUILD_VERSION`
  (`dev` par défaut, affichée en pied de page et par `/sante/`) ; `CSRF_FAILURE_VIEW =
  "comptes.views.formulaire_refuse"` (page claire, ou JSON `csrf_invalide` sous `/api/`, `/lecteur/api/`
  et `/fichiers/`) ; filtre du journal `config/journal.py` (`FiltreSecrets`, `masquer()`).

## 3. Bibliothèque sur le NAS

### 3.1 Arborescence

```
<PARTITIONS_BIBLIOTHEQUE>/          (un sous-dossier d'un dossier partagé, jamais sa racine)
  À importer/                 dossier de dépôt (surveillé par le worker)
    _erreurs/                 fichiers non importables, chacun avec un .txt explicatif
  Bibliothèque/
    <Titre> (<Compositeur>)/
      <Titre> - <Libellé de la partie>.pdf      version courante de la partie
      Anciennes versions/
        <Titre> - <Libellé de la partie>.pdf    partie remplacée (B2), gardée avec ses annotations
  Originaux/
    AAAA-MM/<nom d'origine>   fichier reçu, tel quel (suffixe « (2) » en cas de collision)
  Exports/
    Annotés/<Titre> - <Libellé> - <compte>.pdf    PDF annotés (A4)
    Livrets/<date> <titre> - <compte>.pdf
    Feuilles/<date> <titre>.pdf                    feuilles de setlist (tâche feuille_setlist, §8.3)
  Corbeille/                  fichiers des parties dont la corbeille a été vidée (jamais effacés)
  index-bibliotheque.csv
```

- Noms de fichiers : caractères interdits sous Windows (`\/:*?"<>|`) remplacés par `-`, espaces et
  points finaux retirés, longueur ≤ 120 caractères par élément, « ♭ » écrit « b », « ♯ » écrit « # »
  (`Clarinette en Sib 1`), forme Unicode NFC. Compositeur vide → `<Titre>` seul. Les comparaisons
  de noms se font après normalisation NFC. Précisions (`fichiers.nom_de_fichier`) : caractères de
  contrôle retirés, espaces réduites, `.`, `@`, `#` et `_` retirés en tête (sinon le parcours §3.3
  ignorerait le dossier), au plus 200 octets UTF-8, nom vide → « Sans titre », noms réservés de
  Windows (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`) suivis de « - ». Un nom déjà
  pris sous une autre forme Unicode (NFD d'un Mac) compte comme pris.
- **NFC en base, nom réel sur le disque.** Sous Linux, « é » en NFC et en NFD sont deux noms
  différents. La base et les comparaisons gardent la forme NFC, mais un chemin qui désigne un fichier
  ou un dossier **déjà sur le disque** n'est jamais normalisé : `fichiers.chemin_absolu(chemin_rel)`
  suit le chemin élément par élément et prend, pour chacun, le nom tel qu'il existe (NFC ou NFD) ;
  `fichiers.relatif()` et le dépôt notent toujours la forme NFC ; `deplacer()` prend un chemin absolu
  tel quel. `Fichier.chemin_absolu` passe par `fichiers.chemin_absolu`. Ainsi un fichier déposé, un
  dossier d'œuvre ou un fichier rangé à la main depuis un Mac (NFD) est importé, validé et vérifié
  comme les autres.
- `Bibliothèque/` est tenue par l'appli : on n'y range rien à la main. Un fichier déplacé à la main
  est retrouvé par son empreinte (§10.4), son chemin est mis à jour (tracé), et la tâche
  `renommer_fichiers` suivante le remet à sa place standard, **même s'il a été retrouvé hors de
  `Bibliothèque/`** (`Corbeille/` après une restauration de la base, `Exports/`, dossier créé à la
  racine). Seules exceptions : un fichier retrouvé dans `Originaux/` est **copié** à sa place (un
  fichier de `Originaux/` ne bouge jamais) et un fichier posé dans `À importer/` est laissé au dépôt.
- `index-bibliotheque.csv` : UTF-8 avec BOM, séparateur `;`, colonnes
  `titre;compositeur;arrangeur;partie;instrument;pupitre;formations;statut;chemin;sha256;ajoute_le`.
  Une ligne par partie hors corbeille. `formations` : noms séparés par « , », suivis de « (à travailler) »
  selon le répertoire ; `statut` : « à jour », « ancienne version » (partie remplacée),
  « fichier manquant » ou « fichier altéré » (§10.4). Anti-formule : une cellule qui commence par
  `=`, `+`, `-`, `@`, une tabulation ou un retour chariot est préfixée d'une apostrophe
  (`verification.neutraliser_cellule`), pour qu'un tableur l'affiche au lieu de l'évaluer
  (« -Intro- » devient « '-Intro- ») ; le chemin et l'empreinte ne sont jamais concernés.

### 3.2 Écritures (`bibliotheque/fichiers.py`, seul module qui écrit sur le NAS)

- **Écriture sans écrasement** : écrire dans `.<nom>.<8 caractères aléatoires>.partitions-partiel`
  dans le dossier final (point en tête : fichier caché), `fsync`, puis `os.link(partiel, final)`.
  `os.link` lève `FileExistsError` si le nom existe : essayer alors ` (2)`, ` (3)`… Enfin
  `os.unlink(partiel)`. Les dossiers se créent par `os.mkdir`.
- **Déplacer** (même point de montage) : `os.link(ancien, nouveau)` avec la même boucle de suffixes,
  mise à jour de la base dans une transaction courte, puis `os.unlink(ancien)` ; si la transaction
  échoue, `os.unlink(nouveau)`. Entre deux points de montage différents (`/donnees` → `/bibliotheque`,
  `/nas` → `/bibliotheque`) : copie vers un partiel, `fsync`, `os.link`, puis seulement ensuite effacement
  de la source si c'est une arrivée (§3.4).
- `os.replace` et `os.rename` vers un nom final sont interdits dans ce module (un test le vérifie),
  avec une seule exception : `remplacer_index()`, qui écrit `index-bibliotheque.csv` en partiel puis le
  met en place par `os.replace` (fichier régénéré, pas une donnée reçue).
- Chaque fichier et dossier créé reçoit `os.chown(chemin, PUID, PGID)` si `os.geteuid() == 0` (copie de
  `_approprier` de triphotos), aussi dans `/sauvegardes`. **Jamais de chmod** (un chmod fait sortir le
  fichier des ACL Synology).
- Toute écriture vérifie que le chemin est sous sa racine autorisée et refuse tout chemin existant de
  `Originaux/` (test permanent, recette n° 8). La protection des originaux repose sur ce refus,
  l'ouverture exclusive, la vérification quotidienne des empreintes (§10.4) et ce test, pas sur des
  droits de fichiers (les conteneurs tournent en root).
- Au démarrage, le worker crée s'ils manquent `À importer/_erreurs`, `Bibliothèque`, `Originaux`,
  `Exports` (et ses sous-dossiers) et `Corbeille` (`fichiers.creer_arborescence()`).
- Fonctions (toutes testées) : `ecrire_nouveau(chemin_rel, flux, *, racine=None)` (octets, objet
  fichier ou itérable de blocs) ; `deplacer(src, dst_rel, *, racine=None, mise_a_jour=None)` où
  `mise_a_jour(chemin_rel_final)` est la transaction courte de la base ; `copier(src_absolu, dst_rel)`
  pour les dossiers du NAS (`/nas`, la source n'est jamais touchée) ; `nouveau_partiel()` puis
  `publier_partiel()` pour un fichier écrit par un autre outil (sauvegarde SQLite) ;
  `remplacer_index(contenu)` ; `creer_dossiers()`, `chemin_partie()`, `chemin_original()`,
  `sha256_fichier()`, `horodatage()`. `racine` vaut la bibliothèque (défaut) ou le dossier des
  sauvegardes, rien d'autre. Lève `EcritureInterdite` pour toute écriture refusée.

### 3.3 Parcours (`bibliotheque.fichiers.parcourir(racine)`)

Toute exploration (dépôt, import d'un dossier, vérification, recherche par empreinte, index) passe par
cette fonction. Elle ignore : les dossiers dont le nom commence par `@`, `#`, `.` ou `_` ; les fichiers
`._*`, `.DS_Store`, `Thumbs.db`, `desktop.ini`, `~$*`, `*.tmp`, `*.part`, `*.partitions-partiel` ; et,
pour l'import, toute extension autre que `.pdf .jpg .jpeg .png .heic .heif` (casse indifférente).
Un test crée ces fichiers parasites et vérifie qu'aucun n'est importé. Paramètre facultatif
`ignorer(dossier)` : un sous-dossier pour lequel il renvoie vrai n'est pas parcouru (l'import d'un
dossier du NAS s'en sert pour sauter la bibliothèque de Partitions, §3.4).

### 3.4 Arrivée des fichiers

- **Dossier de dépôt** : le worker regarde `À importer/` (sous-dossiers compris) toutes les 10 s,
  **y compris pendant une tâche longue** (points de contrôle, §10.1). Un
  fichier est pris quand sa taille et sa date de modification sont identiques à deux passages de suite
  et datent de plus de 10 s. Il est **déplacé** (§3.2, pas de suppression) vers `Originaux/AAAA-MM/`
  et, dans la même transaction que la mise à jour de la base, l'`Import` (source `depot`) est créé
  avec sa tâche `recevoir_arrivee` (voir plus bas). Le nom du sous-dossier est proposé comme titre si
  l'en-tête n'en donne pas. Un renommage refusé (fichier verrouillé par SMB) est réessayé au passage
  suivant. Les sous-dossiers vides restent.
- **Envois par l'appli web ou la tablette** : l'app écrit le fichier dans `<DONNEES>/arrivees/<uuid>/<nom>`
  (elle ne voit la bibliothèque qu'en lecture), crée l'`Import` (état `recu`) et la tâche
  `recevoir_arrivee`. Le worker copie vers `Originaux/AAAA-MM/`, vérifie l'empreinte, puis efface
  l'arrivée. Si le worker a été arrêté entre la copie et l'effacement, la reprise reconnaît la copie
  déjà notée dans `Import.originaux` (même empreinte, copie intacte) : elle efface simplement l'arrivée,
  sans deuxième copie « (2) » ni page en double ; `Import.originaux` n'a jamais deux entrées de même
  empreinte.
- **Fichiers apportés par Claude** (§14.1) : par un lien Google Drive que le worker télécharge, ou par une
  adresse d'envoi temporaire. Dans les deux cas `connecteur/reception.py` reconnaît le type à la
  signature du fichier (`importation/signatures.py` : PDF, JPEG, PNG, HEIC ; ni le nom ni le type annoncé ne
  comptent, et l'extension du nom est corrigée au besoin), signale un fichier déjà reçu (même empreinte,
  §4.2) sans créer d'import, puis appelle `services.recevoir(source="claude", dossier=…, indications=…)` :
  la suite est exactement celle d'un envoi du site. `nom_origine` vaut « dossier/nom », comme pour un
  sous-dossier du dépôt ; le dossier sert de titre de secours.
- Un fichier de 0 octet, illisible, corrompu ou protégé par un mot de passe d'ouverture va dans
  `À importer/_erreurs/` (ou, pour un envoi, l'import passe en `erreur`) avec un `.txt` qui dit ce qui
  s'est passé puis ce que la personne peut faire. Un PDF qui s'ouvre est aussi essayé dès la réception
  par pypdf, l'outil de la validation (`services._copiable_par_pypdf`, extraction de sa première
  page) : un PDF que PDFium lit mais dont pypdf ne peut pas copier les pages est refusé tout de suite,
  avec la marche à suivre (« Imprimer → Enregistrer en PDF »), au lieu d'échouer plus tard à la
  validation. Une photo au-delà de la limite de Pillow (2 × `Image.MAX_IMAGE_PIXELS`, environ
  179 millions de pixels : mode 200 Mpx de certains téléphones) n'est jamais décodée :
  `services._ouvrir_photo`, par où passe toute photo, en fait une `FichierIllisible` (« trop grande…
  reprenez-la en 12 ou 50 Mpx »), donc un import en erreur ou un fichier dans `_erreurs/`, jamais une
  tâche qui échoue en boucle. Pour la même raison (mémoire du worker, §11.2), une image à décoder en entier
  (HEIC, PNG avec transparence) a au plus 100 millions de pixels (`PIXELS_A_DECODER_MAX`) et un PDF au plus
  2000 pages (`PAGES_MAX`). Si une réception fait quand même tomber le worker, l'import le dit, puis passe en
  erreur au dernier essai (`importation/taches.reception_plantee`, §10.1) : il ne reste jamais « reçu » sans
  explication. Les PDF chiffrés en AES avec un simple mot de passe propriétaire (fréquents chez les
  éditeurs) sont lus grâce à `cryptography`, épinglé dans `requirements.txt` pour pypdf.
- Mise en œuvre (`importation/depot.py`, `importation/dossier.py`, `importation/services.py`) :
  - le worker appelle `importation.depot.examiner_depot()` toutes les 10 s (mémoire des mesures dans
    le processus ; un redémarrage refait simplement une première mesure) ;
  - un type non pris en charge (ni PDF, ni JPEG, PNG, HEIC/HEIF) va aussi dans `_erreurs/` avec son
    `.txt` ; un nom déjà présent dans `_erreurs/` reçoit le suffixe « (2) » ; trace `depot_en_erreur` ;
  - après la mise en place dans `Originaux/`, `services.preparer(imp)` fabrique le PDF (§3.5), l'ouvre
    une fois, écarte les doublons (§4.2) puis planifie `analyser_import` (état `analyse`). La tâche
    `recevoir_arrivee` de cet import est **planifiée dans la transaction qui crée l'`Import`**
    (`services.planifier_reception`) et close dès que la préparation réussit
    (`services.clore_reception` : état `terminee`, « Préparé dès la réception. ») : si la préparation
    plante, ou si le worker est arrêté brutalement (coupure de courant, `docker stop`), elle reprend là
    où on en est (pas d'arrivée à copier, originaux déjà rangés) avec les nouveaux essais du worker
    (§10.1). Un import n'est donc jamais bloqué « reçu » sans tâche. Filet de sécurité au démarrage du
    worker : `services.reprendre_receptions_interrompues()` planifie une réception pour tout import
    `recu` qui a des originaux et aucune tâche `recevoir_arrivee` (hors tâches terminées), et le
    signale dans le journal (groupes de photos encore ouverts exclus : ils n'ont pas d'originaux) ;
  - **dossier du NAS** (`importation:explorer`, tâche `importer_dossier`) : chaque PDF ou photo est
    **copié** dans `Originaux/` (empreinte vérifiée), avec un `Import` (source `dossier`,
    `nom_origine` = chemin depuis le dossier choisi, « Marche/scan.pdf ») ; les fichiers déjà connus
    (même empreinte qu'un `Fichier` ou qu'un import non écarté) sont **sautés** ; l'avancement
    `{"chemin", "total", "fait", "importes", "deja_connus", "erreurs"}` est écrit dans `Tache.resultat`.
    Comme pour le dépôt, la tâche `recevoir_arrivee` de chaque import est planifiée avec lui et close
    si la préparation réussit ;
  - **la bibliothèque de Partitions n'est jamais réimportée** par « Importer un dossier » : le guide
    d'installation propose justement un partage (`/volume1/musique`) qui la contient
    (`/volume1/musique/Partitions`). `dossier.identites_bibliotheque()` relève l'identité
    (`st_dev`, `st_ino`) du dossier de la bibliothèque, vu par `/bibliotheque` et, si
    `PARTITIONS_BIBLIOTHEQUE_NAS` est connu, sous `/nas` ; un dossier qui a cette identité (montage
    lié ou lien symbolique compris) est sauté par le parcours (`ignorer`, §3.3 : ni `Exports/`, ni
    `Corbeille/`, ni les originaux d'imports écartés ne reviennent comme nouveaux imports). L'explorateur
    l'affiche grisé, sans lien, « Bibliothèque de Partitions (non importable) » et `0` fichier ;
    `resoudre()` refuse de l'importer directement (ou un de ses sous-dossiers) avec un message qui dit
    pourquoi et ce que la personne peut faire.

### 3.5 Fabrication des PDF

- **Découpage** (proposition : `importation/decoupage.py` ; extraction des pages à la validation :
  `importation.services.extraire_pages(chemin_pdf, debut, fin)`) : pypdf, pages copiées sans ré-encodage. Après
  `add_page`, chaque page reçoit un dictionnaire `/Resources` réduit aux noms qu'utilise vraiment son
  flux de contenu (opérateurs `Do` et `Tf`, récursivement dans les Form XObjects). Test : dans un PDF
  de 6 pages à ressources partagées, une partie d'une page pèse au plus 1,3 × (taille d'origine / 6).
- **Feuille double coupée en deux** (§5.6.8) : `extraire_pages(…, feuilles=…)` copie la feuille **deux fois**,
  chaque copie avec une `/CropBox` qui ne montre que sa moitié. Rien n'est ré-encodé et rien n'est retiré :
  contenu, images et polices sont partagés par les deux copies (le fichier ne grossit que de quelques
  centaines d'octets) et la feuille entière reste dans le PDF. C'est la seule zone d'affichage écrite dans un
  PDF de la bibliothèque ; le repère des pages étant la CropBox (§5.5), les lecteurs, le livret, l'export annoté
  et les tablettes hors ligne la voient comme une page ordinaire. L'original reste tel que reçu.
- **Images** : JPEG et PNG convertis par `img2pdf` (épinglé ; JPEG inséré tel quel, orientation EXIF →
  `/Rotate`) ; PNG avec transparence aplati sur fond blanc par Pillow d'abord. HEIC/HEIF décodé par
  `pillow-heif` puis enregistré en JPEG qualité 92 : **seule étape avec perte**, l'original reste
  dans `Originaux/`. Jamais `Image.save(..., "PDF")`. Plusieurs photos déposées ensemble avec la case
  « Ces photos forment une seule partition » donnent un seul import (pages dans l'ordre « naturel » des
  noms : IMG_2 avant IMG_10), nommé « IMG_1.jpg (+ 2 photos) ». Le PDF fabriqué est rangé à côté de la
  première photo (`Originaux/AAAA-MM/IMG_1.pdf`, suffixe « (2) » si le nom existe).
- **Chaque photo est posée sur une page A4** (`services._mise_en_page_a4()`, `layout_fun` d'img2pdf,
  `FitMode.into`, orientation automatique : A4 paysage pour une photo en largeur) : la taille de la
  page ne dépend plus de la résolution notée dans la photo (72 ppp dans l'EXIF d'un téléphone, 96 ppp
  par défaut), qui donnait des pages de plus d'un mètre. Le JPEG reste inséré octet pour octet, sans
  ré-encodage (seule la page qui le contient change de taille).
- **Mémoire de l'analyse** (le worker est limité à 1,5 Go) : un rendu de page ne dépasse jamais
  `analyse.PIXELS_MAX_RENDU` (36 millions de pixels, un A3 à 300 ppp) : `analyse.ppp_plafonne()`
  baisse la résolution des pages géantes (anciens imports, PDF venus d'ailleurs) au lieu de rendre
  plusieurs centaines de millions de pixels. Et `analyser()` ferme puis rouvre le PDF toutes les
  `analyse.PAGES_PAR_OUVERTURE` (20) pages : PDFium garde en cache ce qu'il a lu de chaque page tant
  que le document est ouvert, si bien que la mémoire d'un gros scan grandissait avec le nombre de
  pages. Mesures : photo de 12 Mpx (72 ppp) 1 613 Mo → 221 Mo ; photo de 24 Mpx 1 937 Mo → 231 Mo ;
  scan de 160 pages (290 Mo) 767 Mo → 506 Mo, pour 8 % de temps en plus.
- **Mémoire de la validation et de la réception** : `extraire_pages()` (validation, et
  `_copiable_par_pypdf` à la réception) passe à pypdf un **fichier ouvert**, lu à la demande, jamais un
  chemin : avec un chemin, pypdf copie tout le fichier en mémoire, et cette copie ne part qu'au passage
  du ramasse-miettes cyclique, une fois par partie. Un lecteur par appel (jamais partagé entre parties).
  Mesures sur un scan de 160 pages (234 Mo) : validation en 40 parties 3 047 Mo → 169 Mo ; 6 scans
  déposés ensemble dans « À importer » 1 423 Mo → 91 Mo. Test : `test_memoire_validation` (ramasse-miettes
  coupé, la mémoire tenue après 10 extractions reste sous 2 fois la taille du fichier).
- La rotation et le rognage trouvés par l'analyse ne sont **jamais** écrits dans le PDF : ils vont dans
  `Partie.pages` (§5.3).
- À la validation, chaque page produite est rendue une fois par pypdfium2 (même moteur PDFium
  qu'Android) : une page qui ne se rend pas bloque la validation avec un message clair. **Toutes** les
  parties sont extraites et rendues avant que la première soit écrite dans `Bibliothèque/` : chacune
  attend dans `<DONNEES>/tmp/validation-<n>/` (effaçable, §3.6 b ; sur disque et non en mémoire, pour
  un gros scan), dossier retiré à la fin, réussite ou échec. Une partie qui ne s'affiche pas ne laisse
  donc aucun PDF orphelin sous `Bibliothèque/`. Un arrêt brutal ou un disque plein pendant l'écriture
  peut encore en laisser : la validation relancée les reprend (même empreinte), sinon la vérification
  quotidienne les signale (§10.4).

### 3.6 Suppressions automatiques permises (liste fermée)

Seules ces suppressions sont faites sans action humaine, toutes par `bibliotheque/fichiers.py` ou par
la tâche de nettoyage : (a) les sauvegardes de `/sauvegardes` dont le nom suit
`^partitions_base_\d{4}-\d{2}-\d{2}_\d{2}h\d{2}m\d{2}\.(sqlite3|json)$`, seulement si elles sont **à la fois**
hors des 14 plus récentes **et** datées (d'après leur nom) d'au moins 14 jours avant la plus récente (on
garde donc toujours au moins 14 jours, cahier des charges E3, et toujours les 14 plus récentes ; les
sauvegardes « avant restauration » et à la demande ne poussent rien dehors) ;
(b) `<DONNEES>/tmp/**` après 24 h, et `<DONNEES>/cache/**` pour ce qui n'a été ni lu ni écrit depuis 30 jours (les
miniatures qui servent encore sont rajeunies par la tâche `miniatures`, §10.1 : elles ne partent jamais) ; (c) `<DONNEES>/arrivees/<uuid>` une fois sa copie vérifiée
dans `Originaux/` ; (d) ses propres fichiers `*.partitions-partiel` ; (e) en base seulement : journaux
des tablettes de plus de 30 jours, codes d'appairage et codes OAuth expirés, échecs de connexion et
essais d'appairage (`EssaiAppairage`) ou d'envoi (`EssaiEnvoi`) de plus d'un jour, adresses d'envoi de
Claude (`Envoi`) fermées ou périmées depuis plus d'un jour, liens Google Drive (`LienDrive`) reçus ou refusés
depuis plus de 30 jours (jamais un lien en attente ; l'import, lui, reste) ; (f) un dossier de `Bibliothèque/` resté
**vide** après un rangement (tâche `renommer_fichiers`, §10.1) ou après le vidage de la corbeille (son
dernier PDF parti dans `Corbeille/`, `corbeille._ranger_fichiers`), puis ses parents devenus vides, jamais
`Bibliothèque/` elle-même (`os.rmdir` refuse un dossier qui contient quoi que ce soit, même un fichier
caché ou un `@eaDir`) ; (g) un PDF de `Exports/Livrets/`, `Exports/Annotés/` ou `Exports/Feuilles/`
remplacé par une fabrication plus récente du **même document** (même type, même objet, même compte,
même choix d'annotations), seulement si son SHA-256 est encore celui noté par la tâche qui l'a
fabriqué : un export modifié, renommé ou déposé à la main n'est jamais effacé. Rien d'autre, et jamais
sous `Originaux/` ni `Corbeille/` ; sous `Bibliothèque/` et `Exports/`, seulement (f) et (g).
Fonctions : (a) `supprimer_sauvegarde(chemin)`, (b) `supprimer_technique(chemin)`,
(c) `supprimer_arrivee(chemin, *, empreinte_verifiee)` (exige le SHA-256 de la copie),
(d) `supprimer_partiels(racine)`, (f) `retirer_dossier_vide(dossier_rel)`,
(g) `supprimer_export(chemin_rel, *, empreinte)` (appelée par `web/exports.retirer_exports_remplaces`
après une fabrication réussie). Un test vérifie sur le code (arbre syntaxique) qu'aucun autre module
n'appelle `os.unlink`, `os.remove`, `os.rmdir`, `shutil.rmtree`, `os.replace`, `os.rename` ni
`shutil.move` ; seul `miniatures.py` remplace un JPEG dans le cache (§3.6 b).

## 4. Modèles (serveur)

### 4.0 `Synchronisable` et règles communes

```python
class Synchronisable(models.Model):
    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    revision = models.BigIntegerField(default=0, db_index=True)   # §4.0.1
    modifie_le = models.DateTimeField(auto_now=True)                # horloge serveur, technique
    modifie_le_contenu = models.DateTimeField(null=True)            # dernier changement de contenu (§6.4.4)
    supprime = models.BooleanField(default=False, db_index=True)   # corbeille / pierre tombale
    supprime_le = models.DateTimeField(null=True, blank=True)
    lot_suppression = models.UUIDField(null=True, db_index=True)   # §4.0.5
    suppression_directe = models.BooleanField(default=False)
    dernier_changement = models.UUIDField(null=True)               # id_changement du dernier envoi appliqué
    class Meta: abstract = True
```

`modifie_le_contenu` ne change que sur une modification de contenu (heure serveur pour le web, Claude
et le worker ; date calculée §6.4.4 pour une tablette), jamais sur une restauration ni un
enregistrement technique.

**4.0.1 Invariant des révisions.** Toute écriture d'un modèle synchronisable (création, modification,
mise à la corbeille, restauration) reçoit une révision neuve, strictement supérieure à toutes celles
déjà attribuées, **dans la même transaction que l'écriture de la ligne** :

- `Synchronisable.save()` s'enveloppe dans `transaction.atomic()`, qui contient l'appel à
  `bibliotheque.revisions.prochaine()` et l'écriture. Si `update_fields` est fourni, `save()` y ajoute
  `revision` et `modifie_le`.
- `prochaine()` lève `RuntimeError` si `transaction.get_connection().in_atomic_block` est faux, et
  exécute en une seule requête `UPDATE bibliotheque_compteur SET valeur = valeur + 1 WHERE id = 1
  RETURNING valeur`.
- Les gestionnaires `objects` et `objets_actifs` renvoient un QuerySet dont `update()`,
  `bulk_create()`, `bulk_update()` et `delete()` lèvent `NotImplementedError`. Les écritures en masse
  passent par `bibliotheque.revisions.enregistrer_tous(objets)` (un `save()` par objet, une seule
  transaction). `Model.delete()` est réservé à `bibliotheque.corbeille.vider_corbeille`.
- Une migration de données qui crée ou modifie des objets synchronisables attribue elle-même les
  révisions avec le modèle historique `Compteur` (valeur + 1 par objet), jamais `revision=0`.
- Le compteur démarre à 0 ; la première révision vaut 1.
- `save(contenu=True)` : `contenu=False` pour un enregistrement technique (restauration, champ
  calculé : `modifie_le_contenu` ne bouge pas), ou une date (heure calculée §6.4.4 d'une tablette).
  Si l'écriture échoue, l'objet en mémoire retrouve sa révision d'avant. `save()` calcule aussi les
  uuid déterministes (§4.0.4) et `titre_tri`.
- `Model.delete()` lève une erreur hors du bloc `with revisions.effacement_autorise():`, réservé à
  `vider_corbeille`.
- Tests : après `migrate`, aucune ligne synchronisable n'a `revision=0`, et deux lignes (tous types
  confondus) n'ont jamais la même révision ; deux processus écrivent en parallèle 1 000 objets chacun
  pendant qu'un troisième tire en boucle (§6.2) : sans erreur, l'ensemble tiré est égal à l'ensemble
  écrit.

**4.0.2 Transactions.** Aucune entrée/sortie de fichier, OCR, rendu ou calcul d'empreinte dans un
`transaction.atomic()` : on prépare d'abord les fichiers, puis une transaction courte (moins d'une
seconde) écrit les lignes. Une tâche longue enregistre ses résultats par petites transactions.
`Appareil.vu_le` n'est réécrit qu'au plus une fois toutes les 5 minutes.

**4.0.3 Clés étrangères.** Toutes les FK entre modèles synchronisables sont `on_delete=PROTECT` :
rien n'est effacé implicitement.

**4.0.4 Unicité.** Toute contrainte d'unicité métier d'un modèle synchronisable est conditionnelle :
`UniqueConstraint(fields=[…], condition=Q(supprime=False), name=…)`. Les objets qu'une tablette peut
créer hors ligne et qui doivent être uniques ont un **uuid déterministe** (version 5), calculé à
l'identique en Python, Kotlin et JavaScript (constantes et vecteurs dans `contrats/uuid.json`) :
- `Favori` : `uuid5(ESPACE_FAVORI, "<uuid utilisateur>:<uuid oeuvre>")` ;
- `ChoixPartie` : `uuid5(ESPACE_CHOIX, "<uuid utilisateur>:<uuid oeuvre>:<uuid ensemble ou ->")` ;
- `Lecture` : `uuid5(ESPACE_LECTURE, "<uuid utilisateur>:<uuid partie>")` ;
- `MorceauArchive` : `uuid5(ESPACE_MORCEAU_ARCHIVE, "<uuid utilisateur>:<uuid ensemble>:<uuid oeuvre>")`.
Remettre un favori, c'est renvoyer `supprime=false` sur ce même uuid. Côté serveur, remettre une œuvre
au répertoire réactive la ligne `Repertoire` existante au lieu d'en créer une.

**4.0.5 Corbeille** (`bibliotheque/corbeille.py`).
- `mettre_a_la_corbeille(objet)` tire un `lot_suppression` neuf. L'objet reçoit `supprime=True`,
  `suppression_directe=True`. Ses dépendants **non déjà supprimés** reçoivent `supprime=True`,
  `suppression_directe=False` et le même lot :
  - `Oeuvre` → ses parties, répertoires, favoris, morceaux archivés, choix de partie, lectures et les
    annotations de ses parties ;
  - `Partie` → ses annotations, choix de partie et lectures ;
  - `Ensemble` → ses pupitres, répertoires, choix de partie et morceaux archivés ;
  - `Setlist` → rien.
- `restaurer(objet)` : toutes les lignes du lot de l'objet repassent à `supprime=False`,
  `lot_suppression=None`, `suppression_directe=False`, avec de nouvelles révisions. Les parents encore
  à la corbeille dans un **autre** lot (partie supprimée seule, puis son œuvre) sont restaurés d'abord,
  avec leur lot. Une ligne qu'une contrainte d'unicité empêche de revenir (homonyme actif créé
  entre-temps) reste à la corbeille, sans écraser l'autre.
- Une setlist n'a pas de parent : sa formation n'est qu'une référence (formation à la corbeille :
  setlist inchangée ; formation purgée : `ensemble = null`).
- Une suppression faite par l'utilisateur sur un petit objet (annotation gommée, favori retiré, choix
  retiré) a son propre lot, `suppression_directe=True`. Ces pierres tombales ne sont **jamais purgées
  seules** : elles ne disparaissent qu'avec la ligne qu'elles désignent (ci-dessous).
- `vider_corbeille()` concerne les lots des objets affichés dans la corbeille (œuvres, parties,
  formations, setlists). D'abord, hors transaction, les fichiers des parties concernées sont déplacés
  dans `Corbeille/` (§3.2) ; le dossier de `Bibliothèque/` que cela laisse vide est retiré (§3.6 f).
  Puis **une seule transaction** : les setlists actives qui désignent une
  formation purgée reçoivent `ensemble = null` ; on liste explicitement toutes les lignes de ces lots,
  plus toutes les lignes (pierres tombales comprises) qui désignent une ligne purgée ; on écrit
  `seuil = max(seuil actuel, plus haute révision des lignes effacées)` dans
  `Reglage("plus_ancienne_revision_conservee")` ; on supprime les lignes, dépendants d'abord (aucun
  `PROTECT` ne doit se déclencher ; s'il se déclenche, toute la transaction est annulée). Les lignes `Fichier`
  restent (chemin sous `Corbeille/`) et ne comptent plus comme doublons ; un PDF déjà absent du disque
  est seulement marqué. Une ancienne version de partie encore active dont la version suivante est
  purgée n'est pas effacée : son `remplacee_par` passe à la version suivante encore là, sinon `null`
  (elle redevient la version courante, avec ses annotations) ; dans ce cas, la même transaction planifie
  le rangement (`planifier_rangement`, §10.1) : son PDF quitte « Anciennes versions/ » et reprend le nom
  standard, au moment même où celui de la version purgée part dans `Corbeille/`.
- Le conteneur `app` voit la bibliothèque en lecture seule : le bouton « Vider la corbeille » planifie
  la tâche `vider_corbeille` (`{"par": <pk du compte>, "lots": corbeille.lots_a_vider()}`), exécutée
  par le worker ; seuls les lots affichés au moment de la confirmation sont effacés.
- Un élément de setlist qui désigne une œuvre à la corbeille reste dans la liste et s'affiche
  « (à la corbeille) » ; une œuvre purgée s'affiche « (œuvre supprimée) ».

### 4.1 `bibliotheque`

Valeurs de transposition (communes à `Partie` et `Pupitre`) : `""`, `ut`, `sib`, `mib`, `fa`, `la`,
`re`, `sol`, `reb`, `lab`, `mi`, `autre`. Valeurs de clé : `""`, `sol`, `fa`, `ut3`, `ut4`,
`percussion`, `tablature`.

| Modèle | Champs |
| --- | --- |
| `Compteur` | singleton `valeur` (BigInteger) |
| `Profil` (Sync.) | `utilisateur` (O2O User), `nom_affiche`, `couleur` (#RRGGBB) — type de synchro `utilisateur` |
| `Instrument` (Sync.) | `nom` (unique parmi les actifs, ex. « Clarinette »), `famille` (`bois`, `cuivres`, `percussions`, `claviers`, `cordes`, `rythmique`, `voix`, `autre`), `groupe` (famille de pupitres montrée ensemble, §7.4 : « Saxophones » ; vide : l'instrument forme la sienne), `transposition_defaut`, `cle_defaut`, `synonymes` (JSON liste de chaînes normalisées, `contrats/normalisation.json`), `ordre` (ordre de conducteur), `actif`. Liste initiale par migration de données (≥ 60 instruments, révisions attribuées §4.0.1). |
| `Ensemble` (Sync.) | `nom`, `type` (`harmonie`, `orchestre`, `big_band`, `pop_rock`, `jazz`, `chorale`, `musique_chambre`, `autre`), `couleur`, `description`, `archive` (bool) |
| `Pupitre` (Sync.) | `ensemble` FK, `utilisateur` FK User, `instrument` FK, `transposition`, `cle`, `pupitre` (texte : « 1 », « 2 », « 1 & 2 », « solo », vide), `principal` (bool) |
| `Oeuvre` (Sync.) | `titre`, `sous_titre`, `compositeur`, `arrangeur`, `parolier`, `genre`, `tonalite`, `tempo`, `duree_secondes` (null), `annee` (null), `editeur`, `reference`, `niveau`, `etiquettes` (JSON liste), `notes`, `titre_tri` (titre normalisé, calculé). Une œuvre peut n'avoir aucune partie (liste de titres à numériser). |
| `Repertoire` (Sync.) | `ensemble` FK, `oeuvre` FK, `statut` (`actuel`, `a_travailler`), unique conditionnel (ensemble, oeuvre) |
| `Fichier` | `sha256` (unique), `chemin` (relatif à la racine, unique), `taille`, `mtime`, `nb_pages`, `etat` (`ok`, `manquant`, `altere`, `corbeille`), `cree_le`, `import_origine` (FK `importation.Import`, null) — non synchronisé seul |
| `Partie` (Sync.) | `oeuvre` FK, `fichier` FK (PROTECT, **ne change jamais après la création**), `type` (`partie`, `conducteur`, `grille`, `lead_sheet`, `paroles`, `tablature`, `autre`), `instrument` FK null, `transposition`, `cle`, `pupitre`, `tonalite` (texte court, ex. « Sol » ; affiché dans le libellé : « Grille – Sol »), `libelle` (calculé si vide), `ordre`, `pages` (JSON §5.3), `ordre_lecture` (JSON §5.3, null = ordre naturel), `rognage_independant` (bool, défaut faux), `remplacee_par` FK Partie null, `notes` |
| `ChoixPartie` (Sync.) | `utilisateur` FK, `oeuvre` FK, `ensemble` FK null, `partie` FK null (null = « je ne joue pas ce morceau », tacet) ; unique conditionnel (utilisateur, oeuvre, ensemble) ; uuid déterministe |
| `Lecture` (Sync.) | `utilisateur` FK, `partie` FK, `derniere_position` (index dans l'ordre de lecture), `minutage` (JSON null : `{"positions": [index de pages], "durees_ms": [...]}`, T5) ; uuid déterministe |
| `Setlist` (Sync.) | `titre`, `ensemble` FK null, `type` (`concert`, `repetition`, `autre`), `date` (null), `heure` (null), `lieu`, `notes`, `elements` (JSON §5.4), `proprietaire` FK User null, `deposee_par` FK User null (sur le NAS seulement : le simple utilisateur dont la tablette l'a rendue au nom de son propriétaire, tant que celui-ci ou un administrateur ne l'a pas confirmée, §4.7) |
| `Annotation` (Sync.) | `utilisateur` FK, `partie` FK, `page` (int, 0 = première), `type` (`trait`, `surligneur`, `texte`, `symbole`, `lien`), `donnees` (JSON §5.5), `cree_le_client` |
| `Favori` (Sync.) | `utilisateur` FK, `oeuvre` FK ; uuid déterministe |
| `MorceauArchive` (Sync.) | `utilisateur` FK, `ensemble` FK, `oeuvre` FK : cette personne a archivé ce morceau dans cette formation, **pour elle seule** ; unique conditionnel (les trois) ; uuid déterministe. Le répertoire ne change pas et aucun PDF n'est retiré des tablettes. |
| `Historique` | `quand`, `utilisateur` FK null, `via` (`web`, `tablette`, `claude`, `depot`, `systeme`), `appareil` FK null, `action`, `objet_type`, `objet_uuid`, `resume` (phrase en français), `details` (JSON) |
| `Tache` | `type`, `parametres` (JSON), `etat` (`attente`, `en_cours`, `terminee`, `erreur`), `priorite` (la plus grande passe en premier, défaut 5), `tentatives`, `pas_avant` (null ; heure du prochain essai après un échec, §10.1), `cree_le`, `debut`, `fin`, `message`, `resultat` (JSON) |
| `Reglage` | `cle` (unique), `valeur` (JSON). Clés réservées : `plus_ancienne_revision_conservee` (seuil, §6.3), `epoque` (§6.5), `revision_restauration` (compteur de la dernière sauvegarde restaurée, 0 par défaut, §6.5), `seuil_validation_masse` (0.9), `version_app_minimale`. |

`Oeuvre`, `Partie`, `Ensemble` et `Repertoire` ont aussi `cree_par` (FK User null) : qui l'a ajouté, d'où ce
qu'un simple utilisateur peut supprimer (§4.7). Posé par les écritures partagées (§9) et par la validation d'un
import (la personne qui a envoyé le fichier, à défaut celle qui valide), recopié par une nouvelle version d'une
partie, réécrit quand une ligne de répertoire retirée est remise. Vide : inconnu, donc réservé à
l'administrateur. Jamais envoyé aux tablettes.

Les migrations 0004 à 0006 ont repris l'existant : `groupe` d'après le nom ou un synonyme ; chaque ligne de
répertoire « archive » convertie en un `MorceauArchive` par compte ayant un pupitre dans la formation (aucun
pupitre : par compte), puis passée à « actuel » ; `cree_par` d'après les imports et l'historique.

Le `Profil` est créé avec le compte (signal `post_save`, couleur tirée de `COULEURS_PROFIL`). La
migration `0003_donnees_initiales` crée 64 instruments ; un nom d'instrument ne porte pas sa
transposition (« Clarinette », transposition par défaut `sib`) ; les mots ambigus vont au sens le plus
courant en harmonie, big band ou groupe pop (« alto » = saxophone alto, « ténor » = saxophone ténor,
« basse » = guitare basse, « baryton » = saxhorn baryton ; l'alto des cordes s'appelle « Alto
(cordes) ») et aucun synonyme n'appartient à deux instruments (testé).

**Nouvelle version d'une partie.** L'action web « Remplacer le PDF », ou l'option de validation
d'import « nouvelle version de… » (`remplace` dans un segment, §5.2), crée une **nouvelle** `Partie`
avec les mêmes champs. `ordre_lecture` suit si le nombre de pages est le même, sinon il est remis à zéro ; `pages`
vient de l'analyse du nouveau fichier (tableau ci-dessous). L'ancienne reçoit `remplacee_par`, et les
`ChoixPartie` qui la visaient sont redirigés vers la nouvelle. Une partie remplacée est exclue de la correspondance (§7) ; elle reste
lisible dans « Anciennes versions » avec ses annotations. Les annotations ne passent pas toutes seules
d'une version à l'autre (la mise en page peut avoir changé) : la fiche de l'œuvre propose à chaque
compte « Reprendre mes N annotations de l'ancienne version » tant qu'il n'a rien annoté sur la nouvelle
(`bibliotheque/parties.reprendre_annotations`, §9) ; ses annotations sont **copiées** (nouveaux uuid,
par `echanges.appliquer_changements`, donc avec révision et historique), celles d'une page qui
n'existe plus restent seulement sur l'ancienne version. L'appli Android propose la même reprise ; elle
ne doit pas la proposer quand la nouvelle version porte déjà des annotations du compte (sinon doublons) :
même règle que le NAS, seules comptent les annotations non supprimées du compte, et une annotation de
l'autre compte n'empêche rien (`ServiceAnnotations.aReprendre`, §12.11). Une fois la proposition
affichée, sur la tablette comme sur le site, un trait écrit avant de toucher « Reprendre » ne l'annule
pas : seules des copies déjà arrivées empêchent la reprise (`ServiceAnnotations.reprendre`,
`parties.reprendre_annotations`).

*Réglages des pages d'une nouvelle version de même longueur*, page par page (`parties.pages_nouvelle_version`) : le
nouveau fichier n'a pas forcément la mise en page de l'ancien (scan couché, autres marges).

| Réglage (§5.3) | Valeur dans la nouvelle version |
|---|---|
| `rognage_auto`, `coupure_auto` | toujours ceux que l'analyse a mesurés sur le nouveau fichier |
| `rotation` | celle de l'analyse si `rotation_confiance` ≥ 0,7 (`services.ROTATION_SURE`), ou si elle voit un quart de tour d'écart et que la feuille a changé de sens (debout avant, couchée maintenant, ou l'inverse) ; sinon celle de l'ancienne version, et `coupure_auto` est ramenée dans ce sens (vide si l'écart est d'un quart de tour) |
| `rognage`, `coupure` (faits par une personne) | recopiés si la page garde la même rotation finale **et** le même format, à 2 % près, sinon `null` |

Pourquoi le quart de tour à part : l'analyse n'est jamais « sûre » d'une page scannée sans portée (grille, paroles, page
de garde : 0,6), et rarement d'une page en clé de fa sans en-tête (0,4 à 0,6) ; mais son doute porte alors sur le haut et le
bas, pas sur le côté. Garder l'ancienne rotation montrerait couchée une page que l'on voyait debout.

Le format et le sens (debout, couchée) sont ceux de la page avant toute rotation de l'appli (partie visible, `/Rotate`
appliqué, §5.5) : un quart de tour est un autre format. `services.valider` compare les deux PDF hors transaction
(`parties.comparer_formats`) ; l'un des deux illisible, format et sens comptent comme différents. Autre nombre de pages :
tout vient de l'analyse. L'historique note `rotations_gardees` et `pages_a_regler` (index des pages), et sa phrase dit
quelles pages sont à régler de nouveau ; l'ancienne version garde ses réglages.

**Remettre une ancienne version en premier** (`parties.remettre_en_premier`, bouton de « Versions précédentes » sur la
fiche de l'œuvre) : l'ancienne redevient l'actuelle (`remplacee_par` vidé), l'actuelle est remplacée par elle, et les
`ChoixPartie` suivent. Elle reprend le nom, l'instrument, le pupitre et la place de l'actuelle (`CHAMPS_IDENTITE`), que
quelqu'un a pu corriger depuis ; ses pages, son ordre de lecture et ses annotations restent les siens. Rien n'est
effacé. Les versions forment toujours **une seule file** : A → B → C devient A → C → B quand on remet B (A est rebranchée
sur C) ; mais C → A → B si B est née de la découpe de A (`parties.nee_de_la_decoupe`) : les deux restent voisines, pour que
le report ci-dessous marche encore. Les écritures vont dans l'ordre (celle qui revient, ses précédentes, puis
l'actuelle) : une tablette qui reçoit la suite en deux fois ne voit jamais de boucle. Même droit que « Remplacer le PDF ».
Refusé si le PDF de l'ancienne n'est plus lisible sur le NAS (`Fichier.etat`), et quand l'actuelle est née de la découpe de
ces feuilles : c'est « Revenir aux feuilles entières » (§5.6.8). Une version coupée **plus ancienne** que la copie entière
des mêmes feuilles n'en est pas la découpe : on va de l'une à l'autre, rien n'est recopié d'office, et chacun peut
reprendre ses annotations. Celles de pages coupées ne sont pas proposées sur une version entière d'un autre nombre de
pages. Le rangement (§10.1) échange les noms des deux fichiers.

**De quand est chaque version ?** (`importation/dates.py`) La date du fichier est notée à la réception dans
`Import.originaux` : date de modification du fichier déposé ou lu sur le NAS, ou `File.lastModified` envoyé par la page
(champ `date`, en millisecondes) et porté jusqu'au worker par la date de l'arrivée. Elle n'est pas montrée si c'est le jour
même de la réception. À côté d'elle, la date de création écrite dans le PDF original (jamais sa date de modification) :
pour un fichier téléchargé, la première ne dit que le jour du téléchargement. À défaut des deux, le jour de la réception.
Elles sont montrées à la vérification (`parties_oeuvre`, `donnees.import.date`) et sur la fiche. « Ce fichier semble plus
ancien » ne compare que deux dates de PDF, ou à défaut deux dates de fichier ; rien n'est jamais choisi d'après elles.

**Exception : une version dont les feuilles doubles ont été coupées en deux** (`decoupe` dans ses `pages`,
§5.3, §5.6.8). La mise en page est la même : l'ordre de lecture, les réglages des pages et les annotations de
**chaque** compte sont transposés sur la bonne moitié (`bibliotheque/transposition.py`) sans rien demander, par
le worker. Un trait à cheval sur la pliure va sur la moitié qui en contient la plus grande longueur (coupé au
bord) ; un texte ou un symbole suit son point d'ancrage ; un lien suit son milieu et mène à la première page
montrée de la feuille visée. Une annotation posée sur une moitié non montrée reste sur l'ancienne version.
Rien n'est effacé sur celle-ci. L'uuid d'une copie est calculé
(`identifiants.uuid_annotation_coupee(partie, annotation)`) : la reprise se relance sans doublon, et une copie
effacée exprès ne revient pas. L'appli Android ne propose donc jamais la reprise quand la nouvelle version porte
`decoupe`.

Ce qu'une tablette restée hors ligne envoie après la découpe arrive sur l'ancienne version, puis
`echanges._reporter_sur_les_pages_coupees` le reporte dans la même transaction :

| Sur l'ancienne version | Copie sur la version coupée | Effet |
|---|---|---|
| annotation nouvelle ou corrigée | pas encore faite | tâche `couper_pages_doubles`, qui la recopie |
| corrigée, déplacée, effacée ou rendue | jamais touchée par quelqu'un | la copie suit |
| corrigée, déplacée ou effacée | corrigée ou effacée par quelqu'un | la copie reste ; « conflit » tracé (les deux états) |

Une copie est « jamais touchée » quand son `dernier_changement` est un `id_changement` écrit par le NAS
(`identifiants.changement_du_nas`, `copie_intacte`). Une correction faite sur le site, où l'on ouvre une ancienne
version exprès, ne concerne qu'elle.

**La place d'une partie ajoutée** (`Partie.ordre`, `services.valider`) : à la fin, dernier ordre + 10. Mais si l'œuvre a
déjà en service une partie du même instrument et de la même transposition dont le pupitre a un premier numéro plus grand
(« 2 & 3 » : 2), elle se place juste avant la première d'entre elles, à mi-chemin de sa voisine de devant (10 de moins s'il
n'y en a pas : un ordre peut être négatif). Pas de numéro, ou plus d'entier libre entre les deux : à la fin. L'ordre des
parties déjà là n'est jamais modifié. Placée devant une partie qui utilise le même PDF, elle lui donne son nom (§10.1) :
le rangement des fichiers est alors planifié.

**Une « nouvelle version de… » coupée à l'import** suit la même règle que la découpe si ce sont les mêmes feuilles que l'ancienne
partie (même nombre, mêmes formats : `parties.memes_feuilles`) : `valider` transpose l'ordre de lecture et les
réglages, et planifie la tâche pour les annotations. D'autres feuilles : la reprise ordinaire est proposée.

« Remplacer le PDF » passe par le chemin normal d'un import (le conteneur `app` ne peut pas écrire
dans la bibliothèque) : `web/remplacements.py` reçoit le fichier par `importation.services.recevoir()`
et note une `web.DemandeRemplacement` (§4.6) ; quand l'Import passe « à vérifier », un signal
`post_save` (après la transaction) écrit la proposition « une partie, toutes les pages, `remplace` =
l'ancienne partie » et la confie à `importation.services.demander_validation()` (tâche
`valider_import`). Un doublon ou une erreur d'analyse laisse la demande en échec avec un message ;
l'import reste visible dans la page Import.

### 4.2 `importation`

| Modèle | Champs |
| --- | --- |
| `Import` | `uuid` (fourni par la tablette ou tiré), `utilisateur` FK null, `source` (`web`, `depot`, `dossier`, `appli`, `claude`), `nom_origine`, `originaux` (JSON : `[{"chemin", "sha256", "taille", "date"}]`, chemins dans `Originaux/` ; `date` : celle du fichier chez la personne, ISO 8601 en UTC, absente si elle n'est pas croyable ou si l'import est antérieur à cette règle, §4.1), `chemin_pdf` (PDF analysé : l'original, ou sa conversion rangée à côté), `nb_pages`, `etat` (`recu`, `analyse`, `a_verifier`, `valide`, `ecarte`, `erreur`), `analyse` (JSON §5.1), `proposition` (JSON §5.2), `indications` (JSON §5.2.1, `{}` le plus souvent), `doublon_de` FK `bibliotheque.Fichier` null, `doublon_import` FK `Import` null (l'import qui avait déjà reçu ce fichier, §6.1), `uuid_partie` (UUID null, fourni par la tablette, §12.11), `oeuvres` (JSON : uuids des œuvres créées ou complétées), `parties` (JSON : uuids des parties créées), `message`, `cree_le`, `analyse_le`, `valide_le`, `valide_par` FK null |

Un import est un doublon si l'empreinte d'un de ses originaux est déjà celle d'un original d'un import
non écarté ou d'un `Fichier` hors corbeille : il est signalé, pas réimporté. Pour un envoi ou un dépôt,
le fichier est quand même gardé dans `Originaux/` (règle d'or n° 1), puis l'import passe en `ecarte`
avec `doublon_de` (doublon d'un `Fichier`) ou `doublon_import` (doublon d'un autre import, le cas
habituel : un `Fichier` est un extrait réécrit par pypdf, son empreinte n'est jamais celle de
l'original) et un message qui dit où est déjà ce fichier puis ce que la personne peut faire (trace
`import_doublon`) ; il ne peut pas être repris tant que l'autre copie existe, et « Reprendre » répète
ce même message. L'import d'un dossier du NAS saute simplement les fichiers déjà connus.

Ce qui ne compte **pas** comme doublon, pour qu'une partition supprimée puisse toujours revenir :
- un `Fichier` à l'état `corbeille` (corbeille vidée) ;
- un import `valide` dont aucune partie n'existe plus en base (`services._parties_purgees` : corbeille
  vidée). Une partie encore **à la corbeille** compte : le message invite à la restaurer depuis la
  Corbeille plutôt qu'à l'importer de nouveau.

À la validation, `_ranger_fichier()` ne reprend un `Fichier` de même empreinte que s'il est hors
corbeille **et intact à son chemin** ; sinon (corbeille vidée, fichier manquant ou altéré) un nouveau
PDF est écrit sous `Bibliothèque/` et `valider()` remet cette **même** ligne (`sha256` est unique) à
l'état `ok` avec le nouveau chemin (`_retablir_fichier`, trace `fichier_retabli`). Rien n'est jamais
lié à un fichier de `Corbeille/`.

Découper un gros PDF prend du temps : les œuvres **existantes** de la proposition sont donc relues après
le découpage, juste avant d'écrire les PDF, puis encore dans la transaction finale
(`services._oeuvres_existantes`). Une fiche corrigée entre-temps sur le site est complétée telle qu'elle
est maintenant, jamais remise à son ancien contenu (si le titre ou le compositeur a changé pendant
l'écriture des PDF, le rangement est planifié, §10.1). Une œuvre mise à la corbeille entre-temps n'est pas
ressuscitée : la validation est refusée, l'import reste à vérifier et le message dit quoi faire
(« L'œuvre « X » a été mise à la corbeille pendant ce temps. Restaurez-la depuis la page Corbeille, ou
choisissez une autre œuvre pour cet import, puis validez de nouveau. »).

Le PDF d'une partie active glissé de `Bibliothèque/` dans « À importer » est rangé par le dépôt dans
`Originaux/` (règle d'or n° 1) puis écarté comme doublon du `Fichier` : `preparer()` voit que la copie
de la bibliothèque manque et la **recopie** aussitôt à sa place depuis cet original
(`services.remettre_depuis_original`, trace `fichier_retrouve` ; l'original n'est jamais touché), et le
message le dit (« sa copie y manquait, elle a été remise à sa place »). La vérification quotidienne
fait de même pour un `Fichier` manquant ou altéré dont un original intact a la même empreinte (§10.4).

Compléments (module import) :
- `recevoir()` renvoie l'`Import` avec un attribut `deja_recu` (vrai si l'uuid fourni existait déjà :
  envoi rejoué, aucune nouvelle copie) ; un import groupé est ouvert par `creer_groupe()` (état `recu`,
  pas encore de tâche) et fermé par `terminer_groupe()` ; un groupe ouvert depuis plus d'une heure
  s'affiche « interrompu » et peut être écarté.
- Avancement de l'analyse : le rappel passé à `analyse.analyser()` écrit `{"fait", "total"}` dans
  `Tache.resultat` de la tâche `analyser_import` (au plus une fois par seconde).
- `decoupage.proposer(analyse, nom_fichier, oeuvres_connues=…)` reçoit les œuvres de la bibliothèque
  sous la forme `[{"uuid", "titre", "compositeur", "arrangeur"}]` ; sa réponse est complétée par
  `services.completer_proposition()` (toutes les clés du §5.2, transposition et clé de l'instrument
  quand elles manquent, titre tiré du sous-dossier du dépôt ou du nom du fichier s'il manque ou s'il
  ressemble à un nom de scan, candidats parmi les œuvres existantes).
- La vérification enregistre la proposition corrigée (`enregistrer_proposition`, contrôlée par
  `verifier_proposition`) ; la validation est confiée au worker (`demander_validation` → tâche
  `valider_import`, seule à écrire dans la bibliothèque) ; la validation en masse prend les imports
  dont chaque partie a une confiance ≥ `Reglage("seuil_validation_masse")` (0,9) et chaque œuvre un
  titre sûr ou une œuvre existante, **sauf** ceux dont un segment non écarté remplace une partie
  existante (`remplace`) : une nouvelle version se confirme toujours à l'œil (I8, `services.est_sur`).
- Une validation qui plante de façon inattendue (exception autre que les refus prévus) laisse sur
  l'import un message avec un numéro de détail (« La validation n'a pas pu se faire (détail n° 3F2A)…
  Elle est réessayée automatiquement… ») ; le même numéro est écrit dans le journal du worker avec la
  trace complète. Le message est effacé quand la validation réussit.
- Rattachement automatique (`decoupage._oeuvres`) : une œuvre connue n'est mise dans `existante` que
  si la ressemblance est quasi certaine (`proposition.oeuvre_existante`) **et** que l'arrangeur lu est
  vide ou ressemble à celui de l'œuvre connue (`proposition.arrangeur_compatible`, score ≥ 0,8). Un
  autre arrangeur (ou un arrangeur lu alors que l'œuvre connue n'en a pas) peut être un autre
  arrangement du même morceau : l'œuvre reste un simple candidat, et aucune partie n'est proposée en
  remplacement.
- Miniatures des pages d'un import (page de vérification) : `<DONNEES>/cache/imports/<uuid>/`
  `<page>-<largeur>-r<rotation>[-entete<hauteur en %>].jpg` (cache, §3.6 b), préparées à la fin de
  l'analyse (200 px pour chaque page, bande d'en-tête de 800 px au début de chaque partie).

### 4.3 `synchro`

| Modèle | Champs |
| --- | --- |
| `Appareil` | `uuid`, `utilisateur` FK, `nom`, `modele`, `jeton_empreinte` (SHA-256 hexadécimal du jeton, unique), `cree_le`, `vu_le`, `version_app`, `perimetre` (`tout`, `mes_ensembles`, `mes_parties`, `aucun`), `inclure_autre_compte` (bool, défaut vrai), `revision_vue`, `etat` (JSON, envoyé par la tablette : §6.1 `PATCH /moi`), `decalage_horloge_s` (int), `derniere_synchro_reussie`, `actif` |
| `CodeAppairage` | `code_empreinte` (SHA-256 du code de la maison), `code_distant_empreinte` (SHA-256 du code à distance ; null sans adresse https), `utilisateur` FK, `expire_le` (10 min), `utilise` (commun aux deux codes) |
| `EssaiAppairage` | `ip`, `quand`, `reussi`, `distant` (arrivé par Internet : compté à part, §6.6) |
| `JournalAppareil` | `appareil` FK, `quand`, `niveau`, `message` (≤ 2 000 caractères), `details` (JSON ≤ 8 Ko), `recu_le` ; purgé après 30 jours |

### 4.4 `comptes`

`EchecConnexion(identifiant, ip, quand)`. Verrouillage 15 minutes après 5 échecs en 15 minutes, par
identifiant **et** par adresse (`comptes/verrouillage.py`, repris de triphotos). L'adresse réelle vient
de `comptes/reseau.py` (repris de `coeur/reseau.py` de triphotos) : `adresse_ip(request)` ne croit
`X-Real-IP` (à défaut, la dernière valeur de `X-Forwarded-For`) que si `REMOTE_ADDR` est privée ;
`est_reseau_local(request)` est faux dès qu'un en-tête de proxy est présent.

`EtatCompte(utilisateur O2O, mot_de_passe_a_changer, administrateur, formations M2M Ensemble, partage_avec M2M
symétrique, revision_droits)` ; compte sans cette ligne : simple utilisateur sans formation. Rôle, activité,
formations visibles et partage ne se changent que par `comptes.services.changer_compte(compte, *, par, …)` :
une transaction, une ligne d'historique, toujours un administrateur actif, jamais son propre rôle ni sa propre
activité. Rétrograder garde les formations cochées et ajoute celles où la personne a un pupitre ou qu'elle a
créées. Un compte rétrogradé ou désactivé perd ses accès Claude (`connecteur.acces.fermer_les_acces` : jetons,
codes, envois, liens Drive en attente). Un compte ne s'efface jamais, il se désactive. Le premier compte est
administrateur ; à la mise à jour, les comptes déjà là le sont tous, avec toutes les formations et tous en
partage. Secours : `manage.py reinitialiser_mot_de_passe <identifiant> --administrateur`.
`revision_droits` : révision du dernier changement qui oblige les tablettes du compte à refaire un tirage
complet (rôle, formations visibles d'un simple utilisateur, partage : les deux comptes).

`changer_avec_confirmation(demandes, *, par, confirme)` (page Comptes, « Qui voit cette formation ? ») essaie les
changements et, si quelqu'un, ce compte ou un autre, y perd un morceau d'une setlist **à venir**, n'écrit rien et rend
ces pertes (`bibliotheque.pertes`, §4.7) : la page demande confirmation (retirer un accès la veille d'un concert viderait
une tablette).

`mot_de_passe_a_changer` : vrai après la création d'un compte par l'administrateur ou une
réinitialisation (par un administrateur, ou par `manage.py reinitialiser_mot_de_passe`). Tant qu'il est
vrai, `comptes.middleware.MotDePasseProvisoireMiddleware` renvoie toute page vers
`comptes:changer_mot_de_passe` (sauf la déconnexion, `/api/`, `/lecteur/api/`, `/fichiers/`,
`/static/`, `/sante/`, `/mcp`, `/oauth/`, `/.well-known/`).

### 4.5 `connecteur`

`ClientOAuth`, `CodeOAuth`, `JetonOAuth` : repris de triphotos (`coeur/models.py`), mêmes champs, plus
`ClientOAuth.ip` (adresse d'où l'enregistrement est venu, vraie adresse derrière le proxy de DSM,
`comptes.reseau.adresse_ip`). Différences de comportement avec triphotos, pour la règle d'or 2 : un
code utilisé est **rendu expiré** (jamais effacé à l'échange ; la tâche de nettoyage l'efface,
§3.6 e) ; les enregistrements de clients ne sont jamais effacés automatiquement (seul le retrait d'un
accès par la personne, page `connecteur:connexions`, efface le jeton et, s'il n'en a plus, son
client). Seules des empreintes SHA-256 des codes et des jetons sont gardées.

**Réservé aux administrateurs** (Claude lit et change toute la bibliothèque) : le rôle est vérifié à
l'autorisation (page d'erreur 403), à l'échange et au renouvellement des jetons (`invalid_grant`), et **relu à
chaque appel** de `/mcp` (401). Les pages `connecteur:*` du site sont à l'administrateur.

**Enregistrement borné.** `POST /oauth/enregistrer/` est ouvert sur Internet sans authentification
(RFC 7591) : un robot ne doit pas pouvoir remplir la base et ses sauvegardes. Le nom est tronqué à
100 caractères, 5 adresses de retour au plus (500 caractères chacune). Un enregistrement identique
(même nom, mêmes adresses) encore sans jeton est **réutilisé** (même `client_id`, aucune ligne
créée). Sinon, seuls comptent les clients **sans jeton** (qu'aucune personne n'a autorisés) : au plus
5 par heure depuis une même adresse, 20 par heure et 100 par 24 h en tout ; au-delà, réponse 429
`{"error": "temporarily_unavailable"}` avec `Retry-After: 3600`. Ces clients ne sont pas effacés
d'office (ce cas n'est pas dans la liste fermée du §3.6) : la page `connecteur:connexions` les compte
(« N enregistrements de Claude n'ont jamais servi », ceux de plus d'une heure, pour ne pas casser une
connexion en cours) et un bouton les efface à la demande de la personne (trace
`effacer_enregistrements_claude`).

**Fichiers apportés par Claude** (§14.1), non synchronisés :

| Modèle | Champs |
| --- | --- |
| `LienDrive` | `uuid`, `identifiant` unique (celui du fichier chez Google), `cle_ressource`, `utilisateur` FK, `nom`, `dossier`, `indications` (JSON §5.2.1), `etat` (`en_attente`, `recu`, `refuse`), `message`, `essais`, `prochain_essai`, `demande_le`, `fini_le`, `import_recu` FK null |
| `Envoi` | `jeton` FK `JetonOAuth` (en cascade : retirer la connexion ferme l'adresse), `utilisateur` FK, `secret_hash` unique (SHA-256 ; le secret n'est gardé nulle part), `ensemble` FK null, `ouvert_le`, `expire_le`, `ferme_le`, `nombre_max`, `taille_max`, `nombre_recus`, `taille_recue` |
| `EssaiEnvoi` | `ip`, `quand` (essais ratés d'une adresse d'envoi) |

### 4.6 `web`

`DemandeRemplacement(import_uuid unique, partie_uuid, oeuvre_uuid, par FK User null, etat (attente,
validation, terminee, echec), message, cree_le, modifie_le)` : suivi d'un « Remplacer le PDF » (§4.1),
non synchronisé ; la fiche de l'œuvre affiche les demandes en cours.

### 4.7 Droits (`bibliotheque/droits.py`)

Le seul module qui décide qui voit quoi et qui supprime quoi. Les droits viennent du rôle, jamais d'un bouton
masqué ni du mode d'affichage. `Regard(compte)` lit le compte une fois pour toute une page ; quand une opération
interroge plusieurs comptes (morceau qui entre, formation fermée…), leurs `Regard` partagent une `LectureCommune` :
ce que montrent les setlists de chaque auteur n'est calculé qu'une fois (`test_droits_volume.py`).

**Voir** (`visibles(compte, Modele)` : QuerySet, corbeille comprise ; `est_visible(compte, objet)`) :

| Objets | Administrateur | Utilisateur |
| --- | --- | --- |
| `Ensemble`, `Repertoire`, `Pupitre` | tout | formations cochées pour lui |
| `Oeuvre`, `Partie`, `Fichier` | tout | ce que jouent ses formations (répertoire et setlists), ce que jouent les setlists sans formation des **autres** membres de son cercle, ce qu'il a ajouté |
| `Setlist` | tout (sur ses tablettes : pas les setlists sans formation des comptes hors de son cercle) | celles de ses formations, les siennes, celles sans formation de son cercle |
| `Import` | tout | les siens, et ceux que cite une setlist qui lui ouvre ses morceaux (partition reçue, pas encore rangée) |
| `Historique`, `Appareil` | tout | les siens |
| `Annotation`, `ChoixPartie`, `Favori`, `Lecture`, `MorceauArchive`, `Profil` | son cercle (les profils : tous, sauf sur ses tablettes) | son cercle |
| `Instrument` | tout | tout |

Le cercle : soi et les comptes de `partage_avec`. **Ce qu'ouvre une setlist** : la sienne, rien ; celle d'un
simple utilisateur, seulement ce que son propriétaire voit sans l'aide d'une setlist d'utilisateur (ses formations, les
setlists d'un administrateur qu'il reçoit, y compris celle, sans formation, d'un administrateur de son cercle, et ce
qu'il a ajouté) ; celle d'un administrateur (ou sans propriétaire), tout ce qu'elle cite. Sinon une copie, prêtée à un proche ou rangée dans sa
propre formation, rouvrirait un groupe que l'administrateur vient de fermer. L'écriture n'est pas refusée : ceux
qui ne voient pas le morceau lisent « Pas dans vos groupes ». **Un répertoire ouvre tout ce qu'il joue, quel que
soit celui qui l'y a mis** : un morceau du groupe fermé reste visible s'il est aussi au répertoire d'un autre
groupe visible, y compris celui qu'un utilisateur a créé. C'était permis le jour où il l'a ajouté, et
l'administrateur le voit et peut l'en retirer.

**Setlist déposée au nom d'un autre** (`Setlist.deposee_par`). Après une restauration, la tablette d'un simple utilisateur
rend au NAS les setlists des autres qu'elle avait reçues (§12.3 règle 8 b) ; le NAS ne peut pas savoir si ce compte les a
seulement gardées ou écrites lui-même. La setlist reste donc à l'auteur envoyé, `deposee_par` note le compte du jeton, et
elle n'ouvre que ce que voient **à la fois** son propriétaire et ce déposant (`LectureCommune.ouvertes`, mêmes règles que
ci-dessus pour chacun) : une requête fabriquée au nom d'un administrateur ne rouvre rien. Conditions : le déposant est un
compte qui pouvait avoir reçu une setlist de cette formation et de cet auteur (`droits.recoit_une_setlist`), sinon elle est
à lui ; la tablette d'un administrateur n'est jamais un déposant. Il en va de même d'une setlist que la sauvegarde
contenait, mais plus ancienne : rendue dans sa version reçue, elle retrouve cette version, déposée (§6.4.3 étape 4 bis).
`deposee_par` s'efface, et la setlist rouvre tout, dès que
son propriétaire ou un administrateur la **rend ou l'enregistre, même à l'identique** : depuis sa tablette (§6.4.3 étape 4),
en la modifiant sur le site ou par Claude, ou par « Confirmer la setlist » sur sa page (`POST action=confirmer`, avec
l'alerte « Setlist à confirmer. » et le badge « À confirmer » de la liste). Ces écritures prennent une révision neuve, donc
les morceaux rouverts repartent vers les tablettes (`bibliotheque.signaux`). Une écriture du système
(`remplacer_fichier_recu`) ne confirme rien ; une copie « (version de …) » de cette setlist garde le déposant.

**Sur une tablette** (`tablette=True`), seulement les profils et pupitres du cercle, attendus par les applis déjà
installées. Ses propres annotations, favoris, choix, lectures et archivages lui restent toujours, même sur un morceau
qu'il ne voit plus ; ceux de son cercle, sur ce qu'il voit seulement.

**Ne rien laisser deviner.** Un objet qu'on ne voit pas répond comme s'il n'existait pas : 404 (page, fichier,
miniature), jamais « interdit », et aucun titre dans une liste, un compte, un message ou un document. Un morceau
qu'on ne voit pas dans une setlist qu'on voit s'écrit « Pas dans vos groupes » ; une partition reçue par quelqu'un
d'autre aussi (`Regard.elements_lisibles` : page, feuille A4, export, lecteur, et ce qui part de la setlist d'un
autre sur une tablette ou dans une copie, `droits.elements_a_garder`). Seule exception : le titre écrit dans SA
setlist part tel quel sur sa tablette, qui le renverrait sinon abîmé. Un document fabriqué
(`Tache.resultat["oeuvres"]`) ne se télécharge que si l'on voit encore tout ce qu'il nomme. Un import reconnaît un
doublon caché sans dire son titre. `web/tests/test_groupes_caches.py` le vérifie : une formation cachée au nom, aux
titres et aux uuid uniques, puis toutes les adresses du serveur, le tirage et l'envoi, demandés par un compte qui
ne la voit pas ; une adresse qui n'est pas dans sa table fait échouer le test.

**Rien ne quitte une setlist à venir sans avertissement.** La règle ci-dessus peut enlever un morceau d'une setlist chez
quelqu'un qui n'a rien demandé. `bibliotheque.pertes.essayer(geste, *, par, confirme)` fait le geste dans une
transaction, compare avant et après les couples (setlist datée d'aujourd'hui ou plus tard, morceau visible) de
**chaque** compte actif, et annule tout s'il y a une perte et que `confirme` est faux. Quand le geste ne peut enlever
que quelques morceaux, `morceaux=` les donne et seules les setlists à venir qui les citent sont lues. Elle rend des
`Perte` (titre, date, formation, phrases : « « Marche du soir » ne sera plus visible pour Dominique et Sacha. »). S'en
servent : `changer_avec_confirmation` (rôle, formations, partage), le retrait d'un morceau du répertoire, la mise à la
corbeille d'une formation, d'une setlist ou d'un morceau entier (la fenêtre de confirmation du morceau ne nomme aucune
setlist), le retrait d'un morceau d'une setlist et le changement de sa formation
(`web.vues.confirmer.confirmer_les_pertes`, page `comptes/confirmer.html`, qui renvoie le même formulaire avec
`confirme=1` et dit comment faire autrement), et `modifier_repertoire` et `enregistrer_setlist` de Claude
(`a_confirmer`, puis `confirmer=true`). Sans perte, aucune question. Hors d'un morceau jeté, qui disparaît pour tous, un
administrateur n'y perd que la setlist personnelle de quelqu'un avec qui il ne partage plus, sur ses tablettes : le site
lui montre tout. Un simple utilisateur qui retire un morceau lit « Une setlist que vous ne voyez pas » et « une autre
personne », sans titre, date ni nom, pour ce qui lui est caché. La désactivation d'un compte a sa propre question.

Jeter ou modifier **une setlist** compte aussi, car elle montrait peut-être un morceau d'une **autre** setlist à venir (un
ancien concert de l'administrateur, repris par un utilisateur). Ce qui se perd dans la setlist que l'on change
(`setlist=`) est le geste voulu : il ne compte jamais. Retirer un morceau se fait souvent, par htmx : rien d'autre n'est lu
si aucune autre setlist à venir ne le cite (3 requêtes de plus), ni si toutes celles qui le citent le montrent sans aide,
par leur auteur administrateur ou par le répertoire de leur formation (`droits.visibles_sans_autre_setlist`, 6 de plus) ;
chaque compte n'est relu que dans les autres cas. Avec une perte, la question prend la place de la page (`HX-Retarget`,
`HX-Reselect` et `HX-Reswap` vers `#contenu`), et « Annuler » revient au morceau (`#element-<cle>`). Une **tablette** ne peut
rien demander : son changement est écrit comme avant, et une ligne d'historique (`action = "perte"`, sans compte, donc lue
par les seuls administrateurs) dit quels morceaux ne sont plus visibles, pour qui et dans quelle setlist.

**Supprimer** (`refus_de_suppression` → phrase ou `None` ; `verifier_suppression` lève `ActionInterdite`).
L'administrateur supprime tout sauf les annotations, favoris, lectures et archivages des autres. Un utilisateur :
son œuvre, si personne d'autre n'y a ajouté de partie, de ligne de répertoire, d'annotation ni de setlist ; sa
partie, si personne d'autre ne l'a annotée ; sa formation, sa ligne de répertoire (ou toute ligne de sa
formation), son pupitre, sa setlist. Auteur inconnu : administrateur. **Restaurer** : même règle sur tout ce
qui reviendrait, parents compris. **Remplacer le PDF** d'une partie (`verifier_remplacement`, à la demande et à la
validation d'un import) : son auteur ou l'administrateur. **Pupitre** : un utilisateur n'en ajoute qu'à lui-même,
dans une formation qu'il voit, car recevoir un pupitre ouvre la formation. **Setlist** : la sienne. **Corriger la
fiche** d'un morceau visible reste permis à tous.

**Formations ouvertes** : `ouvrir_formation` et `fermer_formation` cochent et décochent (créateur, pupitre reçu,
page Comptes) et relèvent `revision_droits`. Un changement de rôle, de formations ou de partage le relève aussi pour les
comptes à qui les setlists de ces personnes ouvrent moins ou plus (`suivre_ses_setlists`) ; une setlist qui change de
formation ou de propriétaire, pour ceux dont les tablettes ne la reçoivent plus (`recevant`, `signaux.py`) : elle y
resterait sinon, avec son ancienne date. Une œuvre qui **entre** dans ce que joue une formation reçoit, avec
ses parties, une révision neuve sans changement de contenu (`faire_entrer`) : elle arrive par le tirage normal.
Une œuvre qui en sort reste sur les tablettes jusqu'au prochain tirage complet.

**Dire non, à un seul endroit** : les fonctions partagées lèvent `droits.ActionInterdite` (phrase en français), les
pages réservées `AccesReserve` (`@droits.administrateur_requis`), et `web.middleware.RefusMiddleware` les traduit :
page `403.html` pour une page ouverte ou réservée ; retour à la page du formulaire avec le message ; 403 JSON
`{"message": …}` pour htmx, le JavaScript et les API du site. Aucune vue ne les attrape. Les pages ne proposent pas
ce qui serait refusé. **Réservé à l'administrateur** : Comptes, « Qui voit cette formation ? », Réglages (seuil),
État, Sauvegardes, dossiers du NAS, vider la corbeille, connexions de Claude. **Limité à soi** pour un
utilisateur : imports à traiter, tablettes, exports annotés, corbeille (ce qu'il peut restaurer), historique.
`web/tests/test_droits.py` (`ADRESSES`) dit, pour chaque adresse du site, ce qu'un simple utilisateur obtient : une
adresse ajoutée sans l'y dire fait échouer le test.

## 5. Formats JSON

### 5.1 `Import.analyse`

Coordonnées et tailles en fractions de la page, dans le repère du §5.5. Pas d'OCR pleine page à
l'analyse : seulement les bandes d'en-tête, de pied et de marge (§5.6.2).

```json
{
  "version": 1,
  "duree_ms": 5321,
  "signets": [{"titre": "Marche 1", "page": 0}],      // table des matières du PDF (pypdf), ou []
  "pages": [
    {
      "index": 0,
      "source_texte": "pdf",               // "pdf" | "ocr" | "aucun" ("ocr_page" si OCR pleine page demandé)
      "qualite_texte_pdf": 0.94,           // §5.6.3
      "blocs": [{"zone": "entete", "texte": "Clarinette en Sib 1", "boite": [0.06, 0.04, 0.31, 0.06],
                 "hauteur": 0.011, "confiance": 0.93, "source": "pdf"}],   // une entrée par ligne
      "entete": "Clarinette en Sib 1 | Marche des Volontaires | Louis Ganne", // concaténation des blocs
      "texte": "…",                        // texte de la page s'il existe dans le PDF (≤ 4000 caractères)
      "rotation": 0,                       // rotation horaire à appliquer pour lire (0/90/180/270)
      "rotation_confiance": 0.95,
      "inclinaison": -0.5,                 // degrés, pour information (rien n'est redressé)
      "portees": {"nb": 11, "lignes_par_portee": [5, 5], "portees_par_systeme": 1,
                  "interligne": 0.0105, "y_premiere": 0.124, "y_derniere": 0.93,
                  "retrait_premier_systeme": 0.12,
                  "cle_de_sol": 0.95},     // part des portées qui commencent par une clé de sol, ou null (moins de 3)
                                           // « portees » est null si aucune portée
      "musique_possible": false,           // aucune portée sûre, mais peut-être de la musique (§5.6.0)
      "rognage": [0.04, 0.03, 0.97, 0.95], // §5.6.7, ou null
      "coupure": 0.53,                     // milieu de la bande blanche entre systèmes la plus proche de 0,5, ou null
      "page_double": false,                // §5.6.8
      "seconde_partie": null,              // en-tête d'une autre partie au milieu de la page (§5.6.5, point 9) :
                                           // mêmes champs que « instrument », plus « titre »
      "debut_probable": 0.85,              // score de début de partie (§5.6.5)
      "instrument": {"nom": "Clarinette", "transposition": "sib", "pupitre": "1", "cle": "sol",
                     "texte": "Clarinette en Sib 1", "confiance": 0.92,
                     "tonalite_ecrite": true, "cle_ecrite": false,   // écrites sur la page, ou déduites de l'instrument
                     "en_cle_de_fa": null, // instrument à prendre si la partie est en clé de fa (« Basse Sib »)
                     "a_confirmer": null}, // "sigle" | "trait" : à confirmer par le nom du fichier (§5.6.4, point 7)
                                           // « instrument » est null si aucune étiquette n'est lue
      "tonalite_seule": null,              // « Solo Part in C » : "ut", quand aucun instrument n'est écrit
      "type": "partie",                    // partie | conducteur | grille | lead_sheet | paroles | tablature | garde | vide
      "titre": "Marche des Volontaires",   // ou null
      "compositeur": "Louis Ganne",        // crédit écrit (« Musique : … »), sinon nom aligné à droite, ou null
      "compositeur_confiance": null,       // netteté de la ligne lue par OCR ; null pour le texte du PDF
      "parolier": null,                    // crédit écrit (« Paroles : … », « Words & Music by … »), ou null
      "arrangeur": null,                   // nom lu après « arr. », « bearb. »…, ou null
      "numero_page": 1,                    // numéro imprimé lu, ou null
      "accords": 0.0,                      // part des lignes d'accords (§5.6.6)
      "empreinte": "f0e1d2c3b4a59687"      // hachage perceptuel 64 bits de la page lue (§5.6.5, point 7)
    }
  ]
}
```

### 5.2 `Import.proposition`

```json
{
  "oeuvres": [
    {"cle": "o1", "existante": null,          // uuid d'une Oeuvre existante ou null
     "titre": "Marche des Volontaires", "sous_titre": "", "compositeur": "Louis Ganne", "arrangeur": "",
     "parolier": "", "genre": "", "tonalite": "", "annee": null, "editeur": "",
     "confiance": {"titre": 0.9, "compositeur": 0.7},
     "candidats": [{"uuid": "…", "titre": "Marche des volontaires", "compositeur": "Ganne", "score": 0.88}]}
  ],
  "segments": [
    {"debut": 0, "fin": 1, "oeuvre": "o1", "type": "partie", "instrument": "Clarinette",
     "transposition": "sib", "cle": "sol", "pupitre": "1", "tonalite": "", "libelle": "",
     "copie_de": null, "ecarte": false, "remplace": null, "couper": null, "confiance": 0.92}
  ],
  "ensembles": []                             // uuids d'ensembles où ajouter les œuvres au répertoire
}
```

- `debut`/`fin` : index de pages **inclus** (0 = première page). Les segments couvrent des pages
  distinctes ; une page non couverte est ignorée (page de garde, liste d'instrumentation, page blanche).
  Une page qui peut être de la musique n'est jamais ignorée sans le dire (§5.6.5, point 1).
- La validation crée une œuvre par `cle` (ou complète `existante`) et une partie par segment non écarté.
  Un segment peut être rattaché à une autre œuvre ou à une nouvelle à la vérification.
- `copie_de` : index d'un segment identique (exemplaire en double) ; proposé `ecarte: true`.
- `couper` (facultatif) : ranger chaque feuille double comme deux pages (§5.6.8). `true` ou `false` : choix de la
  personne ou de Claude ; `null` ou absent (import analysé avant cette version, ancienne proposition) :
  automatique, oui si l'analyse a vu au moins une `page_double` dans le segment (`services.faut_couper`).
  `voir_import` donne la valeur effective ; la page de vérification a la case « Couper les pages doubles en
  deux » dès qu'une page du segment est en paysage dans son sens de lecture, décochée si l'analyse n'y a reconnu
  aucune page double (`pages_doubles.pages_en_paysage`). Séparer un segment recopie le choix ; en réunir deux garde
  « oui » si l'un des deux le disait.
- `remplace` : uuid d'une partie dont ce segment est la nouvelle version (§4.1). Il est proposé quand une seule
  partie de l'œuvre a les mêmes type, instrument, transposition et pupitre
  (`proposition.parties_pareilles`), et pas une autre clé : l'euphonium en clé de sol et celui en clé de fa sont
  deux parties, pas deux versions (une clé inconnue ne distingue rien). Sans pupitre, un segment qui a son propre `libelle` ne remplace qu'une partie
  du même nom (deux feuilles de percussions ne sont pas deux versions) ; avec le même pupitre, un libellé écrit
  autrement ne cache pas la même partie. Il n'a de sens que
  si l'œuvre du segment est rattachée à une œuvre existante, et la partie doit appartenir à **cette**
  œuvre. `verifier_proposition` oublie un `remplace` sur un segment dont l'œuvre n'a pas d'`existante`
  (reste d'un rattachement abandonné : « Créer plutôt une nouvelle œuvre ») et refuse (422, message
  pour la personne) une partie qui appartient à une autre œuvre. La page de vérification
  (`verification.js`) efface d'elle-même ces choix quand on crée une nouvelle œuvre ou qu'on change
  l'œuvre rattachée (`oublierRemplacements`), et n'envoie jamais de `remplace` pour une œuvre sans
  `existante` (essai de bout en bout `e2e/import-verification.spec.js`).
- `existante_proposee` (œuvre) et `remplace_propose` (segment), facultatifs : l'uuid déjà proposé à la
  personne, gardé à côté de son choix. Avec `existante` ou `remplace` à `null`, il veut dire « vu, et refusé » :
  la question n'est plus reposée. Sans lui, `null` veut seulement dire que rien n'était à proposer. La page et
  Claude les renvoient tels quels ; `verifier_proposition` les garde.
- **Une proposition vieillit** : plusieurs fichiers sont souvent analysés avant la première validation.
  `importation/actualisation.py` (`actualiser`) la remet à jour partout où elle est montrée ou utilisée (page
  de vérification, `voir_import`, `est_sur`, demande de validation, worker), pour que le résultat ne dépende
  pas de l'ordre :
  - un instrument renommé porte son nom actuel (l'ancien nom reste un synonyme) ; un instrument désactivé
    est à choisir de nouveau, et l'import n'est plus « sûr » ;
  - **un dossier, une œuvre** : les fichiers d'un morceau proposent chacun de créer la même œuvre. Une
    « nouvelle » œuvre rejoint celle de même titre, et de compositeur et d'arrangeur compatibles, créée
    **entre-temps** par un autre fichier du même dossier. Seulement pour la source `claude` avec un dossier,
    et jamais une œuvre que la personne a détachée ; la page de vérification le dit ;
  - la même partie rangée **depuis l'analyse** par un autre fichier devient `remplace` (« nouvelle version
    de… »), et l'import n'est plus « sûr ».
  Un remplacement que la personne n'a pas pu voir (page ouverte trop tôt, plusieurs validations à la suite)
  n'est jamais fait en silence, ni une seconde partie identique : `demander_validation` et `valider`
  s'arrêtent (`a_choisir`), rien n'est rangé, et l'import attend sa réponse.
- Si l'import vient d'une tablette avec `uuid_partie`, et que la validation produit **exactement une**
  partie couvrant toutes les pages, cette partie reçoit l'uuid `uuid_partie` (§12.11).

#### 5.2.1 `Import.indications` (ce que Claude a lu dans les noms, ou sur la page)

```json
{"valeurs": {"titre": "Africa", "compositeur": "Toto", "instrument": "Saxophone alto", "pupitre": "1"},
 "ensemble": null,                          // uuid de la formation donnée pour tout l'envoi, ou null
 "verifie": true, "une_partie": true,       // absents s'ils sont faux
 "completes": ["titre", "pupitre"],         // champs pris dans les indications, à l'analyse
 "ecarts": [{"champ": "instrument", "lu": "Clarinette", "indique": "Saxophone alto",
             "debut": 0, "fin": 1}]}        // null pour la seule œuvre du fichier
```

- Champs permis : `titre`, `compositeur`, `arrangeur`, `type`, `instrument`, `transposition`, `cle`,
  `pupitre`, `libelle` (textes), `verifie` et `une_partie` (booléens, faux par défaut). Contrôlés à la réception
  (`importation/indications.py`, `verifier`) ; un instrument absent du dictionnaire est refusé avec les choix
  proches. Une valeur vide est ignorée, sauf avec `verifie`.
- Un écart sur l'œuvre a aussi `oeuvre` (sa `cle`), celui du découpage `coupes` (les pages des parties trouvées par
  l'appli, `[[0, 0], [1, 1]]`). **Laquelle des deux valeurs est proposée n'est pas gardé** : la proposition se corrige
  après l'analyse. `pour_affichage(imp, proposition)` le lit dans la proposition actuelle : `propose` vaut `lu`,
  `indique`, ou `autre` (`actuel` donne alors la valeur) ; pour une œuvre rattachée, ce sont le titre et les noms de
  l'œuvre de la bibliothèque qui comptent. Une valeur complétée puis changée porte `corrige`.
- Appliquées en **un seul endroit**, `indications.appliquer()`, à la fin de `services.completer_proposition()`
  (donc aussi quand l'analyse est relancée) : la page n'a rien donné, ou sa confiance est ≤ 0,6 →
  l'indication complète la proposition (confiance 0,6) ; la page a été lue avec confiance et dit autre
  chose → sa lecture reste proposée et l'écart est noté. Un fichier à plusieurs parties, ou à plusieurs
  œuvres, n'est jamais complété, seulement comparé. Un instrument ou un pupitre indiqués veulent dire « une
  partie » : sur une page lue avec confiance comme un conducteur ou des paroles, rien n'est complété et
  l'écart est montré. Un conducteur indiqué, lui, retire l'instrument mal lu.
- Un écart, ou **une seule valeur** (même le compositeur) venue d'une indication, et l'import n'est **jamais
  « sûr »** (`indications.a_confirmer`, lu par `services.est_sur` : ni « Valider les imports sûrs », ni
  « sur » pour Claude). Cela vaut aussi quand l'analyse a échoué : la proposition de secours n'est écrite que
  corrigée (`enregistrer_proposition`, `demander_validation`), et ce qu'elle doit aux indications est noté avec elle.
  Une indication que la page confirme ne change rien, sauf l'écriture d'un titre ou d'un nom imprimé tout en
  capitales : mêmes lettres, il prend la casse et les accents indiqués. La page de vérification et `voir_import`
  montrent les deux valeurs, et laquelle est proposée. Une indication ne valide rien.
- **`verifie`** : « ces valeurs ont été vérifiées en regardant la page », jamais d'après le seul nom du fichier. Pour
  un fichier d'une seule partie (ou d'une seule œuvre, pour le titre et les noms), chaque champ donné remplace
  alors la lecture, **même confiante** ; un champ donné vide (`""`) veut dire « rien » et efface une valeur
  mal lue (refusé pour `titre` et `type`) ; un champ absent garde la lecture. Toute valeur changée est notée (écart,
  ou `completes` si rien de sûr n'avait été lu), donc l'import n'est jamais « sûr ». La comparaison se fait avec ce que
  la page a donné, pas avec la proposition : un titre lu qui est aussi le nom du fichier y a déjà cédé la place au
  nom du dossier (§3.4), et l'écart se note quand même.
  Si l'instrument change, la tonalité et la clé non données suivent le nouvel instrument, sauf quand la page en disait
  d'autres que celles d'office de l'instrument mal lu (« Trompette en Ut »). L'œuvre et la partie existantes sont
  cherchées de nouveau avec les valeurs vérifiées. Fichier à plusieurs parties ou à plusieurs œuvres, ou instrument
  désactivé depuis l'envoi : rien n'est changé, mais tout ce qui diffère est noté, partie par partie, **même là où la
  page n'a rien donné** (`lu` vide). Aucune partie trouvée (pages lues comme vides) : si une valeur au moins n'est
  pas vide, le fichier entier est proposé comme une partie, comme avec `une_partie`.
- **`une_partie`** : « tout le fichier est une seule partie », avec ou sans `verifie`. La proposition devient une
  œuvre (la première dont une page dit le titre, avec son rattachement ; à défaut la première) et un segment de la
  première à la dernière page, pages blanches et exemplaires écartés compris. Type : le plus répandu en pages (à
  égalité, le premier) ; instrument : le premier de ce type lu avec confiance, à défaut le premier lu. Un découpage
  automatique différent est décrit dans un écart `decoupage`, qui nomme les œuvres et les parties quand elles
  n'étaient pas les mêmes ; déjà identique, rien ne change. Appliqué avant les autres
  champs, qui portent donc sur la partie entière. `Import.analyse` n'est pas touchée : rotations, rognages et signaux
  de chaque page restent. La partie couvre toutes les pages : `uuid_partie` lui est donné comme d'habitude.
- **`libelle`** : le nom affiché de la partie, quand le libellé automatique ne suffit pas (« Percussions (cymbales,
  triangle) ») ; 200 caractères au plus. Il n'est jamais lu sur la page, donc il est pris tel quel (dans `completes`),
  sauf s'il dit la même chose que le libellé automatique : gardé, il resterait faux une fois l'instrument corrigé.
  Fichier à plusieurs parties : donné à aucune, et signalé.

### 5.3 `Partie.pages`, `Partie.ordre_lecture` et affichage

`pages` : liste de longueur `nb_pages`, un objet par page :
`{"rotation": 0, "rognage": null, "rognage_auto": [x0, y0, x1, y1] | null, "coupure": null, "coupure_auto": 0.53 | null}`.

- `rotation` : degrés dans le sens horaire (0/90/180/270), appliquée à l'affichage **après** le rognage
  (« afficher = rogner puis tourner »).
- `rognage` (choix manuel) prime sur `rognage_auto` ; tous deux dans le repère du §5.5.
- À la validation d'un import, `rotation`, `rognage` et `coupure` de l'analyse (§5.1) deviennent
  `rotation`, `rognage_auto` et `coupure_auto` (l'analyse donne la coupure dans le repère du §5.5 : elle est retournée
  sur une page tournée de 180°). Nouvelle version d'une partie : §4.1.
- Une page tirée d'une feuille double coupée par le NAS porte en plus `decoupe` (`{"page", "boite"}`), que
  seul le serveur écrit : l'appli la garde, ne l'envoie jamais, et ne reprend pas les annotations (§12.11).
- `coupure` (choix manuel, ligne déplacée au doigt en répétition) prime sur `coupure_auto`, puis 0,5
  (une valeur hors de [0, 1] est ignorée) ; ordonnée dans le **repère de lecture** : le repère du §5.5
  tourné de `rotation`, page entière, avant rognage (la page « à l'endroit »). C'est le même nombre que
  dans le repère du §5.5 quand `rotation` vaut 0 ; avec 90 ou 270, une ordonnée du §5.5 serait une
  ligne verticale à l'écran, d'où ce choix. `cible_y` des liens (§5.5) est dans le même repère.
- Ces réglages sont communs aux deux personnes (une partie a une seule mise en page).
- `decoupe` (facultatif) : la partie vient de feuilles doubles coupées en deux (§5.6.8). **Chaque** page de cette
  version le porte :

  ```json
  {"rotation": 0, "rognage": null, "rognage_auto": [0.05, 0.04, 0.96, 0.97], "coupure": null, "coupure_auto": 0.51,
   "decoupe": {"page": 1, "boite": [0.4923, 0.0, 1.0, 1.0]}}
  ```

  `page` : index de la feuille dans la version précédente (ou dans le segment, à l'import) ; `boite` : la région
  de cette feuille que la page montre, dans le repère du §5.5 de la feuille d'origine ; `[0, 0, 1, 1]` pour une
  page restée entière. Clé absente ou `null` : page ordinaire. Elle décrit le PDF et **appartient au serveur** :
  un appareil la garde telle quelle, n'en a pas besoin pour afficher, et ne peut pas la changer (envoyée :
  `changement_invalide` ; `pages` envoyées sans elle, par une ancienne appli : elle reste). Une nouvelle version
  de même longueur ne la reprend jamais.

`ordre_lecture` : liste d'index de pages, répétitions permises (`[0, 1, 2, 0, 1, 3]`), ou null (ordre
naturel). Saisi sous la forme « 1-3, 1-2, 4 » (numéros à partir de 1) ; la lecture et l'écriture de
cette syntaxe sont dans `bibliotheque/ordre_lecture.py` et dans `noyau`, avec les cas de
`contrats/ordre_lecture.json`. Une « position » est un index dans cette liste.

**Règle d'affichage** (Kotlin, lecteur web ; le livret ne rogne pas), cas de test dans
`contrats/geometrie_page.json` (implémentation de référence `bibliotheque/geometrie.py`, dont les
« precisions » du contrat font foi pour les cas limites) :
1. Boîte de chaque page : `rognage` sinon `rognage_auto` sinon page entière `[0, 0, 1, 1]`. Une boîte
   est d'abord ramenée dans [0, 1], puis ignorée si `x1 ≤ x0` ou `y1 ≤ y0`.
2. Sauf si `rognage_independant` : pour les pages sans rognage manuel, `x0` = minimum et `x1` =
   maximum des boîtes automatiques valides de la partie (les bords gauches des portées restent
   alignés), calculés **dans le repère de lecture** ; ils s'appliquent à toutes les pages sans rognage
   manuel, y compris celles sans `rognage_auto` (qui gardent `y0 = 0` et `y1 = 1`).
3. Échelle **commune à toutes les pages de la partie** : `min(largeur zone / plus grande largeur de
   boîte, hauteur zone / plus grande hauteur de boîte)`, les dimensions étant prises en points PDF
   après rotation. En défilement continu : `largeur zone / plus grande largeur` seulement. Avec
   `rognage_independant`, chaque page a sa propre échelle.
4. Chaque page est cadrée sur sa boîte, alignée en haut et centrée horizontalement dans sa **zone** :
   l'écran entier (une page, demi-page, défilement) ou une moitié de largeur (deux pages ; la page de
   droite est décalée de la moitié de l'écran).

### 5.4 `Setlist.elements`

```json
[
  {"cle": "e1", "type": "oeuvre", "oeuvre": "<uuid>", "note": "", "enchainer": true},
  {"cle": "e2", "type": "pause", "texte": "Entracte"},
  {"cle": "e3", "type": "texte", "texte": "Présentation des musiciens"},
  {"cle": "e4", "type": "fichier", "import": "<uuid de l'Import>", "titre": "Africa (reçue)"}
]
```

- `cle` : identifiant stable de l'élément (chaîne unique dans la setlist).
- `enchainer` (facultatif, défaut faux) : affiché « → enchaîner » dans le bandeau du lecteur.
- `fichier` : partition reçue sur une tablette et pas encore rangée (§12.11). Quand l'import est
  validé et a produit exactement une œuvre, le serveur remplace l'élément par
  `{"cle": <même cle>, "type": "oeuvre", "oeuvre": <uuid>}` (via `enregistrer_setlist`, `via=systeme`).
  Une tablette qui n'a pas ce fichier affiche « Partition reçue sur une autre tablette, pas encore rangée ».

### 5.5 `Annotation.donnees` et géométrie

**Repère** = la CropBox (intersectée avec la MediaBox), après application du `/Rotate` propre au PDF,
`/UserUnit` ignoré ; (0, 0) en haut à gauche, (1, 1) en bas à droite ; **avant** la rotation et le
rognage d'affichage choisis par l'utilisateur. C'est ce que rendent PDFium (Android, pypdfium2) et
pdf.js. L'export annoté (pypdf) doit convertir dans ce repère (jamais `mediabox` seul). Contrat :
`contrats/pdf/reperes.pdf` (6 pages : `/Rotate` 0, 90, 180 et 270, CropBox décalées, une MediaBox qui ne
part pas de (0, 0), une MediaBox écrite à l'envers et une page qui hérite `/Rotate` et CropBox de son
nœud `/Pages` ; chacune avec un carré noir et une barre grise en haut au centre) et
`contrats/reperes.json` (boîtes effectives et coordonnées attendues), vérifiés par pypdfium2, pdf.js
(Playwright) et le rendu réel Android (§12.12). `/Rotate` non multiple de 90 (PDF non conforme) : 0,
comme pdf.js. `contrats/geometrie_page.json` donne, pour une taille de page, un `/Rotate`, une rotation
et un rognage d'affichage et un point touché, le point normalisé attendu. Les PDF d'essai de
`contrats/pdf/` (`partie-essai.pdf`, `tailles-mixtes.pdf`, décrits par `essais.json`) sont produits par
`contrats/outils/generer_pdf_essai.py` (à l'octet près) ; leurs rendus `rendus/*.png` (100 ppp) par
`ci/generer_rendus.py` (`--verifier` pour comparer sans écrire).

| `type` | `donnees` |
| --- | --- |
| `trait`, `surligneur` | `{"points": [[x, y, pression], …], "couleur": "#RRGGBB", "epaisseur": 0.003, "opacite": 1.0}` ; pression de 0 à 1 (1.0 si l'appareil n'en donne pas) ; largeur dessinée = `epaisseur × (0,5 + 0,5 × pression) × largeur de page` ; surligneur : opacité 0,35 par défaut |
| `texte` | `{"x": 0.5, "y": 0.2, "texte": "rit.", "taille": 0.025, "couleur": "#000000"}` ; (x, y) = coin haut gauche ; `taille` = hauteur de ligne en fraction de la largeur ; police unique `contrats/polices/NotoSans-Regular.ttf` (licence OFL) |
| `symbole` | `{"x": …, "y": …, "symbole": "<nom>", "taille": 0.04, "couleur": "#000000"}` ; (x, y) = centre ; `taille` = hauteur en fraction de la largeur ; dessins dans `contrats/symboles/<nom>.svg` (viewBox 0 0 100 100), seule source pour Kotlin, web et Python ; noms : `pp`, `p`, `mp`, `mf`, `f`, `ff`, `fff`, `sfz`, `crescendo`, `decrescendo`, `respiration`, `point_orgue`, `accent`, `regard`, `fleche_haut`, `fleche_bas`, `cercle`, `doigte_1` … `doigte_5`, `diese`, `bemol`, `becarre` |
| `lien` | `{"x": …, "y": …, "largeur": …, "hauteur": …, "cible_page": 3, "cible_y": 0.4, "libelle": "D.S."}` ; (x, y) = coin haut gauche ; `largeur` en fraction de la largeur, `hauteur` en fraction de la hauteur ; `cible_y` est une ordonnée du repère de lecture de la page cible (§5.3), utilisée en défilement |

**Rendu à l'écran** (tablette, `annotations/Peintre.kt`, et lecteur web, `lecteur/annotations.mjs`, à
l'identique) : chaque point d'un trait ou d'un surligneur suit la page (rotation d'affichage comprise) ;
pour un texte ou un symbole, seul le point d'ancrage suit la page, le dessin reste droit à l'écran.
Texte : corps de police = hauteur de ligne / 1,362 (ascendante + descendante de Noto Sans), ligne de
base de la ligne n à (n × hauteur + 1,069 × corps) sous (x, y), lignes séparées par `\n`. Lien : cadre
pointillé et libellé. Ordre : les annotations de l'autre compte d'abord (lecture seule, opacité × 0,45),
puis les miennes ; dans chaque couche, les surligneurs sous le reste (web : `ordreDeDessin` et le
paramètre `attenuation` de `dessinerAnnotation`, qui multiplie toutes les opacités, comme
`ATTENUATION_AUTRE_COMPTE` sur la tablette). Sur liseuse (§12.9), une couleur
venue d'ailleurs est affichée en noir, ou en gris #555555 si elle est grise ou claire (luminance ≥ 0,5) ;
un surligneur en gris ; l'annotation garde sa couleur. *Écart connu* : l'export PDF
(`web/pdf/dessin.py`) prend corps = interligne / 1,2, ligne de base à 0,8 interligne et fait tourner le
texte avec la page ; il devra s'aligner sur ces règles (la gomme et la sélection mesurent le texte
avec elles).

### 5.6 Analyse et découpage (`importation/analyse.py`, `credits.py`, `etiquettes.py`, `titres.py`, `decoupage.py`)

Rendu gris d'environ 100 à 150 ppp, binarisé par Otsu (numpy, scipy épinglés ; pas d'OpenCV), seuil
relevé vers le fond du papier pour garder les traits pâles d'un scan flou : seuil = max(Otsu + ½ (fond −
Otsu), fond − max(4,5 × bruit, 0,2 × (fond − Otsu))), fond et bruit étant la médiane et l'écart absolu
médian (× 1,4826) des gris plus clairs que le seuil d'Otsu.
Les seuils ci-dessous peuvent être ajustés sur le jeu d'essai (§13), mais les entrées et les sorties
sont figées ici.

**5.6.0 Portées** (`detecter_portees`). Une portée est un groupe de lignes horizontales longues et régulièrement
espacées ; page en paysage : les deux moitiés sont mesurées à part (§5.6.8). Un interligne très serré (moins
de 0,4 % de la hauteur : conducteur de 20 portées) ou des groupes de lignes irréguliers sont remesurés à
300 ppp, et la seconde mesure n'est gardée que si elle est plus régulière. Sans portée ordinaire,
`portees_d_une_ligne` cherche celles d'une partie de percussion (triangle, cymbales, bongos) : au moins deux
portées d'une ou deux lignes, traits continus d'une moitié de la page (les ligatures d'une suite de croches ne
le sont pas), coupés de barres de mesure courtes qui ne les relient pas (un tableau, un cadre, du papier réglé,
un texte souligné n'en ont pas). Sinon, `musique_possible` est vrai s'il y a une seule de ces portées (une page
de longs silences), une portée très courte, ou trois longues lignes au milieu de la page que des hampes et des
barres croisent sans les relier. `cle_de_sol` = part des portées dont la clé descend nettement sous la portée en
traversant sa ligne du bas : le petit « 8 » écrit sous une clé de fa (contrebasse, guitare basse) n'en est pas une.

**5.6.1 Orientation.** (1) Inclinaison = l'angle entre −3° et +3° (pas de 0,25°, puis 0,05° autour du
meilleur) qui maximise la variance du profil horizontal des points d'encre. (2) Page « de côté » si le
profil des colonnes est plus net que celui des lignes (somme des carrés du profil, chacun à sa meilleure
inclinaison, pour qu'un scan penché de 2 à 3° ne trompe pas) : essayer 90° et 270°. (3) 0° ou 180° :
pour chaque portée, comparer l'encre des 4 premiers interlignes de largeur (clé et armure) à celle des
4 derniers, dans la bande allant de 2 interlignes au-dessus à 2 interlignes au-dessous, sans les lignes
de portée ni les barres de mesure (encre sur toute la hauteur de la portée sans en dépasser : une
double barre de fin pèse plus qu'une clé de fa). La clé et l'armure se répètent à chaque ligne, les notes de
fin de ligne non : la ressemblance des débuts de portées entre eux est comparée à celle des fins
(`sens_des_debuts`, de −1 à 1, 0,7 au moins d'un côté). Un écart d'au moins 0,3 décide. Sinon rapport > 1,25, ou
clés de sol vues sur presque toutes les portées : 0° ; sinon le sens du texte du PDF ; sinon un écart d'au moins
0,2. Rapport < 0,8 : sans doute 180°, mais des clés de fa, légères, à côté de notes serrées en fin de ligne
donnent le même : c'est l'en-tête qui tranche ; il tranche aussi pour des portées de percussion, dont la clé ne
pèse rien. (4) Page indécise : OCR de la bande d'en-tête dans les deux sens ; garder le sens nettement le mieux lu
(note = lettres des mots d'allure normale lus nettement, à 0,88 au moins, × leur confiance ; au moins 6 et 1,8
fois la note de l'autre sens) : des notes ou un texte lus à l'envers donnent des débris, jamais des mots sûrs.
(5) Sinon (en-tête blanc ou illisible), le sens que donne l'encre des clés, puis la rotation de la page
précédente du même import ; sans Tesseract, l'encre des clés décide seule. Une page retournée après cette
lecture garde ses mesures, retournées elles aussi (le retrait du premier système compte dans le début d'une
partie). L'OSD de Tesseract ne sert qu'aux pages sans portée. La rotation ne se
déduit jamais du rapport largeur/hauteur (cartes « format marche », conducteurs en paysage).

**5.6.2 Zones et blocs.** Zone d'en-tête = bande au-dessus de la 1re portée, moins 0,5 interligne,
au plus 30 % de la page (20 % s'il n'y a aucune portée) ; zone de pied = bande sous la dernière portée ;
pages de conducteur : en plus, la marge gauche des systèmes. Une ligne est coupée en blocs aux grands
blancs (2,5 fois sa hauteur ; dans une ligne d'au moins 6 mots, un blanc 4 fois plus large que les autres
suffit), et, dans une ligne lue par OCR, là où la taille des lettres change d'au moins 1,4 fois à côté d'une
étiquette (« Bass in E♭ » et le titre lus d'une traite) : chaque bloc a alors sa taille et sa netteté. Lecture :
- **mentions légales** (licence, copyright, clé, commande d'œuvre, exemplaire accordé à quelqu'un, une copie
  et une interdiction dans la même ligne ; fr, en, de, it, es ; `credits.est_mention_legale`) : écartées
  d'abord, elles ne sont ni un titre, ni un nom ; « Edición exclusiva para… », « Exklusive Ausgabe für… » et leurs
  équivalents en sont. « Tout droit devant », « La commande de la reine » sont des
  titres : il faut une tournure de contrat ;
- **crédits** (`credits.lire_credit`, fr, en, de, it, es) : « Music by », « Paroles & Musique : »,
  « Arrgt : », « arr. for band by », « Ada Fontaine / Arrgt Jean Duroc »… donnent compositeur, parolier et
  arrangeur où qu'ils soient dans l'en-tête, avec le nom à la ligne suivante s'il le faut ; « Performed
  by », « From the motion picture » sont reconnus pour n'en faire ni un titre ni un nom. Une ligne qui
  commence par un rôle n'est jamais prise entière pour un nom. Ce qui précède le crédit dans le même bloc est
  lu à part (« Clarinette en Sib 1 (arr. J. Duroc) ») ;
- **titre** = bloc centré le plus haut en taille, qui n'est ni un crédit, ni une étiquette, ni un numéro
  (un bloc large de 40 % de la page et bien centré est « centré » même s'il commence près de la marge). Un
  crédit qui peut être un titre (« Selections from Harbour Story », « Musique du film Le Phare », « Music by
  Moonlight ») en est un s'il est écrit plus gros que tout le reste du centre. Une parenthèse n'est retirée du
  titre que si c'est un plan de grille (« (Plan : AABA) »). Un tempo, une nuance ou un changement d'allure
  (« Andante (♩ = 88) », « Faster », « rit. », même mal lus ; `titres.n_est_qu_un_tempo`) n'est jamais le titre,
  sauf tout en haut, plus gros que tout le reste (1,1 fois) et au-dessus d'un autre texte, l'auteur ou un
  sous-titre (« Misterioso », « Adagio ») : 0,85 au plus, sauf si le nom du fichier dit le même titre. Avec un
  métronome, c'est toujours un tempo ; « Valse », « Swing 42 » peuvent être un titre, un accord (« Gmaj7 ») jamais ;
- **nom d'une formation** de la base (`Ensemble`), imprimé ou tamponné, même mal lu
  (`credits.est_une_formation_connue`) : ni un titre ni un compositeur. Il faut tous ses mots propres (ceux qui ne
  sont ni « harmonie », ni « big band », ni « municipale »…), à 80 % chacun, dans l'ordre, sans mot étranger, avec un
  mot de formation ou un article : « Jean Duroc » n'est pas le « Big Band Duroc », « Lise Marchal » n'est pas le
  « Quintette Marchal ». Là où l'on cherche un compositeur, un tampon à moitié lu suffit aussi (même premier mot
  propre, même petit mot de liaison, 70 % du nom) ;
- **compositeur** sans crédit écrit = premier nom aligné à droite (dates ôtées ; « van der Linden »,
  « d'Arvor », « traditionnel » compris) ; jamais un numéro de voix, une section, un tempo, une formation, ni un
  nom de groupe (« Les… », « The… ») : mieux vaut un champ vide qu'un compositeur faux. Seule exception, un
  groupe sur une grille, des paroles, une tablature ou une lead sheet : c'est l'auteur du morceau. Lu par OCR,
  il lui faut une netteté d'au moins 0,70 ; au-dessous de 0,90, il est proposé avec 0,5 de confiance ;
- **instrument** = bloc aligné à gauche de l'en-tête (à défaut, du pied) ; deux blocs l'un sous l'autre et
  alignés à gauche n'en font qu'un si, réunis, ils se lisent comme une étiquette plus complète
  (« Saxophone » puis « baryton »). À place égale, l'étiquette qui porte un numéro l'emporte (« Percussion 1 »,
  et « Batterie » dessous) ; une étiquette entre parenthèses ou qui commence par « ou », « or » passe après les
  autres ; « 3 & 4 » écrit juste à côté d'elle est le pupitre ;
- **numéro de page** = nombre seul dans un coin ou centré, à moins de 5 % de la page du haut de l'en-tête
  (plus bas, c'est un numéro de mesure), ou n'importe où en pied. Sur une page de suite sans titre et en
  pied, « Clarinette 2 - 3 » est le pupitre 2, page 3, sauf si un autre numéro est lu ailleurs ; sans espace
  avant le tiret, « Cor en Fa 1-2 » est toujours un pupitre double.

OCR des bandes : `tesseract stdin stdout --psm 6 --dpi 300 tsv` (jamais `--psm 11`), langues
`fra+eng+deu+ita+spa` (celles qui sont installées) ; texte vertical ignoré. Un en-tête où une ligne
de texte a visiblement été sautée (au moins 5 signes alignés hors des mots lus) ou dont deux lignes
sont mêlées (des mots de deux lignes se recouvrent, ou plusieurs mots d'une ligne mal lue sont deux fois plus
hauts que les autres) est relu une fois avec `--psm 4`, et les deux lectures sont réunies ; toujours lire avec
`--psm 4` ferait reculer le jeu d'essai. Avant l'OCR, cadres et soulignés sont effacés (composantes
presque vides, traits horizontaux d'au moins 8 mm et côtés des cadres qu'ils forment), même collés
aux lettres. Un titre lu par OCR doit avoir une confiance d'au moins 0,75 (sinon, au-dessus d'un
conducteur, des nuances mal lues feraient un titre).

**5.6.3 Texte des PDF.** (1) Pour chaque caractère, lire police et taille (`FPDFText_GetFontInfo`,
`FPDFText_GetFontSize`, `get_charbox` de pypdfium2). (2) Police « musicale » si son nom contient (casse
indifférente) : emmentaler, bravura, leland, petaluma, maestro, opus, helsinki, reprise, inkpen,
norfolk, engraver, sebastian, gonville, november, sonata, petrucci, mscore, finale, smufl ; ses
caractères sont retirés. (3) Exception dans un bloc d'en-tête : un glyphe musical, U+0000, U+266D,
U+E260 ou U+F062 collé à un nom de note (B, E, A, D, G, Si, Mi, La, Ré, Sol, Do, Fa) devient « b » ;
U+266F et U+E262 deviennent « # ». (4) Retirer les caractères sous U+0020 et le reste de la zone
privée. (5) `qualite_texte_pdf` = part des caractères non blancs qui sont lettres, chiffres ou
ponctuation courante ; il faut aussi au moins un mot de 3 lettres ou plus du lexique dans l'en-tête.
(6) Qualité < 0,7 ou en-tête vide : OCR des bandes (`source_texte: "ocr"`), même si le PDF a du texte.
Les mentions légales ne comptent pas comme texte d'en-tête, ni les filigranes (point 9) : un scan dont le
seul texte est une licence passe à l'OCR. (7) Taille d'un caractère = taille de police × agrandissement de sa matrice
(`FPDFText_GetMatrix`) : certains logiciels écrivent tout en taille 1. (8) Un saut de ligne de PDFium ne
coupe un mot que s'il y a un écart d'au moins 0,12 cadratin (une capitale accentuée le déclenche au milieu
d'un mot). (9) Filigrane : avant de faire l'image à lire par OCR, les lignes de 8 points au plus qui
traversent la moitié de la page en haut, en bas ou dans une marge et dont le texte est une mention légale
(ou est illisible, avec 6,5 points au plus et 70 % de la page) sont retirées de la page ouverte en mémoire,
jamais du fichier. Sur un scan (une image couvre au moins 80 % de la page), tout texte est ajouté par-dessus :
une ligne de cette taille, longue d'un tiers de la page, est un filigrane quels que soient ses mots.

**5.6.4 Étiquettes** (`importation/etiquettes.py`, `lire_etiquette(texte) -> {instrument,
transposition, pupitre, cle, confiance, reste}`), dans cet ordre :
1. Normaliser (`contrats/normalisation.json` : minuscules, sans accents, ponctuation → espace, espaces
   réduites), bémols selon 5.6.3 ; « Si} / Sih / Si| / E> / B» » après un nom de note → « sib », « mib ».
2. Découper en jetons (espaces, `_`, `-`, ponctuation sauf le point d'abréviation) ; même traitement
   pour les noms de fichiers.
3. Chercher le plus long synonyme sur des groupes de 1 à 4 jetons (« cor anglais » avant « cor »,
   « saxophone alto » avant « alto », « contrebasse » avant « basse »). À défaut : un jeton collé par
   l'OCR (« HorninF1 ») est découpé en mots connus (un mot d'instrument, puis en/in, notes, pupitres),
   confiance × 0,9 ; sinon un mot à 86 % au moins (rapidfuzz) d'un synonyme d'un seul mot, confiance
   × 0,85. Avant cette recherche, un mot de la famille sax (« sax », « saxo », « saxofono »…) à côté
   d'un mot de tessiture (« bariton », « baritono », « bar. », « tenore »…), dans les deux ordres et
   même séparés par la tonalité ou le numéro, est remplacé par un seul jeton, le nom du saxophone : une règle du
   code, pas des synonymes, donc une base déjà en service en profite sans migration. Un mot du nom
   retenu (« baryton » dans « saxophone baryton ») ne compte jamais comme un second instrument.
4. Transposition : « in / en » + note (fr, en ; de avec B = sib, Es = mib, As = lab, Des = reb,
   H = si) ou note collée (Sib, Bb, Mib) ; « (C) », « Ut », « in C » → `ut`. Sinon
   `transposition_defaut`, confiance × 0,8 (× 0,95 pour un saxophone écrit avec sa tessiture : il n'existe
   que dans une tonalité, ce n'est pas une supposition ; « Alto » ou « Ténor » seuls gardent × 0,8, rien n'y
   dit « sax »). Le ♭ se perd souvent à l'OCR : « en Si », « in Bs » → `sib`, « Horn in E » (qui existe) reste en
   mi, tous × 0,7 ; « Tuba in B » × 0,85 (« E♭ » se lit aussi « B ») ; un saxophone dans une tonalité qu'il n'a
   pas (« Baritone Sax in B ») garde la sienne, × 0,7. « Fa » ou « Sol » à côté d'un instrument à clé de fa
   (« Trombone Fa », « Basson Sol »), sans « en » ni « in », dit sa clé et non sa tonalité (× 0,95 si c'est sa clé
   habituelle, × 0,75 sinon) ; « Cor Fa », « Flûte Sol », « Tuba en Fa » restent des tonalités.
5. Pupitre : chiffres arabes ou romains de 1 à 4 ; ordinaux 1st, 2nd, 3rd, 1., 1er, 1re, 2e, 2ème,
   prima ; combinaisons par &, +, /, -, et, and, und, normalisées en « 1 & 2 ». Ne sont pas des
   pupitres : un nombre entre parenthèses suivi de mots, ou un nombre seul en fin de ligne.
6. Clé : « T.C. », treble, « clé de sol » → `sol` ; « B.C. », bass clef, « clé de fa » → `fa` ; sinon
   trombone, euphonium ou tuba en Sib → `sol`, en Ut → `fa` ; sinon `cle_defaut`. Le découpage confronte cette
   clé à celle qui est dessinée (§5.6.5, point 11).
7. **Noms ambigus.** « Bass » avec une tonalité (« Bass in E♭ », « E♭ Bass ») est un tuba, jamais une guitare
   basse ; « Basse Si♭ » un euphonium ou, en clé de fa, un tuba (0,6 au plus) ; « Contrabass » l'emporte
   sur « Bass ». « basse », « baix », « bajo », « basso » après une clarinette, un trombone, un bugle ou un
   saxophone font partie du nom, mais pas devant une clé (« Trombone Bass clef ») ; après une virgule
   (« Trombone, Bass » : index à l'anglaise, ou deux instruments), × 0,75 de plus. Deux percussions différentes
   dans une étiquette → « Percussions » (sauf grosse caisse et cymbales, jouées ensemble, et une seconde
   entre parenthèses) ; « i » entre deux instruments veut dire « et » (catalan). Tous ces cas × 0,8. Deux lettres
   lues seules par OCR (« Ss », « As ») ne comptent que si le nom du fichier dit le même instrument.
Cas dans `importation/tests/donnees/etiquettes.json` (≥ 200 cas : fr, en, de, it, es, abréviations,
sorties OCR bruitées), à 100 %, sans Tesseract.

**5.6.5 Découpage.**
1. Une page sans portée n'est jamais un début de partie et n'est couverte par aucun segment `partie`
   (garde, liste d'instrumentation, blanche) ; son plus grand texte peut donner le titre. Mais une page de
   musique ne disparaît jamais sans signal : `musique_possible` en fait une partie (0,5 de confiance au
   plus) ; après une page de musique, une page ni blanche ni titrée, où presque rien n'est lu, est rattachée à la
   partie en cours ; un fichier où rien n'a été reconnu, sauf s'il est tout blanc, est proposé entier, en une
   partie (0,3 au plus).
2. Les pages dont la médiane de `portees_par_systeme` est ≥ 4 forment un seul segment `conducteur`
   (instrument null) ; les noms à gauche des systèmes n'y déclenchent aucune coupure. Seul un nouveau
   titre sur une page non numérotée (ou numérotée 1) de score ≥ 0,5 ouvre un autre conducteur. Si le nom du
   fichier annonce un conducteur (« - Conducteur », « Full Score », « Partitur », « Guion » ;
   `titres.nomme_un_conducteur`), il faut aussi un compositeur, ou la présentation d'une première page (point 3 ;
   0,85 au plus : un autre morceau, ou un mouvement du même), et une page sans titre ni étiquette où peu
   d'instruments jouent reste dedans (0,85 au plus).
3. `debut_probable` = somme de : retrait du 1er système sur les autres > 3 % de la largeur (0,35) ;
   `y_premiere` > médiane des pages + 0,04 (0,25) ; bloc titre présent (0,2) ; numéro imprimé absent
   ou égal à 1 (0,1) ; étiquette différente de la page précédente (0,3 × confiance) ; titre différent
   de la page précédente (0,3 ; 0,15 à quelques lettres près : pas de coupure, mais une confiance réduite ; 0
   s'ils ne diffèrent que par les espaces). Coupure si ≥ 0,5. Un en-tête courant (« Titre - Instrument[ -
   Éditeur - référence] » sur une seule ligne) donne le titre et l'étiquette ; « Clarinette en Sib - 2ème » est
   une étiquette entière, et un nom d'instrument sans tonalité ni pupitre reste au titre si une autre étiquette
   est écrite sur la page (« Danse provençale - Tambourin »). Avec un numéro de page à partir de 2, la page
   continue la partie précédente (score 0,2 au plus ; 0,4 si le titre n'est que voisin), sauf si son titre ou
   son étiquette est nettement autre : un carnet paginé d'un bout à l'autre a un morceau par page. Un titre qui
   est seul à annoncer un début (ni retrait, ni portée plus basse) ne suffit pas (0,45 au plus) si la page n'a ni
   étiquette ni crédit, ou si, sous la même étiquette, ce titre est déjà écrit dans l'en-tête de la page où la
   partie commence ou n'est qu'un sous-titre (entre guillemets, entre parenthèses, « From… »). Deux preuves lèvent
   ce plafond : un autre auteur (`titres.autre_auteur` : compositeur, à défaut arrangeur, écrit sur les deux pages
   et différent à 80 %), et, si le titre n'est pas déjà écrit, la **présentation d'une première page**
   (`titres.presentee_comme` : titre au moins 0,85 fois aussi haut que celui de la page où la partie commence, et
   musique qui commence aussi bas, à 0,025 près). Un recueil où l'instrument n'est écrit qu'à la première page est
   ainsi coupé à chaque morceau ; le titre d'un épisode, petit et sur une page pleine, ne coupe rien.
4. Si le PDF a des signets (`signets`), ils servent de première proposition de coupures et de titres.
5. Une page de suite sans étiquette reste dans le segment en cours. Coupent aussi : une page identique
   à la 1re page du segment (exemplaire en double) ; une étiquette nette (≥ 0,8) d'un autre instrument
   sur une page non numérotée ou numérotée 1. L'étiquette d'un segment est l'instrument qui pèse le
   plus sur ses pages (somme des confiances, 1re page comptée double), puis sa lecture la plus sûre ;
   un pupitre manquant est repris d'une autre page du même instrument (confiance ≥ 0,8).
6. Un changement de titre crée une nouvelle œuvre dans `oeuvres` (classeur scanné, recueil, Real Book) ;
   un titre déjà vu dans l'import rejoint son œuvre ; deux titres qui ne diffèrent que par un numéro (« n° 5 »
   et « n° 6 », « Menuet I » et « Menuet II ») ou une tonalité (« en la mineur », « en ré mineur ») sont deux
   œuvres, comme deux titres à quelques lettres près (ou l'un contenu dans l'autre) qui n'ont pas le même auteur.
7. Deux segments consécutifs de même étiquette, même nombre de pages et vignettes identiques (hachage
   perceptuel 64 bits, distance ≤ 5) : le second reçoit `copie_de`.
8. Confiance d'un segment = la plus faible de : lecture de l'étiquette, netteté du début, netteté de la
   fin. Début : changement de structure 1 ; signet 0,95 ; titre 0,95 (texte du PDF) ou 0,85 (OCR) ;
   copie 0,9 ; étiquette 0,75 ; score ≥ 0,8 → 1, ≥ 0,65 → 0,93, sinon 0,8. Fin : le début du segment
   suivant ; une page intérieure de score ≥ 0,35 → 0,7 au plus ; une autre étiquette sûre sur une page
   → 0,6 (0,85 si seul le pupitre manque d'un côté) ; deux parties sur une page → 0,5. Lecture :
   conducteur 0,95 ; grille et paroles 0,9 (0,8 par OCR) ; partie sans étiquette 0,3 (lead sheet,
   tablature 0,85) ; étiquette lue seulement sur une page de suite × 0,85. Titre d'œuvre : texte du PDF
   0,95, signet 0,85, OCR 0,8 (0,85 relu sur 2 pages, 0,9 sur 3), nom du fichier 0,4. Plafonds : 0,85 quand une
   règle a tranché entre deux indices ; 0,6 pour des portées d'une ou deux lignes. Compositeur : 0,8, ou 0,5 mal lu.
9. **Deux parties sur une page** (deux demi-pages, chacune avec son en-tête) : un grand blanc entre
   deux portées (1,6 fois l'écart médian), entre 30 % et 70 % de la page, est lu comme un en-tête (sur
   15 % de la page au plus, juste au-dessus de la portée) ; avec un titre et une étiquette nette d'une
   autre partie, il donne `seconde_partie` ; pas « TRIO » suivi d'une réplique (« Cornet solo », ou un nom
   d'instrument écrit bien plus petit que l'étiquette du haut). Une page n'est toujours que dans un seul segment
   (`verifier_proposition`) : celui de la partie que nomme le fichier, sinon celle du haut, avec 0,5 de
   confiance au plus. Signalé sur la vignette (« Deux parties ? ») et dans `voir_import`.
10. **Nom du fichier** (`titres.py`) : `lire_nom_de_fichier` y sépare le titre de l'étiquette (la plus
    longue suite de mots qui se lit comme un instrument sans rien de trop, à une extrémité de
    préférence ; un instrument lié à la phrase, « Concerto pour trompette », reste au titre ; « (2) »,
    « - Copie » et un numéro d'ordre sont ignorés, jamais pris pour un pupitre). C'est un appui, pas
    une preuve. Un seul mot d'instrument, sans tonalité ni vraie séparation (« Jingle Bells », « Ma vieille
    guitare »), peut être au titre : le titre proposé garde le nom entier, et le mot ne contredit rien tant que
    le titre lu sur la page ne dit pas le contraire :
    - il complète une étiquette ou un titre qui n'ont pas été lus, et remet les espaces d'un titre dont
      les lettres sont exactement les mêmes (« Ph are ») ; il ne corrige jamais une lettre ;
    - `titre_confirme` : s'il dit la même chose que la page, il fait préférer la ligne de l'en-tête qui est ce
      titre à un sous-titre, un tempo ou rien (0,85 au plus). Pour un en-tête lu par OCR seulement (le texte d'un
      PDF n'a pas de débris), il enlève aussi les débris lus devant le titre (« R. V. HARBOUR SONG ») et rend un
      début perdu (« ARBOUR SONG »). « Old Harbour Song » reste, comme « Oh Bright Harbour » (un vrai mot court,
      écrit comme le reste du titre) et « Our Harbour » à côté de « Your Harbour » ;
    - pour un fichier d'une seule partie, il tranche entre deux étiquettes lues sur la page, et remplace une
      étiquette lue à 0,7 ou moins quand la sienne est nettement plus sûre ; la tonalité et la clé qu'il écrit
      passent avant celles que la page laisse deviner, jamais avant celles qu'elle écrit ; « Bugle | » est
      « Bugle 1 » s'il le dit (0,85) ;
    - pour un fichier d'une seule œuvre, il plafonne la confiance quand il contredit la page : autre
      instrument, ou titre du fichier trouvé sur une autre ligne de l'en-tête → 0,6 ; titre à quelques
      lettres près, tout autre titre à côté d'une étiquette d'instrument, autre pupitre ou autre
      tonalité → 0,85. Un nom qui ne dit rien (« scan001 », « Repertoire 2031 ») ne change rien.
11. **Clé et transposition d'une partie** (`_regler_tonalite_et_cle`) : la clé dessinée d'abord (au moins 80 %
    des portées en clé de sol → `sol` ; pour un instrument grave, 20 % au plus → `fa`), puis celle qui est écrite
    sur la page, puis celle du nom du fichier, puis la valeur par défaut ; pour un cuivre grave sans tonalité
    écrite, la clé de sol donne Si♭. Deux indices qui se contredisent : 0,85 au plus. Des clés mêlées sont
    normales pour un clavier, une harpe ou un chœur (deux portées par système), un alto, un violoncelle, un
    basson : elles ne mettent rien en doute. Des portées d'une ou deux lignes → `percussion`. « Solo Part in B♭ » : transposition connue, instrument à choisir.

**5.6.6 Type de page.** Un jeton est un accord s'il correspond, casse comprise, à
`^(?:[A-G]|Do|Ré|Re|Mi|Fa|Sol|La|Si)(?:#|b|♯|♭)?(?:m|min|maj|M|dim|aug|°|ø|Δ|\+|-|sus|add|alt)?\d{0,2}(?:\(?(?:[#b♯♭+-]?\d{1,2}|sus[24]?|add\d+)\)?)*(?:/(?:[A-G]|Do|Ré|Re|Mi|Fa|Sol|La|Si)(?:#|b|♯|♭)?)?$`.
Une ligne est une « ligne d'accords » si elle a au moins 2 jetons dont au moins 60 % d'accords, ou au
moins 3 barres `|` avec des accords entre elles ; `accords` = lignes d'accords / lignes de texte. Type :
aucune portée et accords ≥ 0,3 → `grille` ; de même sur des filets pris pour des portées d'une ou deux lignes, où
deux accords complets différents (« Am7 », « D7 »), lus un par un, suffisent aussi ; aucune portée,
accords < 0,1 et au moins 5 lignes de texte → `paroles` ; jeton « TAB », plus de la moitié des portées à 6 ou 4 lignes nettement plus espacées que des
portées de 5, ou une portée et sa tablature l'une sous l'autre → `tablature` (une ligne de trop mesurée sur
quelques portées n'en est pas une) ; au moins 4 portées par système → `conducteur` ; portées de 5 lignes, une
portée par système et des accords au-dessus → `lead_sheet` ; sinon `partie`. Des lettres seules dans l'ordre
(« A », « B », « C ») sont des repères de répétition, pas des accords : il faut un accord complet (« Am7 »,
« F# »), des lettres qui se suivent comme des accords (« C F G C ») ou la même au moins trois fois (« A A A »),
et une ligne d'OCR lue à 0,6 au moins (des têtes de notes, au ras d'une portée, se lisent parfois comme des
lettres).

**5.6.7 Rognage automatique.** Retirer les composantes connexes qui touchent le bord (bords de scan,
ombres ; `scipy.ndimage.label`), celles de moins de 3 × 3 px, et les taches à peu près rondes de 4 à
8 mm situées à moins de 15 % d'un bord (perforations) ; boîte englobante du reste, plus une marge de
2 % de chaque côté, convertie dans le repère du §5.5 ; `null` si la boîte couvre moins de 30 % de la
largeur ou de la hauteur, ou plus de 97 % des deux.

**5.6.8 Page double.** `page_double` vrai si la page est en paysage et si les lignes de portée sont
coupées par une bande blanche verticale entre 40 % et 60 % de la largeur sur toute leur hauteur.
Les portées sont mesurées et l'en-tête est lu sur chaque moitié, chacune ayant sa hauteur d'en-tête (la moitié
gauche donne la lecture, la droite complète ce qui manque). Si la moitié droite porte l'étiquette nette (0,6 au
moins) d'une autre partie, un autre instrument ou un autre pupitre, elle devient `seconde_partie` (point 9 du
§5.6.5) : la page est signalée, avec 0,5 de confiance au plus.

**Couper les feuilles doubles en deux** (`importation/decoupe.py`, `importation/pages_doubles.py`) : une feuille
A3 où deux pages sont côte à côte devient deux pages A4 (fabrication du PDF : §3.5 ; `decoupe` : §5.3).

- *Où couper.* La feuille est rendue dans son sens de lecture (`/Rotate`, puis rotation d'affichage), sans son bruit
  (taches de 5 px au plus). L'abscisse est le centre de la bande blanche verticale la plus large entre 40 % et
  60 % de la largeur. Une bande qui atteint le bord de cette zone (une moitié blanche, une marge large) n'a pas de
  vrai centre : le milieu de la feuille, à 1 % au moins de ce qui est imprimé. Aucune bande sur la feuille telle
  quelle : elle est peut-être posée de travers ; la bande est cherchée sur l'image redressée (`analyse.inclinaison`),
  puis la coupe se fait au plus blanc près de là, si elle passe sous 1 % d'encre au plus. Rien de tout cela, ou une
  ligne qui passe d'un côté à l'autre de la coupe, même penchée : ce n'est pas une feuille double, elle reste entière.
  Dans le doute, elle reste entière aussi.
- *Quelles pages.* La moitié gauche puis la droite, dans l'ordre de lecture. Une moitié blanche n'est pas montrée,
  sauf si quelqu'un a écrit dessus. Blanche : moins de 100 px d'encre à 150 ppp, sans compter les marges, où les
  scans ont leurs traces jaunes, leur liseré noir et leur texte minuscule (2 % en tête, 3 % au pied et sur les
  côtés). Un seul mot (« TACET », « Fine », « V.S. ») suffit donc à garder la page. Le nombre de moitiés non gardées
  est dit : résultat de la tâche, message de l'import validé, historique. `rotation`,
  `rognage_auto` et `coupure_auto` sont recalculés pour chaque moitié. La boîte passe en CropBox par
  `bibliotheque/geometrie.py`.
- *Quelles feuilles.* Seulement en paysage dans leur sens de lecture, et du même format (à 3 % près) qu'une feuille
  reconnue double : la première feuille, dont la moitié gauche est blanche, n'est pas reconnue mais suit les
  autres ; un petit format en paysage d'une seule page (carnet de défilé) n'est jamais coupé. Sans aucune feuille
  reconnue, il faut que quelqu'un le demande pour cette partie : toutes ses feuilles en paysage sont alors étudiées.
  Le connecteur note les parties nommées une à une (`nommees` dans les paramètres de la tâche) : chacune suit cette
  règle, même si une autre a une feuille reconnue. Une partie laissée entière l'est avec sa raison dans le résultat.
- *Sens relu.* Une feuille que l'analyse avait tournée est relue avec l'analyse d'aujourd'hui avant d'être coupée
  (`services.sens_relu`) : à l'envers, la page 2 passerait devant la page 1. Une rotation choisie par quelqu'un
  est gardée.
- *À l'import* : `couper` dans le segment (§5.2), appliqué par `services.valider`. Une partition reçue sur une
  tablette (`uuid_partie`) est d'abord rangée entière, car ses annotations en suspens visent les feuilles, puis
  coupée par la tâche.
- *Partie déjà rangée* : tâche `couper_pages_doubles` (`pages_doubles.demander(oeuvre, parties, *, par, via)`, une
  seule à la fois pour les mêmes parties). Elle crée une nouvelle version par `parties.remplacer_partie(…,
  coupee=True)`, avec l'ordre de lecture, les réglages et les annotations transposés (§4.1) ; l'ancienne va dans
  « Anciennes versions ». Relancée après un arrêt : une partie déjà coupée n'est pas refaite, les annotations qui
  manquent sont recopiées. Partie à la corbeille, remplacée ou PDF absent entre-temps : notée dans le résultat, sans
  arrêter les autres ; disque plein : la tâche échoue avec un message clair et sera réessayée.
- *Ce qui est proposé* (`pages_doubles.a_couper(oeuvre)`) : les parties actuelles où l'analyse gardée dans l'import
  a vu une feuille double, et celles de la même œuvre qui ont une feuille en paysage de ce format. Une œuvre sans
  feuille reconnue ne montre rien et ne coûte qu'une requête ; aucun PDF n'est ouvert.
- *Revenir* (`pages_doubles.revenir(partie, *, par, via)`) : la version d'avant redevient l'actuelle, la version
  coupée va à la corbeille avec les annotations écrites dessus depuis. Une partie coupée dès l'import n'a pas de
  version d'avant : la réimporter depuis `Originaux/`, case décochée.

**5.6.9 Exécution.** `tesseract` en sous-processus, `OMP_THREAD_LIMIT=1`, `nice 10`, au plus 30 s par
appel (au-delà, `source_texte: "aucun"`), une seule analyse à la fois. Les bandes de plusieurs pages
partent ensemble en TIFF multipage (8 pages ou 6 millions de pixels par appel) ; si un appel groupé
échoue, ses bandes sont relues une par une.
L'import apparaît dès sa création dans la liste avec l'état « analyse en cours ».

## 6. API v1 des tablettes (`/api/v1/…`, application `synchro`)

### 6.1 Points d'accès

Authentification : en-tête `Authorization: Bearer <jeton d'appareil>` (sauf `appairage` et
`identite`), par le décorateur `@jeton_appareil` qui remplit `request.appareil` ; la session est
ignorée ; vues `csrf_exempt`. Réponses JSON UTF-8 avec `Cache-Control: no-store`. Erreurs :
`{"erreur": "<code>", "message": "<phrase en français>", "detail": "<n° court>"}`, codes de la liste
fermée `contrats/erreurs.json` (§15). Un 401 `jeton_invalide` ne fait jamais rien effacer sur la
tablette (§12.3).

Précisions (module `synchro` : `authentification.py`, `erreurs.py`, `vues_api.py`) :
- Une requête mal formée n'a pas de code dans la liste fermée : réponse `{"message", "detail"}` sans
  `erreur` (comme les réponses JSON de l'import, §8.2) — 400 (corps illisible, champ manquant,
  paramètre qui n'est pas un entier positif, défi mal formé), 404 (`identite` d'un appareil inconnu,
  page de miniature hors du PDF, adresse inconnue sous `/api/v1/`), 405 (avec `Allow`), 500 (erreur
  imprévue ; la cause et le numéro de détail vont au journal du conteneur, jamais dans la réponse).
  L'appli n'a rien à décider sur ces cas : c'est un défaut de l'appli ou de la requête.
- Base occupée (SQLite verrouillé au-delà de l'attente) : 503 `serveur_occupe`, `Retry-After: 5`.
- `HEAD` est accepté partout où `GET` l'est.
- En-tête facultatif `X-Version-App: <versionCode>` sur chaque requête authentifiée : met à jour
  `Appareil.version_app` (§6.7). `Appareil.vu_le` est réécrit au plus toutes les 5 minutes.
- Le jeton, l'en-tête `Authorization` et les codes d'appairage n'apparaissent jamais dans le journal.

| Méthode et chemin | Rôle |
| --- | --- |
| `POST /api/v1/appairage` | Corps `{"code", "nom", "modele", "version_app"}` (16 Ko au plus) → 201 `{"jeton", "appareil": {"uuid", "nom", "perimetre"}, "utilisateur": {"uuid", "nom_affiche"}, "adresses": [...], "epoque", "revision_restauration"}` (§6.6). Nom vide : « Tablette de <nom affiché> » ; nom, modèle et version coupés à 100, 200 et 50 caractères. « code » : 8 caractères (code de la maison) ou 16 (code à distance). Refus : 403 `appairage_hors_maison` (8 caractères, demande qui ne vient pas directement du réseau de la maison) et 403 `appairage_sans_https` (16 caractères, demande qui n'arrive pas en https), vérifiés avant tout le reste : le code n'est pas consommé et aucun essai n'est compté (§6.6) ; 422 `code_invalide` (mal formé ou inconnu), 422 `code_expire` (déjà utilisé, plus de 10 minutes, annulé, ou compte désactivé), 429 `trop_d_essais` avec `Retry-After`. |
| `POST /api/v1/identite` | Sans jeton : `{"appareil": "<uuid>", "defi": "<32 octets base64>"}` → `{"preuve": HMAC-SHA256(clé = jeton_empreinte en hexadécimal, message = les 32 octets du défi décodé), en hexadécimal minuscule}` ; 404 si l'appareil est inconnu ou révoqué, ou si la demande ne vient pas directement du réseau de la maison (à travers le proxy de DSM) ; défi mal formé : 400 (§6.6, `bibliotheque/appairage.py`). |
| `GET /api/v1/moi` | `{"utilisateur", "appareil", "serveur": {"version", "revision", "seuil", "epoque", "revision_restauration", "version_app_minimale"}, "adresses"}` ; la tablette remplace sa liste d'adresses à chaque appel. |
| `PATCH /api/v1/moi` | `{"nom"?, "perimetre"?, "inclure_autre_compte"?, "version_app"?, "etat"?}` ; `etat` = `{"setlists": [{"uuid", "manquants": n}], "fichiers_manquants", "place_libre", "en_attente", "rejets"}`, calculé par la tablette après chaque synchro, stocké dans `Appareil.etat` (64 Ko au plus) ; l'envoi de `etat` termine une synchro réussie : `derniere_synchro_reussie` prend l'heure du serveur. Tout est vérifié avant d'écrire (un champ faux : 400, rien n'est écrit) ; clés inconnues ignorées ; un changement de nom, de périmètre ou de `inclure_autre_compte` est tracé (`modifier`, via `tablette`). Réponse : celle de `GET /moi`. |
| `GET /api/v1/synchro?depuis=N&limite=L[&complet=1]` | Tirage (§6.2) ; `depuis` et `limite` entiers positifs (sinon 400). La révision rendue est notée dans `Appareil.revision_vue` (sauf réinitialisation). |
| `POST /api/v1/synchro` | Envoi des changements de la tablette (§6.4) : `{"horloge_envoi", "changements": [...]}` ; corps au-delà de 1 Mo ou plus de 200 changements → 413 `requete_trop_grosse`. |
| `GET /api/v1/fichiers/<sha256>` | Le PDF (voir ci-dessous). |
| `GET /api/v1/fichiers/<sha256>/pages/<n>.jpg?largeur=L` | Miniature d'une page (`n` à partir de 0), L ∈ {200, 400, 800, 1600}, 400 par défaut (cache serveur). `ETag: "<sha256>-<n>-<L>"`, `Cache-Control: private, max-age=604800`, 304 sur `If-None-Match`. Largeur refusée : 400 ; page hors du PDF : 404 sans code ; empreinte inconnue : 404 `fichier_introuvable` ; PDF absent ou illisible : 503 `fichier_indisponible` et une tâche `verification`. |
| `GET /api/v1/fichiers/<sha256>/pages/<n>.jpg?cadre=titre[&rotation=R][&zone=A-B]` | Miniature « titre » : le haut de la page, du titre aux premières portées, sur toute sa largeur imprimée (voir ci-dessous) ; JPEG de 560 × 728 (10:13) en niveaux de gris, à montrer en « couvrir, aligné en haut ». R ∈ {0, 90, 180, 270}, la `rotation` de la page (§5.3) ; A-B : la partie de la page à montrer, en millièmes de sa largeur une fois à l'endroit (au moins 100, depuis l'un des bords, de dix en dix : le cache reste borné). `ETag: "<sha256>-<n>-titre[-r90][-z0-510]"` ; mêmes droits, cache et erreurs que la page entière ; `cadre`, `rotation` ou `zone` illisible : 400. Un serveur plus ancien ignore `cadre` et répond la page entière. |
| `POST /api/v1/imports` | Multipart, **un fichier par requête** : `fichier`, `uuid` (uuid de l'Import, tiré par la tablette), `uuid_partie` (facultatif), `nom` → 201 `{"import": {"uuid", "etat", "nom"}}` ; si cet uuid existe déjà : 200 avec l'import existant, sans nouvelle copie. Appelle `importation.services.recevoir` (source `appli`). Taille annoncée au-delà de `PARTITIONS_TAILLE_MAX_FICHIER` + 1 Mo : 413 `fichier_trop_gros` avant lecture ; `uuid` pris par l'autre compte : 400 ; refus de l'import repris tels quels (413 `fichier_trop_gros`, 415, 400). |
| `GET /api/v1/imports?uuids=a,b,…` | `{"imports": [{"uuid", "etat", "oeuvres", "parties", "doublon_parties"}]}`, seulement les imports de cet utilisateur, dans l'ordre demandé (uuids mal écrits ou inconnus ignorés ; plus de 200 : 413 `requete_trop_grosse`). `doublon_parties` : les parties actives qui ont déjà ce fichier (`importation.services.parties_du_doublon`) : celles du `Fichier` (`doublon_de`) ou, cas habituel, celles de l'import qui l'avait déjà reçu (`doublon_import`), chacune remplacée par sa version courante (`remplacee_par`) ; une partie à la corbeille n'y figure pas. |
| `GET /api/v1/application` | `{"version_code", "version_nom", "sha256", "taille"}`, lu dans `/app/apk/version.json` ; 404 `fichier_introuvable` si pas d'APK ou description incomplète. Dossier : réglage ou variable `PARTITIONS_APK`, sinon `<BASE_DIR>/apk` (`/app/apk` dans l'image). |
| `GET /api/v1/application/partitions.apk` | L'APK (`/app/apk/partitions.apk`), `Range` accepté, `ETag` = son SHA-256 annoncé, `Content-Disposition: attachment`. |
| `POST /api/v1/journal` | `{"evenements": [{"quand", "niveau", "message", "details"}]}`, au plus 500 événements (sinon 413 `requete_trop_grosse`) → `{"enregistres": n, "ignores": n}`. `niveau` ∈ `debug`, `info`, `attention`, `erreur` (sinon `info`) ; `message` coupé à 2 000 caractères ; `details` au-delà de 8 Ko remplacés par `{"tronque", "taille", "debut"}` ; `quand` illisible : heure de réception ; au plus 5 000 événements par appareil sur 24 h (les suivants sont ignorés et comptés). |

**Miniature « titre »** (`bibliotheque/cadrage.py`, fonction pure `image_titre(image)`). Une page entière réduite à
118 × 94 est un gris uniforme ; le haut de la page, sans ses marges, se reconnaît. La page est rendue (905 px de petit
côté), tournée, limitée à `zone`, puis :
- **Cadrée sur toute sa largeur imprimée** : portées, titre, instrument et compositeur, avec la même petite marge à gauche,
  à droite et en haut (2,6 % du cadre). Le haut est celui du premier texte utile, jamais entamé : le titre (la plus grande
  ligne au-dessus de la première portée, plutôt au centre) ou le texte juste au-dessus de lui (« Music by… »).
- **Débarrassée des mentions de licence** : les petites lettres rouges, partout sur la page ; les petites lettres isolées loin
  au-dessus du titre ou dans une marge, laissées hors du cadre. Retirées de la miniature, jamais du PDF. Un titre ou un
  tampon en couleur reste, en gris. Une mention noire imprimée sous la dernière portée reste.
- **Blanchie** : le papier, mesuré autour de chaque point, devient blanc (scan gris, papier jauni, photo ombrée). Les traits
  sont foncés d'autant plus qu'ils sont pâles (2,2 fois au plus) : sinon les portées fines disparaissent à 118 px de large.
  L'image est en niveaux de gris, déjà contrastée : **ne pas y ajouter de filtre de contraste**, qui effacerait les traits
  fins ; la nuit, une simple inversion.
- Le bord d'une feuille scannée et l'ombre du capot ne comptent pas. Page sans portée (paroles, grille, page de garde) :
  toute la largeur imprimée. Feuille double pas encore coupée : la page qui porte le titre, à gauche ou à droite. Page trop
  courte : du blanc dessous.
- Le cadrage ne lève jamais d'exception : sans titre reconnu, c'est le haut de la page.
- **Quelle page** : la première que montre la partie (`ordre_lecture[0]`, sinon 0), avec la `rotation` de
  `Partie.pages` (`miniatures.premiere_page`). **`decoupe` ne donne pas de `zone`** : la page d'une feuille coupée par le
  NAS ne montre déjà que sa moitié (CropBox, §5.6.8) ; la couper encore n'en garderait qu'un quart.
- Comptez 60 ms de cadrage en plus du rendu (plusieurs fois plus sur le NAS) ; ensuite, le cache. Le worker les fabrique
  d'avance (tâche `miniatures`, §10.1) ; l'app garde la main à la demande. Changer l'algorithme demande de changer le nom dans
  `miniatures.nom_titre` (il est aussi l'ETag) : sinon les appareils gardent les anciennes images.

**Service des fichiers** (`synchro/fichiers.py`, écrit à la main : Django ne gère pas `Range`). C'est
le **seul** service des fichiers : l'API v1 l'appelle après le contrôle du jeton, le lecteur web
(`/fichiers/`, §8.4) après celui de la session ; les erreurs JSON de la liste fermée viennent de
`synchro/erreurs.py` (`reponse_erreur(code, cause=…, entetes=…)`, `erreurs_contrat()` pour afficher les
messages) pour les deux. Réponse avec `Accept-Ranges: bytes`, `ETag: "<sha256>"`, `Content-Length`,
`Cache-Control: private, no-cache` (le navigateur revalide : 304). Une seule plage `bytes=a-`,
`bytes=a-b` ou `bytes=-n` (les n derniers octets ; espaces tolérés) → 206 avec
`Content-Range: bytes a-b/taille` ; plage invalide → 416 avec `Content-Range: bytes */taille` ;
`If-Range` différent de l'ETag → 200 complet ; plusieurs plages ou une autre unité : en-tête ignoré
(200 complet, permis par la RFC 9110) ; `If-None-Match` égal à l'ETag (ou `*`) → 304 ; empreinte en
majuscules acceptée (le lecteur web), empreinte mal formée → 404 `fichier_introuvable`. Fonctions :
`servir_fichier(request, sha256)`, `servir_miniature(request, sha256, page)`, et le cœur
`servir(request, flux, taille, etag, type_contenu)` (aussi pour l'APK) ; `ouvrir_fichier(sha256)` lève
`FichierIntrouvable`, `FichierIndisponible` ou `FichierAltere`, que `reponse_probleme_fichier(erreur)`
traduit. Un PDF qu'aucune partie visible du compte ne porte (§4.7) → 404 `fichier_introuvable`, comme une
empreinte inconnue. Le serveur lit
`Fichier.chemin` puis ouvre ; sur `FileNotFoundError`, il relit la ligne et réessaie une fois ; si le
fichier reste introuvable alors que la ligne existe → 503 `fichier_indisponible` avec
`Retry-After: 300` et une tâche `verification` ; 404 seulement si aucun `Fichier` n'a cette empreinte.
Si `os.stat` donne une taille ou une date différentes de celles mémorisées, l'empreinte est recalculée ;
si elle diffère → 409 `fichier_altere`, inscrit dans l'historique et au tableau de bord
(`Fichier.etat` = `altere`, une seule ligne `fichier_altere`, comme la vérification quotidienne) ; la
première fois, une tâche `verification` est planifiée : elle cherche le bon PDF ailleurs (§10.4) ; si
elle est identique (copie, restauration), la taille et la date mémorisées sont mises à jour (et un
fichier marqué `manquant` ou `altere` redevient `ok`, ligne `fichier_retabli`). Aucune lecture de
fichier dans une transaction. Le service n'écrit jamais dans la bibliothèque.

### 6.2 Tirage (`GET /api/v1/synchro`)

```json
{
  "revision": 1250,              // prochain « depuis » à utiliser
  "revision_serveur": 1400,      // pour afficher la progression seulement
  "seuil": 900,                  // Reglage plus_ancienne_revision_conservee
  "epoque": "<uuid>",            // §6.5
  "revision_restauration": 1180, // §6.5 (0 : jamais de restauration)
  "encore": true,
  "reinitialiser": false,        // avec "motif": "droits" si ce que le compte peut voir a changé (§6.3)
  "objets": [
    {"type": "oeuvre", "uuid": "…", "revision": 1201, "supprime": false,
     "modifie_le_contenu": "2026-12-21T19:15:03Z", "donnees": { … }}
  ]
}
```

Types et `donnees` (les références sont des **uuid** ; un utilisateur est désigné par l'uuid de son
`Profil`) :

| `type` | `donnees` |
| --- | --- |
| `utilisateur` | `nom_affiche`, `couleur` (uuid = uuid du `Profil`) |
| `instrument` | `nom`, `famille`, `groupe`, `transposition_defaut`, `cle_defaut`, `synonymes`, `ordre`, `actif` |
| `ensemble` | `nom`, `type`, `couleur`, `description`, `archive` |
| `pupitre` | `ensemble`, `utilisateur`, `instrument`, `transposition`, `cle`, `pupitre`, `principal` |
| `oeuvre` | tous les champs de §4.1 sauf `titre_tri` |
| `repertoire` | `ensemble`, `oeuvre`, `statut` |
| `partie` | `oeuvre`, `type`, `instrument`, `transposition`, `cle`, `pupitre`, `tonalite`, `libelle`, `ordre`, `pages`, `ordre_lecture`, `rognage_independant`, `remplacee_par`, `notes`, `fichier`: `{"sha256", "taille", "nb_pages"}` |
| `choix_partie` | `utilisateur`, `oeuvre`, `ensemble`, `partie` |
| `lecture` | `utilisateur`, `partie`, `derniere_position`, `minutage` |
| `setlist` | `titre`, `ensemble`, `type`, `date` (AAAA-MM-JJ), `heure` (HH:MM), `lieu`, `notes`, `elements` (setlist d'un autre : une partition reçue que le compte ne voit pas s'y intitule « Pas dans vos groupes », §4.7), `proprietaire`, et `deposee_par` tant que la setlist attend d'être confirmée (absent sinon ; une appli qui ne le connaît pas le garde et le renvoie sans s'en servir) |
| `annotation` | `utilisateur`, `partie`, `page`, `type`, `donnees`, `cree_le_client` |
| `favori` | `utilisateur`, `oeuvre` |
| `morceau_archive` | `utilisateur`, `ensemble`, `oeuvre` (une appli d'avant ce type l'ignore, §6.7) |

Un objet supprimé est envoyé avec `"supprime": true` et ses `donnees`.

Une setlist à confirmer (`deposee_par`, §4.7) part vers son propriétaire et les administrateurs avec un
`modifie_le_contenu` plus ancien d'**une milliseconde** que sur le NAS. Leur tablette, qui a la même version à la même date,
la trouve alors plus récente que celle du NAS et la rend (§12.3 règle 8 b), ce qui la confirme : les applis déjà installées
n'ont rien à changer.

**Seulement ce que voit le compte du jeton** (`droits.Regard(compte, tablette=True)`, §4.7). Un objet à la corbeille
qu'il ne voit pas, ou plus, part en **pierre tombale nue** (`"supprime": true`, `"donnees": {}`, sans date) : la
tablette retire sa copie si elle en a une, sinon elle n'en fait rien. Jamais les annotations, favoris, choix,
lectures et archivages hors du cercle, même ainsi. `seuil` est le plus grand du seuil de la corbeille et de
`EtatCompte.revision_droits` : ouvrir ou fermer une formation, changer le partage ou le rôle le relève, et les
tablettes du compte refont un tirage complet, qui retire ce qui n'est plus à elles et apporte le reste.

**Algorithme imposé** (`bibliotheque/echanges.py`, `tirer(depuis, limite, complet, *, compte, deja_vu)`) :
1. Si `complet` est faux et (`0 < depuis < seuil` ou `depuis > Compteur.valeur`) : répondre
   `reinitialiser: true`, `objets: []`, avec `"motif": "droits"` si `depuis < revision_droits`. Le même motif
   accompagne la première page d'un tirage complet demandé pour une autre raison, si la dernière révision donnée à
   cette tablette (`deja_vu` : `Appareil.revision_vue`) est d'avant ce changement.
2. Lire d'abord `plafond = Compteur.valeur`.
3. Pour chaque type, parmi ce que voit le compte : `filter(revision__gt=depuis, revision__lte=plafond).order_by("revision")[:limite + 1]`
   (en mode `complet`, la **première page** (`depuis=0`) ne prend que les objets non supprimés ; les
   pages suivantes prennent aussi les pierres tombales, car une réinitialisation interrompue (entrée en
   scène, NAS éteint) reprend parfois des heures après : un objet livré par une page déjà tirée puis mis
   à la corbeille avant la reprise doit arriver comme pierre tombale, sinon la tablette le garderait
   pour toujours. Scénario `suppression_pendant_une_reinitialisation_interrompue`).
4. Fusionner, trier par révision, garder les `limite` premiers (`limite` ≤ 1000, défaut 500), et
   cesser d'en ajouter avant qu'un objet fasse dépasser 2 Mo à la réponse (le premier objet passe
   toujours, même plus gros). Une réponse `reinitialiser: true` a `revision: 0`.
5. Si des objets ont été écartés à l'étape 4 : `encore = true`, `revision` = révision du dernier objet
   gardé. Sinon : `encore = false`, `revision = plafond`.
6. Relire le seuil **après** les requêtes de l'étape 3 : le worker a pu vider la corbeille entre-temps
   (plafond, seuil et requêtes sont des lectures séparées) et effacer des pierres tombales que la
   tablette n'avait pas vues. La réponse donne toujours ce nouveau seuil. Hors mode complet, si
   `0 < depuis < nouveau seuil`, répondre `reinitialiser: true` (comme à l'étape 1) au lieu de la
   page ; en mode complet, la page est gardée et la tablette, voyant le seuil changer, recommence à 0
   (§6.3 étape 4). Pas de transaction de lecture autour du tirage : avec `transaction_mode`
   IMMEDIATE, elle bloquerait le worker.

Pourquoi c'est sûr : la révision et la ligne sont écrites dans la même transaction (§4.0.1), donc toute
révision ≤ compteur lu est déjà visible ; un objet modifié pendant le tirage reviendra plus loin avec sa
nouvelle révision. Le tirage n'est **jamais** filtré par périmètre : le périmètre
(§7.3) choisit seulement les PDF à télécharger. La tablette prend toujours `revision` comme prochain
`depuis`, jamais `revision_serveur`. Cas de test dans `contrats/synchro/` : 600 annotations puis
100 œuvres, `limite=500` : les 700 objets arrivent.

### 6.3 Pierres tombales et réinitialisation

Le seuil (`Reglage("plus_ancienne_revision_conservee")`) ne diminue jamais et s'écrit dans la même
transaction que l'effacement (§4.0.5). Quand la tablette reçoit `reinitialiser: true` (même époque) :
1. Elle passe en **mode complet**, mémorisé dans sa base : `reinit_en_cours = true`, table `vus` vidée,
   puis `GET /api/v1/synchro?depuis=0&complet=1`, page après page. En mode complet, le serveur ne
   répond jamais `reinitialiser`.
2. Chaque uuid reçu entre dans `vus`, dans la même transaction Room que la page. Après une coupure, la
   reprise se fait au dernier `revision` reçu, sans vider `vus`. Les pages de la reprise peuvent
   contenir des pierres tombales (§6.2 étape 3) : elles sont prises comme dans un tirage normal (objet
   retiré, sauf changement en attente d'envoi, qui part ensuite comme modification).
3. Seulement quand `encore = false` : elle supprime les objets locaux absents de `vus`, **sauf** ceux qui
   ont un changement en attente d'envoi, puis met `reinit_en_cours = false`.
   Un objet absent qui attend d'être envoyé perd sa base (il partira comme création) seulement si la
   tablette sait créer son type (annotation, favori, choix, lecture, morceau archivé, setlist) ; une fiche
   (partie, œuvre…) garde la sienne et part comme modification, que le NAS accepte ou refuse.
4. Si `seuil` change pendant le mode complet, elle recommence à `depuis=0`.
   **Droits changés** : une réponse `reinitialiser` marquée `"motif": "droits"` (ce que la personne peut voir
   a changé) suit le même chemin, sans le garde-fou du point 5 : le retrait est voulu par
   l'administrateur. Les PDF, eux, gardent leur délai de 7 jours (§12.4), et ce qui attend d'être envoyé
   n'est jamais retiré. Un NAS qui n'envoie pas `motif` : garde-fou, comme avant.
5. Garde-fou : si l'étape 3 retirerait plus de 50 % des parties locales, elle ne retire rien, l'écrit
   au journal et affiche hors scène « Le NAS a beaucoup moins de partitions que la tablette : rien n'a
   été retiré » (`MoteurSynchro.TEXTE_GARDE_FOU`, le seul texte du garde-fou : `MessagesEtat` le reprend
   pour le bandeau des autres écrans, dont l'action « Voir » mène à l'écran d'état) avec un bouton
   « Retirer quand même… » en tête de l'écran d'état de la synchro (`ui/etat/BandeauGardeFou.kt`,
   affiché par `ContenuEtatSynchro` quand l'indicateur est levé ; le message principal de l'écran ne le
   répète pas ; la question est posée dans l'écran, jamais par une fenêtre surgissante, et rien ne
   s'affiche en scène) ; l'indicateur `gardeFou` de l'état local reste levé tant que la personne n'a pas
   tranché, même après des synchros normales. « Retirer de la tablette » appelle
   `OrchestrateurSynchro.confirmerRetrait()`, sous **le même verrou que les synchros** (et que « Libérer
   de la place » et l'effacement : « déjà en cours » sinon, rien en scène) ; l'orchestrateur appelle
   `MoteurSynchro.confirmerRetrait()` (rien à faire si `gardeFou` est baissé) : `GET /moi` et envoi de la
   file comme une synchro, puis un nouveau tirage complet (mode `reinitialisation_confirmee`, repris
   comme les autres après une coupure) dont l'étape 3 retire les absents **sans** garde-fou (toujours sauf
   les lignes en attente), note au journal le nombre retiré et baisse `gardeFou`. Puis, toujours sous ce
   verrou, une synchro normale recalcule le périmètre (les PDF des parties retirées en sortent, retirés
   après 7 jours, §12.4) et envoie l'état de la tablette (`PATCH /moi`). La liste n'est pas mémorisée :
   elle est refaite au moment de la confirmation, sur l'état du NAS à cet instant (une partie restaurée
   entre-temps reste). Toute étape 3 qui retire sans déclencher le garde-fou baisse aussi `gardeFou`.

### 6.4 Envoi (`POST /api/v1/synchro`)

```json
{"horloge_envoi": "2026-12-22T09:02:11Z",
 "changements": [
  {"type": "annotation", "uuid": "…", "id_changement": "<uuid>", "supprime": false,
   "base_revision": null, "modifie_le": "2026-12-21T20:15:03Z", "age_ms": 45678000,
   "donnees": {"utilisateur": "…", "partie": "…", "page": 2, "type": "trait", "donnees": {…},
               "cree_le_client": "2026-12-21T20:15:03Z"}},
  {"type": "setlist", "uuid": "…", "id_changement": "<uuid>", "supprime": false,
   "base_revision": 1400, "modifie_le": "2026-12-21T20:40:00Z", "age_ms": 44000000,
   "donnees": {"lieu": "Salle B"}, "base": {"lieu": "Salle A"}}
 ]}
```
→ `{"resultats": [{"uuid": "…", "id_changement": "…", "statut": "applique" | "conflit" | "refuse",
"erreur": "<code>"?, "revision": 1401, "message": "", "objet": { … objet serveur final au format §6.2 }}]}`

Champ facultatif du corps : `"restitution": true` (exactement `true`, sinon ignoré), seulement dans un
envoi à part qu'une tablette fait à la fin d'une réconciliation pour rendre au NAS des objets d'un
autre compte (exception du §6.4.1, §12.3 règle 8 c). Le lecteur web ne l'envoie jamais ; reçu sans
appareil (lecteur web), il est ignoré.

**6.4.1 Ce qu'une tablette peut écrire** (seulement avec le jeton de l'utilisateur concerné) :
`annotation` (les siennes), `favori` (les siens), `choix_partie` (les siens), `lecture` (les siennes),
`morceau_archive` (les siens), `setlist` (création ; modification et suppression de la sienne, de toutes pour un
administrateur, sinon étape 4 bis du §6.4.3), `partie` (seulement `pages`, `ordre_lecture`,
`rognage_independant`). `proprietaire` d'une setlist ne s'écrit qu'à la création (par défaut : le compte du jeton ;
un simple utilisateur qui en envoie une au nom d'un autre la **dépose** seulement : elle garde cet auteur, sans rien ouvrir
de plus que ce que lui-même voit, ou devient la sienne s'il ne pouvait pas l'avoir reçue, §4.7 ; dans
`enregistrer_setlist`, celle qu'un simple utilisateur crée est toujours la sienne) ;
il est ignoré dans une modification, comme `deposee_par`, qu'une tablette ne choisit jamais. Tout autre type ou champ → `refuse` `changement_invalide`. Le propriétaire se
vérifie sur la ligne serveur existante ; à la création, `utilisateur` doit être celui du jeton, sinon
`refuse` `proprietaire`. Ce que la tablette a écrit hors ligne sur un morceau qu'on vient de lui retirer (annotation,
favori, réglage d'une page…) est **accepté comme avant** : rien ne se perd, tout revient avec l'accès (essai
`ServeurReelTest`, « accès retiré puis rendu »). Dans une réponse `conflit` ou `refuse`, l'`objet` que le compte ne voit
pas est une pierre tombale nue.

**Seule exception : la restitution après une restauration de la base** (règle d'or n° 5 ; §6.5 ; §12.3
règle 8 c). Une tablette garde les annotations, favoris, choix, lectures et archivages d'un autre compte qu'elle a
reçus, même quand le NAS restauré ne les a plus (cas réel : une annotation faite sur le lecteur web de
l'iPad après la sauvegarde du matin, que seule la tablette de l'autre personne avait tirée). Elle les
rend au NAS dans un envoi marqué `"restitution": true`. Le serveur (`echanges.appliquer_changements(…,
restitution=True)`, constante `echanges.TYPES_RESTITUABLES`) accepte alors, et seulement alors, la
**création** (ni suppression, ni modification, ni `base`) d'un objet `annotation`, `favori`,
`choix_partie`, `lecture` ou `morceau_archive` dont le propriétaire est un **autre compte de son cercle** (§4.7 : sa
tablette n'a jamais rien reçu des autres ; sinon `refuse` `proprietaire`), pour un uuid **inconnu du NAS** (absent
même comme pierre tombale), venant d'une **tablette** (jeton d'appareil).
L'objet est créé au nom de son auteur et daté comme la tablette le dit : elle renvoie la date que le NAS
lui avait donnée (`modifie_le_contenu` du tirage, gardée avec la ligne ; envoi sans `horloge_envoi`, donc
prise telle quelle, §6.4.4). Jamais daté de la réception : une vieille copie passerait alors pour plus
récente que la correction que son auteur a sur sa tablette, et l'écraserait partout. Sans date (copie
reçue par une version de l'appli qui ne les gardait pas), `modifie_le_contenu` reste vide et l'auteur gagne
toujours. L'objet est tracé : `Historique` `creer`, résumé
« Annotation de « Camille » restituée par « Tablette de Sacha » après une restauration de la base. »,
`details` = `{"restitution": true, "restituee_par": <nom de l'appareil>, "proprietaire": <profil>,
"id_changement": …}`. Tout le reste ne change pas : uuid connu d'un autre compte (même effacé) ou envoi
sans la marque → `refuse` `proprietaire` (avec la version du NAS dans `objet`, que la tablette prend) ;
parent purgé → `refuse` `parent_efface` (gardé dans les rejets de la tablette). Seul le renvoi
identique d'une restitution déjà appliquée (même `id_changement`, réponse perdue) répond `applique`
(étape 2). Le serveur simulé du noyau (`ServeurSimule`) suit la même règle. Effet de bord accepté (déjà
vrai pour ses propres annotations) : une annotation créée après la sauvegarde, puis gommée et purgée
de la corbeille avant la synchro de l'autre tablette, peut revenir ; mieux vaut qu'elle revienne que de
la perdre.
Limite connue, acceptée : une **correction** faite sur le lecteur web après la sauvegarde, que seule la
tablette de l'autre compte avait tirée, revient à la version d'avant si la tablette de l'auteur (qui n'a
que l'ancienne version) se synchronise la première après la restauration : le NAS connaît alors l'uuid,
et l'autre tablette ne peut pas modifier l'annotation d'un autre compte. L'annotation reste, seule sa
dernière retouche est à refaire. La fermer demanderait de laisser une tablette modifier les objets de
l'autre compte, ce que la règle du propriétaire interdit.

**6.4.2 Forme d'un changement.** `id_changement` : uuid tiré par la tablette pour chaque nouvelle
version locale. Une création envoie tous les champs dans `donnees`, sans `base`. Une modification
n'envoie que les champs modifiés, chacun avec sa valeur de base dans `base` (la dernière version serveur
connue de la tablette). Pour une partie, `pages` s'envoie page par page :
`{"pages": {"2": {"rotation": 90}}}` avec `{"base": {"pages": {"2": {"rotation": 0}}}}`.
Limites : au plus 200 changements et 1 Mo par requête ; au-delà, 413 et la tablette coupe le lot en deux.

**6.4.3 Traitement** (`bibliotheque/echanges.py`), dans l'ordre, **une transaction par changement** ;
une exception sur un changement donne `refuse` `erreur_serveur` pour ce changement seulement, jamais une
erreur 500 pour tout le lot ; ce refus-là n'est pas tracé (rien n'a été écrit) et la tablette garde le
changement pour le renvoyer avec le même `id_changement` (§12.3 règle 4). La réponse contient **toujours** `objet` (version serveur finale) sauf pour
une suppression d'objet inconnu (et, forcément, pour un changement refusé sur un uuid que le serveur
n'a pas). Chaque refus est noté dans `Historique` (`action = "rejet"`, le changement complet dans
`details`) ; chaque écriture d'une setlist a sa ligne d'historique (avec son `id_changement`) ; chaque
envoi a une ligne de bilan (`action = "synchro"`).
1. Validation (type, champs, tailles, propriétaire) → sinon `refuse`.
2. Ligne connue et `dernier_changement == id_changement` → `applique` avec la révision actuelle, rien
   n'est écrit (renvoi idempotent). Pour une setlist, un `id_changement` déjà noté dans son historique
   compte aussi comme déjà appliqué (renvoi après l'écriture d'un autre appareil : pas de seconde copie).
3. uuid inconnu :
   - `supprime: true` → `applique`, rien n'est créé ;
   - type `partie` → `refuse` `objet_efface` ;
   - un parent référencé n'existe plus (purgé) → `refuse` `parent_efface`, les `donnees` reçues sont
     copiées dans `Historique.details` ;
   - un parent est à la corbeille → création avec `supprime=True`, `suppression_directe=False`, dans le
     lot du parent (la restauration du parent la rendra) ;
   - sinon création avec l'uuid fourni (y compris une setlist purgée puis modifiée hors ligne).
   Précisions : une **modification** (`base` non vide ou `base_revision` > 0) d'un uuid inconnu est
   refusée `objet_efface` : la recréer avec ses seuls champs modifiés perdrait les autres ; la tablette
   la renvoie en entier comme création (§12.3 règle 4). `base_revision` 0 sur un uuid connu est la « base
   inconnue » d'une réconciliation (§12.3 règle 8 b) : l'étape 5 voit toujours un conflit, et l'étape 6
   tranche par la date chaque champ envoyé sans base. Une création à qui manque un champ obligatoire
   (`titre` d'une setlist ; `utilisateur`, `partie`, `page`, `type`, `donnees` d'une annotation…) est
   refusée `changement_invalide`.
4. Ligne connue, `donnees` et `supprime` reçus égaux à ceux du serveur → `applique`, sans nouvelle
   révision ni historique. Une exception : une setlist à confirmer (`deposee_par`, §4.7) rendue par son propriétaire ou un
   administrateur est confirmée, avec une révision neuve et une ligne d'historique (`action = "confirmer"`), sauf si sa
   copie porte elle-même `deposee_par` (elle n'avait jamais été confirmée). Modifiée par eux, elle l'est aussi, sauf si leur
   version perd un conflit (étape 6). Une suppression reçue n'est égale qu'à une suppression **directe** : reçue
   sur une ligne supprimée en cascade, elle la rend directe (la restauration du parent ne la rendra pas).
4 bis. Setlist d'un **autre**, changée par un simple utilisateur (§4.7) : elle reste comme elle est et la réponse est
   `conflit`, jamais `refuse` (la tablette reprend la version du NAS). Ce qu'il a écrit devient une setlist à lui,
   « <titre> (version de <source>) » ; une suppression ne laisse pas de copie. Déjà à la corbeille → `applique`. Rien n'est
   écrit dans la setlist, pas même sa révision : la tablette de l'auteur la retrouve telle que dans la sauvegarde.
   **Exception : la version reçue du NAS, rendue après une restauration** (§12.3 règle 8 b), n'est pas une modification de
   sa part. Elle remplace celle de la sauvegarde, sans copie ni conflit (`applique`), et la setlist est « déposée » par ce
   compte jusqu'à ce que son auteur la confirme (§4.7) ; l'historique garde la version remplacée (`details.avant`). Toutes les
   conditions (`echanges._rendue_apres_une_restauration`) : envoi d'une tablette, daté par le NAS (`modifie_le` sans
   `horloge_envoi` ni `age_ms`), au plus tôt de la date de la version du NAS ; setlist hors corbeille, déjà déposée ou de
   révision ≤ `revision_restauration` (personne n'en a répondu depuis) ; compte qui pouvait la recevoir, dans son ancienne
   formation comme dans la nouvelle. Une requête fabriquée peut remplir ces conditions : elle change alors le contenu d'une
   setlist que personne n'a touchée depuis la restauration, ce qui se voit (« À confirmer », historique), et n'ouvre rien.
   Setlist qu'il ne voit plus : `objet` est une pierre tombale nue et l'historique ne la nomme pas ; si elle a changé
   depuis `base_revision`, sa version ne contient que ce qu'il a envoyé. Le titre « Pas dans vos groupes » que sa
   tablette rend (ou celui qu'elle avait reçu avant qu'il soit caché) n'est pas un changement : avant de comparer
   (étape 4), le titre du NAS y revient. Rendre la setlist d'un autre telle qu'on l'a reçue donne donc `applique`,
   sans écriture ni copie. **« Pas dans vos groupes » n'est jamais une saisie**, quel que soit le compte, dans `donnees`
   comme dans `base` : un compte devenu administrateur a encore ce titre sur sa tablette. À l'inverse, si le NAS n'a que ce
   titre-là (setlist rendue après une restauration par qui ne voyait pas la partition), le vrai titre reçu du propriétaire
   ou d'un administrateur le remplace, même si rien d'autre n'a changé (`echanges._reprendre_les_titres`).
5. `base_revision` nulle compte comme 0. Si `revision serveur ≤ base_revision` : appliquer.
6. Sinon (quelqu'un a modifié l'objet depuis), règles de conflit :
   - **Suppression reçue contre modification** : annotation → la suppression gagne ; setlist → la
     modification serveur gagne (`conflit`, la tablette récupère la setlist) ; favori → l'état reçu
     s'applique ; choix de partie et lecture → la date la plus récente gagne.
   - **Modification reçue sur une ligne supprimée** : si la suppression était en cascade
     (`suppression_directe=False`), la modification s'applique et la ligne reste dans la corbeille avec
     son lot ; si elle était directe : annotation → la suppression gagne (`conflit`) ; setlist → la
     setlist sort de la corbeille avec la ligne d'historique « restaurée par une modification de
     <appareil> » ; favori, choix, lecture → l'état reçu s'applique ; **partie → comme une cascade** :
     les réglages reçus sont fusionnés (par page) sur la ligne supprimée et la partie reste à la
     corbeille avec tout son lot. Une tablette ou le lecteur web ne sort jamais une partie de la
     corbeille (§6.4.1) : la sortir seule laisserait ses annotations dans un lot sans tête, introuvables ;
     seule `corbeille.restaurer()` la rend, avec ses annotations et les réglages gardés. La réponse est
     alors `applique`, avec l'objet `supprime: true` et le message « La partie … est à la corbeille : la
     modification est gardée avec elle et reviendra si on la restaure. » ; le lecteur web ne doit pas
     reprendre la révision d'une pierre tombale comme base d'un nouvel envoi (il annonce que la partie a
     été mise à la corbeille). `corbeille.tete_du_lot(lot)` donne la ligne supprimée directement d'un lot ;
     le banc vérifie qu'une annotation supprimée en cascade a toujours une tête de lot à la corbeille.
   - **Modification contre modification : fusion par champ** (par page pour `pages`). Pour chaque champ
     reçu : si la valeur serveur est égale à la base → appliquer ; si elle est égale à la valeur reçue →
     rien ; sinon (y compris un champ reçu sans base, création rejouée) conflit sur ce champ : la date
     la plus récente (§6.4.4, comparée à `modifie_le_contenu`) gagne ; égalité → le serveur garde la
     sienne. Favori : pas de conflit, l'état
     reçu s'applique.
   - Le perdant est noté dans `Historique` (`action = "conflit"`, les deux versions dans `details`).
   - **Setlist** : s'il y a eu un champ en conflit, la version perdante complète est recréée comme une
     nouvelle setlist « <titre> (version de <source>) » : même ensemble, même date, nouvel uuid. Rien
     n'est perdu et les deux tablettes la voient. La source (`setlists.nom_source`, une seule règle) est
     le nom de l'appareil ; « Claude » pour un changement de Claude ; pour le site et le lecteur web, le
     nom affiché du compte suivi de « site web » (« Concert (version de Sacha, site web) » ; « site
     web » seul si aucun compte n'est connu), jamais « web » tout court. Quand c'est la version du
     serveur qui perd, la source est l'auteur de cette version, d'après la dernière ligne « creer » ou
     « modifier » de l'historique (appareil, via et compte), lue avant toute trace du changement en
     cours : une restauration, une mise à la corbeille, un rejet ou un conflit ne font de personne
     l'auteur d'une version (`setlists.auteur_version`). Le serveur simulé du noyau
     (`ServeurSimule.nomSource`, `auteurVersion`) applique la même règle ; les scénarios
     `copies_venues_du_site_au_nom_du_compte` et `la_version_du_nas_perd_sa_copie_porte_le_nom_de_son_auteur`
     la vérifient des deux côtés. La formation d'une setlist est une référence souple : purgée, elle devient `null`
     au lieu de `parent_efface`.
7. Toute écriture met `dernier_changement = id_changement` et `modifie_le_contenu` = date calculée
   (précision : jamais en arrière, `max(ancienne valeur, date calculée)`). Un changement qui a perdu
   sur tous ses champs n'écrit que `dernier_changement` (nouvelle révision, contenu inchangé), pour que
   son renvoi soit reconnu à l'étape 2.
   Statut `conflit` si au moins un champ reçu a perdu ou si la suppression reçue a été refusée ; sinon
   `applique`.

**6.4.4 Date d'un changement.** La tablette envoie `age_ms` = `SystemClock.elapsedRealtime()` à l'envoi
moins sa valeur au moment de la modification, seulement si `Settings.Global.BOOT_COUNT` n'a pas changé
entre les deux. Date = `maintenant_serveur − age_ms`. Sans `age_ms` : `modifie_le + (maintenant_serveur −
horloge_envoi)`. Sans `horloge_envoi` non plus : `modifie_le` tel quel, c'est déjà une heure du NAS
(réconciliation et restitution, §12.3 règle 8 : la tablette renvoie la date qu'il lui avait donnée ; ces
lignes partent dans des requêtes à part). Résultat plafonné à `maintenant_serveur`. Chaque envoi enregistre
`Appareil.decalage_horloge_s = maintenant_serveur − horloge_envoi` (rien sans `horloge_envoi`) ; la page
Tablettes avertit au-delà de 120 s.

Cas de test (`contrats/synchro/`) : renvoi d'un changement déjà appliqué ; modification locale pendant
l'envoi ; version d'un autre appareil tirée sur une ligne en attente (le serveur fusionne ou répond
« conflit ») ; deux setlists modifiées hors ligne sur deux tablettes ; annotation créée sur une partie
mise à la corbeille entre-temps ; annotation sur une partie purgée.

### 6.5 Époque (restauration de la base)

`Reglage("epoque")` (uuid4) est tiré à l'installation et **remplacé** par chaque restauration de
sauvegarde (§10.3). Il figure dans `GET /moi`, l'appairage et chaque tirage. Si la tablette voit une
époque différente de celle qu'elle a gardée, ou un `revision_serveur` inférieur à son curseur, elle fait
une **réconciliation** (§12.3, règle 8) au lieu d'une réinitialisation.

**Le compteur des révisions ne recule jamais.** Une restauration recopie le `Compteur` de la sauvegarde
(M), puis le remonte au plus grand de M et du compteur de la base remplacée, lu avant la recopie ; si
celui-ci est inconnu (base absente, illisible ou sans contenu, §10.2), il saute à M + 10⁹
(`sauvegardes.SAUT_COMPTEUR_INCONNU`). Ainsi un numéro déjà donné à une tablette n'est jamais redonné à
une autre écriture : une révision reçue après la restauration est toujours plus grande que toutes celles
d'avant. M est gardé dans `Reglage("revision_restauration")` et publié à côté de l'époque (`GET /moi` :
`serveur.revision_restauration` ; appairage et tirage : `revision_restauration` ; 0 sans restauration) :
une version que la tablette avait fait acquitter avec une révision > M a été perdue par la restauration.
D'où le critère de la règle 8 b du §12.3 (qui fait foi et donne le détail, lignes en attente
comprises), pour une ligne écrivable de `revision_base` b et la version reçue de révision r :

- même contenu que la tablette (champs qu'elle écrit, `pages` réglage par réglage), ou b ≤ M (la
  version acquittée est dans la sauvegarde, ou plus ancienne) : la version reçue est prise ;
- b > M et r ≤ M (objet pas retouché depuis la restauration) : renvoi de la version acquittée comme
  modification avec `base_revision` = r et pour base la version reçue (appliqué sans conflit) ;
- b > M et r > M (objet modifié sur le serveur après la restauration ; alors r > b, puisque le compteur
  ne recule pas) : si la ligne porte la dernière version que cette tablette a fait accepter, ou une
  version reçue du NAS plus récente que celle qu'il a maintenant (dates du NAS des deux côtés), renvoi
  avec `base_revision` = `REVISION_INCONNUE` (**0**) et **sans** base, daté de sa vraie modification :
  le serveur voit un conflit (`revision` > 0), tranche champ par champ par la date et le trace (copie
  « (version de …) » pour une setlist) ; sinon (version tirée d'un autre appareil, plus ancienne ou sans
  date), la version reçue est prise.

Pourquoi 0 et pas M dans le troisième cas : le serveur décide pareil (r > M ≥ 0, donc conflit et
arbitrage par la date dans les deux cas), et la même valeur sert quand M est inconnu (NAS qui ne le
publie pas : M compte pour 0). Une seule règle, celle du noyau (`MoteurSynchro.REVISION_INCONNUE`),
vérifiée contre le vrai serveur par `exploitation/tests/test_restauration_synchro.py` et par l'essai
d'intégration du noyau (`ServeurReelTest`). Sans ce critère, la règle « b > r » de la tablette jetait
en silence, dans le troisième cas, la version qu'elle avait fait acquitter.

**Une setlist ne change pas d'auteur** parce que la tablette de quelqu'un d'autre s'est synchronisée la première : rendue
par un simple utilisateur, elle garde son propriétaire et attend d'être confirmée (`deposee_par`, §4.7). La tablette du
propriétaire, ou d'un administrateur, la confirme toute seule à sa synchronisation suivante ; sinon, la page de la setlist
le propose. L'ordre des tablettes ne change donc rien au résultat (`bibliotheque/tests/test_setlist_deposee.py`, les deux
ordres, avec un auteur utilisateur puis administrateur). Limites acceptées : si la formation n'a été ouverte à ce compte
qu'après la sauvegarde, il ne pouvait plus l'avoir reçue aux yeux du NAS restauré, et la setlist devient la sienne ; si
l'auteur n'a pas de tablette qui la garde, il la confirme sur le site, et le titre d'une partition reçue que le déposant ne
voyait pas y reste « Pas dans vos groupes ».

**Les objets de l'autre compte ne sont jamais perdus par une restauration.** Une tablette reçoit aussi
les annotations, favoris, choix et lectures de l'autre compte (le tirage n'est jamais filtré par
utilisateur, §6.2). Après une restauration, ceux que le NAS n'a plus restent sur la tablette (en
lecture seule, comme avant) et lui sont **rendus** (restitution, exception du §6.4.1) : ils reviennent
au nom de leur auteur, avec leur vraie date, tracés dans l'historique, et toutes les tablettes les
retrouvent. Une copie périmée rendue la première ne défait donc jamais la correction de l'auteur : sa
tablette la renvoie et le NAS garde la plus récente (scénarios `restauration_copie_perimee_*`,
`restauration_ancien_choix_de_partie_*`, `restauration_correction_du_site_*`). Si le NAS a
une panne passagère pendant la restitution (`erreur_serveur`), la tablette garde son ancienne époque :
la synchro suivante refait la réconciliation et la restitution. Scénarios du contrat :
`restauration_annotation_web_de_l_autre_compte` (et sa variante sans vérification écrite à la main,
que seul le contrôle final « aucune annotation perdue » des bancs voit), le témoin
`restauration_annotation_web_deja_tiree_par_son_auteur`, et `restitution_apres_une_panne_passagere_du_nas`.

### 6.6 Appairage et adresses

- Fonctions pures de référence (politique des adresses, normalisation, code, lien du QR, preuve
  d'identité) : `bibliotheque/appairage.py`, utilisées par le module `synchro` et par la validation de
  `PARTITIONS_ADRESSES` ; mêmes règles dans le noyau Kotlin.
- **Deux codes** : « Afficher un code » crée **un** `CodeAppairage` avec le **code de la maison** (8
  caractères) et, s'il existe une adresse https acceptée, le **code à distance** (16 caractères : 80
  bits). Tirés par `secrets.choice` dans l'alphabet Crockford base32
  (`0123456789ABCDEFGHJKMNPQRSTVWXYZ`), affichés `ABCD-EFGH` et `ABCD-EFGH-JKMN-PQRS`. À la saisie :
  lettres ASCII mises en majuscules, retrait de la liste fermée des espaces et tirets (espace,
  tabulation, U+00A0, U+202F, `-`, U+2010, U+2011, U+2013, U+2014, U+2212 : ceux qu'un clavier ou un
  correcteur automatique produit), O → 0, I et L → 1 ; il doit rester exactement 8 (ou 16) caractères de
  l'alphabet. Seuls leurs SHA-256 (hexadécimal minuscule de la forme normalisée) sont gardés. Valables
  10 minutes ; **se servir de l'un consomme les deux**, et un nouveau code annule les deux codes non
  utilisés du même compte (leur `expire_le` passe à maintenant). Deux tablettes qui envoient le même
  code (ou l'une le court et l'autre le long) en même temps : une seule l'emporte (mise à jour
  conditionnelle de `utilise`).
- **Qui accepte quoi** (`synchro/vues_api.appairage`) : 8 caractères, seulement une demande directe du
  réseau de la maison (`est_reseau_local`), sinon 403 `appairage_hors_maison` ; 16 caractères, seulement
  une demande arrivée en https (`request.is_secure()` : `X-Forwarded-Proto` posé par le proxy de DSM),
  sinon 403 `appairage_sans_https`. Ces deux refus passent avant tout le reste : le code n'est pas
  consommé, aucun `EssaiAppairage` n'est écrit, aucun `Appareil` créé.
- **Limites** : 5 essais ratés par adresse réelle (`comptes/reseau.py`) et par 10 minutes → 429
  `trop_d_essais` avec `Retry-After` (pendant le blocage, les essais ne sont plus notés). Les essais venus
  d'Internet (`EssaiAppairage.distant`) et ceux de la maison sont **deux comptes séparés**. À la maison,
  après 20 échecs en 10 minutes toutes adresses confondues, tous les codes en cours sont annulés
  (`expire_le` = maintenant) et une ligne `Historique` `appairage_bloque` est écrite (une par vague, pas
  une par échec). Les essais venus d'Internet n'annulent **jamais** rien et ne bloquent jamais un
  appairage à la maison : sinon n'importe qui empêcherait d'ajouter une tablette, alors que 80 bits ne se
  devinent pas. Au plus 200 essais ratés venus d'Internet sont gardés par fenêtre de 10 minutes
  (`ESSAIS_DISTANTS_GARDES`) : au-delà, le refus est le même mais rien n'est écrit en base.
- **Jeton** : `secrets.token_urlsafe(32)`, renvoyé une seule fois ; seul son SHA-256 est gardé.
- **QR** : `partitions://appairer?v=1&code=ABCDEFGH&code_distant=<16 caractères>&adresse=<url
  encodée>&adresse=<…>` (codes sans tiret ; `code_distant` absent sans adresse https ; toutes les
  adresses de `PARTITIONS_ADRESSES`, dans l'ordre). Une appli qui ne connaît pas `code_distant`
  l'ignore. Produit côté serveur en SVG inséré dans la page (bibliothèque `qrcode`, déjà épinglée dans
  `requirements.txt`, sortie `SvgPathImage`, correction M), jamais par une URL qui contient le code. Le
  code n'est créé que par un POST (bouton « Afficher un code ») ; la session ne garde que la clé du
  `CodeAppairage`, jamais les codes ; la page n'est pas gardée en cache. La page
  `synchro:ajouter_tablette` (« Ajouter une tablette ou un téléphone ») montre **un seul QR**, qui
  marche partout, puis pour la saisie à la main deux cadres : « Ailleurs qu'à la maison » (la première
  adresse `https` et le code à distance) et « À la maison » (la première adresse `http` et le code
  court). Un bouton « Ouvrir dans l'appli Partitions » (même lien) appaire l'appareil sur lequel elle
  est ouverte. Sans adresse https : pas de code à distance, et la page dit que l'ajout à distance
  demande l'accès extérieur (guide d'installation, étape 7) ou, si le site s'ouvre déjà en https, de
  déclarer cette adresse (étape 5f). Une appli d'avant le code à distance, pas encore reliée, ne reçoit
  aucune mise à jour (elles passent par la synchro) et refuse toujours hors de la maison avec ses propres
  textes : la page, l'aide et le guide disent d'installer d'abord la dernière version par-dessus. Elle suit
  l'appairage en rechargeant
  `synchro:etat_code` toutes les 3 s (htmx), qui répond 286 (fin du suivi) dès que le code est utilisé
  ou n'est plus valable. Adresses encodées en pourcent (RFC 3986 : tout sauf `A-Z a-z 0-9 - . _ ~`,
  hexadécimal majuscule). À la lecture : préfixe `partitions://appairer` sans casse (sinon
  `lien_invalide`), premier `v` ≠ `1` → `version_inconnue`, premier `code` invalide → `code_invalide`,
  premier `code_distant` illisible → ignoré (le reste du lien sert), paramètres inconnus ignorés,
  adresses normalisées, sans doublon, celles que la politique refuse écartées (aucune adresse valable :
  saisie manuelle). Vecteurs dans `contrats/appairage.json` (format du QR, normalisation des deux codes,
  ordre des essais, calcul de la preuve d'identité).
- **Politique des adresses** (`noyau`, `PolitiqueAdresses.estAutorisee(url)`) : `https` toujours ;
  `http` seulement si l'hôte est une IPv4 littérale de 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 ou
  169.254.0.0/16, ou un nom en `.local`. L'adresse est analysée à la main, sans bibliothèque d'URL (elles
  divergent sur « 192.168.1 » ou « 0x7f.0.0.1 ») : ASCII visible seulement, ni identifiants, ni
  paramètres, ni ancre ; IPv4 stricte (sans zéro en tête), un nom dont la dernière étiquette est toute en
  chiffres est refusé ; port de 1 à 65535 ; jamais d'IPv6 ni de boucle locale en `http`. Une adresse
  tapée à la main est d'abord normalisée (`http://` ajouté s'il manque, schéma et hôte en minuscules,
  `/` final retiré). Vecteurs dans `contrats/adresses.json` ; le serveur valide `PARTITIONS_ADRESSES` au
  démarrage avec les mêmes cas (`synchro/services.signaler_adresses`, appelé par `config/wsgi.py`) :
  chaque adresse refusée est écrite au journal du conteneur avec ce qu'il faut corriger, puis la liste
  retenue ; la page État (`exploitation:etat`, section « Adresses de l'appli ») montre le même bilan
  (`bilan_adresses()`), avec une alerte si aucune adresse n'est valable hors poste de développement.
  Une adresse refusée est ignorée (jamais dans le QR ni dans `GET /moi`), l'appli démarre quand même.
- **Preuve d'identité** : avant d'envoyer le jeton à une adresse `http://`, la tablette appelle
  `POST /api/v1/identite` avec un défi aléatoire (32 octets en base64 standard : 44 caractères dont un
  `=` final) et compare, en temps constant, la preuve à son propre calcul : HMAC-SHA256 avec pour clé
  SHA-256(jeton) en hexadécimal minuscule (les 64 caractères ASCII, ce que le serveur garde) et pour
  message les 32 octets du défi décodé, rendu en hexadécimal minuscule. Sans concordance, l'adresse est
  ignorée (autre appareil à la même adresse sur un Wi-Fi étranger). Le résultat est gardé 15 minutes par
  adresse **et par réseau** (identifiant du réseau Android actif dans la clé du cache) : en changeant
  de réseau, la tablette refait la preuve avant d'envoyer le jeton en http, et l'adresse active
  (`ChoixAdresse`, gardée 15 minutes) est choisie de nouveau. L'identifiant vient du paramètre
  `reseau` de `ClientApi` (repris par son `ChoixAdresse`) ; l'appli le lit dans `ConnectivityManager`
  (`commun/ReseauActuel.kt` : `activeNetwork.networkHandle`, null hors réseau), le noyau seul n'en a pas.
- **`/identite` ne répond qu'au réseau de la maison** (`comptes.reseau.est_reseau_local` : demande
  directe d'une adresse locale, sans aucun en-tête de proxy `X-Forwarded-For`, `X-Real-IP`,
  `Forwarded`, `X-Forwarded-Proto`) ; sinon 404 « Cet appareil n'est pas connu de ce serveur. », comme
  un appareil inconnu. La preuve ne sert qu'aux adresses `http://`, toujours locales : rendue à
  travers le proxy de DSM, elle se relaierait (un faux NAS sur un Wi-Fi étranger demanderait la preuve
  au vrai NAS par https, la rendrait à la tablette, puis recevrait son jeton en clair).
- **Pourquoi deux codes** : le code de la maison est un secret court qui peut circuler en clair en http ;
  racheté à travers le proxy de DSM, il se relaierait comme la preuve (un faux NAS sur un Wi-Fi étranger
  reçoit le code en http, l'envoie au vrai NAS par https et garde le jeton). Une preuve tirée du code
  (HMAC) n'y changerait rien : le jeton repartirait en clair, et 8 caractères (2^40) se retrouvent hors
  ligne ; il faudrait un PAKE, disproportionné ici. Il reste donc réservé à la maison. Le code à distance
  prend l'autre chemin : il n'est envoyé qu'en https, où le certificat prouve à la tablette qu'elle parle
  au bon NAS, et le NAS le refuse s'il arrive en http. Les deux chemins ne se croisent jamais.
- **Ordre des essais, côté tablette** (`essais_appairage` dans `bibliotheque/appairage.py`, vecteurs
  « essais ») : avec un code à distance, d'abord les adresses `https://` avec ce code (délai de connexion
  court), puis les adresses `http://` de la maison avec le code court (une box ne sait pas toujours
  revenir sur sa propre adresse publique) ; sans code à distance, la maison d'abord. Le code à distance
  n'est **jamais** envoyé en http ; le code court n'est jamais envoyé en https quand il existe un code à
  distance. Des adresses rendues par l'appairage, seules les `https://` et celle qui vient de servir sont
  gardées (défense en profondeur) ; les autres adresses locales reviennent avec `GET /moi` à la première
  synchro.
- **Limite connue du repli en http** : une réponse en http n'a pas de certificat. Quelqu'un qui tient le
  Wi-Fi, y bloque le https et fait tourner un faux serveur Partitions à l'adresse de la maison ne peut pas
  relayer les codes au vrai NAS, mais il peut accepter lui-même le code court : la tablette se croit reliée,
  et ne se synchronise plus avec le vrai NAS tant qu'on ne la relie pas de nouveau. Écarter les adresses
  https absentes du QR n'y changerait rien : ce faux serveur les rendrait par `GET /moi` à la première
  synchro. Pour fermer ce cas, il faudrait que le NAS prouve dans sa réponse qu'il connaît le code à
  distance (HMAC avec son empreinte), donc une évolution du protocole.
- **Renommer, révoquer** (`synchro:renommer`, `synchro:revoquer`) : chacun voit, renomme et révoque **ses**
  tablettes ; un administrateur, toutes (une tablette perdue doit pouvoir être coupée par quelqu'un
  d'autre). Chaque action est tracée dans l'historique (`revoquer`,
  `modifier`) au nom de qui l'a faite ; quand ce n'est pas le compte de la tablette, le résumé le dit
  (« Tablette « X » de A déconnectée du NAS par B ») et `details.proprietaire` nomme le compte de la
  tablette. Une révocation n'efface rien sur la tablette (§12.3).

### 6.7 Compatibilité des versions

L'API v1 n'évolue que par **ajouts**. La tablette ignore les champs et les types inconnus
(`Json { ignoreUnknownKeys = true }`, objet de type inconnu sauté). `version_app_minimale` (dans
`GET /moi`) : en dessous, la tablette continue de lire hors ligne, suspend la synchro et affiche, hors
scène, « Mettez à jour l'appli ». `version_app` est le `versionCode` de l'appli (entier, envoyé à
l'appairage, par `PATCH /moi` et par l'en-tête `X-Version-App`) ; `Reglage("version_app_minimale")`
vaut 0 par défaut (pas de minimum). En dessous du minimum, le serveur répond 426
`version_trop_ancienne` sur `GET`/`POST /api/v1/synchro` et `GET`/`POST /api/v1/imports` ; `moi`,
`application`, les fichiers et le journal restent permis (la tablette peut se mettre à jour et
signaler ses ennuis). Des réponses de référence figées dans `contrats/api_v1/*.json` sont vérifiées
par les tests Python (`synchro/tests/test_contrats_api.py` : chaque réponse réelle contient toutes les
clés de sa référence, avec le même type JSON ; des clés nouvelles sont permises) et `noyau`
(`reseau/ReponsesApiContratTest.kt` : chaque réponse et chaque corps de requête se lit avec les modèles
du client, sans qu'aucune valeur ait à être corrigée, et chaque objet du tirage avec sa fiche typée) ;
le tirage de référence a un objet de chaque type.

## 7. « Ma partie » et périmètre

Fonctions partagées : Python `bibliotheque/correspondance.py`, Kotlin `noyau`, mêmes cas dans
`contrats/correspondance.json` (égalités comprises).

### 7.1 Correspondance d'une partie et d'un pupitre

Une partie remplacée (`remplacee_par` non nul) ou à la corbeille n'est jamais candidate.
- **Partie d'instrument** (`partie`, `tablature`, ou tout type avec instrument) : (1) même instrument ;
  (2) transposition compatible (une transposition vide côté pupitre vaut la `transposition_defaut` de
  l'instrument ; vide côté partie ou égale) ; (3) pupitre compatible : vide d'un côté, égal, ou contenu
  dans une partie combinée (« 1 & 2 », « 1+2 », « 1/2 », « I-II » contiennent « 1 » et « 2 ») ;
  (4) clé compatible (vide d'un côté ou égale).
- **Grille, lead sheet, paroles sans instrument** : correspondent à tout pupitre si leur transposition
  est vide ou égale à celle du pupitre (`ut` pour un instrument non transpositeur).
- Un conducteur n'est jamais « ma partie » automatiquement.
- Précisions (inscrites aussi dans `contrats/correspondance.json`) : transposition effective d'un
  pupitre = la sienne, sinon la `transposition_defaut` de son instrument, sinon `ut`. Un pupitre est lu
  comme un ensemble : « 1 & 2 », « 1+2 », « 1/2 », « 1-2 », « 1, 2 », « 1 et 2 », « I-II » valent
  {1, 2} ; « 1st », « 2e », « 1er » valent « 1 ». Exact = ensembles égaux ; combiné = celui de la
  personne strictement contenu dans celui de la partie ; vide = l'un des deux vide ; sinon incompatible.
- Un `ChoixPartie` qui désigne une partie remplacée mène à sa dernière version (en suivant
  `remplacee_par`) ; s'il mène à une partie à la corbeille, il est ignoré et l'on passe à l'étape
  suivante de §7.2.

### 7.2 Résolution de « ma partie » pour l'utilisateur U, l'œuvre O, le contexte E

E = l'ensemble de la setlist, ou du répertoire qu'on parcourt ; null sinon.
1. `ChoixPartie(U, O, E)` non supprimé → sa partie, ou tacet si `partie` est null.
2. Sinon, si E n'est pas null, `ChoixPartie(U, O, null)` → idem.
3. Sinon les règles : pupitres de U dans E ; si E est null, ceux des ensembles de U dont le répertoire
   contient O, ou à défaut tous ses pupitres. On classe les couples (pupitre, partie) qui correspondent,
   selon cet ordre (le premier critère qui départage décide) :
   1. pupitre principal avant les autres ;
   2. partie d'instrument avant grille, lead sheet et paroles ;
   3. pupitre exact, puis combiné, puis vide ;
   4. transposition égale avant vide ;
   5. clé égale avant vide ;
   6. si le pupitre de U n'a pas de numéro (« Saxophone alto ») : la partie sans pupitre, faite pour tous, puis les
      parties numérotées (plus petit numéro, puis le moins de numéros : « 1 », « 1 & 2 », « 2 »), puis celles qui
      n'ont aucun numéro (« solo »), dans l'ordre du texte. On ouvre donc toujours la première partie, quel que soit
      l'ordre d'arrivée des fichiers. Si U a un numéro, le critère 3 l'a déjà suivi : celui-ci ne départage rien ;
   7. `Partie.ordre` croissant ;
   8. `instrument.ordre` du pupitre croissant, puis uuid du pupitre croissant ;
   9. uuid de la partie croissant (texte hexadécimal minuscule).
4. Rien ne correspond : le lecteur n'ouvre **jamais** une autre partie de lui-même. Il affiche « Pas de
   partie pour <pupitre> » avec la liste des parties de l'œuvre ; un toucher ouvre la partie choisie,
   « Toujours celle-ci pour ce morceau » crée le `ChoixPartie` (contexte E), « Je ne joue pas ce
   morceau » crée le `ChoixPartie` tacet.

### 7.3 Périmètre d'une tablette (PDF à télécharger ; `noyau` seulement)

Les **données** (fiches, annotations, setlists…) sont toujours toutes tirées ; seul le téléchargement
des PDF dépend du périmètre.
- Œuvres retenues : œuvres au répertoire (archivées par la personne ou non) des ensembles où l'utilisateur a un
  pupitre ; œuvres des setlists retenues ; favoris. Setlists retenues : non supprimées, dont
  l'utilisateur est propriétaire, ou d'un ensemble où il a un pupitre, ou sans ensemble ; et parmi
  elles, celles à venir, sans date, ou datées de moins de 30 jours.
- `aucun` : rien (téléphone qui sert seulement à scanner).
- `tout` : toutes les parties non supprimées.
- `mes_ensembles` : toutes les parties des œuvres retenues.
- `mes_parties` : dans les œuvres retenues, les parties résolues (§7.2) dans chaque contexte utile
  (chaque ensemble concerné, chaque setlist retenue, contexte null) ; toutes les autres parties
  de la même **famille** que les instruments de ses pupitres (§7.4 : tous les saxophones ; tous pupitres,
  toutes transpositions), pour que les boutons de l'écran d'une formation s'ouvrent sans réseau ; les grilles, lead sheets et
  paroles ; les parties de ses `ChoixPartie` ; les anciennes versions où il a des annotations ; si
  `inclure_autre_compte` (défaut vrai), la même chose pour l'autre compte. Si rien ne résulte pour une
  œuvre : toutes ses parties.
- Toujours en plus : les partitions « Reçues » de la tablette et les parties ouvertes depuis moins de
  30 jours.

Le périmètre n'est recalculé qu'après un tirage terminé (`encore = false`), jamais pendant une
réinitialisation ou une réconciliation. Retrait d'un PDF sorti du périmètre : §12.4.

### 7.4 Parties d'une famille d'instruments (`bibliotheque/familles.py`, `noyau`, `contrats/familles.json`)

Sur la page d'une formation, pour chaque morceau : ma partie (§7.2, celle qu'on ouvre en touchant le morceau), puis
toutes celles de la famille que je joue dans cette formation (« tous les saxophones »), puis les grilles, lead sheets et
paroles sans instrument. Un sélecteur propose « Mes instruments », chaque famille présente et « Tous ». Fonctions pures :
- la famille d'un instrument est son `groupe`, sinon son nom ; rien n'est écrit en dur pour un instrument ;
- `mes_groupes` : familles de mes pupitres dans la formation ; aucun ici : celles de tous mes pupitres ; aucun
  pupitre : tout est montré ;
- `groupes_choisis` traduit le choix retenu sur l'appareil ; une famille disparue vaut « Mes instruments » ;
- `parties_montrees` : la mienne, les autres pupitres de mon instrument, les instruments de sa famille qui le **suivent**
  dans l'ordre du conducteur, puis ceux qui le **précèdent** (alto : « Alto 2 · Ténor · Baryton · Soprano », le soprano,
  rare, ne passe pas devant), puis mes autres familles ; pour un même instrument, le numéro de pupitre, puis l'ordre de
  la partie. Jamais une ancienne version ; le conducteur seulement avec « Tous », en dernier ;
- mon instrument est celui de ma partie dans ce morceau, sinon (tacet, pas de partie) le premier de `mes_instruments` :
  pupitre principal, puis ordre du conducteur. Aucun instrument à moi dans la famille montrée (une autre famille choisie),
  « Tous » ou aucun pupitre : l'ordre du conducteur. Ce n'est qu'un affichage, calculé sur chaque appareil : rien n'en
  passe à la synchro, une appli et un NAS de versions différentes s'entendent toujours ;
- libellés courts : dans une seule famille, le mot commun disparaît (« Alto 1 », « Ténor ») ; transposition et
  clé écrites seulement si elles sortent de l'ordinaire ; deux libellés identiques redeviennent complets.

## 8. Pages web et lecteur web

### 8.1 Préfixes et noms d'URL

Préfixes dans `config/urls.py` : `''` (web), `comptes/`, `import/` (importation), `tablettes/`
(synchro, pages), `api/v1/` (synchro, API), `lecteur/` et `fichiers/` (lecteur), `mcp`, `oauth/` et
`.well-known/` (connecteur), `etat/` et `sante/` (exploitation), `aide/` (web).

Noms réservés (chaque module implémente les siens) :
- `web:accueil`, `web:bibliotheque`, `web:oeuvre` (uuid), `web:partie_remplacer` (uuid),
  `web:ensembles`, `web:ensemble`, `web:setlists`, `web:setlist`, `web:livret` (uuid setlist, uuid
  utilisateur), `web:livret_oeuvre` (uuid œuvre, uuid utilisateur), `web:exporter_annote` (uuid partie),
  `web:feuille_setlist` (uuid), `web:manquants`, `web:reglages`, `web:corbeille`,
  `web:historique`, `web:aide`, `web:aide_sujet` (sujet) ; ajouté par le module web :
  `web:telecharger` (`exports/<pk de la tâche>/`, le PDF d'une tâche `livret_setlist`,
  `exporter_annote` ou `feuille_setlist` terminée, seulement sous `Exports/`), `web:acces_formation`
  (`formations/<uuid>/acces/`, « Qui voit cette formation ? »), `web:ajouter_a_une_setlist` (`oeuvres/<uuid>/setlist/`, §8.3),
  `web:mon_compte` (`mon-compte/`), `web:plus` (`plus/`), `web:mode`
  (`mode/`, POST ; en GET, l'accueil : c'est là que ramène une connexion redemandée), `web:apparence` (`apparence/`, POST ; en GET, « Mon compte ») et `web:manifeste` (`manifeste.webmanifest`, sans connexion) ;
- `comptes:connexion`, `comptes:deconnexion`, `comptes:premiere_connexion`, `comptes:comptes` ;
- `importation:liste`, `importation:verifier` (uuid), `importation:deposer`, `importation:explorer`
  (dossiers du NAS, par le serveur interne du worker) ; ajoutés par le module import :
  `importation:sections` (contenu de la liste, rechargé par htmx), `importation:groupe`,
  `importation:groupe_terminer` (uuid), `importation:etats` (`?uuid=…`), `importation:page` (uuid,
  page : `<uuid>/pages/<n>.jpg?largeur=200|400|800|1600[&bande=entete]`), `importation:pdf` (uuid),
  `importation:enregistrer`, `importation:valider`, `importation:ecarter`, `importation:reprendre`
  (uuid, POST), `importation:valider_sures` (POST), `importation:chercher_oeuvres` (`?q=`),
  `importation:parties_oeuvre` (uuid d'œuvre) ;
- `synchro:tablettes`, `synchro:ajouter_tablette`, `synchro:revoquer` (uuid), `synchro:installer_appli` ;
  ajoutés par le module synchro : `synchro:etat_code` (`ajouter/etat/`, fragment htmx du suivi de
  l'appairage), `synchro:renommer` (uuid, POST), `synchro:telecharger_appli` (`installer/partitions.apk`,
  l'APK pour la première installation). `synchro:installer_appli` et `synchro:telecharger_appli` sont
  **les seules pages ouvertes sans connexion**, et seulement depuis le réseau de la maison
  (`comptes/reseau.est_reseau_local`) : la tablette neuve télécharge l'APK sans avoir de compte sur le
  NAS ; la page publique ne montre que le bouton de téléchargement et les étapes d'installation (ni
  tablettes, ni code). Depuis Internet, sans session : page de connexion, comme partout, **sauf avec le
  lien du QR** de la page « Installer l'appli » : `https://…/tablettes/installer/?jeton=<jeton>`, un jeton
  signé (`synchro/installation.py`, `TimestampSigner` avec son propre sel) valable 30 minutes, qui ouvre
  cette page publique et l'APK, et rien d'autre (aucune session, aucune API). La page ouverte ainsi n'a ni
  en-tête, ni pied de page, ni lien vers le site ; `Referrer-Policy: no-referrer`, jamais gardée en cache,
  jeton masqué dans tous les journaux (§2.2). Jeton périmé ou faux : message clair et page de connexion
  (le jeton ne passe pas dans `next`). Sans adresse https, le QR donne l'adresse de la maison ; avec, un
  second QR replié donne celle de la maison (box qui ne revient pas sur sa propre adresse publique) ;
- `lecteur:partie` (uuid), `lecteur:setlist` (uuid) ;
- `connecteur:connexions` ; ajoutés par le connecteur : `connecteur:retirer` (pk du jeton, POST),
  `connecteur:effacer_inutilises` (POST, enregistrements sans jeton, §4.5), `connecteur:fermer_envoi` (pk de
  l'envoi, POST), `connecteur:envois` (`oauth/envois/`, POST sans session, secret temporaire, §14.1), `connecteur:mcp`, `connecteur:ressource`, `connecteur:serveur`, `connecteur:enregistrer`,
  `connecteur:autoriser`, `connecteur:jeton` ;
- `exploitation:etat`, `exploitation:sante`, `exploitation:sauvegardes`.

Branchement (socle) : web, connecteur et exploitation sont branchés à la racine (chaque route écrit son
préfixe). Espaces de noms réservés sans page : `api` (`api/v1/`, `synchro/urls_api.py`) et `fichiers`
(`fichiers/`, `lecteur/urls_fichiers.py`). Noms ajoutés par le socle : `web:styles` (`/aide/styles/`,
référence des composants de la charte), `comptes:changer_mot_de_passe`, `comptes:reinitialiser` (pk du
compte, POST). Chaque nom réservé mène à la page provisoire « Bientôt disponible »
(`web.vues_socle.bientot`) jusqu'à ce que son module le remplace ; `web/tests/test_adresses.py` vérifie
noms et préfixes (la page provisoire n'est attendue que pour les noms encore branchés sur `bientot`).

### 8.2 Règles communes

- **Administration et mode jeu** (`web/mode.py`) : mêmes adresses, deux présentations. L'administration montre tout ;
  le mode jeu a une navigation courte (Accueil, Formations, Morceaux, Setlists, Ajouter, Mon compte) et un accueil
  court (prochaines setlists et formations : celles où l'on a un pupitre ou qu'on a créées, sinon toutes celles qu'on
  voit). Un simple utilisateur est toujours en mode jeu ; un administrateur y passe
  par le bouton « Mode jeu » / « Administration » de l'en-tête (dans « Plus » sur un téléphone), retenu un an, appareil par appareil, par le cookie
  `mode`. Sous 1024 px de large, le bouton dit « Jeu » / « Admin » (le nom lu reste entier), 44 px de haut. En mode jeu, la fiche d'un morceau s'arrête à ce qu'on joue ; tout ce qui la
  change est replié sous « Modifier ce morceau » (`details#gestion`, ouvert par les adresses qui visent l'une de ses
  parties), l'import d'un dossier du NAS n'est pas proposé et les pages portent le nom du menu (« Morceaux »,
  « Ajouter »). **Les droits viennent du rôle, jamais du mode.** `web:mon_compte` réunit profil, mot de passe, tablettes,
  corbeille et historique ; `web:reglages` y renvoie un simple utilisateur. Icône d'écran d'accueil :
  `apple-touch-icon` et `web:manifeste` (`display: standalone`), sans service worker : hors réseau, le site ne
  s'ouvre pas.
- **Sans pupitre, une seule question** : quand on voit une formation sans y avoir dit ce qu'on joue, l'accueil, la page
  de la formation et ses setlists proposent « Choisir mon instrument » (`web:formation` avec `?pupitre=1` ouvre le
  dialogue « Ajouter un pupitre »), à la place d'une alerte « pas de partie » par morceau (`sans_pupitre`,
  `web/setlists_etat.py`). Un administrateur en administration la voit partout tant qu'il n'a aucun pupitre,
  puis seulement dans les formations qu'il a créées.
- **Réponse d'un formulaire au milieu d'une longue page** : quand l'adresse de retour vise une ancre, les messages
  suivent en haut de l'écran (`.messages.suivent`, `position: sticky`) pendant 12 secondes ; une erreur ou un
  avertissement reste jusqu'à ce qu'on le ferme.
- **Formulaire refusé** : il revient avec la saisie, dit que rien n'est enregistré (ou que le compte n'est pas créé…)
  et montre l'erreur sans qu'on la cherche : `montrerErreur` (`partitions.js`) amène le premier champ en rouge à
  l'écran, sous le message, et y place le curseur, même au bas d'une longue page, sous un volet replié ou dans un
  dialogue rouvert (`data-ouvrir`). Un formulaire au bas d'une page a une ancre dans son `action`.
- **Fenêtres** (`dialog.dialogue`) : `.dialogue-actions` reste collée en bas, opaque ; le contenu défile dessous, et une
  ombre au-dessus d'elle (`reste-a-defiler`, posée par `partitions.js`) dit qu'il en reste. La fenêtre tient dans la partie
  visible de l'écran, clavier d'un téléphone compris (`visualViewport` → `--hauteur-visible`, `--haut-cache`,
  `--bas-cache`). Une nouvelle fenêtre n'a rien à faire de plus que mettre ses boutons dans `.dialogue-actions` ; `e2e/roles.spec.js`
  ouvre toutes celles des pages en 1080x720, 390x664 et 390x320. Dans le lecteur, `.sommaire-entete` reste en haut et
  `.confirmation-actions` en bas.
- **En-tête du site** (ordinateur, iPad) : une ligne de 64 px posée sur la table, sans fond à elle ni filet ; l'onglet de la page
  est une pastille blanche, au mot plus gras et en couleur. Il reste collé en haut, opaque (la couleur de la table), sauf si la page
  a sa propre bande collée (`.bande-page`) ou si l'écran est bas. En-tête et pages ont la même largeur (`--largeur-page`, 90rem)
  et la même marge (`--marge` : 40, 28 ou 16 px). Le compte n'est qu'un rond à son initiale. Seuils en `em` (64em = 1024 px) :
  ils suivent la taille de texte du navigateur. Sous 1024 px (iPad debout), Tablettes et Réglages laissent la place à « Plus » ; en
  mode jeu, Accueil et Mon compte s'en vont (la marque et le menu du compte y mènent). `.messages` sans message ne prend aucune place.
- **Téléphone** (moins de 700 px) : pas d'en-tête, la page commence par son titre. Une barre flottante, comme dans l'appli, HTML
  et CSS seuls (`web/_barre_bas.html`), la même pour tous et dans les deux modes : Accueil, Formations, Setlists, Morceaux, Plus.
  `web:plus` (`plus/`) porte le reste selon le rôle : Import ou Ajouter (avec le nombre à vérifier, un point sur la barre), Tablettes, Corbeille, Mon
  compte, Réglages, Aide, le mode, Se déconnecter. Pas de barre dans le lecteur, sur les pages sans session, à
  l'impression, ni sur la vérification d'un import, qui a déjà sa barre d'actions. Le clavier la couvre sans la remonter.
  Ce qui est fixé en bas d'une page se pose à `var(--bas-libre)` du bord, ce qui est collé en haut à `var(--haut-colle)` : la place
  prise par la barre et par l'en-tête, 0 s'il n'y en a pas. Le fil d'Ariane y devient une flèche vers la page d'où l'on vient.
- Gabarit de base `web/templates/web/base.html` : en-tête (Bibliothèque, Import, Formations, Setlists,
  Tablettes, Réglages, « ? » vers l'aide du sujet de la page ; sur un téléphone, ce lien est au bas de la page), messages, contenu ;
  feuille de style `web/static/web/partitions.css`. Pages lisibles dès 320 px de large, texte à 130 % compris.
- **Charte du site** (modèle « Cartes ») : une table grise, des cartes blanches sans cadre ni ombre, chaque partition est une
  vraie feuille. Un seul bouton plein par écran. **Peu de texte** : une rangée = une icône, un titre court, au plus une valeur,
  jamais une explication ; ce qui s'apprend va dans l'aide. On n'abrège pas ce qui supprime, un problème de synchro, les droits, la
  première installation.
  - **Rangées** : `.lot` (carte) et `.entree` (toute la ligne se touche), `.titre-lot` (titre d'un groupe) ; plusieurs gestes par
    ligne : `.liste`. **Réglages** : `.interrupteur` (oui ou non), `.segment` (deux ou trois mots), `.menu` (au-delà). Un exemple de
    chacun dans `/aide/styles/`. Un champ ou un bouton n'a de trait que dans une carte (`--bord-champ`, `--bord-bouton`).
  - **Variables** en tête de `partitions.css`, une par rôle, redéfinies pour la nuit dans `nuit.css` ; jamais une
    couleur en dur ailleurs. `/aide/styles/` les lit dans la feuille elle-même ; un test vérifie les contrastes AA, jour et nuit.
  - **Apparence** (`web/apparence.py`) : claire, sombre ou comme l'appareil (par défaut), dans Réglages et Mon compte ; mêmes mots
    que l'appli (`Apparence.kt`). Retenue un an, appareil par appareil, par le cookie `partitions_apparence` (effacé par « Comme
    l'appareil ») ; le serveur le lit, donc la page arrive d'emblée comme il faut, connexion comprise. Aucune feuille ne teste
    `prefers-color-scheme` : le gabarit branche `web/nuit.css` (et `lecteur/nuit.css` pour les barres du lecteur) avec
    `media="screen"` (sombre), `media="screen and (prefers-color-scheme: dark)"` (comme l'appareil), ou pas du tout (claire).
    Toujours « screen » : on imprime avec les couleurs du jour. Le papier des partitions n'en dépend jamais (§8.4). La page
    d'erreur 500, sans gabarit ni cookie, suit l'appareil.
  - **Couleur d'une formation** : `style="{% couleurs_formation … %}"` sur un élément suffit, `--accent`, le bouton plein,
    les liens et `--sigle` y prennent cette couleur, jour et nuit. Ailleurs, le bleu de l'appli.
  - **Police** : Instrument Sans (graisses 400 à 700), servie par le NAS (`web/static/web/polices/`, licence OFL à côté),
    préchargée ; en attendant, une police de l'appareil ramenée à la même largeur (`size-adjust`). Gardée par le navigateur
    sans limite (`WHITENOISE_IMMUTABLE_FILE_TEST`) : une nouvelle version prend un autre nom de fichier. C'est celle de l'appli
    (§12.9), convertie en woff2 : ♭ et ♯ y sont ajoutés, l'apostrophe droite dessinée comme la courbe.
  - **Page d'une partition en petit** : `--page-vignette`, `--page-ombre`, et sur l'image `--page-filtre` et
    `--page-melange` : rien le jour ; la nuit, le papier s'éteint et les notes s'allument.
  - `theme-color` (`base.html`) et le manifeste reprennent `--papier` (vérifié par un test).
- `/lecteur/api/*` et `/fichiers/*` demandent une session ; toute méthode autre que GET exige
  l'en-tête `X-CSRFToken`. Ils ne redirigent jamais : sans session, 401 JSON
  `{"erreur": "session_expiree"}` ; CSRF invalide, 403 JSON `csrf_invalide`. Ordre des contrôles
  (décorateur `lecteur.views.api_session`) : session (401), méthode (405), CSRF (403) ; base occupée
  (`database is locked`) → 503 `serveur_occupe` avec `Retry-After: 5`.
- **Comptes** : `comptes:premiere_connexion` crée le premier compte ; libre si `est_reseau_local`,
  sinon elle exige le code de création (`comptes/creation_compte.py`, repris de triphotos : HMAC de la
  clé secrète, 16 caractères hexadécimaux, écrit dans le journal du conteneur tant qu'aucun compte
  n'existe). `comptes:comptes` (administrateur) ajoute un utilisateur (identifiant, nom affiché, couleur, mot de
  passe provisoire à changer à la première connexion, rôle, groupes visibles, partage des annotations : par défaut
  simple utilisateur, sans groupe ni partage), 12 comptes **actifs** au plus, et règle pour chacun le rôle, les groupes visibles, le partage des
  annotations, l'activité. La page envoie ce qu'elle montrait (`vu_…`) : seul ce qui a été coché ou décoché
  s'écrit. `web:acces_formation` est le même réglage vu d'une formation. Mot de passe
  oublié : un administrateur le réinitialise ; sinon `python manage.py reinitialiser_mot_de_passe
  <identifiant>` lancé par le Planificateur de tâches (documenté).
- **Dépôt web** : la page envoie un fichier par requête (au plus 3 à la fois, en JavaScript), avec la
  case « Ces photos forment une seule partition » (import groupé : `POST import/groupe/` → uuid, puis
  chaque fichier avec `groupe=<uuid>`, puis `POST import/groupe/<uuid>/terminer`). Les adresses de
  l'import appelées en JavaScript (`Accept: application/json`) répondent `{"import": {...}}` (201 à la
  création, 200 pour un envoi rejoué ou ajouté à un groupe) ou `{"message": "…"}` avec le statut (415
  type refusé, 413 + `"erreur": "fichier_trop_gros"`, 403 groupe d'un autre compte, 409 groupe fermé,
  422 proposition refusée) ; sans session, 401 `session_expiree` au lieu d'une redirection. Sans
  JavaScript, le formulaire envoie tous les fichiers dans une seule requête.
- **Aide intégrée** : source unique `aide/*.md` (18 sujets, dans cet ordre : demarrer, importer,
  verifier, formations, setlists, tablettes, reglages-tablette, lecture, liseuse, annotations, pedale,
  scene, mise-a-jour, tablette-pleine, tablette-cassee, ipad, sauvegardes, probleme ; liste
  `web/aide.SUJETS`, un test vérifie qu'aucun fichier n'est oublié et que les liens entre sujets mènent
  quelque part). Les pages qui décrivent les écrans de la tablette (`lecture`, `tablette-pleine`,
  `reglages-tablette`) n'écrivent en gras que des libellés de l'appli, tels qu'affichés ; un test
  Android (`LibellesAideTest`) vérifie que chacun existe dans `res/values` ou dans le code. Pour les 18
  pages, un test du serveur (`web/tests/test_libelles_aide.py`) vérifie que chaque texte en gras existe
  mot pour mot dans le site ou dans l'appli, sauf une liste d'exceptions motivées (insistance, libellés
  d'Android, d'iPadOS ou de DSM) : un bouton renommé fait échouer le test tant que l'aide ne suit pas. Servie par
  `web:aide` et copiée dans l'APK (`assets/aide/`, lisible hors ligne). Markdown restreint : titres,
  paragraphes, listes à puces ou numérotées sans imbrication (une liste numérotée coupée par un
  paragraphe reprend à son numéro, `<ol start>`), gras, italique, code, liens relatifs `sujet.md`.
- **Composants communs** (socle) : la page `/aide/styles/` montre chaque composant avec ses classes
  (`.bouton`, `.segment`, `.carte`, `.liste`, `.badge`, `.alerte`, `.vide`, `.tableau`, `dialog.dialogue`,
  `.zone-depot`, `.grille-miniatures`, `.sigle`…). Icônes : `{% icone "nom" taille titre="…" %}` (disponible
  sans `{% load %}`), sprite `web/icones.html` ; filtres `taille_lisible` et `duree`. Formulaires :
  `{% include "web/_formulaire.html" with formulaire=form %}`. JavaScript `web/partitions.js` :
  `Partitions.requete(url, {methode, donnees, formulaire})` (fetch avec `X-CSRFToken`, renvoie le JSON,
  lève `Partitions.ErreurRequete`), `Partitions.message(texte, niveau)`,
  `Partitions.confirmer(texte, {titre, bouton, danger})` (promesse d'un booléen) ;
  attributs `data-confirmer` (formulaires), `data-ouvrir-dialogue`/`data-fermer-dialogue`,
  `data-fermer-message`, `data-zone-depot`, `data-triable` (Sortable, poignée `.poignee`, événement
  `partitions:ordre`), `<dialog data-ouvrir>` (rouvert au chargement : formulaire renvoyé avec ses
  erreurs ; aucun script en ligne dans les pages), `data-statut-formation` (un `<select>` actif
  seulement si le `select[name=formation]` du même formulaire a une valeur). htmx 2.0.11 et
  Sortable 1.15.7 sont fournis dans `web/static/web/vendor/` (aucun CDN) ; htmx envoie le jeton CSRF
  par `hx-headers` sur `<body>`. **Session terminée pendant qu'une page est ouverte** : une requête
  htmx renvoyée vers la page de connexion (`data-adresse-connexion` du `<body>`) n'est jamais insérée
  dans la page : on y va pour de bon, avec `?next=` = la page en cours ; un 403 sans message JSON (jeton
  CSRF d'une autre session) affiche « La page a expiré : rechargez-la, puis recommencez. ».
- **Fiches ouvertes depuis un moment** : une fiche web (setlist, partie, œuvre, formation) peut rester
  affichée pendant qu'une tablette, Claude ou l'autre compte change la même ligne. Elle transmet donc,
  avec les champs du formulaire, les valeurs **affichées à son chargement** (`base`) : champs cachés
  `initial-<nom>` (`show_hidden_initial=True` sur les champs du formulaire, `ordre_lecture_texte` et
  `etiquettes_texte` compris ; Django les garde tels quels quand le formulaire revient avec une erreur),
  relus par `formulaire.base()` (`web.formulaires.AvecBase`, mêmes formats que `donnees()` / `champs()` ;
  une valeur de base qu'on ne sait plus relire, formation ou instrument passés à la corbeille, est
  ignorée ; une page sans ces champs, ouverte avant une mise à jour, écrit ce qu'elle envoie). La
  formation d'une setlist est choisie par son uuid (`to_field_name="uuid"`). La fonction partagée relit
  la ligne au moment d'écrire et n'écrit que les champs que la personne a changés : une seule règle,
  `bibliotheque.fiches` (`trier` décide champ par champ, `modifier` écrit une fiche d'œuvre, de formation
  ou de profil, appelée par `web.ecritures.modifier`), suivie aussi par
  `parties.modifier_partie(partie, champs, …, base=…)` et `setlists.enregistrer_setlist(donnees, …,
  base=…)` (§9) ; l'ordre des parties d'une œuvre passe aussi par `parties.modifier_partie`. Un champ
  changé des deux côtés est un conflit (§6.4.3) : la valeur de la personne gagne ; pour une setlist,
  l'ancienne est gardée dans « <titre> (version de <auteur>) » (attribut `version_gardee` de la setlist
  renvoyée, annoncé : « Pendant que vous la modifiiez, cette setlist a aussi été modifiée ailleurs
  (tablette, Claude ou une autre page). Vos changements sont enregistrés ; la version qu'ils remplacent
  est gardée dans la setlist « … » ») ; pour une partie, une œuvre ou une formation, elle est notée dans
  l'historique (« conflit », les deux valeurs dans le détail, et l'ancienne valeur écrite en clair dans
  la phrase, seule montrée par la page Historique : « … Valeur remplacée : titre « … ». » ; la fonction
  renvoie la liste des champs écrits avec `conflits`), et la page l'annonce : « Fiche enregistrée. Pendant que la page était
  ouverte, « Titre » avait aussi été changé ailleurs (tablette, Claude ou une autre page) : c'est votre
  saisie qui est gardée ; l'ancienne valeur est notée dans l'Historique. ». Une formation passée à la
  corbeille pendant que la fiche était ouverte : le formulaire revient, dialogue rouvert, avec « Cette
  formation n'est plus proposée (elle a peut-être été mise à la corbeille entre-temps) : choisissez-en
  une autre, ou « Aucune ». ». Rien de changé : « Rien n'a changé. », sans écriture. Seuls les champs
  modifiés sont enregistrés (`save(update_fields=…)`), jamais `pages`. Fins de ligne des notes et des
  descriptions ramenées à « \n ».
- **Messages** : ce qui s'est passé, puis ce que la personne peut faire, sans jargon ; le détail
  technique va au journal avec un numéro court affiché (« détail n° 4F2A »). Partout, y compris dans les
  `.txt` de `_erreurs/`.
- **Page introuvable, erreur** : `web/templates/404.html` (hérite de `web/page.html`, menu compris :
  « Cette page n'existe pas, ou plus : l'élément a peut-être été mis à la corbeille… », liens
  « Retour à la bibliothèque » et « Corbeille ») ; `web/templates/500.html` autonome (ni gabarit de
  base ni requête SQL : « Une erreur est survenue sur le NAS. Réessayez dans un instant ; si cela
  revient, ouvrez la page État »). Les API (`/api/v1/`, `/lecteur/api/`, `/fichiers/`) gardent leurs
  réponses JSON. Dans l'**historique**, une ligne dont l'œuvre, la formation ou la setlist est à la
  corbeille mène à la corbeille (« (à la corbeille) ») et non à sa fiche, qui n'existe plus ; un
  élément effacé pour de bon n'a pas de lien.

### 8.3 Pages particulières

- **Tableau de bord** (`web:accueil`) : le même corps pour l'administration et le mode jeu (`_accueil.html`, comme
  l'appli) : la prochaine setlist et ses premières pages (« Jouer la setlist » ; « 2 parties manquantes » pendant les 7
  jours qui précèdent la date), derniers ajouts, formations, setlists d'après ; deux colonnes à partir de 1024 px.
  L'administrateur a d'abord ce qui attend quelque chose de lui, une rangée chacun : imports à vérifier ou illisibles,
  tâches en erreur, fichiers altérés ou manquants, tablettes incomplètes, sauvegarde absente, abîmée ou trop ancienne.
  Ce qui va bien ne se dit pas.
- **Setlist** (`web:setlist`) : « Jouer » seulement s'il y a au moins un élément à montrer
  (`setlists_etat.se_lit`, sur l'accueil aussi) ; la réponse htmx à un ajout ou à un retrait remet le bouton
  (`_lire.html`, `hx-swap-oob`). Glisser-déposer pour l'ordre. La liste rendue porte l'ordre qu'elle
  affiche (`data-ordre-affiche` de `#elements`, clés des éléments) ; le déplacement l'envoie avec le
  nouvel ordre (`POST action=ordre, ordre=[clés], avant=[clés affichées]`). Si la liste a changé ailleurs
  depuis l'ouverture de la page (élément ajouté, retiré **ou déplacé**), ou si `avant` manque, rien n'est
  écrit (400) : « Pendant que la page était ouverte, cette setlist a changé ailleurs (tablette, Claude ou
  une autre page) : votre déplacement n'est pas enregistré. La liste à jour est maintenant affichée :
  refaites le déplacement. », et `setlist.js` remet aussitôt à l'écran la liste du NAS (Sortable avait déjà
  déplacé les lignes) : pas besoin de recharger la page. Chaque action sur les éléments
  (ordre, ajout, retrait, note) écrit avec `revision_attendue` = la révision lue au début de la requête
  (§9) : un changement arrivé entre-temps fait refuser l'écriture au lieu d'être remplacé (« … rechargez
  la page, puis recommencez. »). Retirer un morceau qu'une autre setlist à venir ne montrait que grâce à celle-ci, la jeter
  ou en changer la formation pose d'abord la question (§4.7). Setlist à confirmer (`deposee_par`) : alerte et bouton
  « Confirmer la setlist » pour son propriétaire et les administrateurs, une phrase pour les autres ;
  pour chaque compte, la partie trouvée (§7.2) de chaque élément et les manques ; l'état de
  chaque tablette (« prête » ou « N fichiers manquants », d'après `Appareil.etat`) ; durée totale et
  durée cumulée (somme des `duree_secondes`), celle-ci écrite sur chaque pause et sur le dernier morceau avant elle
  (« 9 min 30 · 18 min 10 depuis le début » ; « au moins 18 min 10 » si un morceau d'avant n'a pas de durée). Une ligne montre **ma** partie, puis ce
  qui manque, une seule fois pour plusieurs personnes (« Pas de partie : Sacha, Dominique ») ; la partie de chacun si je n'y joue pas.
  Les pauses n'ont pas de numéro (« · » à la place) : les numéros suivent les morceaux. Bouton
  « Dupliquer », proposé aussi sur la setlist d'un autre, qui se lit sans se changer (§4.7) (`POST action=dupliquer`, titre « <titre> (copie) » ou celui saisi, date vide ou
  saisie) : nouvelle setlist avec les mêmes éléments, mêmes type, heure, lieu et notes, même formation si elle
  n'est pas à la corbeille, par `setlists.enregistrer_setlist`.
  « Ajouter l'œuvre » propose chaque œuvre sous un libellé **unique** (`libelles_distincts`) :
  « Titre (Compositeur) », précisé seulement pour des homonymes (arrangements d'un même morceau) par
  « arr. … », le sous-titre, « éd. … », « répertoire de <formations> », puis « n° k ». Le champ caché de
  l'uuid est vidé à chaque remise à zéro du formulaire (un second clic n'ajoute rien) ; un champ vide ou
  un texte qui ne désigne pas exactement une proposition est refusé par le navigateur, avec un message en
  français (`setCustomValidity`). Dans la liste des morceaux, une œuvre arrangée montre « arr. … ».
- **Page d'une formation** (`web:ensemble`, `web/repertoire.py`, `formation.css`, `formation.mjs`), présentée comme dans
  l'appli : **un morceau = une vignette**, que l'on touche pour ouvrir sa partie. La **liste** est à un toucher.
  - **Bande collée en haut** (`_bande.html`) : le nom de la formation, qui ouvre le menu des autres (celles que l'on voit ;
    pour un administrateur, celles où il joue ou qu'il a créées, et « Toutes les formations »), le compte et mon pupitre
    dessous, la recherche, les instruments montrés, « En vignettes » / « En liste », « Gérer » (jusqu'à 1000 px : dans le
    menu de la formation). Quand la place manque, la recherche se resserre d'abord, puis le nom passe à la ligne. Le menu
    montre le carré de chaque formation (`{% sigle %}` : initiales des deux premiers mots qui comptent, `repertoire.sigle`).
    La couleur de la formation, calmée (`{% couleurs_formation %}`), est posée sur `<main>` : elle y remplace l'accent.
    Sur un téléphone couché, trop bas pour toute la bande, seule la recherche reste collée. Seuils en `em`, comme l'en-tête du site.
  - **Un morceau** (`_morceau.html`) : la miniature « titre » de ma partie (§6.1), le titre à l'article allégé, « Alto 1 »
    (ma partie, écrite seulement si le morceau en a d'autres à montrer), « À travailler », le compositeur, puis les autres
    parties de la famille en boutons (`familles.parties_montrees`, §7.4), **sur un seul rang**, dans l'ordre
    du §7.4. Ce qui n'y tient pas est derrière « +n », et d'abord les variantes (« Alto 1 (solo alto) » quand l'alto a
    déjà une partie).
  - **Vignettes** : l'image n'est jamais entamée. « ⋮ » est à droite du titre, l'étoile d'un favori dans un rond au coin de
    la page. Un titre sur deux lignes prend celle du compositeur. Plusieurs parties : deux feuilles dépassent derrière la
    page et, dessous, une rangée de boutons porte les autres parties, chacune à la largeur de son nom et 44 px au moins ;
    `formation.mjs` mesure ce qui tient, et abrège la première si elle est seule à tenir. « Tacet » s'écrit à la place de la
    page ; « Pas de partie pour moi » a un cadre en pointillés. Colonnes : trois au téléphone, deux avec plusieurs parties ou
    un texte agrandi ;
    cinq à sept ailleurs, trois à cinq avec plusieurs parties. Huit morceaux au plus (`PEU_DE_MORCEAUX`) : moins de colonnes,
    et on voit davantage de chaque page. Les archivés sont dans une zone plus sombre, d'un bord à l'autre de l'écran.
  - **Liste** : sur un écran large, une colonne par instrument, la même pour tous les morceaux, dans l'ordre du §7.4, les
    rares à la fin (`repertoire._colonnes`, `_repartir` : deux répartitions, tablette et ordinateur, écrites dans la page),
    et « 13 parties › » vers la fiche ; sur un téléphone, les parties sous le titre, mesurées comme en vignettes.
  - **« ⋮ » et « +n »** ouvrent le menu du morceau : « Alto 1, Ouvrir ma partie », les autres parties, « Toutes les parties »
    ou « Fiche du morceau », favori, setlist, archiver ; au téléphone, le haut de la page en grand au-dessus. Un seul `<dialog>` pour toute la page (`_actions.html`), rempli d'après la ligne touchée : 300 morceaux n'en
    portent pas 300. Une feuille en bas d'un téléphone, un menu à côté du bouton ailleurs. Il est placé à l'écran
    **avant** `showModal()`, sinon le navigateur fait défiler la page jusqu'à lui. L'étoile n'est écrite que sur un favori.
    Ses deux formulaires servent à tous les morceaux : `formation.mjs` en lit les champs au toucher (`htmx.ajax`) et la zone
    met les demandes à la file (`hx-sync="this:queue all"`), sinon un second morceau archivé avant la réponse au premier
    remplaçait sa demande.
  - **« Setlist »** (ici et sur la fiche, comme dans l'appli) mène à `web:ajouter_a_une_setlist` : les setlists que la personne
    peut changer, lues à ce moment-là (à venir, sans date, passées), et « Nouvelle setlist ». `morceaux.js` l'ouvre dans une
    fenêtre, une seule par page ; sans JavaScript, c'est une page. `ecritures.ajouter_a_la_setlist` met le morceau à la fin, sur la
    setlist relue dans la transaction. Refusé : la setlist d'un autre, un morceau qui y est déjà (deux touchers), une setlist à
    confirmer (l'écrire la confirmerait, §4.7). « Annuler » retire cet élément par sa clé, de la même façon, avec la question du §4.7 s'il le faut.
    La fenêtre ne répond pas au doigt pendant 400 ms après son ouverture (double toucher), et ne se referme qu'à la réponse.
  - **Recherche** : tous les morceaux sont dans la page, `formation.mjs` les filtre pendant la frappe d'après
    `data-cherche` (titre, sous-titre, compositeur, arrangeur, normalisés). Chaque mot demandé commence un mot du texte ;
    si aucun morceau ne va, il suffit qu'il y soit (`repertoire.trouver`, même règle en JavaScript, essayée des deux
    côtés). « / » y mène, « Entrée » ouvre le premier. Le filtre est refait après chaque réponse htmx et reste dans
    l'adresse (`?q=`, sans recharger) : « Retour » le retrouve. « Archivés » dit alors combien sont montrés. Sans
    résultat : un lien cherche la même chose dans toute la bibliothèque.
  - **En cours, puis « Archivés »** (`MorceauArchive`, pour cette personne et cette formation ; titre estompé mais
    contrasté à plus de 4,5). `POST action=archiver_morceau` (`oeuvre`, `archive` 1 ou 0) et `action=favori` renvoient en
    htmx le seul contenu de `#repertoire`, sans bouger la page (`overflow-anchor: none`), et hors bande le compte de la
    bande (`#compte-morceaux`) et le bandeau `#bandeau-annuler`, qui propose « Annuler » (effacé au bout de 12 s par
    `morceaux.js`). Deux touchers rapprochés : la zone elle-même n'est jamais remplacée (sinon la seconde réponse
    n'aurait plus de cible ; en-tête `HX-Reswap: innerHTML`), et l'en-tête `Partitions-Lu-A` (`vues/outils.fragment`,
    heure de lecture de la base) fait garder par `morceaux.js` la réponse la plus récente, dans quelque ordre qu'elles
    arrivent. De même sur la fiche d'un morceau (`#au-repertoire`).
  - **Retenu sur l'appareil** (cookies d'un an, lus par le serveur : la page arrive d'emblée comme il faut, puis
    l'adresse redevient simple) : `?instruments=` (mes, une famille ou tous) **par formation**, dans
    `partitions_instruments`, limité à l'adresse de cette formation (une valeur inconnue vaut « Mes instruments ») ;
    `?affichage=` (vignettes, ou liste) pour toutes, dans `partitions_affichage`.
  - **Sans JavaScript** : le serveur filtre (`?q=`), « ⋮ » et « +n » mènent à la fiche (où l'on archive, choisit un
    favori ou une setlist) ; en vignettes et sur un téléphone, les boutons passent à la ligne au lieu de se cacher ; chaque action redirige avec un message.
  - Dessous, « Gérer la formation » (membres, répertoire, statut, formation ; replié si le contexte `mode_jeu` est vrai) :
    chaque bouton suit `bibliotheque.droits`, et le serveur revérifie ; un administrateur y lit qui voit la formation, avec
    un lien vers la page Comptes. Une formation cachée répond 404.
- **D'où l'on vient** : la fiche d'une œuvre et le lecteur ouverts depuis une formation portent
  `?formation=<uuid>` ; `repertoire.formation_d_origine` n'accepte que l'uuid d'une formation en service et visible
  (jamais une adresse). La fiche prend alors la famille jouée dans cette formation et un fil d'Ariane qui y ramène ;
  « Fermer » du lecteur revient à `/formations/<uuid>/#morceau-<uuid de l'œuvre>`, y compris après « Autres parties ».
- **Fiche d'une œuvre** (`web:oeuvre`) : en haut, le haut de ma page, le bouton qui l'ouvre, les mêmes boutons de parties
  (la famille, puis « Autres instruments », repliés) et « Au répertoire de », où l'on archive pour soi (fragment `#au-repertoire`) ; l'ordre des parties (champ `Partie.ordre`) se change par les
  boutons « monter »/« descendre » (`POST action=deplacer_partie`, `partie`, `sens`) ou par
  glisser-déposer (`POST action=ordre_parties`, liste `ordre` des uuid) ; seules les parties dont le
  rang change sont réécrites, et seulement ce champ, par la fonction partagée `parties.modifier_partie`
  (historique « Ordre des parties de « … » changé. » ; jamais `ecritures.modifier`, qui réécrirait toute
  la ligne), et le rangement des fichiers est planifié si un fichier partagé change de « première
  partie » (§10.1). `POST action=reprendre_annotations` (`partie`) : voir §4.1. Pages doubles (§5.6.8) :
  `POST action=couper_pages_doubles` (toute l'œuvre, ou `partie`), `POST action=feuille_entiere` (`partie`), et
  `web:oeuvre_decoupe` (`oeuvres/<uuid>/pages-doubles/`), l'avancement redemandé toutes les 2 s par htmx tant que
  la découpe dure ; le résultat reste affiché une heure.
- **Livret** (`web:livret`, tâche `livret_setlist`) : pour un compte, dans l'ordre de la setlist : une
  page sommaire (avec liens), puis la partie trouvée de chaque élément, avec la rotation appliquée mais
  pas le rognage, et ses annotations (case cochée par défaut ; liens de saut exclus). Dans la marge haute
  de chaque page, l'en-tête « 3/14 · Titre · Trompette en Sib 2 · p. 1/2 ». Une page « Tacet : Titre »,
  « Pas de partie : Titre » ou « Entracte » pour chaque élément sans partie. Rangé dans
  `Exports/Livrets/<date> <titre> - <compte>.pdf` et téléchargeable. Le livret est aussi la solution
  hors ligne de l'iPad et de l'iPhone (ouvert dans Fichiers ou Livres) et la liasse papier de secours.
  Même bouton sur une œuvre (ma partie de l'œuvre). Pour un compte hors de son cercle (administrateur seulement), le
  livret se fabrique sans les annotations ; un export annoté ne se télécharge que dans le cercle de son compte.
  Les pages `web:livret`, `web:livret_oeuvre` et `web:exporter_annote` montrent les dernières
  fabrications (rechargées par htmx tant qu'une tâche avance ; chaque fragment rechargé renvoie aussi
  « hors bande » le bouton `#bouton-fabriquer`, qui se réactive quand le PDF est prêt, sans recharger
  la page) ; `POST` planifie la tâche (priorité 3,
  pas de doublon tant qu'une tâche du même objet et du même compte attend). Paramètres :
  `livret_setlist` `{"setlist"|"oeuvre": uuid, "utilisateur": pk, "annotations": bool, "par": pk}`,
  `exporter_annote` `{"partie": uuid, "utilisateur": pk, "par": pk}`, `feuille_setlist`
  `{"setlist": uuid, "par": pk}` ; résultat `{"chemin": "Exports/…", "resume": "…", "sha256": "…"}`,
  écrit par `fichiers.ecrire_nouveau` (jamais d'écrasement : « (2) » si le nom est pris).
  **Les exports ne s'empilent pas** : après une fabrication réussie, `web/exports.retirer_exports_remplaces`
  efface les fabrications précédentes du **même document** (`cle_document` : même type, même setlist ou
  œuvre ou partie, même compte, même choix d'annotations), seulement si leur fichier a encore le SHA-256
  noté dans leur tâche (§3.6 g) ; un export modifié, renommé ou déplacé à la main reste. La liste des
  « dernières fabrications » ne montre que les fichiers encore présents.
  Mise en page (`web/pdf/`) : chaque page copiée sans perte (`merge_transformed_page` de pypdf, liens
  et annotations PDF d'origine retirés), dans l'ordre naturel des pages, rotation appliquée, mise à
  l'échelle dans une feuille A4 portrait (paysage si la page tournée est plus large que haute) ; les
  annotations du compte sont dessinées par-dessus (reportlab), dans le repère du §5.5. Un fichier
  absent donne une page « Partition manquante : Titre » ; un élément `pause` ou `texte` une page avec
  son texte. **Export annoté** : même mise en page pour une seule partie, sans sommaire, dans
  `Exports/Annotés/`.
- **Feuille de setlist** (`web:feuille_setlist`) : une seule page A4, police d'au moins 24 pt : n°,
  titre, tonalité, tempo, durée, « → enchaîner », notes. En `GET`, fabriquée à la demande et envoyée
  au navigateur (rien n'est écrit sur le NAS) ; en `POST` (bouton « Feuille A4 » de la page de la
  setlist, ouvert dans un nouvel onglet), elle est montrée de même et la tâche `feuille_setlist`
  (priorité 3, pas de doublon en attente) en range une copie dans `Exports/Feuilles/<date> <titre>.pdf`
  (date de la setlist, sinon du jour ; la même pour tous les comptes) ; la page de la setlist donne le
  lien de la dernière (`web:telecharger`). Une
  longue setlist passe sur deux colonnes, puis une ligne par morceau, sans descendre sous 24 pt
  (au-delà : « … et N de plus »).
- **Bibliothèque** (`web:bibliotheque`) : une bande qui reste en haut (`.bande-page` : titre et nombre d'œuvres,
  recherche, « Filtres », « Gérer » : importer, nouvelle œuvre, il me manque), puis les morceaux. Sur téléphone, le titre
  s'en va en défilant et la recherche reste ; six morceaux entiers au moins se voient sans défiler, dès 320 × 568 (e2e).
  Les filtres sont repliés dans `#panneau-filtres` ; le bouton dit combien sont en place, et chacun
  s'affiche sous la bande en étiquette qui le retire (`recherche.filtres_poses`, un lien ordinaire : l'adresse sans ce
  filtre). « / » mène à la recherche (`bibliotheque.js`).
  Recherche instantanée (htmx, titre, compositeur, arrangeur, étiquettes, sans accents ; « l'homme », « homme », « lhomme »
  et « jveux » trouvent), filtres formation, statut au répertoire (toujours présent, désactivé et
  vidé, avec l'indication « Par formation », tant qu'aucune formation n'est
  choisie), instrument, genre, « où j'ai une partie », favoris, corbeille exclue ; tris titre,
  compositeur, derniers ajouts, durée ; 48 œuvres par page ; miniature « titre » de ma partie (§6.1, `{% vignette_titre %}`),
  titre à l'article allégé (`recherche.separer_article`), étoile seulement si favori. Page suivante ou
  précédente par htmx (`hx-get`, `hx-target="#resultats"`, `hx-push-url`). **Tout est dans l'adresse** (texte, filtres, tri,
  page) : un lien et « Retour » redonnent la même page. Trois précautions, car la même adresse sert la page et le fragment :
  `Vary: HX-Request` ; `est_htmx` faux quand htmx redemande une page qu'il n'a plus en mémoire
  (`HX-History-Restore-Request`) ; après un « Retour », `bibliotheque.js` remet dans les champs ce que dit l'adresse, que la
  page gardée par htmx ignore. Le champ de recherche ne lance rien quand on le quitte (`change` écouté dans le panneau
  seulement) : la même adresse entrerait deux fois dans l'historique. **Volume** : les œuvres sont
  filtrées et triées d'abord (aucun tri ne dépend de « ma partie »), puis seule la page affichée reçoit
  « ma partie », vignette et favori (`web/recherche.Resultats`, découpée par `Paginator`) ; le filtre
  « où j'ai une partie » calcule « ma partie » pour toutes les œuvres filtrées par
  `Correspondances.uuid_partie` (parties lues en tuples `values_list`, sans objet Django). Nombre de
  requêtes SQL indépendant du nombre d'œuvres (test `web/tests/test_recherche_volume.py`) ; moins
  d'une seconde pour 2000 œuvres de 25 parties.
- **Aide** (`web:aide`, `web:aide_sujet`) : `web/aide.py` lit `aide/<sujet>.md` et n'en rend qu'un
  sous-ensemble sûr de Markdown (titres `#` à `###`, listes, `>` en encadré, gras, italique, code,
  liens vers un autre sujet `x.md`, une adresse du site `/…` ou `https://…`) ; tout le reste est
  échappé.
- **Il me manque** (`web:manquants`) : œuvres du répertoire actuel et des setlists à venir sans partie
  qui corresponde à un pupitre de la personne connectée : c'est la liste de numérisation.
- **État** (`exploitation:etat`) : dernière sauvegarde et sa vérification, dernière vérification de la
  bibliothèque, âge du signe de vie du worker, tâches en erreur, espace libre du volume
  (`exploitation.outils.place_libre()`, `shutil.disk_usage('/bibliotheque')`, mesuré en direct, sans
  lire ni écrire la base). **Disque presque plein** (moins de 5 Go ou de 5 % libres) : la même alerte
  (`exploitation/_alerte_disque.html`, « Libérez de la place… ») s'affiche aussi sur le tableau de bord,
  la liste des imports et la page de vérification d'un import, car sur un disque plein le message d'un
  import en échec peut lui-même ne pas s'écrire (la base est sur le même volume). Une validation qui
  échoue faute de place (`OSError` `ENOSPC` ou `EDQUOT`, SQLite « database or disk is full ») écrit
  « Le disque du NAS est plein… Libérez de la place… » au lieu du conseil de réimprimer le PDF
  (`services.disque_plein`) ; au dépôt, l'erreur est journalisée en erreur et le fichier, resté dans
  « À importer », est repris au passage suivant. Ses boutons envoient un `POST` à la même adresse :
  `action=verifier` (tâche `verification`, priorité 3), `action=sauvegarder` (tâche `sauvegarde`,
  priorité 8), `action=relancer` avec `tache=<pk>` (tâche en erreur) ; une tâche déjà en attente ou en
  cours du même type n'est pas dédoublée. Pas de nom d'URL supplémentaire.
- **Sauvegardes** (`exploitation:sauvegardes`) : liste des sauvegardes (lue dans
  `Reglage("inventaire_sauvegardes")`, l'app ne voyant pas `/sauvegardes`) et la commande exacte à copier
  dans le Planificateur de tâches pour en restaurer une (§10.3) ; `POST action=sauvegarder` comme
  ci-dessus.
- **Imports** (`importation:liste`) : sections « À vérifier » (avec « Valider les imports sûrs (N) »),
  « En cours » (avancement de l'analyse, copies de dossiers), « Erreurs » (vérifier à la main si le
  PDF s'ouvre, relancer l'analyse, écarter) et « Derniers imports traités » (30 jours) ; rechargée
  toutes les 3 s tant que quelque chose avance.
- **Vérification** (`importation:verifier`, `importation/static/importation/verification.js`) : les
  pages dans l'ordre, regroupées par partie ; une bande d'en-tête agrandie au début de chaque partie,
  les miniatures de toutes les pages, un bouton ✂ entre deux pages pour couper ou réunir, les pages
  ignorées en bandeau ; pour chaque partie : instrument (liste filtrable, synonymes compris), pupitre,
  transposition, clé, type, tonalité, œuvre (existante, proposée ou nouvelle), libellé (le libellé
  automatique en exemple, `importation/static/importation/libelles.js` passe `contrats/libelles.json`),
  « nouvelle version d'une partie existante » ; enregistrement automatique ; raccourcis J/K, N, I, P,
  T, X, R, C, ?, Ctrl+Entrée (valider et passer au suivant).

### 8.4 Lecteur web

- Lecture en ligne seulement (iPad, ordinateur) : mêmes thèmes, mêmes règles d'affichage (§5.3), ordre
  de lecture, demi-page, pédale/clavier, annotations des deux comptes affichées, et les mêmes outils
  d'annotation que l'appli, au stylet, au doigt ou à la souris. Le mode hors ligne est assuré par le **livret** (§8.3), pas par un service
  worker (qui exigerait HTTPS et que Safari efface).
- Lecture des annotations : `GET /lecteur/api/annotations?partie=<uuid>` (objets au format §6.2,
  révision comprise). Écriture : `POST /lecteur/api/synchro` accepte **exactement** le corps et renvoie
  exactement la réponse de `POST /api/v1/synchro` (§6.4), et appelle la même fonction. Le JavaScript
  ne tient un changement pour enregistré qu'après avoir lu le statut `applique` ou `conflit` ; les
  changements non acquittés restent dans IndexedDB, repartent au retour du réseau, et un bandeau en
  affiche le nombre (sans la position de lecture, qui part sans se dire). Hors ligne, les outils d'annotation sont désactivés (« Hors ligne : lecture
  seule »).
- PDF : `/fichiers/<sha256>.pdf` (session, même service `Range` que §6.1), miniatures
  `/fichiers/<sha256>/pages/<n>.jpg` (page entière, ou son titre avec `?cadre=titre`, §6.1) ; PDF d'affichage d'une partition reçue (élément `fichier` d'une
  setlist) : `/fichiers/imports/<uuid de l'Import>.pdf` (`fichiers:import_pdf`, session, `Range`).

Précisions (module lecteur) :
- **Adresses** : `lecteur:partie` et `lecteur:setlist` (session ; sinon redirection vers la
  connexion comme les autres pages ; 404 pour un objet inconnu ou à la corbeille) ; `lecteur:api_annotations`,
  `lecteur:api_synchro` ; ressources `lecteur:symboles` (`/lecteur/ressources/symboles.json` :
  `{"symboles": {nom: [chemins SVG « d »]}}` lus dans `contrats/symboles/`) et `lecteur:police`
  (`contrats/polices/NotoSans-Regular.ttf`) ; `fichiers:pdf` et `fichiers:miniature`
  (`?largeur=200|400|800|1600`, 400 par défaut, ou `?cadre=titre[&rotation=90][&zone=0-510]` ; autre valeur 400,
  page absente 404, fichier absent du disque 503 `fichier_indisponible`), dont les gabarits écrivent l'adresse par
  `{% vignette sha256 page largeur %}` et `{% vignette_titre partie %}` (une Partie lue avec son fichier, ou
  `{"sha256", "pages", "ordre_lecture"}` ; aucune requête ; vide sans partie) ; `fichiers:import_pdf` (le PDF d'affichage de l'Import, celui
  que la tablette a envoyé ou fabriqué, §6.7 ; 404 `fichier_introuvable` si l'import est inconnu ou
  si son PDF n'est pas, ou plus, sur le disque ; lu par `bibliotheque/fichiers.chemin_absolu`, donc
  jamais hors de la bibliothèque). La page est autonome (pas le gabarit de base, plein écran) ;
  sa configuration (parties, position de lecture, comptes, adresses, erreurs du contrat) est écrite en
  JSON dans `<script id="config-lecteur">`.
- **`GET /lecteur/api/annotations?partie=<uuid>`** → `{"partie", "revision", "objets"}` : les
  annotations non supprimées **des deux comptes** (`echanges.serialiser`, format §6.2), par révision
  croissante ; `revision` = compteur global lu avant les objets ; 400 uuid illisible, 404 partie
  inconnue (`{"message"}`). **`POST /lecteur/api/synchro`** : corps de plus de 1 Mo ou plus de 200
  changements → 413 `requete_trop_grosse` ; JSON illisible → 400 `{"message"}` ;
  `appliquer_changements(via="web", appareil=None)`.
- **JavaScript** (`lecteur/static/lecteur/`, modules ES sans outil de construction) :
  `geometrie.mjs`, `navigation.mjs`, `ordre_lecture.mjs` (passent les mêmes cas que Python et Kotlin :
  `geometrie_page.json`, `modes_de_page.json`, `setlist.json`, `ordre_lecture.json`), `themes.mjs`,
  `annotations.mjs`, `outils.mjs` (outils, couleurs, tailles et symboles de l'appli : un test les compare à
  `Outils.kt`, `Symboles.kt` et `contrats/symboles/`), `selection.mjs` (lasso, déplacement),
  `historique.mjs` (annuler, rétablir), `modifications.mjs` (changements envoyés, relus et rejoués),
  `zoom.mjs` (agrandissement), `file_envoi.mjs`, `selecteur.mjs` (choix d'une autre partie, partitions
  reçues) : fonctions pures testées ; `palette.mjs` (contenu de la palette), `rendu.mjs`, `lecteur.mjs`. Tests `node --test`
  (`lecteur/tests/js/*.test.mjs`, lancés par `lecteur/tests/test_javascript.py`, qui échoue en CI si
  Node manque). pdf.js **6.5.438**, variante legacy (Safari), copié tel quel avec sa licence dans
  `vendor/pdfjs/` (`LISEZMOI.md` : source et empreinte) ; aucun CDN.
- **Rendu** : chaque page est rendue par pdf.js dans un canevas à la densité de l'écran (au plus 2,
  au plus 8 mégapixels par canevas), rognage et rotation dans la matrice de rendu (§5.3) ; cache des
  8 derniers canevas et des 4 derniers documents ; l'écran suivant est préparé à l'avance et
  l'ancien reste affiché jusqu'à ce que le nouveau soit prêt. **Page qui ne vient pas** (PDF sorti
  du cache et NAS injoignable, WL-01) : pas de page blanche, un message dans son cadre, sans fenêtre
  (« Cette page n'a pas pu être chargée : le NAS ne répond pas. Elle reviendra dès que le réseau sera
  rétabli. Sans réseau, utilisez le livret de la setlist… ») ; l'échec réseau fait passer hors ligne
  (sonde toutes les 15 s, même si le navigateur se croit en ligne) et le retour en ligne (événement
  `online` ou sonde) réaffiche la page, le cache ayant oublié l'échec. Le cache reste de 4 documents :
  garder toute une setlist en mémoire ferait fermer l'onglet par Safari sur iPad ; la lecture sans
  réseau reste celle du livret.
- **Agrandir** : de 1 à 4 fois, en pinçant, avec Ctrl + molette, ou par les boutons − et + du
  menu ; la page web, elle, n'est jamais agrandie par le navigateur. C'est une transformation de
  l'**écran** `z × p + (x, y)` appliquée après la mise en page : à 1, rien ne change (`contrats/`
  intacts) ; agrandi, le toucher, les traits et la gomme se servent des mêmes morceaux d'écran,
  agrandis (`zoom.agrandirMorceau`), et l'épaisseur enregistrée ne dépend pas du zoom (§5.5). Jamais
  hors du papier ; sous 1,05, retour exact à la page entière. En lecture, un doigt qui glisse déplace la
  page ; toucher, pédale et boutons tournent, en gardant l'agrandissement et la place en largeur, et
  arrivent en **haut** de la page (un lien, sur l'endroit visé). En défilement, on glisse d'une page
  à l'autre et une pression avance de 90 % de ce qu'on voit. La pastille « 150 % · Page entière » n'est là
  qu'agrandi. Rien n'est enregistré : autre morceau, autre affichage, iPad tourné, page tournée d'un
  quart de tour → page entière ; la palette ouverte ou fermée garde la place et la taille de ce qu'on
  regarde. Rendu : pendant le geste, le canevas de la page entière est étiré par CSS ; ensuite, seule la
  partie visible est redessinée, à la densité de l'écran (canevas « détail », jamais plus grand que lui,
  4 au plus, mémoire rendue aussitôt), par-dessus l'image étirée : jamais de page blanche. Écran lent
  (`update: slow`, liseuse) : aucune image pendant le geste, puis une seule, déjà nette ; l'image étirée
  ne se montre que si la nette tarde plus d'une seconde. Si la page change sous les doigts (pédale,
  bouton), le geste repart de ce qu'on voit ; un autre morceau l'arrête jusqu'à ce qu'ils se lèvent. Après
  un lien, « Retour » et « précédente » remettent ce qu'on regardait ; « suivante » arrive en haut.
- **Jamais une page blanche sans texte** : tant que rien n'est prêt, « Préparation de la partition… » et
  « Fermer » (`#chargement`, écrit dans la page, montré après 0,4 s) ; setlist vide ouverte quand même, ou
  lecteur qui n'a pas pu démarrer : un avis en grand, quoi faire et « Fermer » (`montrerAvis`), le menu ne
  gardant que « Fermer ». Un texte de setlist vidé s'appelle « Texte vide ». Morceau hors de vos groupes, à
  la corbeille, supprimé ou sans partie : la page de l'élément le dit (§12.6).
- **Thèmes** : mêmes six thèmes que l'appli, par matrice de couleurs appliquée aux pixels après le
  rendu (comme `ColorMatrix`, §12.5) : le blanc devient le « papier » et le noir l'« encre » —
  sépia (244, 236, 216) / (59, 47, 37), gris clair (218, 218, 218) / (20, 20, 20), anthracite
  (43, 45, 48) / (226, 226, 226), noir (0, 0, 0) / (255, 255, 255) ; contraste élevé : seuil d'Otsu
  sur une copie de 256 px, gain 16. Avec anthracite et noir, le calque des annotations est inversé
  (`invert(1) hue-rotate(180deg)`), pour garder l'encre claire sur fond sombre et les teintes.
- **Annotations** : texte et symbole restent droits à l'écran quelle que soit la rotation (seul leur
  point d'ancrage suit la page) ; texte en Noto Sans, `taille` = hauteur de ligne = 1,362 corps
  (ligne de base à 1,069 corps sous le haut, métriques de la police). **Outils**, ceux de l'appli :
  stylo, surligneur, gomme, sélection, texte, symboles, lien ; mêmes couleurs, épaisseurs et tailles
  (`outils.mjs`), retenues outil par outil (préférence `outils`) ; au stylet (Pointer Events, Apple
  Pencil, pression ; un surligneur garde la même largeur partout) ou à la souris ; au doigt tant
  qu'aucun stylet n'a été vu (case « Dessiner au doigt »). **Mes annotations seulement** : toute
  écriture passe par `ecrivain`, qui refuse celles d'un autre compte ; les toucher avec la gomme, le
  lasso ou le lien donne une annonce brève, sans fenêtre (« Cette annotation est celle de
  <nom> : vous ne pouvez gommer que les vôtres. ») ; l'outil texte, lui, en ouvre un nouveau par-dessus,
  comme l'appli. **Annuler et rétablir** : règles de l'appli — un
  geste est une action (tout un passage de gomme, toute une sélection), 100 au plus, pour la partie
  affichée et les gestes faits ici (page tournée à la pédale au milieu d'un geste : un trait se termine sur
  la sienne, un passage de gomme au changement de morceau) ; une suppression défaite recrée l'annotation
  sous un nouvel uuid (§6.4.3) ; un geste défait hors de vue est annoncé (« Annulé sur la page 1. »). **Sélection** : un
  lasso prend un trait dont la moitié des points y sont, le reste par son milieu ; glisser le cadre (au
  moins 44 px) déplace le tout, sans sortir de la page, et n'écrit qu'au relâcher. **Symbole** : posé au
  toucher (pas par une main posée plus de 700 ms). **Lien** : un rectangle de plus de 24 × 16 px, puis un
  formulaire **dans la palette** (page, hauteur d'arrivée, libellé) ; toucher un de ses liens ou de ses
  textes avec le même outil le modifie, en gardant les champs inconnus. Clavier : Ctrl+Z, Maj+Ctrl+Z ou
  Ctrl+Y, Suppr (sélection), Échap (formulaire, puis sélection, puis outil). **Ce qui attend** dans la file
  est rejoué par-dessus toute lecture du serveur (`modifications.fusionnerLecture`) : une réponse
  partie avant un geste ne le fait pas disparaître de l'écran. Seule la file dit ce qui attend, car une
  autre page du site peut l'envoyer : un changement parti pendant une lecture fait relire, et un changement
  déjà reçu n'est jamais rejoué (il effacerait à l'écran ce qu'une tablette a écrit depuis).
  **Paume et second doigt** : un doigt posé pendant qu'un stylet écrit, ou pendant un trait ou un
  gommage déjà commencé, est ignoré (même case cochée) et le trait en cours continue ; la main posée
  juste avant le stylet commence un trait au doigt qui est abandonné, sans être enregistré, dès que le
  stylet touche (case décochée : son geste est annulé, elle ne tourne pas la page en glissant pendant
  l'écriture). Jamais deux traits à la fois. **Deux doigts** (sans stylet posé) agrandissent et déplacent,
  sans rien écrire ni effacer, même si l'un d'eux touche la palette, la pastille ou la ligne de coupure
  (les doigts se comptent sur tout l'écran) : un doigt n'écrit qu'après 10 px de chemin (un petit rond sur
  place compte) ou au relâcher (point) ; un trait né depuis moins de 150 ms et de moins de 40 px quand le
  second doigt se pose est abandonné au profit du pincement, comme tout lasso, déplacement ou rectangle
  commencé au doigt (rien n'est encore écrit) ; un doigt immobile depuis 700 ms est une
  main posée (il n'écrit pas, et ne pince pas avec le doigt qui écrit). Le stylet levé, quel que soit
  l'outil, les doigts sont ignorés 400 ms, ainsi qu'un second doigt posé dans la foulée. Outil texte :
  la saisie s'ouvre au relâcher du pointeur qui l'a demandée ; Entrée ou toucher ailleurs l'enregistre,
  Échap l'abandonne (un seul point de sortie). **Palette** : deux rangées — les sept outils, annuler et
  rétablir ; puis les réglages de l'outil choisi, ou la sélection, ou le lien en cours, avec les pages
  (seulement quand le doigt écrit : il ne les tourne plus), les options et « Terminer ». Sa hauteur ne
  change pas d'un outil à l'autre, sauf pour les 25 symboles (une rangée de plus couché, deux debout) et
  le formulaire d'un lien ; cibles de 44 px ; sur un téléphone, les rangées glissent de côté. Les options
  (« Dessiner au doigt », « Annotations partagées avec vous », « Barre en haut » ou « en bas ») se
  déplient d'un toucher. Elle est en haut en paysage, en bas en portrait ; le choix de la personne est
  retenu (préférence `palette`). Elle **ne cache jamais la musique** : tant
  qu'elle est ouverte, la scène lui laisse sa bande (variables CSS `--reserve-palette-haut` /
  `--reserve-palette-bas`, calculées par `majPalette`) et les pages se rangent dans le reste de
  l'écran, quels que soient l'orientation et le mode (une page, deux pages, demi-page, défilement) ;
  elles reprennent toute la hauteur quand on la ferme (K3 : en paysage 1024 × 768, la palette sur
  deux rangées cachait le titre et la première portée). En bas, le bandeau d'état, « Ensuite » et
  « Retour » remontent au-dessus d'elle. **Même mode, autre taille d'écran** (palette ouverte, déplacée ou
  fermée, iPad ou fenêtre tournés, page tournée) : on reste au même endroit — vue demi-page, « Retour » d'un
  lien et, en défilement, même hauteur dans la page (`navigation.redimensionner`, propre au lecteur web,
  testé par node). Choisir un autre affichage dans le menu suit, lui, la règle commune
  (`changer_mode`, §12.6 : haut de la position, sans demi-page ni « Retour »). Les traits sont simplifiés (Douglas-Peucker,
  0,0004) et arrondis à 5 décimales. Les annotations de l'autre compte sont affichées (case
  « Annotations partagées avec vous »), jamais modifiables.
- **File d'envoi** : IndexedDB `partitions-lecteur`, magasin `changements` (clé `id_changement`,
  index `compte`), lots d'au plus 200 changements et 900 Kio ; `age_ms` n'est envoyé que s'il a été
  mesuré dans la même page (`performance.now()`), sinon le serveur prend l'heure de réception ;
  réessai de 5 s à 60 s, et `Retry-After` respecté. Jamais deux changements du même objet dans un lot :
  la suite d'un geste part après l'accusé de son début (sinon, un `erreur_serveur` passager sur une création
  ferait refuser son déplacement pour de bon, et une réponse perdue ferait croire à un conflit) ; une
  suppression prend alors la révision que le serveur vient de donner : annuler un trait à peine tracé n'est
  pas un conflit (`aJour`). Sans IndexedDB (navigation privée), la file
  reste en mémoire et le bandeau demande de garder la page ouverte jusqu'à l'envoi. Les uuid sont
  tirés par `crypto.getRandomValues` (pas de `randomUUID` hors HTTPS, à la maison). Hors ligne
  (échec réseau, y compris d'un PDF), sondage toutes les 15 s ; le bandeau dit d'abord « Hors ligne : les
  pages déjà affichées restent lisibles, les autres reviendront avec le réseau. » pendant 6 s, puis se
  réduit à « Hors ligne » : il reste là toute une soirée (NAS éteint à 20 h) et ne doit ni cacher la
  dernière portée ni couper « Ensuite : … » (`placerBandeauEtat` le range au-dessus s'ils se touchent) ;
  la phrase entière reste dans l'infobulle et dans le menu (`#conseil-hors-ligne`). Les outils
  d'annotation sont grisés (« Hors ligne : lecture seule »). L'envoi d'un lot et le tri de la file selon les résultats
  sont dans `file_envoi.envoyerLot` (testé par node), partagé par le lecteur et par
  `envoi_differe.mjs` : ce module, chargé par le gabarit de base pour une personne connectée (uuid du
  Profil), envoie depuis **n'importe quelle page du site** les modifications restées en attente quand
  le lecteur a été fermé, avec un message tant qu'elles attendent (il ne crée jamais la base IndexedDB).
  Il passe les réponses du serveur aux lecteurs ouverts dans d'autres onglets (`BroadcastChannel` `partitions-lecteur`, `ouvrirCanal`),
  qui se mettent à jour aussitôt ; sans ce canal (vieux Safari), ils le font en relisant les annotations.
  **« Fermer »** : enregistre la position de lecture, tente un dernier envoi (8 s au plus) ; s'il reste
  des modifications (position de lecture exclue), un dialogue le dit (« 1 modification n'est pas
  encore enregistrée sur le serveur… ») avec « Rester ici » et « Fermer quand même ». `beforeunload`
  seulement sans IndexedDB (file en mémoire : seul cas où fermer perd quelque chose). **Partie mise à
  la corbeille pendant la lecture** : le serveur garde la modification avec elle (§6.4.3) et renvoie
  l'objet `supprime=true` ; le lecteur n'en reprend pas la révision, annonce « Cette partie a été mise
  à la corbeille : vos réglages sont gardés avec elle et reviendront si on la restaure. » et refuse
  ensuite rotation et coupure avec le même motif.
- **Lecture** : clavier et pédale — → ↓ Page suivante Espace : suivante ; ← ↑ Page précédente
  Maj+Espace : précédente ; R ou ⌫ : retour après un lien ; N / P : morceau suivant / précédent ;
  Début : première page ; F : plein écran ; Échap : ferme le menu. Anti-rebond de 250 ms par touche,
  répétition automatique ignorée. Listes « Affichage » et « Papier » du menu : choisies à la souris
  ou au doigt, elles rendent le focus au document ; tant qu'une liste a le focus, Échap ferme le menu
  et les touches de pédale (Page suivante, Page précédente, Espace) tournent la page. Les flèches (autre
  réglage courant des pédales) tournent la page si la liste a été ouverte à la souris ou au doigt puis
  refermée sans rien changer ; elles restent à la liste si ses choix sont encore déroulés ou si l'on y est
  arrivé au clavier (Tab). Toucher : bande du haut = menu, tiers gauche = précédente, reste =
  suivante, lien = saut ; balayage horizontal ; molette (défile en défilement continu, tourne la page
  ailleurs). « Pivoter la page » et le déplacement de la coupure écrivent `Partie.pages` (changement
  `partie` avec `base`). Hors setlist,
  la position est mémorisée (`Lecture`, uuid déterministe, 4 s après le dernier changement) et la
  partie rouvre à `derniere_position`. Le repère court (« n°/total », « p. 2/3 ») reste affiché ; le
  titre du morceau s'y ajoute 4 s à chaque changement. L'écran reste allumé par l'API Wake Lock
  quand le navigateur la permet (HTTPS seulement) ; sinon (adresse http de la maison), le menu
  affiche une ligne discrète, sans fenêtre (`#conseil-veille` : « À cette adresse, l'écran peut se
  mettre en veille pendant la lecture : réglez le verrouillage automatique de l'appareil (voir
  l'aide) »), et l'aide iPad dit quel réglage changer. Un élément `fichier` de setlist affiche le PDF
  d'affichage de l'import (`fichiers:import_pdf`, clé `import:<uuid>` dans la configuration
  `recues`), **en lecture seule** : pas d'annotation ni de rotation tant qu'il n'est pas rangé (les
  outils l'annoncent : « Partition reçue, pas encore rangée : lecture seule. Rangez-la depuis la page
  Import pour l'annoter. »). Une fois l'import rangé, l'élément devient une œuvre (§5.4) et se lit
  comme les autres ; si le PDF de l'import manque, la page « Partition reçue sur une autre tablette, pas
  encore rangée » reste.
- **Autres parties** : bouton « Autres parties » de la barre (et sur les pages spéciales « Pas de
  partie » et « Tacet ») : une fenêtre liste les parties actives du morceau, « Pour vos pupitres »
  d'abord (celles qui correspondent à un pupitre du compte, §7) puis « Les autres parties ». Hors
  setlist, choisir ouvre `lecteur:partie` de cette partie ; dans une setlist, la partie remplace la
  trouvée **pour ce morceau et cette lecture seulement** (rien n'est enregistré : pour changer de partie
  pour de bon, la fiche de l'œuvre écrit un `ChoixPartie`). L'annonce « Grille : affichée pour ce
  morceau. » est une annonce **du morceau** : elle s'efface dès qu'on passe à un autre morceau, comme
  les autres annonces qui parlent du morceau affiché (partition reçue en lecture seule, partie à la
  corbeille, gomme sur l'autre compte) ; celles de l'envoi et du réseau gardent leur durée.
- **Essais de bout en bout** : `e2e/serveur_essai.py` (seul lanceur, pour les pages web comme pour le
  lecteur) crée une installation jetable (dossier temporaire, `donnees_demo --forcer`, puis chaque
  `e2e/*_donnees.py`), la sert sur le port 8622 (`E2E_PORT`) et lance aussi le worker (livrets) ;
  identifiants fixes dans `e2e/lecteur-donnees.json` et `e2e/import-donnees.json` (page de vérification
  d'un import, `e2e/import-verification.spec.js`), pages doubles dans `e2e/pages-doubles.spec.js`, page d'une formation dans `e2e/formation.spec.js`, administrateur et utilisateur dans `e2e/roles.spec.js`. `npx playwright test` dans `e2e/` (Chromium
  ordinateur et émulation d'iPad, Apple Pencil simulé par des Pointer Events `pen`).

## 9. Fonctions partagées (seul point d'entrée des écritures)

```python
# bibliotheque/historique.py
tracer(action, objet, *, par, via, resume, details=None, appareil=None)
# bibliotheque/corbeille.py
mettre_a_la_corbeille(objet, *, par, via, appareil=None) -> lot ; restaurer(objet, *, par, via, appareil=None) -> n
vider_corbeille(*, par, lots=None) -> {"lignes", "fichiers", "seuil"} ; lots_a_vider()   # tâche « vider_corbeille »
tete_du_lot(lot) -> objet ou None   # la ligne mise directement à la corbeille (celle que restaurer() reçoit)
# bibliotheque/revisions.py
prochaine() ; enregistrer_tous(objets)
# bibliotheque/echanges.py
tirer(depuis, limite, complet=False, *, compte, deja_vu=0) ; appliquer_changements(changements, *, utilisateur, appareil, via, horloge_envoi)
serialiser(objet) ; nue(objet) ; relire(modele, **filtre)   # format §6.2 ; RequeteTropGrosse (> 200 changements : 413)
# bibliotheque/fichiers.py
ecrire_nouveau(chemin_rel, flux, *, racine=None) -> chemin_rel_final ;
deplacer(src, dst_rel, *, racine=None, mise_a_jour=None) -> chemin_rel_final ;
copier(src_absolu, dst_rel) ; parcourir(racine, *, extensions=None) ; NOMS_IGNORES ; §3.2 et §3.6
retirer_dossier_vide(dossier_rel) -> [retirés] ; supprimer_export(chemin_rel, *, empreinte) -> bool   # §3.6 f, g
# bibliotheque/miniatures.py   cache <DONNEES>/cache/miniatures/<sha[:2]>/<sha>/<page>-<largeur>.jpg
#                              et <page>-titre[-r90][-z0-510].jpg
miniature(sha256, page, largeur)        # largeur ∈ {200, 400, 800, 1600} ; page 0 = première
                                        # lève Fichier.DoesNotExist, PageIntrouvable, ValueError
miniature_titre(sha256, page, rotation=0, zone=None)   # 560 × 728, le haut de la page sur toute sa largeur (§6.1)
planifier_manquantes(depuis=None)       # d'avance, appelée par le worker seul (§10.1)
premiere_page(pages, ordre_lecture=None) -> (page, rotation) ; lire_cadre(rotation, zone) ; nom_titre(…)
# bibliotheque/cadrage.py
image_titre(image) -> image             # niveaux de gris ; pure, jamais d'exception
# synchro/fichiers.py   (seul service des fichiers, lecture seule du disque ; API v1 et lecteur web)
servir_fichier(request, sha256) ; servir_miniature(request, sha256, page)   # §6.1, après le contrôle d'accès
# synchro/erreurs.py
reponse_erreur(code, *, cause="", entetes=None, niveau=INFO)   # erreur JSON de contrats/erreurs.json
erreurs_contrat()                       # toute la liste fermée (réponses et refus par changement)
# bibliotheque/taches.py
planifier(type, parametres, priorite=5)
@gestionnaire("type")                   # dans <app>/taches.py ; gestionnaire_de(type) pour le worker
@apres_plantage("type")                 # facultatif : fonction(tache, definitif) si la tâche a fait tomber le worker (§10.1)
# bibliotheque/correspondance.py
correspond(partie, pupitre) ; ma_partie(utilisateur, oeuvre, ensemble=None) -> Partie | TACET | None
# bibliotheque/droits.py   (§4.7)
visibles(compte, modele, *, tablette=False) -> QuerySet ; est_visible(compte, objet) ; Regard(compte, *, tablette=False, commun=None)
LectureCommune()   # partagée par les Regard d'une même opération ; à jeter dès que quelque chose est écrit
est_administrateur(compte) ; administrateur_requis (décorateur de vue) ; cercle(compte) ; comptes_visibles(compte)
verifier_suppression, verifier_restauration, verifier_remplacement (compte, objet)   # lèvent ActionInterdite
verifier_pupitre(compte, ensemble, utilisateur) ; peut_modifier_formation, peut_modifier_setlist, peut_traiter_import
Regard.elements_lisibles(elements) ; elements_a_garder(regard, setlist)   # « Pas dans vos groupes » (TITRE_CACHEE)
ouvrir_formation(compte, ensemble) ; fermer_formation(compte, ensemble) ; faire_entrer(oeuvres) ; auteur(par)
suivre_ses_setlists(etat, partage=())   # « with », autour d'un changement de rôle, de formations ou de partage ; recevant(setlist) -> {EtatCompte}
# bibliotheque/pertes.py   (§4.7)
essayer(geste, *, par, confirme, morceaux=None, setlist=None) -> (résultat du geste, [Perte(titre, date, formation, phrases)])   # pertes : rien n'est écrit
qui_quittent(elements, nouveaux=()) -> {uuid}   # morceaux qu'une setlist ne montrera plus (sans nouveaux : jetée, ou autre formation)
Avant(None, morceaux, setlist).pertes()         # sans question (tablette) : lu avant d'écrire, comparé après, pour l'historique
# bibliotheque/familles.py   (§7.4, fonctions pures)
groupes_presents ; mes_groupes ; mes_instruments ; groupes_choisis ; parties_montrees ; instrument_de_depart ; rang_instrument
libelles_courts ; donnees_instruments ; donnees_partie
# comptes/services.py et connecteur/acces.py   (§4.4)
changer_compte(compte, *, par, administrateur=None, actif=None, formations=None, partage_avec=None, via="web") -> [phrases]
changer_avec_confirmation([(compte, réglages)], *, par, confirme) -> ([(compte, [phrases])], [Perte])
fermer_les_acces(compte) -> nombre de connexions de Claude retirées
# web/ecritures.py   (écritures du site, reprises par Claude) : posent cree_par ; un pupitre ouvre la formation
archiver_morceau(utilisateur, ensemble, oeuvre, archive, *, par, via="web") -> nouvel état
ajouter_a_la_setlist(setlist, oeuvre, *, par, via="web") -> clé de l'élément ajouté
# bibliotheque/fiches.py   (fiches ouvertes depuis un moment, §8.2)
modifier(objet, champs, *, par, via, resume, base=None, action="modifier", appareil=None, quoi=None) -> ChampsModifies
trier(champs, actuels, base=None) -> (a_ecrire, conflits) ; tracer_conflit(objet, conflits, avant, apres, *, par, via, quoi)
# bibliotheque/setlists.py
enregistrer_setlist(donnees, *, par, via, appareil=None, base=None, revision_attendue=None)
    # lève SetlistInvalide ; base : §8.2 ; revision_attendue (modification) : révision lue par celui qui
    # écrit, comparée dans la transaction ; différente -> SetlistModifieeEntretemps (sous-classe de
    # SetlistInvalide, rien d'écrit, message : qui l'a changée, d'où, quand, d'après la dernière ligne
    # « creer »/« modifier » de l'historique)
instantane_setlist(setlist) ; auteur_version(setlist) ; garder_version(version, *, source, origine, par, via, …)  # §6.4.3
remplacer_fichier_recu(uuid_import, uuid_oeuvre, *, par=None, via="systeme")   # §5.4, élément « fichier »
# bibliotheque/parties.py
remplacer_partie(ancienne, nouveau_fichier, *, par, via, uuid=None, pages=None, comparaison=None, appareil=None, coupee=False)
    # pages : réglages trouvés par l'analyse ; comparaison : [{"rotation_sure", "meme_format", "meme_sens"}], par page (§4.1)
    # coupee : pages doubles coupées en deux, « pages » porte « decoupe » (§5.3) ; ordre et réglages transposés
pages_nouvelle_version(anciennes, nouvelles, comparaison) -> (pages, bilan) ; comparer_formats(chemin, nouveau_chemin) -> [{"meme_format", "meme_sens"}]
memes_feuilles(pages, chemin, ancienne) -> bool   # ces pages coupées montrent-elles les feuilles de l'ancienne ?
version_precedente(partie) ; annotations_a_reprendre(partie, utilisateur) -> [Annotation]
reprendre_annotations(partie, *, par, via="web", appareil=None) -> {"reprises", "hors_pages"}   # §4.1
modifier_partie(partie, champs, *, par, via, base=None, appareil=None, resume=None) -> [champs modifiés]   # fiche ; §8.2
    # « rotation » : {index: angle final} ; seule la rotation de ces pages change
# bibliotheque/transposition.py   (d'une feuille double à ses deux pages, §4.1 ; calculs purs)
est_coupee(pages) ; transposer_ordre(ordre, pages) ; transposer_reglages(anciennes, pages)
transposer_annotation(type, feuille, donnees, pages) -> (page, donnees) | None
# importation/pages_doubles.py   (§5.6.8)
a_couper(oeuvre, parties=None) -> [Partie] ; demander(oeuvre, parties, *, par, via, nommees=False) -> Tache
en_cours(oeuvre) ; pages_en_paysage(imp) -> [bool]
revenir(partie, *, par, via) -> Partie   # lève DecoupeImpossible
# importation/services.py
recevoir(flux_ou_chemin, nom, *, source, utilisateur, uuid=None, uuid_partie=None, groupe=None, dossier=None, indications=None)
valider(imp, proposition, *, par, via) ; ecarter(imp, *, par, via)
creer_groupe(*, source, utilisateur) ; terminer_groupe(imp, *, par)       # import groupé de photos
enregistrer_proposition(imp, proposition, *, par, via)                     # vérification (web, Claude)
demander_validation(imp, proposition, *, par, via) -> Tache              # côté app : tâche valider_import
reprendre(imp, *, par, via)                                               # écarté -> à vérifier, erreur -> analyse
traiter_arrivee(imp) ; preparer(imp) ; analyser(imp, *, tache=None) ; executer_validation(imp, *, par, via)  # worker
planifier_reception(imp) -> Tache ; clore_reception(tache) ; reprendre_receptions_interrompues() -> int   # §3.4
remettre_depuis_original(fichier, original_rel, *, via, raison, altere=False) -> chemin | None   # worker, §4.2 et §10.4
parties_du_doublon(imp) -> [uuid]                                         # doublon_parties, §6.1
message_pour(imp, compte) ; proposition_pour(proposition, compte)         # sans les titres que ce compte ne voit pas (§4.7)
# importation/indications.py   (§5.2.1)
verifier(valeurs) ; a_garder(valeurs, ensemble=None) -> contenu de Import.indications   # lèvent IndicationRefusee
appliquer(imp, proposition, *, lue, analyse=None) ; a_confirmer(imp) ; pour_affichage(imp, proposition=None)
# importation/proposition.py   (§5.2)
partie_remplacee(oeuvre_uuid, segment) -> uuid | None ; parties_pareilles(oeuvre_uuid, segment) -> [uuid]
# importation/actualisation.py   (§5.2)
actualiser(imp, proposition) -> proposition ; a_choisir(avant, apres) -> message | None ; instruments_inconnus(proposition)
# connecteur/reception.py, liens.py, envois.py   (fichiers apportés par Claude, §14.1)
recevoir(contenu, nom, *, empreinte, utilisateur, dossier="", indications=None) -> Recu (« recu », « deja_recu »)
liens.demander(identifiant, cle, *, utilisateur, …) -> (LienDrive, nouveau) ; liens.telecharger(lien)   # worker
envois.ouvrir(jeton, *, nombre, ensemble=None) -> (Envoi, secret) ; envois.ouverts() ; envois.fermer(envoi, *, par)
# bibliotheque/instruments.py
chercher(texte) ; proches(texte) ; par_forme() -> {forme normalisée: Instrument} ; mot_d_etiquette(forme)
enregistrer(instrument=None, *, par, via, **valeurs) -> (instrument, changés)   # lève InstrumentRefuse
# bibliotheque/textes.py   (textes venus d'un JSON : un emoji coupé en deux ne s'écrit ni en base ni en réponse)
sans_demi_caracteres(valeur) ; lire_json(contenu)   # lève ValueError, aussi pour un JSON trop imbriqué
# importation/depot.py et importation/dossier.py (worker)
examiner_depot() ; reprendre_apres_arret(plantage) ; explorer(chemin) ; reponse_explorer(chemin) -> (statut, json) ;
planifier_import(chemin, *, utilisateur) ; importer(chemin, *, utilisateur=None, tache=None)
identites_bibliotheque() ; est_la_bibliotheque(dossier, identites=None)  # la bibliothèque n'est jamais réimportée
```

Le socle écrit `historique`, `revisions`, `fichiers`, `miniatures`, `taches` et `correspondance` ;
le module « Échanges et corbeille » écrit `corbeille`, `echanges`, `setlists`, `parties` et `fiches`. Chaque fonction trace dans l'historique
(qui, quand, d'où). Le web, l'API, le lecteur web, le
connecteur et le worker n'écrivent que par elles.

## 10. Worker et tâches

### 10.1 Boucle (`exploitation/worker.py`)

- Toutes les 5 s, prend la `Tache` en attente de plus haute priorité ; toutes les 10 s, regarde
  `À importer/` (§3.4, `importation.depot.examiner_depot()`), **aussi pendant une tâche longue** :
  une seule boucle, mais des **points de contrôle coopératifs** (`bibliotheque.taches.point_de_controle()`)
  appelés à chaque page analysée (`services.rappel_progression`), entre deux fichiers d'`importer_dossier`
  et de la `verification`, entre deux parties d'une validation. Le worker y enregistre, le temps de
  chaque tâche (`taches.points_de_controle(rappel)`), un rappel qui fait un passage sur le dépôt si
  10 s sont écoulées, **dans le même fil** (PDFium n'est pas sûr entre fils : pas de fil à part), jamais
  dans une transaction (`connection.in_atomic_block`), jamais après l'arrêt demandé, jamais dans un
  passage, et dont une erreur est journalisée sans faire échouer la tâche hôte. Hors d'une tâche du
  worker (app web, commandes) et depuis un autre fil (serveur interne), le point de contrôle ne fait
  rien. Ainsi un fichier déposé apparaît en moins de 30 s même pendant l'analyse d'un gros scan
  (cahier des charges, critère 4). Si le worker tombe pendant un tel passage (`depot_prise_en_cours`
  rempli), c'est le fichier déposé qui est mis de côté ; la tâche hôte reprend sans compter d'échec. Tâches du jour (avec rattrapage au démarrage si l'heure est passée) : sauvegarde
  à 8 h 45, vérification de la bibliothèque et index CSV à 13 h, nettoyage (§3.6) à 13 h 30.
- Types : `recevoir_arrivee`, `analyser_import`, `valider_import`, `importer_dossier`, `miniatures`,
  `renommer_fichiers`, `exporter_annote`, `livret_setlist`, `feuille_setlist`, `sauvegarde`,
  `verification`, `nettoyage` (`bibliotheque.taches.TYPES_PREVUS`), `vider_corbeille` (gestionnaire
  déclaré dans `bibliotheque/corbeille.py`, §4.0.5), `importer_lien` (`connecteur/taches.py`, §14.1 : un
  fichier de Google Drive ; ses échecs passagers replanifient une tâche datée au lieu d'échouer) et
  `couper_pages_doubles` (`importation/pages_doubles.py`, §5.6.8 ; avancement `fait`/`total` dans `resultat`).
- `renommer_fichiers` (`exploitation/rangement.py`) remet à sa place standard (`chemin_partie`, §3.1)
  chaque fichier d'état `ok` utilisé par une partie active (ni à la corbeille, ni remplacée) d'une
  œuvre active ; un fichier qui ne sert plus qu'à d'**anciennes versions** (parties remplacées, hors
  corbeille, œuvre active) va dans `<Titre> (<Compositeur>)/Anciennes versions/`
  (`fichiers.chemin_ancienne_version`), pour que le nom standard désigne toujours la version courante
  (règle d'or n° 3) ; un fichier encore utilisé par une partie courante garde le nom de celle-ci. Le
  tout **où qu'il ait été retrouvé** (sous `Bibliothèque/`, mais aussi dans `Corbeille/` après
  une restauration de la base, dans `Exports/` ou dans un dossier créé à la racine) ; un fichier partagé
  par plusieurs parties n'existe qu'une fois et prend le nom de la première partie active (ordre de
  l'œuvre, puis l'œuvre la plus ancienne). Par `fichiers.deplacer` seulement (jamais d'écrasement,
  suffixe « (2) ») ; un fichier retrouvé dans `Originaux/` est **copié** (`fichiers.copier`, trace avec
  `"copie": true`), jamais déplacé ; un fichier posé dans `À importer/` est laissé au dépôt ; un fichier
  déjà à sa place ne bouge pas (tâche relançable) ; un fichier à sa place avec un suffixe « (n) » ne
  bouge pas tant que le nom sans suffixe est pris par un autre fichier, et le reprend dès qu'il est
  libre (deux passes : d'abord ceux qui libèrent un nom, puis les autres) ; un dossier de
  `Bibliothèque/` vidé par un déplacement est retiré, ainsi que ses parents devenus vides
  (`fichiers.retirer_dossier_vide`, §3.6 f), mais rien n'est jamais retiré hors de `Bibliothèque/`
  (`Corbeille/`, `Exports/`, dossier créé à la main) ; trace `fichier_renomme` (via `systeme`).
  Planifiée par la fiche d'œuvre du web (titre ou compositeur modifiés, un champ de la partie qui change
  son libellé affiché, ou l'ordre des parties quand un fichier est partagé), par le connecteur (§14),
  par la vérification quand elle retrouve un fichier déplacé (§10.4) et par la **validation d'un
  import** (dans sa transaction) quand un segment remplace une partie (nouvelle version : l'ancienne
  part dans « Anciennes versions/ »), quand l'import complète le compositeur d'une œuvre existante
  (son dossier « <Titre>/ » devient « <Titre> (<Compositeur>)/ »), quand une partie ajoutée se place devant
  une autre qui utilise le même PDF (§4.1) ou quand la fiche d'une œuvre a changé pendant l'écriture des PDF ; enfin par la **corbeille vidée** (dans sa transaction) quand la version
  courante d'une partie est purgée : l'ancienne version redevient la courante et quitte « Anciennes
  versions/ » (§4.0.5). Web, connecteur, validation et corbeille passent par une seule fonction, `bibliotheque.taches.planifier_rangement(raison)` (reprise par
  `web.ecritures` et `exploitation.rangement`) : rien n'est planifié si une tâche `renommer_fichiers`
  est déjà **en attente** (elle rangera tout ; une tâche en cours ne compte pas, elle a pu passer le
  fichier avant la correction).
- `miniatures` (`bibliotheque/miniatures.py`) fabrique **d'avance** les images que montrent les listes : sans elle, la
  première page d'une formation en demande une centaine d'un coup, chacune à calculer. Pour chaque partie active : le
  « titre » de sa première page montrée, dans son sens (§6.1), les dernières parties changées d'abord. Les pages entières ne
  servent plus qu'une à la fois : à la demande.
  - **Quand** : aucune écriture n'a à la demander. Quand la file est vide, le worker regarde la plus grande révision des
    parties (§4.0) ; si elle a bougé et qu'une image manque, il planifie la tâche. Import validé, page tournée, ordre de
    lecture, feuille coupée, retour de la corbeille, site, tablette ou Claude : tout passe par là. Au démarrage, puis une
    fois par jour, il la planifie sans regarder (rattrapage de toute la bibliothèque).
  - **Sans gêner** : priorité 1, la plus basse. Entre deux images, elle rend la main à l'arrêt demandé, à toute tâche plus
    urgente, à un fichier déposé ; et de toute façon toutes les 20 s. Son gestionnaire répond alors `{"a_suivre": True}` :
    `execution.executer` remet **la même tâche** en attente, et la suite reprend où elle en était (ce qui est dans le cache
    n'est pas refait). Une image à la fois, aucune transaction pendant le rendu.
  - **Page impossible** (PDF illisible) : les autres continuent ; un second essai après toutes les autres, puis plus rien
    pendant 30 jours. Les essais sont comptés dans le cache, un octet par essai dans `.<miniature>.essais`, écrit **avant** le
    rendu : un PDF qui fait tomber le worker est compté aussi. Un PDF absent n'est pas un essai ; un disque plein fait
    échouer la tâche, comme les autres.
  - **Avec l'app** : les deux conteneurs écrivent le même cache, sous le même compte (`0:0`, §11.2). Chaque image est écrite
    à côté puis mise en place d'un coup : la même fabriquée des deux côtés au même moment ne se voit pas.
  - Elle rajeunit (`os.utime`) les images de plus de 7 jours qui servent encore : le nettoyage (§3.6 b) n'efface que celles
    d'avant une rotation ou d'une partie jetée. Un volume du NAS ne note pas toujours les lectures.
  - Mesuré avec 300 parties (poste de 4 cœurs, 2 processus de 8 fils ; le NAS est plus lent) : 300 images en 18 s, 14 Mo de
    cache, 150 Mo de mémoire au plus pour le worker. Sur la page d'une formation (Chromium, ordinateur), les images visibles
    arrivent 0,1 s après la page au lieu de 0,9 s.
- Une tâche en échec est retentée 3 fois (1 min, 10 min, 1 h), puis reste en `erreur` avec son message,
  visible sur le tableau de bord. Chaque tâche peut être relancée sans dégât (`valider_import` vérifie
  d'abord si un `Fichier` de même empreinte existe déjà).
- Au démarrage, les tâches `en_cours` repassent en `attente` (`execution.remettre_interrompues`). Deux
  cas, lus dans le dernier `etat_worker` du worker précédent (`sante.arret_brutal_precedent()`) :
  - **arrêt demandé** (`arrete_le` ≥ `vu_le` : NAS éteint à 20 h, mise à jour, `docker compose stop`,
    restauration) : « interrompue par un redémarrage », **sans compter** comme une tentative, même si
    Docker a coupé la tâche net à la fin du délai de grâce ;
  - **arrêt brutal** (pas d'`arrete_le` : processus tué par le noyau pour mémoire dépassée —
    `mem_limit` 1536m —, plantage de PDFium, qui tourne dans le processus, ou coupure de courant) : la
    tâche coupée **compte un échec** (message « Le worker s'est arrêté brutalement pendant cette
    tâche… », mêmes nouveaux essais 1 min, 10 min, 1 h, puis `erreur`). Sans cela, une tâche qui fait
    tomber le worker serait reprise la première à chaque redémarrage (`restart: unless-stopped`), pour
    toujours, et bloquerait toute la file (vérification et index CSV compris). Pendant ses délais, les
    autres tâches passent. La fonction `@apres_plantage(type)` du gestionnaire est alors appelée
    (`definitif` vrai au dernier échec), car son propre `except` n'a jamais tourné : pour
    `analyser_import`, l'import passe « en erreur » avec un message qui dit quoi faire (sinon il
    resterait « en analyse ») ; pour `valider_import`, l'import reste « à vérifier » mais porte un
    message (« … trop gros pour la mémoire du NAS. Elle sera réessayée » ; au dernier essai : « Coupez le
    PDF en plusieurs fichiers plus petits… ; vous pouvez écarter cet import »). Le démarrage est noté dans `etat_worker.arret_brutal` (`le`, libellés des
    tâches coupées, fichier du dépôt mis de côté) : la page État le signale dans son bandeau pendant 24 h,
    puis dans la carte du worker jusqu'au démarrage suivant.
- Toujours au démarrage : `importation.services.reprendre_receptions_interrompues()` planifie la
  réception de tout import resté `recu` sans tâche (filet de sécurité, §3.4) ; ses propres fichiers
  `*.partitions-partiel` sont supprimés sous `/bibliotheque` et `/sauvegardes` (ce motif seulement) ;
  contrôle que `tesseract --list-langs` contient fra, eng, deu, ita, spa et osd.
- Sur SIGTERM (Watchtower, arrêt du NAS), il ne prend plus de nouvelle tâche, et le fil du signe de vie
  écrit **aussitôt** `arrete_le` dans la base, même si une tâche tourne encore (c'est ce qui distingue
  ensuite un arrêt demandé d'un arrêt brutal) ; la fin de la boucle l'écrit de nouveau en sortant.
- À chaque tour, si la base contient une migration inconnue de son code (base plus récente que le
  worker), il ne prend plus de tâche et attend d'être remplacé.
- Signe de vie : il touche `/tmp/partitions-signe-de-vie` toutes les 30 s (chemin modifiable par
  `PARTITIONS_FICHIER_SIGNE_DE_VIE`, pour les essais) et écrit son état dans la base.
- Réglages tenus par le worker (`Reglage`, JSON, lus par la page État) : `etat_worker` (démarrage,
  dernier signe de vie, `arrete_le` sur SIGTERM, version, langues de Tesseract, état des migrations,
  `arret_brutal`), `depot_prise_en_cours` (fichier du dépôt en train d'être pris),
  `planification_worker` (dernier lancement de chaque tâche du jour), `inventaire_sauvegardes` (liste des
  sauvegardes et résultat de leur vérification), `etat_verification` (problèmes déjà signalés).
- Dossier de dépôt : la boucle appelle `importation.depot.examiner_depot()` (§3.4), qui déplace chaque
  fichier stable dans `Originaux/` (ou dans `_erreurs/` avec son `.txt`) et crée l'`Import`. Un fichier
  qui a provoqué une erreur imprévue est mis de côté jusqu'à ce qu'il change (ou jusqu'au redémarrage du
  worker) : il n'est pas réessayé toutes les 10 s. Un fichier qui fait **tomber** le worker (PDFium
  appelé dans le processus par `verifier_lisible`) ne lève aucune exception : juste avant de le prendre,
  le réglage `depot_prise_en_cours` (`{"relatif", "mesure", "le"}`) est écrit, puis remis à `null` après.
  Au démarrage, `depot.reprendre_apres_arret(plantage)` : après un arrêt brutal, si ce fichier est
  toujours là et n'a pas changé, il va dans `_erreurs/` avec un `.txt` (« le service d'import s'est
  arrêté brutalement pendant qu'il ouvrait ce fichier… ») ; après un arrêt demandé, il est simplement
  repris.
- **Serveur interne** (port 8001, réseau des conteneurs seulement, aucun `ports:`) :
  `GET /explorer?chemin=` (sous-dossiers et nombre de PDF, refus en dehors de `/nas`), appelé par l'app
  avec l'en-tête `X-Jeton-Interne` (repris de `coeur/serveur_interne.py` et `coeur/worker_client.py` de
  triphotos). `importer_dossier` lit sous `/nas/…` et **copie** dans `Originaux/`. Le serveur interne
  (`exploitation/serveur_interne.py`) vérifie le jeton puis répond avec
  `importation.dossier.reponse_explorer(chemin)` : 200 `{"chemin", "parent", "dossiers":
  [{"nom", "chemin", "nb_fichiers", "complet"}], "fichiers": [{"nom", "taille"}] (50 au plus),
  "nb_fichiers", "nb_fichiers_total", "complet"}` (chemins du NAS, « /volume1/musique/Harmonie » ;
  racine = les dossiers de `PARTITIONS_PARTAGES` ; comptage borné à 1000 fichiers et 3 s), ou 404
  `{"erreur": "introuvable", "message"}` hors des dossiers partagés (liens symboliques résolus) ; 403 sans
  le bon jeton. Le dossier de la bibliothèque de Partitions, s'il est dans un dossier partagé, est
  marqué `"bibliotheque": true` avec `nb_fichiers` 0 (clé absente pour les autres dossiers) : il n'est
  ni compté ni importable (§3.4). Le chemin tapé dans la page (champ « Aller au dossier ») est mis en
  forme NFC, et chaque élément est cherché aussi sous son autre forme Unicode (dossier créé depuis un
  Mac, en NFD) ; un chemin recopié de File Station, sans le volume (« /musique/Harmonie »), est complété
  par le dossier partagé du même nom s'il n'y en a qu'un. Côté app, `importation.dossier.demander_exploration(chemin)` passe par
  `exploitation.client_worker.explorer(chemin)` (connexion directe, jamais par un proxy ; lève
  `WorkerInjoignable` ou `RefusDuWorker`). Sur un poste de développement sans
  `PARTITIONS_JETON_INTERNE`, l'app explore directement. En développement : `manage.py worker
  --port-interne <port>`.

### 10.2 Sauvegarde

`sqlite3.connect(base).backup(copie)` (une seule transaction de lecture pour le comptage et la copie) vers
un fichier de `<DONNEES>/tmp/`, passé en `journal_mode=DELETE` ; puis `PRAGMA integrity_check` doit
répondre `ok` et le nombre de lignes par table doit concorder ; alors seulement la copie est écrite par
`fichiers.ecrire_nouveau` (partiel caché, `fsync`, `os.link`, §3.2) sous
`partitions_base_AAAA-MM-JJ_HHhMMmSS.sqlite3`, avec à côté `partitions_base_….json` (`sauvegarde`,
`creee_le`, `version`, `raison`, `taille`, `sha256`, `lignes` par table) ; propriétaire PUID:PGID ; rétention
(`supprimer_anciennes`, §3.6 a) : au moins 14 jours, et toujours les 14 plus récentes (une sauvegarde
n'est effacée que hors des 14 plus récentes et datée d'au moins 14 jours avant la plus récente ; la date
de référence est celle de la plus récente sauvegarde, pas l'horloge). La sauvegarde est aussitôt restaurée à l'essai dans
`<DONNEES>/tmp/` (intégrité, lignes et empreinte comparées au `.json`) par `verifier_sauvegarde`.
Commandes : `sauvegarder_base`, `verifier_sauvegarde <fichier>`.

**Base perdue.** `donnees/` n'est pas dans Hyper Backup : après une panne de disque, la base repart vide
et attend sa restauration. Une base « sans contenu » n'a aucune ligne dans `TABLES_DU_CONTENU`
(`auth_user`, `bibliotheque_oeuvre`, `importation_import`). La tâche `sauvegarde` du worker appelle
`sauvegarder(refuser_base_perdue=True)` : si la copie est sans contenu alors qu'une sauvegarde du dossier
en a (d'après son `.json` ; sans `.json`, elle compte comme pleine), rien n'est écrit (`BasePerdue`) et la
tâche se termine `{"ignoree": true, "resume": "… restaurez …"}`. Sinon cette base vide deviendrait la
sauvegarde « la plus récente », celle qu'on restaurerait par erreur, et pousserait les bonnes hors des 14
gardées. Une installation neuve (aucune sauvegarde avec contenu) est sauvegardée normalement, et la
commande `sauvegarder_base` sauvegarde toujours.

### 10.3 Restauration

Uniquement par la commande `python manage.py restaurer_sauvegarde <fichier> [--forcer]`, conteneurs
arrêtés, lancée depuis le Planificateur de tâches ; la page `exploitation:sauvegardes` donne la ligne
exacte (`sauvegardes.commande_restauration(nom)`) : `cd /volume1/docker/partitions && { docker compose
stop app worker && docker compose run --rm --no-deps worker python manage.py restaurer_sauvegarde
"<fichier>" ; docker compose up -d ; } > restauration.log 2>&1`. Elle attend d'abord que le worker soit
arrêté (`etat_worker.arrete_le`), vérifie la sauvegarde choisie (restauration d'essai), refuse une
sauvegarde qui contient une migration inconnue du code, sauvegarde d'abord la base actuelle (§10.2 ;
`--forcer` passe outre si la base actuelle est illisible : le refus donne alors la ligne complète,
`commande_restauration(nom, forcer=True)`, avec ` --forcer` juste après le nom du fichier, dans les
accolades ; avec `--forcer`, la base illisible est d'abord copiée octet pour octet (et son `-wal`) dans
`donnees/base-abimee_AAAA-MM-JJ_HHhMMmSS.sqlite3`, sans jamais rien écraser ; une base actuelle sans contenu, §10.2, n'est
pas sauvegardée : la sortie le dit, « La base actuelle est vide »), puis **recopie la sauvegarde dans la base par
l'API de sauvegarde de SQLite** (le fichier n'est ni remplacé ni effacé : SQLite réécrit ses pages et vide
son `-wal`), vérifie les lignes, écrit un nouveau `Reglage("epoque")` (§6.5) et trace l'opération dans
l'historique. Les rôles, groupes visibles et désactivations redeviennent ceux de la sauvegarde : la sortie le dit, et
`Reglage("comptes_a_verifier")` affiche un bandeau à l'administrateur (accueil et page Comptes) jusqu'à « Les comptes
sont vérifiés ». Le compte rendu se termine par « RESTAURATION TERMINÉE ». Recette : restaurer la sauvegarde
du matin ne fait perdre aucune annotation présente sur une tablette (seule limite, sur une retouche faite
sur le site : fin du §6.4.1).

La ligne vise le projet `partitions` de Container Manager (§11.1) : même dossier, même nom (`name:` du
fichier). Elle l'arrête et le redémarre elle-même ; elle reste une seule commande, pour que la base ne soit
jamais recopiée sous un conteneur en marche parce qu'une étape faite à la main aurait été oubliée.

Après une panne de disque (`docs/installation-nas.md`), l'ordre est imposé : fichiers remis par Hyper
Backup, installation relancée avec `--appliquer` **sans** `&& docker compose up -d`, puis la ligne de
restauration ci-dessus (qui démarre les conteneurs) avec la plus récente sauvegarde **d'avant la
panne**, et enfin le projet recréé dans Container Manager (le créer démarre les conteneurs : jamais
avant la restauration). Un test du guide (`test_docker.GuideInstallationTests.test_panne_de_disque_pas_a_pas`) et
l'étape « panne de disque » du faux NAS (§11.4) le vérifient.

### 10.4 Vérification quotidienne

Chaque `Fichier` existe et a la bonne empreinte (sinon, et s'il n'est pas retrouvé, `etat` = `manquant`
ou `altere`, signalé). D'abord tous les fichiers sont contrôlés ; ensuite seulement, chaque fichier
manquant **ou altéré** est cherché parmi les fichiers inconnus de même taille (par `parcourir`), puis
comparé par SHA-256 (méthode `copies_par_empreinte` de la gestion locative) ; retrouvé, son chemin est mis
à jour et tracé (puis `renommer_fichiers` le remet à sa place, §3.1). « Altéré » compte comme
« manquant » parce qu'un **autre** PDF a pu prendre son nom : base restaurée (§10.3) alors que le
rangement de la journée avait déplacé le bon PDF dans « Anciennes versions/ ». Le PDF qui occupe le nom
n'est jamais touché : il est lui-même un candidat pour les autres fichiers cherchés (deux parties dont les
PDF ont échangé leurs noms échangent leurs chemins en base, dans une transaction), sinon il est signalé
« sans partie » (ci-dessous). S'il n'est pas retrouvé ainsi mais qu'un original intact de `Import.originaux`
a la même empreinte (le PDF de la bibliothèque glissé dans « À importer », que le dépôt a rangé dans
`Originaux/`), il est **recopié** à sa place (à côté, avec le suffixe « (2) », si le nom est occupé) depuis
cet original (`services.remettre_depuis_original`, trace `fichier_retrouve` ; l'original n'est jamais
touché). Les originaux (`Import.originaux`) sont vérifiés de la même façon. Les chemins sont relus par
`fichiers.chemin_absolu` (noms NFD d'un Mac, §3.1) ; un fichier qui pose problème est compté introuvable
sans arrêter la vérification. Puis l'index CSV est régénéré (`remplacer_index()`, §3.2),
sauf si la base est sans contenu (§10.2, base perdue) alors qu'un index existant liste des parties : il
est alors gardé tel quel (c'est la seule liste lisible sans l'appli, règle d'or n° 3), et le résumé le
dit (« index CSV gardé tel quel … restaurez »).

**PDF sans partie.** Les PDF de `Bibliothèque/` qu'aucune ligne `Fichier` ne décrit (une fois les
fichiers retrouvés mis à part : validation interrompue puis écartée, PDF posé à la main) sont
**signalés, jamais effacés ni déplacés** (règle d'or n° 2) : comptés dans le résumé (« N PDF sans partie
dans Bibliothèque/ (laissés en place) »), journalisés, et listés (50 au plus) sur la page État avec
l'action proposée : « Aucune partie ne les utilise. Dans File Station, glissez-les dans « À importer », ou
sortez-les de Bibliothèque/. »
(`Reglage("etat_verification")`, clés `inconnus` et `nb_inconnus`). Le worker est seul : aucune
validation n'écrit pendant la vérification, donc pas de faux positif.

## 11. Conteneurs et installation

### 11.1 Sur le NAS

`/volume1/docker/partitions/` contient `docker-compose.yml`, `.env` (droits 0600), `installation.log`,
`donnees/` (base SQLite, sur le disque local, jamais sur un partage réseau) et `sauvegardes/`.

**Un projet de Container Manager.** Les deux conteneurs forment un seul projet, `partitions`, visible
dans l'onglet Projet de Container Manager (démarrer et arrêter ensemble ; les deux conteneurs, avec leurs
journaux, au même endroit). Un projet lancé en ligne de commande n'est pas inscrit dans cet onglet
(rapporté par des utilisateurs, pas par l'aide de Synology) : la tâche planifiée **écrit donc les fichiers sans rien démarrer**, puis le projet est créé
dans Container Manager (nom `partitions`, chemin `docker/partitions`, `docker-compose.yml` déjà présent,
sans portail Web Station), ce qui démarre les conteneurs. Le nom est le même des deux côtés
(`NOM_DU_PROJET`, écrit en `name:` dans le fichier) : les commandes `docker compose` lancées ensuite par
une tâche dans `/volume1/docker/partitions` agissent sur ce projet. Trois cas :

| Situation | Ce qui démarre les conteneurs |
| --- | --- |
| Première installation | la création du projet dans Container Manager (guide, 5d) |
| Adresse ou dossier partagé changé | la tâche, terminée par `--appliquer && docker compose up -d` (guide, 5f) : les conteneurs sont recréés ; le « Redémarrer » du projet garderait les anciens réglages |
| Restauration, panne de disque | la ligne de restauration (§10.3) |

Ce que DSM fait d'un projet, observé sur DSM 7.4.1 par les tests d'un outil tiers
([emberstack/terraform-provider-synology](https://github.com/emberstack/terraform-provider-synology),
`design/architecture.md`, « Container Manager »), jamais encore sur le NAS visé (DS1522+) :

- créer un projet dans un dossier qui a déjà un `docker-compose.yml` garde ce fichier et son contenu ;
- DSM lit, comme Docker, le premier de `compose.yaml`, `compose.yml`, `docker-compose.yml` : un
  `compose.yaml` oublié dans le dossier ferait ignorer nos réglages sans un mot. `preparer-installation`
  le refuse donc avant d'écrire (`verifier_seul_fichier_de_projet`), sans le supprimer ni le renommer ;
- un nom de projet avec des majuscules est refusé, ainsi qu'un second projet dans le même dossier : un
  projet mal nommé doit être supprimé puis recréé (guide, 5d) ;
- « Supprimer » enlève le projet, ses conteneurs et leurs images, et laisse le dossier. L'aide de Synology
  dit « les conteneurs et les données » : le guide continue donc à le déconseiller.

Commande du Planificateur de tâches (utilisateur root), à blanc puis réelle (avec `--appliquer`) :

```
mkdir -p /volume1/docker/partitions && cd /volume1/docker/partitions && { docker run --rm --pull always -v /volume1/docker/partitions:/installation -v /volume1:/hote/volume1:ro ghcr.io/mathiaspayet/partitions:latest preparer-installation --bibliotheque "<dossier>" --partages "<p1>,<p2>" --adresses "https://partitions.<domaine>,http://<IP du NAS>:8050" ; } > installation.log 2>&1
```

`preparer-installation` (`serveur/exploitation/preparer_installation.py`, sans Django, sur le modèle de
triphotos ; le NAS est vu sous `/hote`) : à blanc par défaut ; vérifie que les dossiers existent
(NFC/NFD acceptés) ; la commande ne montre que `/volume1` : un dossier (bibliothèque ou partage) d'un
autre volume (`/volume2`, `/volumeUSB1`…) non monté sous `/hote` est refusé avec la ligne exacte à
ajouter à la commande (« -v /volumeN:/hote/volumeN:ro » juste après celle de `/volume1`,
`verifier_volume_montre`), jamais « n'existe pas, créez-le » ni une remarque qui l'ignorerait ; refuse
une bibliothèque hors d'un `/volumeN`, à la racine d'un dossier partagé (`/volume1/<partage>`), dans le dossier de l'appli ou le contenant ; refuse un partage situé dans la
bibliothèque ou dans le dossier de l'appli (un partage absent d'un volume montré n'est qu'une
remarque) ; refuse les
chemins relatifs, `..`, les caractères de contrôle et les virgules ; refuse toute adresse que les
tablettes refuseraient (§6.6 : la fonction `bibliotheque.appairage.adresse_autorisee`, sans Django, est
appelée telle quelle, et un test passe `contrats/adresses.json`) ; lit PUID/PGID sur le dossier
de la bibliothèque (`stat().st_uid/st_gid`) ; tire les secrets (gardés s'ils existent, comme les clés
inconnues du `.env`) ; écrit `.env` (créé en 0600) et `docker-compose.yml` ; crée `donnees/` et
`sauvegardes/` (ce dernier redonné à PUID:PGID). Une erreur sort par « ERREUR : … » et le code 2. Avec
`--appliquer`, ses dernières lignes disent l'« ÉTAPE SUIVANTE » (`etape_suivante`), selon ce que contient le
dossier : la base existe → recréer les conteneurs (`&& docker compose up -d`) ; pas de base mais des
sauvegardes → restaurer avant de créer le projet (panne de disque) ; ni l'une ni les autres → créer le
projet.

### 11.2 `docker-compose.yml` (écrit par l'installation)

`name: partitions` (nom du projet, §11.1). Services `app` (`container_name: partitions-app`) et `worker`
(`container_name: partitions-worker`) :
même image, `restart: unless-stopped`, `env_file: .env`, étiquette
`com.centurylinklabs.watchtower.scope=gestion-locative`, `user: "0:0"` (ils partagent la même base
SQLite : même utilisateur obligatoire ; les fichiers écrits sont redonnés à PUID:PGID, §3.2).

| | `partitions-app` | `partitions-worker` |
| --- | --- | --- |
| `command` | `["app"]` | `["worker"]` |
| ports | `8050:8000` | aucun (8001 interne) |
| volumes | `./donnees:/donnees`, `"<bibliothèque>:/bibliotheque:ro"` | `./donnees:/donnees`, `"<bibliothèque>:/bibliotheque"`, `./sauvegardes:/sauvegardes`, chaque partage `"<p>:/nas<p>:ro"` |
| santé | `python /app/sante_app.py` (`GET http://127.0.0.1:8000/sante/`) | `python /app/sante_worker.py` (signe de vie < 180 s) |
| ressources | `mem_limit: 768m` | `mem_limit: 1536m`, `cpu_shares: 256`, `environment: OMP_THREAD_LIMIT=1` |

Les deux montent le **même dossier** `donnees/` (pas le seul fichier), pour partager `base.sqlite3-wal`
et `-shm`. Clés du `.env` : celles du §2.1.

### 11.3 Entrée Docker (`docker/docker-entrypoint.sh`)

- `app` : `python manage.py migrate --noinput`, puis
  `gunicorn config.wsgi:application --no-control-socket --bind 0.0.0.0:8000 --worker-class gthread
  --workers 2 --threads 8 --timeout 120 --access-logfile - --error-logfile -`.
- `worker` : `python manage.py attendre_base --migrations` (boucle tant que le plan de migrations n'est
  pas vide ; copie de triphotos ; jamais de `migrate`), puis `ionice -c3 nice -n10 python manage.py
  worker` (sans `ionice` s'il n'est pas permis).
- `preparer-installation` : `python /app/exploitation/preparer_installation.py "$@"`.
- Tout autre premier argument est exécuté tel quel (`exec "$@"`), ce qui permet
  `docker compose run --rm --no-deps worker python manage.py restaurer_sauvegarde …`.
- `/sante/` (`exploitation:sante`, sans connexion) : `{"base": "ok", "version": BUILD_VERSION}`, 200 ou 503.

### 11.4 Essai sur « faux NAS » (CI)

`ci/essai_integration.sh` lance l'installation à blanc puis réelle dans un faux `/volume1`, démarre les
conteneurs comme le fait Container Manager à la création d'un projet (construire, puis démarrer : l'interface
de DSM elle-même n'est pas essayée), et vérifie : santé des deux ; un seul projet, `partitions` ; une écriture de l'app dans `/bibliotheque` échoue ; une
écriture sous `/nas` échoue ; l'app ne voit pas `/nas` ; un fichier créé par le worker appartient à
PUID:PGID ; un PDF déposé dans `À importer/` arrive dans « À vérifier ». En plus : contenu de l'image
(dossiers interdits absents, langues de Tesseract, APK), refus d'une racine de partage, étiquettes
Watchtower, explorateur avec et sans jeton, rattrapage des tâches du jour, sauvegarde manuelle,
restauration par la ligne exacte de la page, index CSV, secrets conservés à la réinstallation, et la
panne de disque du guide (base perdue, réinstallation sans démarrage, restauration : le compte revient
et aucune sauvegarde vide n'est créée).

### 11.5 Contrôle complet ou contrôle rapide (CI)

- `ci.yml` : le contrôle complet (serveur, interface, appli, émulateurs, image, faux NAS), environ
  40 minutes. Sur `main`, il publie l'image.
- **Un contrôle n'est refait que si ce qu'il vérifie a changé.** Le job « tri » lance d'abord
  `ci/deja_controle.py`, qui répond « oui » (à faire) ou « non » (déjà fait) pour deux groupes :
  - `tests` (serveur, site, essais contre le vrai serveur, import dans l'image) : refait dès qu'un fichier
    change, sauf la documentation ;
  - `appli` (tests de l'appli, captures, émulateurs) : refait si `android/`, `aide/`, `contrats/`, `ci/`,
    `ci.yml` ou `serveur/web/aide.py` a changé.

  Après une fusion, `main` ne refait donc pas ce que la branche vient de réussir ; un changement du serveur
  seul ne relance pas les émulateurs ; le correctif d'un test rouge ne refait pas les autres groupes.
- La preuve exigée pour « non », contrôle par contrôle : la dernière fois qu'il a **vraiment tourné** sur
  exactement les mêmes fichiers (`git diff`), sur n'importe quelle branche, il a réussi, et c'était il y a
  moins de 14 jours (API `jobs`, toutes tentatives comprises, passages en cours compris). Un contrôle sauté ne
  prouve rien ; un échec plus récent annule la preuve. Dans le doute (API muette, commit introuvable, « Run
  workflow », « Re-run all jobs »), tout est contrôlé. « Re-run failed jobs » reprend la réponse d'avant : au
  delà de la date `limite` donnée par le tri, le job « image » refuse de publier.
- Dans le job « android », les étapes de l'appli passent avant les essais contre le serveur : un défaut du
  serveur ne fait pas perdre la preuve de l'appli, donc son correctif ne relance pas les émulateurs.
- Jamais sautés : la construction de l'APK, les contrôles de l'APK et de son certificat, la construction de
  l'image, l'essai sur le faux NAS, et les tests qui comparent la documentation au code (une fusion peut
  réunir un guide et un code qui n'ont jamais été contrôlés ensemble).
- Une étape ajoutée à `ci.yml` avec une condition du tri doit être ajoutée aux `controles` de
  `ci/deja_controle.py` : `test_deja_controle.py` le vérifie, et essaie le script dans un vrai dépôt git avec
  un faux `gh`.
- `documentation.yml` : une minute. Il ne lance que les tests qui lisent la documentation. Quand un envoi
  ne touche **que** `docs/`, `README.md` ou `CLAUDE.md`, il tourne seul : ces fichiers n'entrent ni dans
  l'image ni dans l'appli, donc rien n'est publié et ni le NAS ni les tablettes ne se mettent à jour.
- `aide/` et `contrats/` ne sont pas de la documentation au sens de la CI : ils sont livrés dans l'image et
  dans l'appli, donc `ci.yml`. Un envoi mélangé (code et documentation) aussi.
- Les deux workflows ont des groupes séparés : un envoi de documentation n'annule jamais un contrôle
  complet en cours ou en attente. `test_ci.py` (`DocumentationSeuleTests`) garde les deux listes égales,
  refuse d'y mettre un dossier livré et vérifie que tout test qui lit la documentation est bien relancé.

## 12. Appli Android

### 12.1 Identité, versions, structure (définitives)

- `namespace` et `applicationId` = `fr.partitions.lecteur` (ne change jamais).
- **Signature** : une clé de publication unique, créée une fois par Mathias (`keytool -genkeypair -v
  -keystore partitions.jks -alias partitions -keyalg RSA -keysize 4096 -validity 36500`, étapes dans
  `docs/installation`), stockée dans les secrets GitHub `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_MDP`,
  `ANDROID_CLE_ALIAS`, `ANDROID_CLE_MDP`, avec une copie dans son gestionnaire de mots de passe.
  `signingConfigs.release` lit ces variables. Sur `main`, la CI échoue si l'une manque : jamais d'APK
  signé debug dans l'image. Sur les autres branches : build debug avec `applicationIdSuffix = ".essai"`.
  Si les secrets y sont, la clé est quand même essayée : une copie jetable de l'APK est signée avec elle,
  son certificat est comparé à l'empreinte attendue, puis elle est effacée (étape « Essai de la clé de
  publication (hors main) ») : un secret mal recopié se voit avant la fusion.
  La CI vérifie par `apksigner verify --print-certs` que l'empreinte SHA-256 du certificat est celle de
  `android/certificat-attendu.txt` (déposé avant la première fusion, ou juste après sur `main`, guide
  d'installation étape 2b ; la ligne `SHA256: …` de `keytool -list -v`, écrite `SHA 256: …` par un
  keytool en français, toute sa sortie ou l'empreinte seule ; s'il manque, simple avertissement). Le libellé changeant avec la langue, `ci/empreinte_attendue.py` ne le lit pas :
  il cherche l'empreinte elle-même (32 paires hexadécimales séparées par « : », ou 64 chiffres
  hexadécimaux isolés), casse, tabulations, CRLF et BOM indifférents ; la SHA-1 n'est jamais prise, et
  deux empreintes différentes sont refusées. Testé sur de vraies sorties de keytool (fr, en, de) par
  `serveur/exploitation/tests/test_ci.py`, qui lance l'étape de `ci.yml` telle quelle.
  Contrat d'environnement entre la CI et Gradle : `ANDROID_KEYSTORE_FICHIER` (chemin du fichier de clés
  décodé dans `$RUNNER_TEMP`), `ANDROID_KEYSTORE_MDP`, `ANDROID_CLE_ALIAS`, `ANDROID_CLE_MDP`,
  `PARTITIONS_VERSION_CODE`, `PARTITIONS_VERSION_NOM` ; sans les secrets (hors `main`), la CI construit
  `assembleDebug`. La CI refuse aussi `fallbackToDestructiveMigration` dans `android/`.
- **`-PessaiAppliPubliee`** : propriété Gradle réservée à l'essai de l'appli publiée sur émulateur
  (§12.12). Elle ajoute `x86_64` aux architectures de la variante release, et rien d'autre : le code, les
  ressources, le manifeste et `mapping.txt` sont ceux de l'APK publié, qui reste ARM seulement. Cet APK
  est signé par une clé créée dans le job et jetée avec lui, jamais par la clé de publication.
- `versionCode` = `github.run_number` du workflow `ci.yml` ; `versionName` =
  `JJ/MM/AAAA à HH:MM · <sha7>`, date et heure de Paris du commit. Le bas des pages du site affiche la même
  chose (`BUILD_DATE` et `BUILD_VERSION` de l'image) : même date, même version. La CI
  produit `partitions.apk` et `version.json` (`version_code`, `version_nom`, `sha256`, `taille`), copiés
  dans l'image sous `/app/apk/`. Aucune adresse ni aucun domaine dans `BuildConfig`.
- Versions figées dans `android/gradle/libs.versions.toml` (validées par un projet d'essai complet :
  compilation, tests Robolectric et Roborazzi, APK signé) : Gradle 9.9.4 (wrapper avec
  `distributionSha256Sum`), AGP 9.5.3, Kotlin 2.5.0, KSP 2.3.16, Room 3.0.3 (`androidx.room3`,
  `room3-runtime`, plugin `androidx.room3`), OkHttp 5.5.1, kotlinx.serialization 1.13.0, coroutines
  1.11.0, Robolectric 4.18.1. `minSdk = 28`, `targetSdk = 36`, **`compileSdk` 37.2** écrit
  `compileSdk { version = release(37) { minorApiLevel = 2 } }` (obligatoire pour Compose BOM 2026.12,
  core 1.20, lifecycle 2.11, navigation 2.10 et OkHttp 5.5 ; les tests Robolectric tournent sur
  l'API 36). Monter `targetSdk` seulement quand l'AGP et le Robolectric figés prennent en charge la
  version suivante. JDK 21 ; le module `noyau` produit du bytecode 17. `local.properties` n'est jamais
  commité. Bibliothèques : Jetpack Compose (Material 3), Room, WorkManager, DataStore, OkHttp,
  kotlinx.serialization, `android.graphics.pdf.PdfRenderer`, CameraX, ML Kit `barcode-scanning` et
  `face-detection` (modèles embarqués, sans services Google), `play-services-mlkit-document-scanner`
  (utilisé seulement si les services Google sont là), `androidx.ink:ink-authoring` 1.0.0, SDK Onyx (§12.8),
  `org.lsposed.hiddenapibypass:hiddenapibypass`.
- **Une seule activité**, déclarée avec `android:configChanges="orientation|screenSize|screenLayout|
  smallestScreenSize|keyboard|keyboardHidden|navigation|uiMode|density"` (la connexion d'une pédale
  Bluetooth ne recrée rien). La `SessionLecture` (MoteurPdf, caches, position) vit dans le scope de
  l'application. Aucun `android:screenOrientation` : le mode deux pages se choisit selon la largeur. Bord
  à bord : barres d'outils dans `WindowInsets.safeDrawing`.
- **Téléphone pris en charge** : même appli, même APK, mêmes écrans ; ce sont les dispositions qui
  s'adaptent à la fenêtre, jamais au type d'appareil (une tablette en écran partagé étroit en profite
  aussi). Deux seuils, lus dans la configuration d'Android par `ui/theme/TailleEcran.kt` :
  `ecranEtroit` (moins de 600 dp de large : téléphone tenu droit) et `ecranBas` (moins de 480 dp de haut :
  téléphone couché). La taille de la fenêtre, pas la place restante : le clavier qui s'ouvre ne change
  donc rien. Aucune tablette ni liseuse de 7 pouces ou plus n'est concernée en plein écran. Un troisième
  seuil, propre à la navigation : `navigationEnColonne` (840 dp de large et plus, `ui/bibliotheque/BarreBas.kt`),
  colonne à gauche, sinon barre en bas (§12.11). Règles : sur
  un écran étroit, ce qui était à droite d'un texte passe dessous, les boutons se replient sur plusieurs
  lignes, un titre a droit à deux lignes ; sur un écran bas, tout ce qui n'est pas une liste défile. Cible
  tactile de 48 dp partout, y compris avec la taille de texte d'Android à 1,3. Rien dans le manifeste
  n'écarte un téléphone : aucun matériel exigé (caméras `required="false"`), pas de `supports-screens`
  (`ManifesteTest`).
- `res/xml/network_security_config.xml` = `<network-security-config><base-config
  cleartextTrafficPermitted="true"><trust-anchors><certificates src="system"/></trust-anchors>
  </base-config></network-security-config>`, référencé par `android:networkSecurityConfig` ; la sécurité
  vient de `PolitiqueAdresses` et de la preuve d'identité (§6.6).

### 12.2 `noyau` (Kotlin JVM, sans Android)

Modèles §6.2 ; client API (OkHttp) ; `PolitiqueAdresses` et choix d'adresse (d'abord la dernière qui a
marché, `connectTimeout` 3 s pour une adresse locale, 10 s pour https, adresse active gardée 15 min) ;
moteur de synchro (§12.3) ; interface `Depot` (stockage) ; correspondance « ma partie » et périmètre
(§7) ; ordre de lecture ; navigation (modes de page, demi-page, setlist, liens et retour) ; géométrie
des annotations (lissage, gomme, sélection, normalisation §5.5) ; correspondance des touches de pédale ;
détecteur de geste de tête (T4) ; minutage (T5) ; uuid5 ; normalisation. Testé sur JVM, y compris
contre un vrai serveur Django lancé par `ci/serveur_de_test.sh`, avec tous les cas de `contrats/`.

Précisions d'implémentation (paquets sous `fr.partitions.noyau`) :
- `reseau` : `ClientApi` (tous les points du §6.1 ; erreurs lues en `ErreurApi` avec les textes de
  `contrats/erreurs.json`, copié dans les ressources du noyau ; `NasInjoignable` quand aucune adresse ne
  répond), `ChoixAdresse` (l'adresse active passe en tête tant qu'elle a moins de 15 min, puis on revient
  à l'ordre donné par le NAS), `Telechargeur` (§12.4 ; la place libre lui est donnée par une fonction,
  `StatFs` côté Android ; le `.partiel` vérifié est installé par un lien dur, jamais par écrasement ; Android
  refuse les liens durs aux applis, il est alors renommé si la place est libre).
  Sur une adresse `http://`, une tablette **révoquée** dont la preuve d'identité n'est plus en cache
  reçoit 404 à `/identite` : l'adresse est écartée comme le veut §6.6, la tablette affiche donc « NAS
  injoignable » ; elle ne voit « Tablette déconnectée » (401) que si la preuve est encore en cache ou en
  https. Rien n'est effacé dans les deux cas.
- `synchro` : `MoteurSynchro`, `Depot` et `DepotMemoire` ; `MoteurSynchro` est le portage de
  `TabletteSimulee` (banc Python). Les modifications de `Partie.pages` ne portent que sur `rotation`,
  `rognage` et `coupure` (les valeurs `*_auto` sont calculées par le NAS).
- `perimetre` : `Correspondance`, `Familles` (§7.4), `Perimetre` (§7.3, ordre des téléchargements, plan de retrait §12.4 ;
  pour les protections du retrait, une setlist ou un favori de **n'importe quel** compte présent sur la
  tablette protège le fichier) et `LignesPerimetre` (lignes de la synchro → données du périmètre). Avec
  `inclure_autre_compte`, tout le calcul « mes parties » (œuvres retenues comprises) est refait pour
  l'autre compte.
- `annotations` : `Encre` (lissage, simplification, normalisation à 5 décimales) et `Selection`
  (emprise, gomme, lasso, déplacement). La gomme efface l'annotation entière qu'elle touche (pas de
  découpe d'un trait) : un seul objet supprimé, donc une seule ligne d'historique.
- `tournepage` : `TouchesPedale` (seul l'appui initial déclenche, sans répétition ; anti-rebond par
  touche ; une touche apprise est toujours consommée ; les touches système Accueil, Retour, Marche et
  Applis récentes ne s'apprennent pas ; les touches de volume ne s'apprennent pas non plus, elles passent
  par le réglage T3), `DetecteurGesteTete`, `TourneMinute`.
- Tests : rejeu de tous les fichiers de `contrats/` ; `contrats/synchro/tablettes.json` est rejoué sur le
  vrai `MoteurSynchro` face à un serveur en mémoire (`ServeurSimule`, test seulement, qui reprend les
  règles de `echanges.py` et de `corbeille.py`) ; les corps d'envoi et les objets de `tirage.json`,
  `envoi.json` et `corbeille.json` sont relus et réécrits avec les modèles typés. Le comportement exact du
  serveur est vérifié par l'essai d'intégration : `./gradlew :noyau:test -Pintegration
  -Ppython=<python du serveur> [-Pserveur=<dossier serveur/>]` lance `ci/serveur_de_test.sh` (base neuve
  dans un dossier temporaire, migrations, `donnees_demo --forcer`, codes d'appairage connus, `runserver`
  sur un port libre) puis enchaîne appairage, synchro complète, périmètre et téléchargements, annotation
  créée hors ligne puis envoyée, conflit entre deux tablettes, révocation et ré-appairage, puis un groupe retiré et
  rendu à un simple utilisateur qui annotait hors ligne (§4.7). Sans
  `-Pintegration`, cet essai est exclu ; avec, il échoue (jamais sauté) si le serveur ne démarre pas.

### 12.3 Règles du moteur de synchro

1. **Une seule synchro à la fois** : `Mutex` global du noyau ; une synchro lancée pendant qu'une autre
   tourne s'arrête aussitôt (« déjà en cours »). Le moteur relit `modeScene` (DataStore) avant chaque lot
   et chaque fichier, et s'arrête proprement s'il est vrai.
2. **Ordre** : `GET /moi` (époque, adresses, version minimale) ; envoi de toute la file de changements ;
   tirage jusqu'à `encore = false` ; puis la suite propre à l'appli (`SuiteAppli`, branchée sur la
   `SuiteSynchro` du moteur) : envoi des fichiers reçus (§12.11), état des imports envoyés, recalcul du
   périmètre et passe de retrait, téléchargements, vignettes ; enfin `PATCH /moi` avec `etat`. Les
   fichiers reçus partent donc **après** le tirage (le moteur du noyau n'a pas de point d'accroche entre
   l'envoi et le tirage) : c'est sans conséquence, la partie rangée n'arrivant de toute façon qu'à un
   tirage ultérieur, une fois l'import validé par le worker.
3. Chaque ligne locale synchronisable porte `revision_base` (dernière version serveur connue),
   `donnees_base` (JSON de cette version), `version_locale` (incrémentée à chaque modification locale),
   `version_envoyee`, et l'uuid de son auteur. Elle est « en attente » si `version_locale >
   version_envoyee`. Un changement envoyé = les champs où la donnée locale diffère de `donnees_base`, avec
   `base` = les valeurs de `donnees_base` (création : tous les champs). Sa date (`modifie_le`, `ecoule_ms`,
   `boot`) est celle de la modification locale, à l'heure de la tablette ; une version reçue ou acquittée
   prend celle du NAS (`modifie_le` = `modifie_le_contenu` de l'objet, `ecoule_ms` et `boot` vides :
   `LigneLocale.dateDuNas`), que la réconciliation compare et renvoie (règle 8).
4. **Accusé** (`applique` ou `conflit`) : si `version_locale` n'a pas bougé depuis l'envoi, la ligne
   prend `objet`, `revision_base = objet.revision`, `donnees_base = objet.donnees`, `version_envoyee =
   version_locale`. Si l'utilisateur a modifié entre-temps : **rebasage** — seuls les champs modifiés
   localement **depuis l'envoi** (valeur différente de celle envoyée, ou de l'ancienne `donnees_base`
   pour un champ non envoyé) sont reposés sur `objet.donnees`, puis `donnees_base` et `revision_base`
   prennent `objet` ; la ligne reste en attente. `pages` d'une partie se rebase **réglage par réglage**
   (page × `rotation`/`rognage`/`coupure`), comme le NAS les fusionne (§6.4.3) : un réglage qu'une autre
   tablette a posé sur une autre page, présent dans `objet`, n'est jamais remplacé par l'ancienne valeur
   locale (sinon l'envoi suivant le déferait sans conflit). `refuse` : le changement quitte la
   file pour la table locale `rejets`, visible dans l'état de la synchro et jamais effacée sans action
   humaine. Sauf `refuse` `erreur_serveur` (exception imprévue ou base verrouillée côté NAS, rien
   d'écrit ni de tracé là-bas) : rien ne bouge sur la tablette (ni `version_envoyee`, ni
   `id_changement`), une ligne « erreur » va au journal et le changement repart **tel quel, avec le même
   `id_changement`**, à la synchro suivante (le NAS le reconnaît à l'étape 2 s'il l'avait écrit
   finalement) ; jamais basculé dans `rejets` après N essais, car une réinitialisation retirerait alors
   la ligne (§6.3 étape 3) ; le bandeau « pas encore envoyées » (règle 10) le rend visible.
   Exception : `refuse` `objet_efface` sur une modification d'un objet que la tablette peut
   créer (§6.4.1 ; annotations, favoris, choix, lectures : seulement les siens) : la ligne reste en
   attente et repart **en entier** comme une création (`base_revision: null`, `base` absente, nouvel
   `id_changement`) ; si cette création est refusée à son tour (`parent_efface`…), elle va dans `rejets`.
   De même, une ligne en attente gardée par une réinitialisation (§6.3 étape 3) alors qu'elle est
   absente du serveur repart comme une création.
5. **Tirage** : pour une ligne en attente, ne toucher ni à ses données, ni à `revision_base`, ni à
   `donnees_base`, et ne pas l'effacer sur `supprime: true` ; c'est l'envoi suivant qui déclenche la
   fusion côté serveur. Une ligne non en attente n'est remplacée que si la révision reçue dépasse sa
   `revision_base`. Une page tirée et le nouveau curseur (`max(curseur, revision)`) s'écrivent dans une
   seule transaction Room.
6. **Room** : aucune contrainte `FOREIGN KEY` ni `CASCADE` entre tables synchronisées ; les références
   sont des uuid en texte et l'interface fait des jointures internes : un objet dont le parent n'est pas
   encore arrivé reste invisible.
7. Réinitialisation : §6.3.
8. **Réconciliation** (époque différente ou `revision_serveur` < curseur) : (a) tirage complet (mode
   complet du §6.3) **sans rien supprimer** ; les objets que la tablette ne peut pas écrire (§6.4.1)
   prennent la version reçue quelle que soit sa révision ; (b) pour ceux qu'elle peut écrire et dont
   l'auteur est l'utilisateur du jeton (setlists : toutes, celles d'un autre restant à leur auteur,
   §4.7 ; parties : `pages` et `ordre_lecture`) :
   renvoi comme créations (`base_revision: null`, nouvel `id_changement`) de ceux qui sont absents du
   serveur et non supprimés localement ; pour les autres, **jamais de comparaison entre la
   `revision_base` locale b et la révision reçue r** : une restauration recopie le compteur de la
   sauvegarde, et le NAS redonne alors des numéros déjà vus par la tablette (b ≥ r ne prouve rien dès
   qu'un objet est retouché entre la restauration et la synchro). Avec M = `revision_restauration` du
   tirage (compteur de la sauvegarde restaurée, §6.5, qui résume la même règle ; absent ou 0 : inconnu,
   tout b compte comme « peut-être perdu ») :
   - même contenu (champs que la tablette écrit, `pages` sur les trois réglages) : version reçue prise ;
   - b ≤ M : la sauvegarde contient la version de la tablette ou sa suite : version reçue prise ;
   - b > M et r ≤ M (objet pas retouché depuis la restauration) : renvoi de la version acquittée en b
     (`donnees_base`, jamais un changement refusé depuis, qui reste dans `rejets`) comme modification,
     base = la version reçue (`base_revision` = r), appliqué sans conflit ;
   - sinon, si la ligne porte la **dernière version que cette tablette a fait accepter** (`id_changement`
     acquitté, pas dans `rejets`), ou une version **reçue** dont la date du NAS est postérieure à celle de
     l'objet qu'il envoie (une autre tablette vient de lui rendre une copie périmée ; un objet sans date
     compte comme plus ancien) : renvoi avec `base_revision` = `REVISION_INCONNUE` (0) et **sans
     base**, toutes les valeurs que la tablette écrit (`pages` page par page), daté de sa vraie
     modification (celle du NAS part sans `horloge_envoi`, §6.4.4). Le NAS voit un conflit (r > 0), tranche
     champ par champ par la date, le trace et garde la version perdante (copie « (version de …) » pour
     une setlist) : la version acquittée puis perdue revient si elle est plus récente, la retouche faite
     sur le site depuis la restauration est gardée si elle l'est, et rien ne disparaît sans trace ;
   - sinon (version tirée d'un autre appareil, plus ancienne ou sans date) : version reçue prise.
   Les objets d'un **autre compte** (annotations, favoris, choix, lectures reçus) absents du NAS restauré,
   non supprimés, pas en attente et qu'aucun rejet ne retient (sauf `parent_efface` : le parent est
   peut-être revenu avec une autre sauvegarde, et l'objet repart à chaque restauration), ne sont jamais
   retirés : après l'envoi de la file, ils partent comme créations entières (`base_revision: null`, nouvel
   `id_changement`, datées de la date que le NAS leur avait donnée), dans des envois à part marqués `"restitution": true` (§6.4.1, exception ; mêmes lots de 200 et
   1 Mo, 413 coupé en deux). Réponse : `objet` présent (accepté, ou uuid déjà connu du NAS, même effacé)
   → la ligne prend la version du NAS (ou disparaît si le NAS l'a effacée depuis) ; refus sans `objet`
   (parent purgé…) → gardé dans `rejets` (une seule fois par objet et par raison), la ligne reste ; `erreur_serveur` → la ligne reste et
   l'époque n'est pas mise à jour, pour refaire la réconciliation à la synchro suivante.
   Une ligne **en attente** garde sa base si le NAS l'a encore à l'identique ou si b ≤ M ; sinon, base =
   version reçue si r ≤ M, ou `REVISION_INCONNUE` : les champs modifiés depuis `donnees_base` partent
   avec leur base, les autres sans base (tranchés par la date), nouvel `id_changement`. Compromis
   accepté : quand le NAS tranche par la date, une version rejouée qui gagne crée aussi, pour une
   setlist, une copie « (version de …) » de la version qu'elle remplace (bruit, rien de perdu) ; sans M
   (NAS qui ne le publie pas), cela arrive même pour un objet pas retouché depuis la restauration. Les
   résultats de ces renvois et des restitutions comptent dans le bilan de la synchro. (c) seulement
   ensuite, retrait des seuls objets que personne ne peut recréer depuis une tablette (œuvres, parties,
   ensembles…) absents de la liste, avec le garde-fou des 50 % (§6.3) : jamais une annotation, un favori,
   un choix, une lecture ou une setlist, quel qu'en soit l'auteur (règle d'or n° 5) ; (d) nouvelle époque
   mémorisée, sauf restitution à refaire (panne passagère du NAS).
9. **Jeton refusé (401)** : la synchro est suspendue sans rien effacer, bandeau « Tablette déconnectée
   du NAS : reliez-la de nouveau ». Ré-appairer garde la base locale, la file d'envoi et les fichiers. Même
   utilisateur et même époque : le curseur est gardé ; sinon tirage complet sans supprimer les lignes en
   attente. Un changement en attente n'est envoyé qu'avec un jeton de son auteur ; sinon il reste dans la
   file, affiché « N annotations de <nom> en attente ». Seul le bouton « Effacer les données de la
   tablette » vide la base, après avoir affiché le nombre de changements non envoyés et demandé une
   confirmation.
10. Une synchro est aussi tentée à la sortie du mode scène et à la fermeture d'une partie annotée.
    L'écran Bibliothèque affiche « N annotations pas encore envoyées au NAS » quand il en reste depuis
    plus de 24 h. NAS injoignable = « NAS éteint ou hors de portée : tout est disponible hors ligne »,
    jamais en rouge ; en mode scène, aucun message.

**Déclencheurs** : `ProcessLifecycleOwner` ON_START (appli au premier plan) ; une boucle toutes les
15 min dans le scope de l'application tant qu'elle est au premier plan et hors scène ; la sortie du mode
scène ; le bouton « Synchroniser » ; le geste « tirer vers le bas » (ci-dessous) ; en plus `enqueueUniquePeriodicWork("synchro",
ExistingPeriodicWorkPolicy.UPDATE, 15 min, NetworkType.CONNECTED)` (un bonus : les liseuses gèlent
souvent les applis en arrière-plan). Jamais de travail expedited, jamais de `setForeground`, aucune
notification. Le premier remplissage se fait dans un écran « Première synchronisation » au premier plan
(`FLAG_KEEP_SCREEN_ON`, progression). Ces déclencheurs sont les mêmes en données mobiles (§12.4).

**Tirer vers le bas** (`TirerPourSynchroniser`, `ui/etat`) : toutes les pages de la navigation (accueil, une
formation, setlists, « Morceaux », « Plus »), une setlist et la fiche d'une œuvre. Le geste marche aussi sur un écran vide ; il ne fait rien en
scène ni sur une tablette pas encore reliée. La synchro tourne sur la portée de l'appli (changer d'écran ne
l'arrête pas). Le repère s'efface quand les fiches sont là ; s'il reste des partitions à télécharger, ou si la
synchro a échoué, un message passager le dit. Sur liseuse, le repère est un texte fixe, sans animation.

**Messages passagers** (`MessagesPassagers`, posé par `RacinePartitions`) : ils affichent en bas de l'écran,
quelques secondes, ce que les modules envoient à `gardien.signaler()`. Jamais en scène. Un `Signalement` peut
porter une action (« Annuler » après un archivage) : il reste alors 12 s ; un toucher à côté du bouton le retire.
Un écran qui a une barre en bas réserve sa place (`PlaceDesMessages(hauteur)`) : le message s'affiche au-dessus.

### 12.4 Stockage local et fichiers

- PDF dans `filesDir/fichiers/<sha256>.pdf`, jamais dans `cacheDir`. Téléchargement dans
  `<sha256>.partiel`, reprise avec `Range: bytes=<taille du partiel>-` et `If-Range: "<sha256>"` ; sur
  200, on tronque et on repart de zéro ; sur 416, on efface le partiel ; sur 503, on garde le partiel.
  À la fin : taille attendue, puis SHA-256, puis renommage atomique en `<sha256>.pdf`. Empreinte fausse :
  partiel effacé, au plus 3 essais, puis erreur visible « fichier abîmé sur le NAS ». Sur 409
  `fichier_altere` : aucun nouvel essai avant la synchro suivante. Un fichier n'est utilisé qu'une fois
  son empreinte vérifiée ; le worker teste `isStopped` entre deux fichiers.
- Avant chaque fichier : `StatFs(filesDir).availableBytes ≥ taille restante + 500 Mo`, sinon arrêt avec
  l'erreur visible « Place insuffisante : il manque X Go ».
- Ordre des téléchargements : setlists à venir (par date, ma partie d'abord), puis ma partie du
  répertoire, puis le reste.
- **Données mobiles** : d'origine, tout vient aussi en 4G et 5G, comme en Wi-Fi. Le réglage de l'appareil
  « Télécharger en 4G et 5G » (Plus › Synchronisation, `ReglagesAppareil.telechargerEnMobile`,
  vrai par défaut) permet d'économiser un forfait. Coupé, il s'applique dès que le réseau en cours est
  « facturé », c'est-à-dire sans la capacité Android `NET_CAPABILITY_NOT_METERED`
  (`ReseauActuel.facture()` : données mobiles, partage de connexion, Wi-Fi déclaré facturé à l'usage) ;
  c'est relu avant chaque fichier. La synchro va quand même au bout : fiches, setlists et annotations
  passent dans les deux sens (quelques Ko), les partitions reçues partent (la personne vient de les
  ajouter, elles ne sont nulle part ailleurs) ; les PDF et les vignettes attendent le Wi-Fi.
  `ResultatSynchro.attenteWifi` dit combien et quelle taille, et l'appli l'affiche : « Données mobiles : 128
  partitions (312 Mo) attendent le Wi-Fi. » (bandeau de la bibliothèque, dernier en priorité ; « Première
  synchronisation », qui ne dit alors pas « C'est prêt » ; état de la synchro). Trois demandes explicites
  passent outre, pour cette fois seulement : « Télécharger maintenant (312 Mo) »
  (`synchroniser(memeFacture = true)`), « Tout télécharger maintenant » d'une setlist (ses partitions
  seulement) et, pour l'APK d'une mise à jour, le « Télécharger maintenant » de son écran (sinon elle attend
  aussi le Wi-Fi, `MiseAJour.enAttenteDeWifi`). Sans réseau, ou si Android ne dit rien, rien n'est considéré
  comme facturé.
- **Retrait** d'un PDF sorti du périmètre : colonne `hors_perimetre_depuis` ; le fichier n'est supprimé
  que si elle date de plus de 7 jours, que la partie n'est pas ouverte, que l'appli n'est pas en mode
  scène, que la partie n'appartient à aucune setlist datée d'aujourd'hui ou plus tard, n'est pas un
  favori et n'a pas été ouverte depuis moins de 30 jours. Une passe qui retirerait plus de 50 % des
  parties locales est ignorée et notée au journal. Les annotations restent dans Room. Les vignettes des
  PDF retirés restent (quelques Ko, utiles si la partie revient dans le périmètre).
- **« Libérer de la place »** (écran État de la synchronisation et Plus › Tablette, hors scène, après
  une confirmation qui donne le nombre de partitions et la place gagnée) : même plan de retrait, mais
  **sans** le délai de 7 jours ni le garde-fou des 50 % (`Perimetre.planifierRetrait(…, liberation = true)`
  du noyau) ; toutes les autres protections restent (partie ouverte, setlist à venir, favori, ouverture
  depuis moins de 30 jours, mode scène). Seuls des PDF sortis du périmètre peuvent partir. Les deux écrans
  passent par la même classe (`synchro/RetraitFichiers`) avec les parties ouvertes de l'orchestrateur.
- La place manquante d'une synchro arrêtée faute de place est gardée dans DataStore
  (`synchro.place_manquante`, réglage du module) pour le bandeau de la bibliothèque, et effacée à la
  synchro suivante qui va au bout.
- **Miniatures « titre »** (§6.1) : `filesDir/miniatures/<sha256>-titre.jpg`, téléchargées à la synchro après les PDF
  (`…/pages/<n>.jpg?cadre=titre[&rotation=R]`, `ClientApi.cheminMiniatureTitre`), jamais calculées pendant la lecture.
  Page et rotation : celles de la première page que montre la partie (`SuiteAppli.premieresPages`, même règle que
  `premiere_page` du serveur ; pas de `zone` : une feuille double coupée ne montre déjà que sa moitié). L'adresse
  demandée est gardée à côté (`<sha256>-titre.txt`) : si elle change (page tournée, ordre de lecture), l'image est
  redemandée, et l'ancienne reste à l'écran jusqu'à l'arrivée de la nouvelle. `Dossiers.miniaturesPosees` fait redessiner les
  listes ouvertes. À défaut, `MiniatureTitre` montre l'ancienne vignette de la page entière (`<sha256>.jpg`, d'une
  version précédente, plus jamais demandée), sinon une feuille blanche.
- **Room** : `exportSchema = true`, `room.schemaLocation = android/app/schemas` (versionné), une
  `Migration` explicite par version, testée par `MigrationTestHelper`. `fallbackToDestructiveMigration`
  est interdit (une vérification CI par recherche de texte échoue s'il apparaît). La construction
  (KSP) réécrit le schéma de la version actuelle d'après le code : un schéma changé sans monter la
  version est refusé deux fois, par `SchemaBaseTest` (test JVM : l'`identityHash` de chaque
  `N.json` est figé dans une table version → empreinte, aucun `N.json` au-delà de la version, et pour
  chaque N > 1 une `MIGRATION_<N-1>_<N>` et un test `migration_de_<N-1>_a_<N>` dans
  `MigrationBaseTest`) et par la CI (`git status --porcelain -- android/app/schemas` vide après la
  construction, nouveau fichier non versionné compris).
- Données propres à l'appareil, non synchronisées et perdues avec lui : pédale, zones tactiles, thème,
  profil d'écran, réglages de lecture.

### 12.5 `MoteurPdf` et rendu

- Interface `MoteurPdf` ; implémentation `MoteurPdfAndroid` (PdfRenderer) et, pour les tests,
  `MoteurPdfImages` (PNG de référence).
- **Un seul thread de rendu** (`Executors.newSingleThreadExecutor()` utilisé comme dispatcher) et une
  file à priorités : pages visibles > suivantes > précédentes ; une requête devenue inutile est annulée
  avant de démarrer. Au plus 2 `PdfRenderer` ouverts : la partie courante et le premier morceau suivant de
  la setlist.
- Rendu : `bitmap.eraseColor(Color.WHITE)`, puis `page.render(bitmap, null, matrice,
  RENDER_MODE_FOR_DISPLAY)`, la matrice combinant rognage, rotation et échelle (§5.3) pour que la zone
  affichée remplisse un bitmap à la taille de l'écran en pixels (jamais plus, sauf zoom).
- Cache LRU borné en octets à 6 × largeur × hauteur de l'écran × 4, bitmaps réutilisés, vidé (sauf
  les images de l'écran affiché et du précédent) sur `onTrimMemory` à partir de `TRIM_MEMORY_RUNNING_LOW`,
  y compris `TRIM_MEMORY_UI_HIDDEN` et `TRIM_MEMORY_BACKGROUND` (les seuls niveaux encore envoyés depuis
  Android 14) : l'appli cachée rend sa mémoire et risque moins d'être arrêtée. Au retour au premier plan
  (`LifecycleStartEffect` du lecteur), `SessionLecture.preparerVoisins()` replanifie l'écran affiché, le
  suivant et le précédent, sans rien republier (aucun nettoyage e-ink) : le premier tourne-page qui suit
  reste immédiat (L2).
- Tourner une page : l'ancienne page reste affichée jusqu'à ce que le bitmap suivant soit prêt, sans
  état intermédiaire (un seul rafraîchissement e-ink). Les annotations de la nouvelle page sont prêtes
  elles aussi : la session ne publie un écran qu'une fois les annotations de ses parties lues
  (`RappelsLecture.annotationsLues` / `lireAnnotations`, attente bornée à 1 s pour qu'une base lente ne
  bloque jamais la page). Les calques d'une partie partagent une seule lecture (compte de la tablette et
  annotations ensemble, `ServiceAnnotations.lecture(partie)`), gardée 5 s après le dernier calque puis
  oubliée : le calque d'une page nouvelle dessine ses annotations dès sa première image.
- `IOException` ou `SecurityException` à l'ouverture : écran « Partie illisible », jamais de plantage.
- **Page agrandie** (`Zoom`, `SessionLecture.zoomer` / `finirZoom`) : une translation et un facteur de 1 à 4,
  propres à l'écran, appliqués **après** la mise en page aux `Morceau` publiés. Images, annotations, liens,
  coupure, formulaires et saisie les lisent dans `PageAffichee` : tout suit d'un coup, et la géométrie partagée
  (`contrats/`) ne change pas. `PageAffichee.entiere` garde le placement d'avant, pour ce qui s'arrange autour
  de la page (forme de la barre d'annotation). Page entière, `Affichage` est exactement celui d'avant.
  - Pendant le geste, l'image déjà prête est étirée, sans rien demander au rendu ni changer de `numero`. Les
    doigts levés, un seul rendu **net** de la partie visible de chaque page (jamais plus d'un écran d'images
    en tout : le cache de 6 écrans suffit), posé par-dessus dès qu'il est prêt. Un échec (mémoire) ramène à la
    page entière au lieu de déclarer la partie illisible. La page suivante est préparée agrandie elle aussi.
  - Bornes : au moins la page entière (moins de 1,05 : exactement elle), jamais hors du papier ; si la page
    est plus petite que l'écran dans un sens, elle y reste entière. « L'écran » est ce que les barres laissent
    voir (`MargesZoom` : barre du lecteur, outils d'annotation, bandeau) : tout peut être amené hors d'elles.
  - Jamais enregistrée : autre morceau, autre mode de page, appareil tourné, page spéciale ou entrée en scène
    remettent la page entière. Le clavier qui s'ouvre la garde agrandie, et la remet à sa place en se fermant.
  - Profil e-ink : rien ne bouge pendant le geste ; au lever des doigts, un seul écran, compté comme une page
    tournée par `Rafraichisseur`.
- Thèmes par `ColorMatrix` ; contraste élevé = seuil global par page : histogramme de luminance sur une
  copie de 256 px de large, seuil `t` par la méthode d'Otsu, gardé en cache par (sha256, page), appliqué
  par `ColorMatrix` (luminance 0,299 R + 0,587 G + 0,114 B, gain 16, décalage −16·t, même valeur sur R,
  G et B).

### 12.6 Lecture : navigation

Règles dans `noyau`, cas dans `contrats/modes_de_page.json`, `contrats/ordre_lecture.json`,
`contrats/setlist.json` ; implémentation de référence `bibliotheque/navigation.py` (dont les « regles »
des contrats font foi pour les cas limites résumés ici).
- Les commandes « suivante » et « précédente » (pédale, toucher, balayage) suivent l'**ordre de
  lecture** (§5.3) dans tous les modes.
- **Une page.** **Deux pages** (paysage) : réglage « avancer d'une page / de deux pages » (une page par
  défaut : la page de droite passe à gauche ; le dernier écran montre alors les deux dernières positions,
  jamais la dernière seule ; en avançant de deux, la dernière position peut rester seule à gauche).
  **Défilement continu** : une pression fait défiler de la hauteur visible moins 10 % (déconseillé en
  profil e-ink), sans dépasser le bas de la dernière page ; la position courante est celle de la page en
  haut de l'écran (à une jonction exacte, celle qui commence).
- **Demi-page** : pression 1 depuis la page entière i → en haut, la page suivante (de sa première ligne
  jusqu'à sa coupure, §5.3, rognée à la ligne de séparation si besoin) ; en bas, la page i sous sa propre
  coupure, à sa place ; un trait les sépare. Pression 2 → la page suivante entière. « Précédente » défait
  exactement la dernière étape. En répétition, la ligne de coupure se déplace au doigt et s'enregistre
  dans `Partie.pages`.
- **Liens de saut** : un toucher sur un lien va à la première position, après la position courante
  (strictement : celle où le lien est dessiné), dont la page est `cible_page` (à défaut, la première
  position de cette page ; page absente de l'ordre de lecture : rien), à la hauteur `cible_y` (en
  défilement ; ailleurs la page est montrée entière). Un bouton « ← retour » reste affiché jusqu'au
  prochain changement de page (en défilement : de la page du haut) ; la première pression
  « précédente » ramène au point de départ du lien. Un seul niveau de retour ; changer de mode ou de
  morceau l'efface. Les liens restent actifs en mode scène.
- **Setlist** : les pages forment un seul flux. Après la dernière position d'un morceau, « suivante »
  affiche directement la première page du morceau suivant, sans écran entre les deux ; « précédente » sur
  la première position revient à la dernière position du morceau précédent. En setlist, chaque morceau
  commence à sa première position (la reprise L11 ne s'applique pas). Exception : si Android recrée
  l'écran (processus arrêté pendant la veille ou derrière une autre appli), le lecteur revient au même
  morceau et à la même page : la cible, l'élément et la position affichés sont gardés par
  `rememberSaveable` dans `EcranLecture` (un élément disparu entre-temps : début de la setlist). La route
  peut aussi porter une `position` (`RouteLecture.position`, « Reprendre » en scène, §12.10). Un élément `pause` ou `texte`, un
  morceau tacet, sans partie, à la corbeille ou reçu non disponible devient une page plein écran dans le
  flux (titre en gros, motif : « Tacet », « Partition manquante »…), passée d'une pression. En mode deux
  pages, chaque morceau commence sur un nouvel écran. Sur la dernière page d'un morceau, un bandeau
  discret en bas : « Ensuite : 5/14 Africa – Trompette en Sib 2 » suivi de la note et de « → enchaîner »
  en gros si `enchainer`. Un repère « n°/total » reste affiché discrètement. Précisions (contrat
  `setlist.json`) : seuls les éléments `oeuvre` et `fichier` sont numérotés ; la note du bandeau est celle
  de l'élément suivant, « → enchaîner » celui de l'élément courant ; pour un élément suivant non jouable,
  le motif remplace le libellé ; une œuvre purgée s'affiche « Œuvre supprimée ». « Précédente » au début
  d'un morceau ouvre le dernier écran du précédent (deux pages : `max(0, n − 2)` ou `2·⌊(n − 1)/2⌋` ;
  demi-page : la dernière page entière ; défilement : tout en bas). « Morceau suivant / précédent » vont
  au début de l'élément voisin.
- **Hors setlist**, chaque partie rouvre à `Lecture.derniere_position`.
- En répétition, un sélecteur rapide montre les autres parties qui correspondent (Trompette 2 ↔ Grille ↔
  Paroles), et la bibliothèque montre en grisé « pas sur la tablette » les parties non copiées.

**Précisions du lecteur** (module `lecture/`, décidées en le construisant) :
- **Rendu** : `RenduPages` a la portée de l'appli (un exemplaire par `Conteneur`, cache gardé d'un écran
  à l'autre, vidé par `siMemoireBasse`) ; `SessionLecture` vit le temps d'un écran de lecture. Les images
  affichées et celles de l'écran précédent sont épinglées (jamais retirées ni réutilisées). Hors
  défilement, une image par page, à la taille de sa boîte à l'écran, calculée dans la zone de la page :
  la page de droite qui passe à gauche garde la même image. En défilement, la page est coupée en
  tranches de la hauteur de l'écran et seules les tranches visibles sont rendues. Les écrans suivant et
  précédent sont rendus d'avance : tourner la page publie l'écran pendant la commande (0,3 ms mesurées
  sous Robolectric, image prête), puis une trame d'affichage.
- **Contraste élevé** : le seuil d'Otsu est gardé par (chemin du fichier, page) ; le chemin d'une partie
  contient son sha256 (`files/pdf/<sha256>.pdf`), une partition reçue a son propre fichier.
- **Erreur de rendu en cours de lecture** : la partie devient « Partie illisible » (écran avec
  « Revenir » ; en setlist, page plein écran de motif « Partie illisible », le flux continue).
- **Deux pages** sur un écran plus haut que large : une page par écran (le réglage reste choisi).
- **Zones tactiles (T1)** : dessinées par le lecteur (le module tourne-page fait les touches). Un toucher
  dans la bande de gauche ou de droite (largeur réglable, bornée entre 10 et 50 %) émet
  `CommandeLecture(PRECEDENTE | SUIVANTE, TOUCHER)` sur le bus, un balayage horizontal d'au moins 8 % de
  la largeur `BALAYAGE` : le tourne-page minuté les entend comme la pédale. Avec le réglage du module
  tourne-page `tournepage.zones_sens` à `VERTICAL`, les bandes sont en haut (précédente) et en bas
  (suivante), et le balayage se fait vers le haut. Un toucher au milieu montre ou cache la barre d'outils. Zones coupées (réglage, ou « en scène, pédale seulement ») : les bandes ne
  font rien (un doigt qui frôle le bord sur scène ne fait rien surgir), le milieu montre la barre.
  Exception : tant que l'indicateur « pédale déconnectée » est allumé (pédale apprise absente), « en scène,
  pédale seulement » ne coupe plus les zones : le toucher reprend le relais le temps de rallumer la pédale,
  et les bords redeviennent inertes dès qu'elle revient (`GestesLecture.zonesActives(…, pedaleDeconnectee)`,
  même règle dans `ZonesTourneePage.actives`). Un
  stylet ne tourne jamais la page en mode « stylet seulement ». Le calque d'annotations reçoit le
  toucher en premier : ce qu'il prend n'est pas compté deux fois.
- **Agrandir** (§12.5), hors scène et sans panneau ouvert : deux doigts agrandissent et déplacent la page. Page
  agrandie, un doigt qui glisse la déplace au lieu de la tourner ; toucher les bords, la pédale et les boutons
  tournent la page comme d'habitude : même agrandissement, même place en largeur, et en haut de la page (aussi
  en revenant ; un lien amène sa cible en haut). Une pastille « 150 % · Page entière », visible seulement alors,
  remet la page entière d'un toucher. Sans pincer (liseuse, un seul doigt, TalkBack) : « − » et « + » du panneau
  « Page », par crans (125, 150, 200, 250, 300, 400 %). Pas de double toucher : il retarderait chaque page
  tournée. En défilement, on se déplace dans l'écran courant ; la pression suivante avance comme d'habitude.
- **Pince ou main posée** (`SuiviPince`, le même tri en lisant et en annotant) : deux doigts font une pince dès
  que le second se pose, sauf si l'un d'eux tient seulement l'appareil. C'est le cas s'il est posé à moins de
  32 dp d'un bord gauche ou droit, ou immobile depuis plus de 700 ms, tant qu'il ne s'est pas éloigné de 10 dp
  **depuis que le dernier doigt s'est posé** : un pouce qui roule en se posant ne prend jamais un trait. Un
  contact d'au moins 18 mm est une main et ne compte jamais (sauf si les autres sont aussi larges : l'appareil
  mesure mal). Ce qui s'est posé en même temps (150 ms) qu'elle ou que le pouce du bord est de la même main.
  Deux contacts immobiles, puis un doigt plus de 700 ms après : c'était une main, le doigt écrit. La page ne
  bouge qu'après 6 dp, en rattrapant alors les doigts. Pendant une pince, un autre doigt ne fait rien. Page
  agrandie, un doigt la déplace même si un pouce tient l'appareil.
- **Liens de saut** : le lecteur lit les annotations `lien` visibles (les miennes, celles de l'autre
  compte si le réglage les montre) ; un toucher sans glissement dans le rectangle d'un lien passe avant
  les zones (aussi en scène).
- **Barre d'outils** : montrée à l'ouverture en répétition, cachée à chaque page tournée et en scène,
  rappelée par un toucher au milieu ; aucune minuterie. Retour, titre, « Aller à » (setlist), et hors
  scène « Parties » (sélecteur rapide), « Affichage » (mode de page, couleurs), « Page » (tourner de 90°,
  rogner, ordre de lecture) et « Scène ». En scène il ne reste que « Aller à ». Panneaux et éditeurs sans
  animation, jamais de dialogue. La proposition d'entrer en scène (concert daté du jour) s'affiche sous
  la barre et s'efface avec elle ; « Pas maintenant » la retire pour la séance.
- **Entrée en scène depuis le lecteur** : `etatScene.entrer()` (le module scène applique ses effets en
  suivant `modeScene`), en attendant que le contrôleur du module scène soit dans le `Conteneur`.
- **Sélecteur rapide** : parties de l'œuvre, celles de mon pupitre d'abord (correspondance du noyau),
  les absentes en grisé « pas sur la tablette ». Hors setlist, ouvre l'autre partie à sa dernière
  position ; en setlist, remplace la partie du morceau pour la séance, sans rien enregistrer.
- **Réglages de page** (répétition, vraies parties seulement ; une partition reçue n'a pas de `Partie`) :
  rotation, rognage manuel (éditeur plein écran, cadre montré à l'endroit, enregistré dans le repère des
  annotations à 4 décimales ; « Rognage automatique » remet `null`), ordre de lecture (texte lu par
  `OrdreLecture` du noyau), coupure de la demi-page au doigt. Tout passe par les écritures locales.
- **Position (L11)** écrite 3 s après le dernier changement de page, et tout de suite en quittant ;
  l'ouverture est notée dans `ouverture_partie` (parties récentes, périmètre).
- Le défilement avance par pressions (zones, pédale), comme ci-dessus ; pas de glissement continu au
  doigt.
- **Téléphone couché** (`ecranBas`, §12.1) : une page entière n'y prendrait qu'un tiers de la largeur,
  illisible. Quel que soit le mode choisi, la partition prend toute la largeur et avance comme en
  défilement (`SessionLecture.dimensionner(…, ecranBas)`). Le choix n'est pas modifié : il revient en
  redressant l'appareil, à la page qu'on lisait ; le panneau « Affichage » le dit.
- **Téléphone tenu droit** (`ecranEtroit`) : le titre sur une ligne avec « Scène », les autres boutons
  dessous, sur une seule ligne même en setlist (repliés si le texte est agrandi) ; les panneaux s'ouvrent sous
  la barre, à sa hauteur mesurée ; le bandeau « Ensuite » met « → enchaîner » sous le titre du morceau ; la
  proposition d'entrer en scène est en bas de l'écran, à la **place** du bandeau, qui revient dès qu'on a
  répondu. Quand le blanc sous la page est plus petit que le bandeau (`Affichage.bandeauReduit`), les deux se
  font plus petits, sur une ligne, pour laisser voir la dernière portée.
- **Place de la page dans l'écran** (`MiseEnPage.decalage`) : la géométrie partagée aligne la page en haut
  (`geometrie_page.json`, règle 4) ; l'appli ajoute une translation, quand la page ne remplit pas l'écran.
  `libre` = hauteur de l'écran − hauteur de la plus haute page de la partie à l'échelle affichée ; décalage =
  `min(libre, max(libre / 2, hauteur de la barre du lecteur))`, en pixels entiers. La page est donc au
  milieu, jamais sous la barre dès qu'il y a la place, et rien ne change sur une tablette où elle prend toute
  la hauteur. Le décalage est le même pour toutes les pages de la partie, barre affichée ou non, en
  répétition et en scène : tourner une page ou toucher l'écran ne fait jamais sauter la musique (liseuse).
  En setlist, la page laisse aussi la place du bandeau « Ensuite » (`basReserve`) s'il y a assez de blanc pour
  la barre et pour lui : elle est remontée juste ce qu'il faut ; sinon le haut de la page passe avant.
  Les hauteurs de la barre (complète) et du bandeau sont mesurées sans rien dessiner (`MesureZoneLecture`)
  dans la même passe que la taille de l'écran : la première page est tout de suite à sa place. Le décalage est
  ajouté aux `Morceau` du noyau : images, annotations, liens, coupure et touchers en découlent tous. En
  défilement, il ne joue que si toute la partie tient sur un écran ; sinon la musique part du haut, et la
  barre, montrée à l'ouverture, en cache le début jusqu'au premier toucher (la décaler ferait sauter des
  mesures à la première pression, dont le pas de 90 % est fixé par le contrat de navigation).
- **Pendant qu'on annote** : quand le doigt écrit (pas de « stylet seulement »), les gestes du lecteur sont
  coupés partout, aussi dans le blanc autour de la page ; la pédale marche toujours, et la barre d'outils
  montre « ‹ » et « › » (§12.8). « Retour » d'Android termine l'annotation au lieu de fermer la partition.
  Sur une page spéciale de setlist (pause, tacet, partition manquante), il n'y a rien à annoter, donc ni
  calque ni barre d'outils : les outils se ferment, et l'écran répond comme à la lecture.

### 12.7 Tourne-page

- **Touches** : captées par `Activity.dispatchKeyEvent`, avant Compose, dans tous les écrans de
  lecture ; on ne garde que `ACTION_DOWN` avec `repeatCount == 0`, avec un anti-rebond de 300 ms par
  touche (réglable) ; on ne consomme (`return true`) que les touches apprises. Actions affectables :
  suivante, précédente, morceau suivant, morceau précédent, retour de lien. `KEYCODE_VOLUME_*` n'est
  consommé que si T3 est activé ; `KEYCODE_PAGE_UP/PAGE_DOWN` (boutons de certaines liseuses) s'apprend
  comme une pédale. Indicateur discret « pédale déconnectée » (rouge) dès que la pédale apprise n'est plus
  connectée.
- **Aucun appui avalé avant l'activité.** Android distingue le « mode tactile » (le dernier geste était un
  doigt) du mode clavier. Pour une touche de navigation (flèches, centre, Tab, Espace, Entrée, Page suivante
  ou précédente, Début, Fin : ce qu'envoient les pédales), `ViewRootImpl` quitte le mode tactile AVANT de
  livrer l'appui à la fenêtre ; si aucune vue n'a le focus, il le propose et, dès qu'une vue le prend, il
  CONSOMME l'appui (même ordre dans Android 9, 11, 14 et 16, vérifié). Or, depuis Android 9, aucune vue n'a
  le focus en mode tactile tant qu'aucun champ ne l'a pris : sans précaution, le premier appui de pédale
  après chaque toucher de l'écran est perdu (seul le relâchement arrive). Règle : la vue racine de
  l'activité (`RacineFenetre`) refuse le focus proposé à la sortie du mode tactile, et à ce moment-là
  seulement ; l'appui arrive donc à `dispatchKeyEvent`. Si la pédale ne le prend pas, Android repropose le
  focus après coup pour Tab et les flèches, et il est accepté : la navigation au clavier physique est
  inchangée.
  Aucune vue ne garde un focus factice : un conteneur focalisable qui garderait le focus marcherait pour la
  pédale, mais bloquerait les flèches d'un clavier physique (la vue Compose a la même taille que lui, Android
  ne la voit donc pas comme « la suivante ») et serait à reprendre à chaque champ fermé. Ne jamais donner le
  focus à la vue Compose pour contourner le problème : elle le passerait au premier champ de texte, qui
  ouvrirait le clavier. L'interface se pose donc avec `setContentView(RacineFenetre)`, pas `setContent { }`.
  Limite : une touche va à la fenêtre d'Android qui a le focus. Le lecteur n'ouvre aucune autre fenêtre
  (barre, panneaux et formulaires sont dans celle de l'activité), mais une fenêtre du système (volet des
  notifications, confirmation d'épinglage) ou l'autre appli d'un écran divisé, touchée en dernier, reçoit
  les appuis à la place du lecteur : toucher la partition les lui rend.
- **Zones tactiles** (T1) ; réglage « en scène, pédale seulement » qui désactive les zones de tourne-page,
  sauf tant que l'indicateur « pédale déconnectée » est allumé (le toucher prend alors le relais). La source
  des périphériques (`SourcePeripheriques`, vraie par défaut) peut être posée pour tout un écran par
  `LocalPeripheriques` (tests) : l'indicateur et les zones voient alors la même pédale.
- **Geste de tête** (T4, option désactivée par défaut, seulement si `FEATURE_CAMERA_FRONT`) : ML Kit
  `face-detection` embarqué, `PERFORMANCE_MODE_FAST`, sans repères ni classification ; CameraX
  `ImageAnalysis` 640 × 480, `STRATEGY_KEEP_ONLY_LATEST`, au plus 10 images par seconde ; aucune image
  écrite ; permission CAMERA demandée à l'activation dans les réglages, jamais en scène ; pastille
  « caméra active » dans le lecteur. Machine à états `DetecteurGesteTete(angleY, horodatage)` dans le
  noyau : geste reconnu si |angleY| > 25° pendant au moins 150 ms puis retour sous 10° ; droite = page
  suivante ; 1 s de pause après un geste ; aucun geste si aucun visage n'est vu depuis plus de 500 ms.
  Précisions : le retour sous 10° doit venir au plus 2 s après le début de la rotation (au-delà, la
  personne regarde ailleurs) ; au démarrage, après une pause, une absence ou un maintien trop long, la
  tête doit d'abord revenir sous 10° ; les 150 ms se mesurent entre la première et une autre image
  au-delà de 25° du même côté ; une image dont l'horodatage ne dépasse pas le précédent est ignorée.
  Vecteurs dans `contrats/gestes_tete.json`.
- **Tourne-page minuté** (T5, option) : l'apprentissage ne se fait que sur un « filage » lancé
  explicitement en répétition et joué sans arrêt jusqu'au bout ; les durées par position sont stockées
  dans `Lecture.minutage` (`positions` = l'ordre de lecture du filage ; ignoré si l'ordre de lecture a
  changé depuis). Ensuite, l'appli tourne seule au même rythme (réglable en %), avec une barre discrète
  (10 crans en profil e-ink) ; la pédale et le toucher restent prioritaires et recalent le minutage.
  Le temps d'un écran est attribué aux positions qui le quittent quand la première position affichée
  avance (à parts égales en ms entières) ; un filage qui recule, saute une position, s'interrompt ou
  s'arrête avant la fin est refusé. Entrer en scène pendant un filage l'interrompt sans rien afficher sur la
  partition (L7) : la raison va au journal par `GardienScene`, et aucun message du minuté ne s'affiche en scène. Délai = durée × 100 / vitesse (vitesse ramenée entre 50 et 200 %) ;
  en demi-page, la fraction de la page au-dessus de sa coupure précède l'écran partagé ; pas de tourne-page
  minuté en défilement. Cas dans `contrats/minutage.json`.

**Mise en œuvre dans l'appli** (paquet `tournepage/`) :
- `RacineFenetre` : la vue racine de l'activité, qui laisse passer le premier appui après un toucher (règle
  ci-dessus). Testée à travers le vrai `ViewRootImpl` (`PremierAppuiPedaleTest`) : un test qui appelle
  `dispatchKeyEvent`, ou qui injecte par `UiAutomation` sous Robolectric, saute cette étape d'Android.
- `RecepteurPedale` (`conteneur.recepteurTouches`) applique `TouchesPedale` du noyau avec les réglages
  à jour (`reglagesActuels`) et émet sur le bus (source `PEDALE`). Une touche apprise n'est consommée
  **que si un lecteur écoute le bus** (`bus.ecoute`) : hors lecture, les flèches et les boutons de page
  gardent leur rôle habituel (listes, champs). Pendant un apprentissage (`commencerApprentissage(action)`,
  observé par `apprentissageEnCours`), la première touche acceptable est retenue, écrite dans
  `ReglagesAppareil.pedale` avec l'appareil (`InputDevice.descriptor`, périphérique externe seulement),
  et ses rebonds sont avalés ; retour, accueil, alimentation, changement d'appli et volume ne
  s'apprennent pas (le volume a son propre réglage, T3).
- Indicateur « Pédale déconnectée » (`IndicateurPedale`, `InputManager.InputDeviceListener`) : seulement
  si l'appareil appris est connu (pas pour les boutons intégrés des liseuses).
- Zones tactiles : `Modifier.zonesTourneePage(actif)` posé sur la page par le lecteur (sources `TOUCHER`
  et `BALAYAGE`) ; règles pures dans `ZonesTourneePage` ; le milieu de l'écran et les éléments
  cliquables de la page (liens de saut) restent au lecteur. Sens (gauche/droite ou haut/bas) : clé de
  module `tournepage.zones_sens`.
- Geste de tête : `GesteTeteLecteur` (dans `EffetsScene`) démarre la caméra tant que le lecteur est
  affiché ; inversion droite/gauche : clé de module `tournepage.tete_inverse`. ML Kit et CameraX ne
  tournent pas sous Robolectric : la machine à états et le débit (≤ 10 images/s) sont testés seuls.
- Tourne-page minuté : `TourneMinuteLecteur(partie, contexte, etat, …)` placé par le lecteur par-dessus
  la page. Le filage commence par un bouton « Filage » (depuis la première position) et se termine en
  quittant la dernière position ; le minutage est écrit par `conteneur.ecritures.enregistrerLecture`.
  La lecture minutée commence « armée » : elle démarre au premier appui (pédale, toucher) ou par
  « Démarrer le minuté » ; une commande venue d'ailleurs relance le délai de l'écran affiché.
- Réglages publics (réutilisables par le premier lancement et les réglages) : `AssistantPedale`
  (passable), `EssaiPedale`, `SectionPedale`, `SectionVolume`, `SectionZonesTactiles`, `ApercuZones`,
  `SectionGesteTete` (l'autorisation CAMERA est demandée là, jamais en scène), `SectionTourneMinute` ;
  l'écran `EcranPedale` les regroupe en quatre onglets. Les écritures de réglages partent dans
  `conteneur.portee` (elles survivent à l'écran qui les lance).

### 12.8 Saisie au stylet

- Interface `SaisieEncre` : `activer(zone: RectF, exclusions: List<RectF>)`, `desactiver()`, rappel
  `traitTermine(points)`. Les points partent dans le noyau (lissage, normalisation §5.5), puis dans Room.
  Le trait terminé est toujours redessiné par le calque d'annotations commun.
- `SaisieOnyx`, choisie si `Build.MANUFACTURER.equals("ONYX", ignoreCase = true)` : dépendances
  `com.onyx.android.sdk:onyxsdk-pen`, `onyxsdk-base`, `onyxsdk-device`, transitives sauf
  `com.tencent:mmkv` et `pub.devrel:easypermissions` (exclus ; versions relevées sur le dépôt à la
  première construction puis figées ; voir §12.13) ; dépôt
  `https://repo.boox.com/repository/maven-public/` limité par `content { includeGroup("com.onyx.android.sdk") }`.
  `HiddenApiBypass.addHiddenApiExemptions("")` est appelé dans `Application.attachBaseContext`, seulement
  sur Onyx. Le mode « raw drawing » n'est actif que quand un outil d'écriture est sélectionné ; il est
  coupé (`setRawDrawingEnabled(false)`) avant tout tourne-page, menu ou dialogue, et la barre d'outils est
  déclarée en zone d'exclusion.
- `SaisieJetpackInk` sur les autres appareils : `androidx.ink:ink-authoring` 1.0.0,
  `InProgressStrokesView`, pinceaux `StockBrushes`.
- Mode « stylet seulement » (A2) : `TOOL_TYPE_STYLUS` écrit, `TOOL_TYPE_ERASER` gomme,
  `TOOL_TYPE_FINGER` tourne les pages.
- Le SDK Onyx n'est instancié que derrière l'interface, jamais dans les tests Robolectric. En CI,
  `gradle/actions/setup-gradle` (cache) évite de casser si `repo.boox.com` est indisponible.
- Choix de la saisie : `Fabriques.typeSaisie(Build.MANUFACTURER, Build.BRAND)` (`Appareil.estOnyx`)
  → `SaisieOnyx` ou `SaisieJetpackInk` ; les deux posent une couche transparente sur
  `android.R.id.content` (`SaisieParCouche`) qui ne garde que les touchers d'encre (`RoutageSaisie`) et
  rend les autres à Compose. Sans Jetpack Ink (échec au démarrage), la couche dessine elle-même le trait
  (`SaisieSimple`).
- **Paume et doigt** : une paume n'est écartée que si un stylet sert sur l'appareil, c'est-à-dire si l'un a
  été vu (survol ou contact) depuis l'installation (`MemoireStylet`, réglage de module
  `annotations.stylet_vu`) ou si « stylet seulement » est choisi. Elle se reconnaît alors à un doigt posé moins
  de 600 ms après le stylet, ou à un contact d'au moins 11 mm (au-delà de 100 mm, la mesure est absurde : on
  l'ignore). Les deux sont relus à chaque mouvement et au lever : une main s'écrase après s'être posée, et son
  trait déjà commencé s'efface. Le stylet qui se pose prend toujours la main, même sur un trait de doigt en
  cours, et un doigt presque immobile plus de 700 ms n'écrit pas de point. Sans stylet, le doigt écrit quelle que
  soit sa taille : un bout de doigt fait 6 à 10 mm, un pouce 15 mm et plus.
- **Aucun trait perdu sans raison** (`SaisieParCouche`) : tous les doigts posés sont suivis depuis leur pose, et
  c'est le premier qui s'éloigne de plus de 10 dp qui écrit, avec tous ses points ; ceux qui ne bougent pas (le
  pouce qui tient le téléphone, une main qui s'appuie) ne laissent rien et n'interrompent rien, qu'ils se
  posent avant ou après lui. Un toucher bref sans bouger est un point (staccato) ; de deux touchers brefs,
  c'est le premier posé, écrit dès que l'autre est levé ou posé depuis plus de 700 ms. Un trait interrompu
  par une page tournée, un menu ou la disparition du calque garde ce qui est écrit, sur sa page ; un geste
  annulé par Android (`ACTION_CANCEL`, `FLAG_CANCELED`) le garde aussi quand aucun stylet ne sert (sinon
  c'est une paume). Un geste du système à plusieurs doigts n'écrit rien.
- **Deux doigts agrandissent la page, même en écrivant** (§12.5, `Rappel.pince` / `pinceFinie`) : si aucun doigt
  ne trace encore (10 dp), la pince abandonne ce que les doigts avaient posé : ni trait, ni point, jusqu'à ce
  qu'ils se lèvent tous. Un trait commencé n'est jamais interrompu par un second doigt, et le stylet passe avant
  une pince. Tout doigt compte, où qu'il se pose : ceux du blanc, de la pastille ou de la barre d'outils sont
  aussi donnés à l'écran du dessous (`rendus`, doigt par doigt), et repris si une pince ou un trait commence ;
  la barre répond donc pendant que l'autre main tient l'appareil. Quand un stylet sert, un pouce large (11 à
  18 mm) n'écrit pas mais pince ; deux contacts larges ne pincent que s'ils bougent tous les deux ; un doigt posé
  juste après le stylet ne compte pas. En « stylet seulement », un contact large ne tourne pas la page. Sur une
  liseuse, la saisie est coupée avant chaque écran agrandi ou déplacé (`pageRedessinee`, comme une page
  tournée), et le stylet qui se pose abandonne l'agrandissement en cours. La gomme, la sélection, le texte, les symboles et les liens abandonnent de même leur
  geste (`suivrePinces`, première passe de Compose). Les points sont ramenés à la page par `PageAffichee` : même
  endroit et même épaisseur enregistrée à toutes les échelles (§5.5) ; le trait en cours est à celle de l'écran.
- **Bords de l'écran** : avec la navigation par gestes, un trait parti du bord serait pris pour « retour ».
  Pendant l'annotation, une bande de 200 dp (la limite d'Android par bord) est réservée à l'appli
  (`systemGestureExclusion`) et suit la hauteur du dernier geste. Un trait repris quand même est perdu, mais
  la bande vient à cette hauteur, et le « retour » qui suit est ignoré (`ServiceAnnotations.retour`) : on reste
  dans les outils. Android annule le trait dès son début mais n'envoie ce « retour » qu'au lever du doigt :
  il est donc attendu jusqu'au toucher suivant (`Rappel.toucherPose`), 10 s au plus. Un geste « retour » fait
  exprès sur la page est, lui aussi, pris pour un trait : on finit par « Terminer » (le bouton retour de la
  barre à trois boutons, lui, termine toujours). Un « retour » dans le formulaire de texte pose ce qui est tapé.
- **Contrat lecteur ↔ annotations** (`annotations/`) :
  - `CalqueAnnotations(page, modifier, verrouille)` (signature du socle inchangée) occupe **toute la vue
    de lecture** (même origine que `PageAffichee`) ; il dessine les annotations de sa page, rognées à
    `rectangleEcran`. Outil fermé, il ne prend aucun toucher. Stylo et surligneur passent par la
    saisie ; gomme, sélection (lasso, glisser le cadre), texte, symboles et lien sont des gestes
    Compose du calque, sur la page seulement. En « stylet seulement », le doigt n'est jamais pris.
  - Les gestes du lecteur (tourner la page, suivre un lien) sont posés sur la boîte qui contient pages
    et calques (un **parent** du calque, qui reçoit les touchers après lui) et ignorent les touchers
    consommés (`detectTapGestures`, `detectDragGestures` le font).
  - Le calque gère **lui-même** la saisie au stylet par `ServiceAnnotations.de(conteneur)` (un par
    `Conteneur`) : attachée à la vue à la première page affichée, détachée à la dernière, active
    seulement avec un outil d'écriture, hors scène, sans menu ni formulaire ouvert ; zone = réunion des
    pages affichées, barre d'outils en exclusion. Elle est coupée 300 ms à chaque commande de
    `conteneur.bus` (pédale, touches). Le lecteur appelle `couper()` avant un tourne-page qu'il décide
    lui-même (balayage, zone touchée), et `menu(cle, true/false)` autour de ses menus et dialogues.
  - Liens de saut : `Liens.aLaPosition(annotations, page, x, y, moi, autreCompte)` → `LienTouche(uuid,
    ciblePage, cibleY, libelle)` (le dernier dessiné l'emporte) ; `Liens.dePage(…)` les liste.
  - Barre d'outils : affichée par le calque le plus à gauche (outil fermé : un bouton « Annoter »),
    sauf si le lecteur place `BarreAnnotations(modifier)` lui-même. En haut ou en bas (bouton « Barre en
    bas », réglage de module `annotations.barre` ; sans choix : en haut, mais en bas sur un téléphone tenu
    droit), et à l'opposé d'un formulaire de texte ou de lien ouvert. Sur un écran étroit ou bas, elle est
    compacte : les outils (des dessins, leur nom pour le lecteur d'écran), puis les couleurs et tailles, sur des
    lignes qui glissent du doigt, « Terminer » toujours visible. Sur un téléphone tenu droit, elle se partage entre le blanc du haut (Annuler,
    Rétablir, « ‹ » « › », Terminer) et celui du bas (outils et réglages) dès que le blanc du haut fait 64 dp
    (§12.6). « ‹ » et « › » (`TournePages`, donné par le lecteur) tournent la page sans fermer les outils, quand
    le doigt écrit ; un trait fin montre où la page s'arrête. Sur une tablette et une liseuse, ils sont sous
    « Terminer », à droite des couleurs : la barre garde la même hauteur avec et sans eux. Ces formulaires vivent dans la barre : aucune
    fenêtre surgissante. Rien en scène, où l'outil revient à « aucun ».
  - Annuler / Rétablir : 100 pas, pour la partie affichée (vidé quand elle ne l'est plus) ; annuler une
    suppression recrée l'annotation sous un **nouvel** uuid (une suppression peut déjà être partie au
    NAS, où l'uuid est à la corbeille). Toute écriture passe par
    `conteneur.ecritures` (un objet synchronisable par annotation) ; tablette pas appairée : rien n'est
    écrit et `gardien.signaler()` dit quoi faire.
  - Les dessins des symboles et la police sont copiés de `contrats/` dans les assets de l'APK
    (`contrats/symboles/*.svg`, `contrats/polices/NotoSans-Regular.ttf`) par la tâche Gradle
    `copierDessins` : une seule source.

### 12.9 Charte de l'appli, clair et sombre, profil e-ink

- **Charte** (`ui/theme/`, la même que le site, §8) : une table gris clair (#EEEFF1), des cartes blanches posées dessus, sans
  cadre ni ombre, une seule couleur, celle de la formation. Un champ ou un bouton n'a de trait que dans une carte : sur la
  table, son blanc suffit (`LocalSurTable`). Un écran n'écrit jamais une couleur, un rayon ni une graisse lui-même : `Couleurs.kt`
  (`MaterialTheme.colorScheme`, `LocalNuancier`, `AccentFormation(couleur) { … }`, `accentDe`, `fondSigle`), `Formes.kt`
  (`LocalFormes`, `Modifier.feuille()` : la page, son filet et son ombre légère ; `Modifier.flottant()` : la barre), `Typographie.kt` (Instrument Sans,
  un fichier à graisse variable dans l'APK, licence OFL dans `assets/licences/`, vérifié d'Android 9 à 16 ; ♭ et ♯ y sont
  ajoutés, l'apostrophe droite dessinée comme la courbe ; `Graisses`).
  Contrastes vérifiés par `ThemePartitionsTest`.
- **Briques** (`ui/composants/`, communes à tous les écrans ; un écran n'en redessine pas) : `Carte` et ses `Rangee` (icône,
  titre, valeur actuelle en une ligne, chevron), `RangeeInterrupteur`, `BlocCarte` (un titre et sa commande), `TitreGroupe`,
  `TitrePage`, `ChoixMenu`, `ChoixSegments`, `RangeeChoix` (les réponses toutes visibles), `CarteMessage` (une étape, une
  synchronisation, une mise à jour), `ListeEnCartes` (une longue liste ; titres et pauses entre les cartes), `PanneauFlottant`
  (lecteur), `Feuille`, `ChampRecherche`, `BarreFlottante`, `ColonneFlottante`. Chacune a sa
  variante liseuse : cadre noir de 2 dp, « Oui » / « Non » à la place de l'interrupteur, rien ne flotte ni ne bouge. Ce qui
  défile sous la barre laisse `LocalMargeBasse` à la fin (`Modifier.margeBasse()`). Icônes : une seule famille au trait
  (24, trait 1,65, bouts ronds). Ensemble dans `GalerieBriquesTest` (captures `briques-*`).
- **Apparence** (`Apparence.kt`) : « Comme l'appareil » (par défaut), « Claire », « Sombre » ; réglage de l'appareil, absent
  sur liseuse, toujours claire. En sombre, toute image de partition hors du lecteur passe par `LocalNuancier.filtrePage` ;
  le lecteur garde ses thèmes de page (§12.5). Figée en scène. Le choix est donné à Android (`setApplicationNightMode`, 12 et
  plus) pour que l'écran de lancement (`values-night/`) soit de la même couleur ; avant, celui-ci suit l'appareil.
- Réglage `ProfilEcran {CLASSIQUE, EINK}`, choisi au premier lancement avec une présélection : `EINK` si
  `Build.MANUFACTURER` vaut ONYX, Bigme ou Meebook (casse indifférente) ; toujours modifiable.
- En `EINK` : aucun ripple (`LocalRippleConfiguration provides null`) ; aucun effet de fin de défilement
  (`LocalOverscrollFactory provides null`, ou l'équivalent de la version de Compose figée) ; ni
  `AnimatedVisibility` ni `Crossfade` (un simple `if`) ; navigation sans transition ; pas d'indicateur
  indéterminé (texte fixe « Synchronisation… ») ; horloge mise à jour une fois par minute ; palette
  #000000, #FFFFFF, #555555, #AAAAAA, élévation 0, bordures de 2 dp ; listes par pages avec boutons plutôt
  qu'un défilement lancé ; stylo en noir et gris seulement (surligneur gris) ; annotations venues
  d'ailleurs affichées en noir ou gris (§5.5). Un écran ne s'affiche pas par morceaux (chaque
  changement est un rafraîchissement) : la liste des setlists montre « Chargement… »
  jusqu'à ce que leur état hors ligne soit connu, puis tout d'un coup. L'accueil attend de même, sur tous les profils : l'état
  des setlists et leurs miniatures (`premierAffichagePret`), 0,7 s au plus, 3 s sur liseuse, puis il s'affiche avec ce qui est
  lu ; une fois affiché, plus jamais. Une setlist et son état arrivent dans la même valeur
  (`SourceBibliotheque.setlistsAccueil`) : la carte à la une n'est jamais vide, même quand une autre setlist prend sa place. La
  barre du bas ne dépend pas de la base : elle est là dès la première image et ne bouge plus. Tout le reste
  attend que la base ait répondu à tout (`lire`, `EcranBibliotheque.kt`) : formations de la colonne, nom du
  compte, bandeaux, contenu ; la colonne garde sa place, vide, puis se remplit d'un coup. Le choix d'une formation est un
  panneau bordé posé d'un coup au-dessus de la barre, sans voile ni glissement ; l'entrée choisie de la barre
  ou de la colonne est noire, son texte blanc. La fiche d'une œuvre attend de même ses formations et mes pupitres (« Au répertoire
  de », « Pour … »), la liste des setlists et la setlist le nom de leur formation.
  Les bandeaux (`BandeauEtat`, annotations en attente, NAS éteint) sont lus avec le reste et
  arrivent avec lui : après coup, ils feraient descendre « Jouer la setlist ». Le repère « Mode scène »,
  lui, n'attend rien (§12.10). Sur tous les profils, un écran qui attend la base n'affiche jamais un
  message faux (« Aucune setlist prévue », « tablette pas encore reliée », « Tout est envoyé au NAS »,
  « Œuvre supprimée ») : il attend la première réponse (`collectAsState(initial = null)`, jamais une liste
  vide). L'écran Synchronisation attend même ses calculs (ce qui reste à envoyer, ce qui manque) ; s'ils
  échouent, il dit qu'il ne sait pas. La barre d'annotations, par exemple,
  lit ensemble le compte de la tablette et l'autre compte de la maison et ne s'affiche qu'ensuite,
  complète (outils et bouton « Annotations de … » dans la même image). De même, une page tournée arrive avec ses
  annotations dans la même image, jamais la page nue puis ses annotations (§12.5).
- **Page d'une formation** sur liseuse (`PagesLiseuse`) : des pages remplies d'avance. En vignettes, des rangs entiers de
  vignettes toutes de la même taille : la hauteur qui reste va aux pages de musique ; rien n'y est pâli. En liste, des
  lignes toutes de la même hauteur, calculée d'après la taille de texte d'Android (`hauteurFixe`), séparées de filets de
  2 dp ; une seule partie par morceau : deux colonnes, lues de haut en bas (une seule si le texte est très agrandi). Le
  bandeau « Archivés » n'est jamais le dernier d'une page ni d'une colonne (`decouperEnPages`, `rangerEnColonnes`). La
  feuille d'un morceau est un cadre posé d'un coup, sans voile ni glissement. Les miniatures y sont lues avant d'afficher la
  page (elle arrive entière) ; ailleurs, celles du premier écran aussi (`miniaturesPretes`, 0,7 s au plus), et le reste à
  côté, pour qu'une longue grille défile sans à-coup : une page qui arrive ensuite apparaît en douceur.
- Interface `Rafraichisseur` : sur Onyx, `EpdController.invalidate(vue, UpdateMode.GC)` toutes les N pages
  (réglage « Nettoyage complet toutes les N pages », 5 par défaut, 0 = jamais) et après la fermeture d'un
  menu par-dessus la page ; e-ink générique : une image entièrement noire puis une entièrement blanche,
  une trame chacune ; classique : rien. L'appli fonctionne sans le SDK Onyx.

### 12.10 Mode scène

- À l'entrée : `FLAG_KEEP_SCREEN_ON` ; `WindowInsetsControllerCompat.hide(systemBars())` avec
  `BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE` ; geste et bouton retour interceptés (`BackHandler`) ; sortie
  par un appui long de 2 s sur une icône discrète « Quitter la scène » ; épinglage d'écran
  (`startLockTask`) proposé en option ; `modeScene = true` dans DataStore.
- Restent actifs : tourner les pages, les liens de saut et le retour, la liste de la setlist (« aller
  à »). Annotations verrouillées. Page toujours entière : deux doigts, ou une main posée, n'agrandissent rien. Heure (une fois par minute) et batterie discrètes.
- « Ne pas déranger » : optionnel ; l'accès (`ACCESS_NOTIFICATION_POLICY`) est demandé au premier
  lancement ou dans les réglages (`Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS`), **jamais** à
  l'entrée en scène. S'il est accordé : on mémorise le filtre courant dans DataStore, puis
  `setInterruptionFilter(INTERRUPTION_FILTER_NONE)`, et on le restaure en sortant ; au démarrage de
  l'appli, si `modeScene` était resté vrai (plantage) et que la scène continue (moins de 6 h), on recoupe
  aussitôt les notifications (l'accès a déjà été accordé : aucune fenêtre ; le filtre d'avant la scène
  reste mémorisé) ; si la scène est trop ancienne, on restaure le filtre et on sort de scène. S'il
  manque, on entre quand même en scène, sans aucune fenêtre (une ligne au journal).
- Place lue en scène : le lecteur la note (`ControleurScene.noterPlace`, clé de module `scene.place`,
  `PlaceScene` en JSON : setlist ou partie, élément, position, et de quoi l'afficher), au plus une écriture
  3 s après le dernier changement, tout de suite à la fermeture du lecteur ; rien hors scène ; effacée à
  la sortie de scène. Après un arrêt de l'appli en pleine scène, l'appli **ne rouvre jamais le lecteur
  toute seule** (une page qui fait planter l'appli la ferait replanter à chaque lancement) : le repère
  « Mode scène » de la bibliothèque propose « Reprendre : Concert de Noël – 3/5 Carmen, p. 2 », qui ouvre
  `RouteLecture(setlist, element, position)`. La place est relue avant l'état de la scène
  (`ControleurScene.chargerPlace`, puis `etatScene.charger`) et gardée en mémoire : le repère arrive
  d'un coup, avec son bouton.
- `GardienScene` : en scène, aucun Toast, Snackbar ni dialogue ; les erreurs vont au journal. Aucune
  synchro ne démarre ; une synchro en cours s'arrête au lot suivant.
- Hors du lecteur, la scène se voit et se quitte : on peut s'y retrouver en pleine scène (relance de
  l'appli dans les 6 h, « Revenir » depuis une partie illisible). La bibliothèque, les setlists et la
  setlist affichent alors en haut, sur toute la largeur (au-dessus de la colonne, quelle que soit la page) et
  sans attendre la lecture de la base (une grande bibliothèque est longue à lire), le repère `RepereScene` (« Mode scène », ni synchronisation ni message)
  avec la même icône « Quitter la scène » (appui de 2 s) ; l'écran Synchronisation écrit sous son bouton
  grisé pourquoi il l'est et comment sortir de scène (`etat:scene`). Les réglages restent ouverts en
  scène ; ceux qui ouvriraient une fenêtre d'Android y sont désactivés.
- Écran toujours allumé dès qu'une partition est ouverte, en répétition comme en scène.
- Ouvrir une setlist de type `concert` datée du jour propose d'entrer en mode scène.

**Mise en œuvre dans l'appli** (paquet `scene/`) :
- `ControleurScene` (`conteneur.scene`, le seul à faire entrer et sortir de scène) : `entrer()` écrit
  `modeScene`, l'heure d'entrée (clé de module `scene.entree_ms`) puis coupe les notifications (filtre
  mémorisé dans `ReglagesAppareil.filtreNePasDeranger`) si `nePasDerangerEnScene` et l'accès sont là ;
  `sortir()` remet le filtre puis `modeScene = false`. Un appel direct à `etatScene.entrer()/sortir()`
  par un autre module a les mêmes effets (le contrôleur suit `modeScene`).
- Au démarrage (`Conteneur.demarrer()` → `scene.demarrer()`) après un arrêt en pleine scène : la scène
  **continue** si elle a commencé il y a moins de 6 heures, et les notifications sont recoupées tout de
  suite (`appliquerNePasDeranger`, sans fenêtre ; le lecteur rouvert ne refait rien) ; sinon le filtre est
  remis et on sort de scène (place effacée) pour que la synchro ne reste pas arrêtée.
- L'épinglage (`startLockTask`, option `epinglageEnScene`) n'est demandé qu'à une entrée explicite en
  scène, jamais après une relance (Android afficherait sa confirmation) ; il est retiré à la sortie.
- `EffetsScene()` : appelé **une fois** par le lecteur dans la Box plein écran de la page (il se dessine
  par-dessus, `zIndex` 1000) ; il porte l'écran allumé, les barres, `BackHandler`, l'icône « Quitter la
  scène » (appui long de 2 s ; un appui court ou un « retour » affiche seulement « Maintenez 2 secondes
  pour quitter la scène »), l'heure et la batterie (`HeureBatterie`, une fois par minute), l'indicateur
  de pédale et le geste de tête.
- Pour entrer : `BoutonEntrerScene` (barre d'outils du lecteur, en répétition) et `BandeauProposerScene`
  (setlist de concert du jour). Réglages publics : `SectionNePasDeranger` (lien vers l'accès Android, hors
  scène), `SectionPedaleEnScene`, `SectionEpinglage` ; écran `EcranReglagesScene`.
- Garde : `GardienScene.toast(contexte, texte)`, `GardienScene.erreur(texte, cause, journal)` et
  `DialogueHorsScene` (un dialogue qui ne s'affiche jamais en scène) pour les autres modules.

### 12.11 Premier lancement, appairage, imports, mise à jour

- **Premier lancement**, dans cet ordre : bienvenue ; appairage ; « Est-ce une liseuse ? » (présélection
  §12.9) ; périmètre (avec estimation de taille et place libre) ; accès « Ne pas déranger » ; exemption
  d'optimisation de batterie (`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`,
  `Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`) ; apprentissage de la pédale (passable) ;
  première synchronisation avec progression. Chaque étape (sauf l'appairage) se retrouve dans les
  réglages.
- **Appairage** : champ « Adresse du NAS » (pré-rempli `http://`, clavier URL ; `192.168.1.10:8050` est
  complété en `http://192.168.1.10:8050` ; une adresse complète tapée ou collée à la suite du `http://`
  pré-rempli le remplace) et champ « Code » ; le bouton « Scanner le QR code » n'apparaît
  que si `FEATURE_CAMERA_ANY` (ML Kit `barcode-scanning` embarqué et CameraX) ; le lien
  `partitions://appairer?…` ouvre directement l'écran pré-rempli. Deux codes, deux chemins (§6.6) : à la
  main, l'adresse en `https://` va avec le code de 16 caractères, l'adresse locale avec celui de 8 ; un
  mélange donne un message qui dit quoi corriger, sans rien envoyer. Avec le QR, l'appli essaie d'abord
  l'https avec le code à distance, puis la maison avec le code court.
- **Recevoir une partition** : filtres d'intent `ACTION_SEND` et `ACTION_SEND_MULTIPLE` pour
  `application/pdf`, `image/jpeg`, `image/png`, `image/heic` ; bouton « Importer des fichiers »
  (`ActivityResultContracts.OpenMultipleDocuments`, PDF et images) ; bouton « Scanner » seulement si
  `GoogleApiAvailability…isGooglePlayServicesAvailable(ctx) == SUCCESS` et `FEATURE_CAMERA_ANY` (ML Kit
  Document Scanner, `SCANNER_MODE_BASE_WITH_FILTER`, `RESULT_FORMAT_PDF`, `setGalleryImportAllowed(true)` ;
  pas besoin de la permission CAMERA). À la réception, le fichier est copié aussitôt dans
  `filesDir/envois/<uuid>.<ext>` et une ligne Room `EnvoiImport(uuid, uuid_partie, nom, type, taille,
  sha256, etat)` est créée.
- **Reçues** (pas encore rangées) : un filtre de « Morceaux ». Une partition reçue s'y lit,
  s'annote et s'ajoute à une setlist (élément `fichier`, §5.4) tout de suite, hors ligne ; une image y est
  affichée via un PDF d'une page fabriqué pour l'affichage seulement (orientation EXIF appliquée), c'est
  l'original qui part au NAS. Ses annotations portent `partie = uuid_partie` et restent **en suspens**
  dans la file tant que la tablette n'a pas tiré de partie de cet uuid ; elles partent alors normalement.
  L'envoi au NAS (`POST /api/v1/imports`, un fichier par requête, avec `uuid` et `uuid_partie`) est fait
  par le moteur de synchro, réessayé à chaque synchro. À chaque synchro, `GET /api/v1/imports?uuids=…` :
  si l'import est validé et que ses `parties` contiennent `uuid_partie`, la reçue disparaît une fois le PDF
  rangé téléchargé ; s'il est validé autrement, écarté ou doublon, elle reste avec un message (« rangée
  en plusieurs parties », « écartée sur le NAS », « déjà dans la bibliothèque » avec un lien) et ses
  annotations restent locales jusqu'à ce que la personne la supprime (confirmation avec le nombre
  d'annotations ; détail du module en §12.14).
- **Nouvelle version d'une partie** : à la première ouverture de la nouvelle version, si l'utilisateur
  avait des annotations sur l'ancienne, le lecteur propose « Reprendre mes N annotations de l'ancienne
  version » : copie avec de nouveaux uuid, mêmes coordonnées et numéros de page (celles au-delà du nombre
  de pages sont signalées). L'ancienne version est la plus proche, en remontant les `remplacee_par`, qui
  porte des annotations à moi, sans remonter au-delà d'une version dont les pages portent `decoupe` (§5.3 :
  les coordonnées n'y correspondent plus, le NAS transpose lui-même) ; celle-ci ne compte que si la version ouverte a
  autant de pages (sinon ce sont des feuilles entières remises en premier, §4.1). Le bandeau (`PropositionReprise`) est affiché par le calque de la première
  page de la partie, jamais en scène ; accepté ou refusé, il ne revient plus (réglage de module
  `annotations.reprise.<partie>`) ; la reprise s'annule d'un seul « Annuler ». Ce réglage est propre à
  l'appareil : la règle qui compte est celle du NAS (§4.1), rien n'est **proposé** dès que la nouvelle
  version porte une de mes annotations non supprimées (reprise faite sur le site, sur l'autre appareil
  du compte ou avant une réinstallation, copies arrivées par la synchro). Une fois le bandeau affiché, ce
  que j'écris sur la nouvelle version n'empêche rien : `reprendre` copie quand même, et garde le nouveau
  trait. Il ne refuse que si des **copies** des anciennes sont arrivées par la synchro entre l'affichage
  du bandeau et le toucher (au moins une annotation à moi de même page, même type et même dessin) :
  `ResultatReprise(0, 0)`, et le bandeau dit « Vos annotations sont déjà sur cette version ». Limite connue : deux appareils qui
  reprennent tous deux hors ligne, avant toute synchro, ne se voient pas et créent des doublons.
- **Mise à jour de l'appli** : à chaque synchro, si `version_code > BuildConfig.VERSION_CODE`, l'APK est
  téléchargé dans `filesDir/maj/partitions-<code>.apk` (reprise par `Range`) et son SHA-256 vérifié. Un
  bandeau discret « Mise à jour disponible » apparaît seulement dans l'écran Bibliothèque, jamais dans le
  lecteur ni en scène. Au toucher : d'abord envoyer la file au NAS (si l'envoi échoue, ne pas installer
  et dire pourquoi) ; si `!packageManager.canRequestPackageInstalls()`, ouvrir
  `Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES` avec `package:fr.partitions.lecteur` et une explication ;
  sinon `PackageInstaller.createSession(MODE_FULL_INSTALL)`, `setRequireUserAction(USER_ACTION_NOT_REQUIRED)`
  à partir d'Android 12 (au mieux), puis `commit` vers un `BroadcastReceiver` (`PendingIntent.getBroadcast`
  avec `FLAG_UPDATE_CURRENT or FLAG_MUTABLE`) qui traite `STATUS_PENDING_USER_ACTION` (lancer
  `EXTRA_INTENT`), `STATUS_SUCCESS` et les échecs (journalisés par `/api/v1/journal`).
- **Ce que le module synchro a fixé** (paquets `synchro/`, `appairage/`, `premierlancement/`, `maj/`,
  `ui/etat/`) :
  - **Point d'entrée** : `conteneur.declencheursSynchro` porte `orchestrateur` (une synchro complète,
    `progression` et `dernier` en StateFlow, `enAttente()`, `calculerPerimetre()`, `apercuLiberation()`,
    `libererPlace()`), `appairage` (`ServiceAppairage`), `miseAJour` (`MiseAJour`) et `effacement`.
    Pour les autres modules : `demander()` lance une synchro silencieuse si elle est permise (lecture :
    à la fermeture d'une partie annotée, §12.3 règle 10) ; `orchestrateur.partiesOuvertes` est le crochet
    où le lecteur donne les parties ouvertes (jamais retirées) ; `BandeauEtat()` et `BandeauMiseAJour()`
    se posent en haut de la Bibliothèque (ils ne montrent rien en scène).
  - **Appairage** : le QR code scanné relie aussitôt la tablette (le code est dedans) ; le lien
    `partitions://appairer` ne fait que **pré-remplir** le formulaire (une personne confirme) avec le
    premier essai de `Appairage.essais` (§6.6) : l'adresse https et le code long, ou l'adresse de la maison
    et le code court. Tant que le code du formulaire est un de ceux du lien, tout le lien sert : chaque
    adresse reçoit son code, l'adresse tapée passe avant les autres de son groupe. Un jeton n'est enregistré
    (coffre, puis `apresAppairage` du noyau) qu'après la réponse du NAS ; la preuve d'identité des adresses
    `http` est celle du noyau.
  - **Le code à distance ne part jamais en http**, avec deux barrières : l'ordre des essais, puis
    `ClientApi.appairer`, qui refuse 16 caractères vers une adresse `http` quoi que demande l'appelant.
  - **Quand un essai échoue** : un code refusé par le NAS (`code_invalide`, `code_expire`) arrête tout,
    car les deux codes n'en font qu'un ; tout autre échec fait passer à l'adresse suivante, et le message
    affiché est celui de l'essai qui en dit le plus (réponse perdue, puis autre refus du NAS, proxy mal
    réglé, mauvais chemin, réponse étrangère en https, NAS muet, réponse étrangère en http). Une réponse
    sans code d'erreur de Partitions (`ErreurApi.duNas` faux : proxy sans l'appli derrière lui, box, autre
    appareil sur un Wi-Fi étranger) n'est jamais prise pour celle du NAS. Délai de connexion en https :
    5 s pendant l'appairage (10 s pour la synchro).
  - **Réponse perdue** (`NasInjoignable.demandePartie`) : la demande est partie, la connexion s'est coupée
    avant la réponse ; le NAS a peut-être accepté le code. L'appli dit d'en afficher un nouveau, et rien n'a
    bougé sur la tablette. La demande d'appairage n'est jamais renvoyée toute seule (OkHttp le ferait après
    une coupure : le second envoi ferait croire à un code périmé). Il peut rester sur la page Tablettes un
    appareil jamais synchronisé, à révoquer.
  - **Premier lancement** : juste après l'appairage, une synchro « données seulement » (fiches, sans
    PDF) donne l'estimation de taille de chaque périmètre ; la première synchronisation complète vient à la
    dernière étape. L'accès « Ne pas déranger » et l'exemption de batterie se demandent ici, jamais en
    scène. Si le NAS est injoignable à la première synchronisation, on peut terminer quand même : la
    synchro reprendra seule.
  - **État de la synchronisation** : les confirmations (« Libérer de la place », « Effacer les données »)
    s'affichent **dans la page**, sans fenêtre surgissante. Un rejet marqué « J'ai compris » reste en base
    (`ecarte_le` renseigné) et se retrouve dans la liste repliée des rejets déjà lus : rien n'est effacé.
  - **« Effacer les données de la tablette »** vide la base, les PDF, les envois, les vignettes, la mise à
    jour téléchargée **et le jeton** (`CoffreJeton.effacer()`), oublie l'appareil (`appareilUuid`) et
    relance le premier lancement ; les réglages de l'appareil (écran, pédale, zones) restent.
  - **Mise à jour** : l'installation ne commence que si l'envoi de la file s'est terminé (`TERMINEE`) ;
    sinon un message dit pourquoi. Un APK plus ancien ou égal à la version installée est effacé à la
    relecture du dossier `maj/` (liste fermée §3.6 : fichier temporaire de l'appli).
- **État d'une setlist** : en ouvrant une setlist, une ligne d'état « Prête hors ligne » ou
  « N problèmes » ; chaque élément porte une marque : ✓ (ma partie trouvée et fichier vérifié), « pas de
  partie pour moi », « tacet », « fichier pas encore téléchargé », « reçue, pas encore rangée ». Un bouton
  « Tout télécharger maintenant » lance une synchro prioritaire pour cette setlist.
- **Édition des setlists sur la tablette**, hors ligne, en mode répétition : créer, dupliquer, ajouter
  un morceau (recherche dans les données locales) ou une partition reçue, retirer, réordonner par
  glisser, insérer une pause ou un texte, cocher « enchaîner ». En scène : seulement « aller à ».
- **Écrans de la bibliothèque, réalisation** (`ui/bibliotheque/`, `ui/oeuvre/`, `ui/setlists/`) :
  - Navigation (`EcranBibliotheque`, la coquille de l'appli). Moins de 840 dp de large : une barre en bas, qui flotte sur
    la page (`BarreBas.kt`), à cinq entrées, « Accueil », « Formations », « Setlists », « Morceaux », « Plus », aux noms
    entiers même à 130 % sur 320 dp de large. À partir de 840 dp : une colonne de 92 dp qui flotte à gauche
    (`ColonneNavigation`), les mêmes entrées, chaque formation à la place de « Formations » ; elle défile, sauf
    « Plus », toujours en bas. La page ouverte et son entrée prennent la couleur de la formation. « Retour » ferme la
    feuille ouverte, efface la recherche (celle d'une formation aussi), puis ramène à l'accueil, puis quitte l'appli.
  - « Formations » ouvre la dernière formation ouverte sur l'appareil (réglage de module
    `bibliotheque.derniere_formation`), la première sinon ; un second toucher, ou le nom de la formation dans
    sa page, ouvre le choix (`FeuilleFormations.kt`) : les miennes, puis les autres, avec leur nombre de
    morceaux. Dans l'écran lui-même, jamais une fenêtre (§12.10). La page d'une formation est `PageFormation`
    (§12.9), aussi montrée seule par `EcranFormation`. Une formation disparue ramène à l'accueil. Les setlists
    sont une page (`EcranSetlists(dansCoquille = true)`) : la barre reste.
  - « Morceaux » : toute la bibliothèque de la tablette, avec ses filtres « Tous », « Favoris », « Récents » et
    « Reçues ».
  - « Plus » (`PagePlus.kt`) est la page des réglages : une ligne par rubrique, avec sa valeur actuelle, en trois cartes
    (`PageRubriques` et l'énumération `Rubrique`, dans `ui/reglages/`). La coquille ne donne que deux valeurs : le nombre de
    partitions reçues à ranger et l'état de la synchronisation en une ligne (`resumeSynchro`), ce qui demande quelque chose
    d'abord ; « À jour » seulement si elle a réussi aujourd'hui, sinon la date de la dernière réussie.
  - Le jour (« Ce soir », « Aujourd'hui », setlists à venir) vient d'`instantDuJour()` ou de `jourPresent()`
    (`JourPresent.kt`), relu au retour au premier plan et à minuit : une tablette reste ouverte plusieurs jours.
  - Accueil (`Accueil.kt`) : recherche instantanée en tête (normalisation du noyau : accents, `œ`, ordre
    sans importance ; titre qui commence par la recherche en premier) ; à la une, la prochaine setlist avec les pages de
    ses morceaux et « Jouer la setlist » ; « Reprendre » (ouvertes récemment, les mêmes vignettes que dans une formation) ;
    « Mes formations », sauf si la colonne les montre déjà ; les autres setlists à venir avec leur état ; les reçues à ranger.
    Une partie vide n'est pas montrée. Sur liseuse, l'accueil se lit en pages : aucune partie n'est coupée (`PagesAccueil`). Une partie pas encore copiée a sa page pâlie, un nuage dessus, et « à
    copier » ; les miniatures viennent de la synchro (§12.4). Favoris, récents, toutes les œuvres et recherche
    ont la même ligne qu'une formation (`LignePartition`), sans « Archiver » : on archive dans une formation.
  - Bandeaux discrets, jamais en scène : « N annotations pas encore envoyées au NAS » (plus de 24 h,
    ton « attention », lien vers l'état de la synchro), « NAS éteint ou hors de portée : tout est
    disponible hors ligne » (ton « info », jamais rouge ; sur l'accueil et « Morceaux » seulement : il l'est
    chaque soir, la page d'une formation garde sa place pour les morceaux), `BandeauEtat` et `BandeauMiseAJour`
    du module synchro. « Plus » ne garde que la mise à jour : la ligne « Synchronisation » dit le reste.
  - Toucher une œuvre ouvre directement ma partie quand elle est sur la tablette, sinon sa fiche. Fiche :
    dans une carte, ma partie (« Ouvrir ma partie », le bouton de la feuille d'un morceau), deux interrupteurs,
    « Favori » et « Je ne joue pas ce morceau » (choix tacet ; l'éteindre retire le tacet de la formation et le tacet
    général), et « Ajouter à une setlist » (hors scène) ; les formations qui le jouent ; puis toutes les parties, les remplacées en dernier. Toucher une partie l'ouvre ;
    cocher son rond (dit « Toujours celle-ci ») en fait la mienne pour ce morceau (`choisirPartie`).
  - **Ce que la bibliothèque demande à la synchro** : l'interface `ServiceSynchroBibliotheque`
    (`ui/bibliotheque/ServicesBibliotheque.kt`) — `nasInjoignable: Flow<Boolean>` et
    `toutTelecharger(setlist): Boolean` (faux si la synchro ne peut pas partir ; l'écran le dit sans
    fenêtre). Le module synchro écrit l'implémentation et la branche au démarrage, avant le premier
    écran : `ServicesBibliotheque.brancherSynchro(conteneur, service)`. Sans branchement,
    `ServiceSynchroNul` (pas de bandeau NAS, « Tout télécharger » répond que le NAS ne répond pas).
  - Édition : un brouillon (gardé pendant une rotation) que rien n'écrit avant « Enregistrer ». À
    l'enregistrement, seuls les champs changés par la personne sont reportés sur la version **actuelle**
    de la setlist (une synchro a pu la modifier entre-temps) ; rien de changé, rien d'écrit ; setlist
    supprimée entre-temps, une nouvelle est créée (rien ne se perd). Date saisie `JJ/MM/AAAA` (ou `JJ/MM`,
    année courante ou suivante), heure `20:30` ou `20h30`. Tablette classique : poignée à glisser ;
    liseuse : boutons ▲ ▼ et listes en pages ; au lecteur d'écran, la poignée propose « Monter » et « Descendre ». Un ajout se
    place après l'élément choisi, sinon à la fin. Écran étroit : au repos, une ligne ne garde que la croix ; la toucher la
    choisit et montre dessous « Enchaîner » et « Note » ; les quatre boutons d'ajout tiennent sur une ligne, ou défilent de côté.
    En scène, l'éditeur ne modifie rien et la setlist n'offre que « aller à ».
  - « Setlist », dans la feuille d'un morceau et sur sa fiche (`AjoutASetlist.kt`), jamais en scène : les setlists de la
    tablette, à venir puis sans date, « Nouvelle setlist » (l'éditeur s'ouvre avec le morceau et la formation d'où l'on vient),
    et les passées, repliées. En toucher une ajoute le morceau à la fin, sans réseau, par la même écriture que l'éditeur ;
    « Ajouté à « … » » propose « Annuler ». Celle qui l'a déjà le dit et ne se touche pas. L'appli ne connaît pas les droits :
    la setlist d'un autre est proposée aussi, comme « Modifier », et le NAS décide (§6.4.3).
  - `EcrituresLocales.creerSetlist` / `changerSetlist` écrivent les éléments **sans champ nul** (le NAS
    refuse `null` dans un élément, §5.4). `SetlistResume.nbMorceaux` ne compte que les éléments
    `oeuvre` ; l'écran affiche ce nombre.
  - `changerSetlist` relit la setlist et la réécrit dans la **même transaction** : une synchro ne peut pas passer entre les
    deux, donc ce qu'elle vient de poser n'est jamais écrasé. Toute modification d'une setlist passe par elle.

### 12.12 Tests Android

- `./gradlew test` : noyau (tous les cas de `contrats/`) et appli (Robolectric). Fichier
  `src/test/resources/robolectric.properties` avec la plus haute `sdk` prise en charge par le Robolectric
  figé ; tests de captures Roborazzi annotés `@GraphicsMode(NATIVE)`, avec deux profils d'écran
  (tablette classique paysage, liseuse portrait). Le lecteur y utilise `MoteurPdfImages`, qui dessine les
  PNG de référence `contrats/pdf/rendus/<nom>-p<n>.png` produits par `ci/generer_rendus.py`
  (pypdfium2) et versionnés. Références enregistrées et vérifiées uniquement sous Linux
  (`verifyRoborazziDebug` en CI).
- Tâche CI « android-appareil » sur `ubuntu-24.04` : activer KVM (règle udev), puis
  `reactivecircus/android-emulator-runner@v2` (x86_64), deux fois par une matrice : Android 9 (API 28,
  le `minSdk`) et Android 14 (API 34) ; le job ne réussit, et l'image n'est publiée, que si les deux
  passent. Elle lance un petit jeu d'`androidTest` :
  rendu réel de `contrats/pdf/*.pdf` comparé aux PNG de pypdfium2 (luminance moyenne par carrés de 4 × 4 pixels, écart de plus de 40 niveaux sur moins de 3 % des carrés : deux moteurs de rendu s’écartent de 0,1 à 3,5 %, une échelle fausse de 1 % donne 17 %),
  par le moteur seul (`RenduPdfReelTest`) et par le chemin complet du lecteur (`RenduLecteurReelTest`),
  avec le même critère (`ComparaisonRendu`, utilitaire commun des `androidTest`),
  `reperes.pdf`, `MigrationTestHelper`, accès `http` à `10.0.2.2` autorisé par la configuration réseau,
  la pédale à travers le système (`PedaleReelleTest` : un appui, puis « toucher l'écran, appuyer », deux
  fois ; §12.7). La touche est injectée seulement quand la fenêtre a le focus (Android jette une touche
  arrivée avant) ; en cas d'échec, le message donne le mode tactile, la vue qui a le focus, le focus de la
  fenêtre et les touches vues par la fenêtre.
- **Les tests du noyau tournent aussi sur ces deux Android** : la JVM accepte des choses qu'Android refuse
  (`Regex("(?U)…")` a fait tomber l'appli à la première synchro). Rien n'est recopié : les classes de test
  compilées par `:noyau` entrent dans l'APK de test (tâche `jarTestsNoyau`), avec les vecteurs de
  `contrats/` en assets, que `LanceurEssais` copie sur l'appareil avant le premier test
  (`partitions.contrats`). Le format DEX d'Android 9 interdit les espaces dans les noms : la tâche les
  remplace par « _ » dans le jar, jamais dans les sources. Un test qui ne peut pas tourner sur l'appareil
  s'écarte dans `ecartes` (`app/build.gradle.kts`), avec sa raison ; seul `noyau.integration` l'est (il
  lance un vrai serveur Python).
  - `app/src/essaisCommuns/` : tests de l'appli compilés à la fois pour Robolectric et pour l'appareil
    (`ScenariosTablettesRoomTest`, car le SQLite d'Android 9 est bien plus ancien).
  - `InitialisationClassesReelTest` initialise toutes les classes du projet trouvées dans l'APK (appli et
    noyau) : une expression régulière ou un `object` qu'Android refuse se voit là, même sans autre test.
  - `ci/compter_tests_android.py` compare les résultats à la liste écrite par `jarTestsNoyau` et échoue si
    un test manque ou a été sauté ; comptes et tests écartés sont dans le journal du job. En cas d'échec,
    `ci/afficher_echecs_android.sh` y met les traces et les plantages lus dans logcat.
- Tâche CI « appli-publiee » (« Appli publiée sur émulateur ») : tous les autres essais portent sur la
  variante debug ; les musiciens installent la variante release, compactée par R8
  (`isMinifyEnabled`, `isShrinkResources`). Une classe, un constructeur ou une ressource retirés à tort ne
  se verraient que chez eux. Ce job construit donc l'APK publié avec `-PessaiAppliPubliee` et une clé
  jetable (§12.1), le relit (`ci/controler_apk.py` et `ci/controler_api_android.py`, plus bas), puis
  `ci/essai_appli_publiee.py` (bibliothèque standard seulement) l'installe sur les mêmes émulateurs que
  « android-appareil » (Android 9 et 14, avec en plus une caméra frontale simulée) et le parcourt comme un
  musicien, contre le vrai serveur
  (`ci/serveur_de_test.sh`, données de démonstration, vu en `http://10.0.2.2:<port>`) : premier lancement,
  liaison par le lien `partitions://appairer`, pédale apprise puis pages tournées par de vraies touches,
  première synchro, page rendue (assez de papier et d'encre dans la capture), annotation reçue dans la
  base du serveur, setlist, réglages, appareil photo et lecteur de QR codes, aide, arrière-plan, arrêt
  forcé et relance NAS éteint, puis geste de la tête (caméra frontale et recherche de visages). Il voit
  l'écran par `uiautomator dump` et agit par `input`.
  - Chaque attente est une condition avec un délai ; un toucher resté sans effet pendant 8 s est refait, où
    que soit alors le bouton ; la fenêtre d'erreur d'une autre appli de l'émulateur (« System UI isn't
    responding ») est écartée ; un adb qui ne répond pas n'est pas pris pour une appli arrêtée ; si le
    serveur n'a reçu aucune demande à la liaison, le Wi-Fi de l'émulateur est relancé une fois, avec un
    avertissement (vu une fois : l'émulateur démarre sans réseau). Après
    chaque étape : le processus vit, et logcat ne contient ni plantage, ni ANR, ni exception de compactage venue de l'appli (`ClassNotFoundException`, `NoSuchMethodError`,
    `SerializationException`…, y compris sous le nom que R8 lui a donné, lu dans `mapping.txt`). Seules
    sont tolérées, et affichées, les classes d'Android absentes de l'appareil (liste fermée). Les erreurs
    que l'appli note dans son propre journal sont lues dans la base du serveur, une fois finie la synchro du
    retour au premier plan (elle envoie le journal en dernier, puis demande `/api/v1/application`).
  - Ce que l'appli remplace en silence quand ça ne démarre pas (encre du stylet, lecteur de QR codes,
    recherche de visages) est vérifié par les bibliothèques natives présentes dans la mémoire de l'appli
    (`/proc/<pid>/maps`), ou par celles qu'Android note dans logcat (« nativeloader » ; Android 14 ne le fait pas). Un appareil photo absent de l'émulateur donne un avertissement, pas un échec.
  - Tout diagnostic est dans le journal du job, sans rien à télécharger : étape, textes à l'écran, aperçu
    de la page en caractères, trace avec les noms d'origine (`retrace` du SDK), fin de logcat et du
    journal du serveur.
  - Il refuse un appareil qui n'est pas un émulateur (réinstaller effacerait les annotations pas encore
    synchronisées) et un APK débogable.
  - Le script est éprouvé sans émulateur par `serveur/exploitation/tests/test_essai_appli_publiee.py`,
    avec un faux adb (`ci/faux_adb.py`) et le vrai serveur : parcours réussi malgré des lectures d'écran
    et des touchers perdus, plantage (même à la dernière étape), écran inattendu, page blanche, appareil
    photo muet… Une commande adb nouvelle dans le script s'ajoute aussi au faux adb. **Un texte
    d'écran changé dans l'appli** : ces tests vérifient que chaque texte cherché existe encore
    (ressources, ou liste `TEXTES_DU_CODE` du script).
- Avant chaque émulateur, `ci/faire_de_la_place.sh` retire de la machine jetable de GitHub des
  outils inutiles au projet : sous 7,2 Go libres, l'émulateur s'arrête aussitôt et l'action l'attend
  10 minutes pour rien. Le script échoue tout de suite, avec un message clair, sous 15 Go libres, et refuse
  de se lancer hors de GitHub Actions.
- L'image embarque l'APK : le job « image » attend donc aussi ces deux tâches (`needs`), et sur `main` ne
  publie que si « android-appareil » et « appli-publiee » ont réussi, ou si le tri a la preuve qu'ils ont déjà
  réussi avec la même appli (§11.5) ; sur les autres branches, l'image est quand même construite et essayée dès que serveur,
  interface et appli sont verts (condition `!cancelled()` explicite, jamais `always()`). Testé par
  `serveur/exploitation/tests/test_ci.py`.
- Essais d'intégration contre un vrai serveur Django (`ci/serveur_de_test.sh`), seulement avec
  `-Pintegration` (et `-Ppython=…`) : `:noyau:test` (moteur seul, deux tablettes) et
  `:app:testDebugUnitTest` (paquet `integration/` : appairage par le formulaire, synchro dans Room, PDF
  vérifiés par SHA-256, vignettes, annotation créée par `EcrituresLocales` puis envoyée). Sans cette
  option, les tests `integration/` sont écartés.
- Relier hors de la maison (`integration/AppairageDistanceReelTest`, même commande) : le vrai serveur
  derrière `ProxyInverse`, qui joue le proxy inversé de DSM (vrai HTTPS, certificat jetable fait par
  `keytool`, en-têtes `X-Forwarded-Proto: https` et `X-Real-IP`). Les codes et le lien du QR sont ceux du
  serveur (`PARTITIONS_ADRESSES` réglable par la variable `ADRESSES` de `ci/serveur_de_test.sh`). Le QR relie
  par https ; la première synchro, PDF compris, n'a que cette adresse, puis `GET /moi` rend celle de la
  maison ; avec un certificat refusé, la maison prend le relais et le code à distance n'est jamais parti.
- Essai de bout en bout (`integration/ParcoursMusicienTest`, même commande, même job de CI) : la vraie
  appli (`ActivitePrincipale`, Compose, Room, PDFium) face au vrai serveur **et à son worker**
  (`serveur_de_test.sh --worker`). Étapes : import d'une partition d'harmonie du jeu d'essai par le site
  (dépôt, analyse par le worker, validation) ; premier lancement et appairage par le formulaire ; première
  synchro ; « sa » partie ouverte, pages tournées à la pédale (`KeyEvent`), demi-page ; trait et symbole ;
  réseau coupé (`ReseauSimule`) : trait au stylet, autre partie ouverte depuis le PDF de la tablette,
  setlist créée, sans aucune fenêtre, Toast ni requête aboutie ; retour du réseau et synchro ; contrôle
  dans la base du serveur (annotations, setlist, historique) ; vraie sauvegarde (`sauvegarder_base`),
  nouveaux changements, vraie restauration (`restaurer_sauvegarde`, serveur et worker arrêtés puis
  relancés par `--manage` et `--relancer`) : la tablette renvoie ce que la sauvegarde n'avait pas
  (§12.3 règle 8), rien n'est perdu ; seconde tablette (profil liseuse) appairée au même compte, qui reçoit
  tout ; ménage massif sur le serveur : garde-fou des 50 % (bandeau, jamais en scène), confirmation qui ne
  retire que les parties (annotations, setlists et PDF gardés) ; mode scène sans synchro, sans fenêtre
  ajoutée, retour intercepté, écran allumé, puis sortie par appui long qui lance la synchro restée en
  attente ; changement d'écran filmé image par image (fondu sur la
  tablette, aucune image intermédiaire sur la liseuse) ; révocation (rien d'effacé) puis ré-appairage.
  Une capture Roborazzi par étape clé dans `app/build/captures-integration/` (gardée en artefact si la CI
  échoue).
- **L'APK publié est relu à part.** Tous ces tests tournent en debug ; l'APK publié, lui, est compacté par
  R8, qui retire ou renomme ce qui n'est appelé que par son nom. `ci/controler_apk.py` (Python seul, quelques
  secondes) relit l'APK release et échoue si l'un de ces points se perd : chaque classe nommée dans le
  manifeste (composants, modules ML Kit, `androidx.startup`, CameraX) garde son nom et son constructeur ; de
  même `BaseLecteur_Impl`, la base de WorkManager et `TravailSynchro` (WorkManager garde ce nom dans sa base
  d'une version à l'autre : ne jamais la renommer) ; chaque classe `@Serializable` garde son sérialiseur ; aide, symboles, police et
  `erreurs.json` sont ceux du dépôt ; les bibliothèques natives sont là pour les deux processeurs. Sur
  `main`, c'est l'APK livré (job « android ») ; sur toutes les branches, c'est aussi l'APK que
  « appli-publiee » va lancer, jamais livré. Avec AGP 9, une règle `-keep class X` seule ne garde **pas** le
  constructeur : écrire `{ <init>(); }` (ML Kit avait perdu les siens : QR code et geste de la tête auraient
  fait tomber l'appli).
  Ce contrôle ne remplace pas un lancement : il ne voit que ce qui est dans ses listes. Testé par
  `serveur/exploitation/tests/test_controler_apk.py`, sur de vraies sorties de R8 (`ci/exemples-apk/`).
- **Rien de plus récent qu'Android 9.** L'appli est compilée avec les fonctions du dernier Android, et le noyau
  avec celles de Java 21, que Lint ne relit pas : une fonction absente des tablettes plus anciennes passe tous
  les tests (JVM, Robolectric, émulateur récent) puis ferme l'appli. Juste après, `ci/controler_api_android.py`
  compare donc chaque appel de l'APK release à `api-versions.xml` du SDK. Dans l'appli et le noyau, un appel
  plus récent que `minSdk` est refusé, sauf si la même fonction lit `Build.VERSION.SDK_INT` ; les bibliothèques
  ne sont pas jugées. Testé par `serveur/exploitation/tests/test_controler_api_android.py` (`ci/exemples-api/`).
- **Ce que la JVM accepte et qu'Android fait autrement** (aucun test JVM ne le voit) : les expressions
  régulières passent par ICU, qui refuse `(?U)`, `\pL` sans accolades, `\b{g}`, une accolade fermante seule et
  une recherche arrière sans longueur maximale, et pour qui `\d`, `\w`, `\s` et `\b` sont Unicode. Dans le noyau, une
  saisie se lit avec les classes de `regles/Motifs.kt` (les mêmes que celles de Python) ; un numéro, avec
  `Motifs.entier`. Un lien dur est toujours refusé aux applis : prévoir l'autre voie, elle aussi d'un seul coup.
- CI : JDK 21 (`actions/setup-java`), `gradle/actions/setup-gradle`.
- Ce que seuls les appareils réels vérifient (rémanence, latence du stylet, pédale Bluetooth, 2 h en mode
  scène) est dans la liste « Essai sur appareils réels » du guide d'installation.

### 12.13 Structure de l'appli (socle)

Le socle (`android/app`) donne à chaque module de l'appli **son paquet, ses écrans provisoires et son
fichier de textes**, plus des interfaces communes : plusieurs agents peuvent travailler en parallèle, chacun
dans ses fichiers. Tout est sous `fr.partitions.lecteur`.

**Paquets et propriétaires** (un module ne modifie pas les fichiers d'un autre ; un besoin commun passe
par le socle) :

| Paquet | Propriétaire | Contenu fourni par le socle |
|---|---|---|
| racine, `commun/`, `donnees/`, `reglages/`, `pdf/`, `ui/theme/`, `ui/composants/`, `ui/navigation/`, `ui/RacinePartitions.kt` | socle | `AppliPartitions`, `ActivitePrincipale`, `Conteneur`, interfaces communes, Room, DataStore, coffre du jeton, `MoteurPdf`, thème, composants, routes |
| `lecture/` | lecture | `EcranLecture` (provisoire) |
| `annotations/` | annotations | `CalqueAnnotations(page: PageAffichee, modifier, verrouille)`, `Fabriques` (`saisie()` → `SaisieOnyx` ou `SaisieJetpackInk`, `rafraichisseur()` → selon le profil d'écran) ; ajoutés par le module : `ServiceAnnotations`, `BarreAnnotations`, `PropositionReprise`, `Liens` (§12.8) |
| `tournepage/`, `scene/` | tourne-page et scène | `RecepteurPedale` (ne consomme rien), `EcranPedale`, `EcranReglagesScene`, `EffetsScene` (vide) ; remplis par le module (§12.7, §12.10), qui ajoute `ControleurScene` (`conteneur.scene`) |
| `ui/bibliotheque/`, `ui/oeuvre/`, `ui/setlists/` | bibliothèque | `EcranBibliotheque`, `PageFormation`, `EcranFormation`, `EcranRecherche`, `EcranOeuvre`, `EcranSetlists`, `EcranSetlist`, `EcranEditionSetlist` |
| `synchro/`, `appairage/`, `premierlancement/`, `maj/`, `ui/etat/` | synchro | `DeclencheursSynchro` (vide), `EcranPremiereSynchro`, `EcranAppairage`, `EcranPremierLancement`, `EcranMiseAJour`, `BandeauMiseAJour`, `RecepteurInstallation` (vide, déclaré au manifeste), `EcranEtatSynchro`, `BandeauEtat` |
| `imports/`, `ui/reglages/`, `aide/` | imports, réglages, aide | `EcranRecues`, `EcranReglages`, `EcranReglagesAffichage`, `EcranReglagesPerimetre`, `EcranAide`, `EcranSujetAide` |

Pendant le développement en parallèle, un écran provisoire affichait son titre, « Bientôt disponible » et
des liens vers d'autres écrans ; chaque module a remplacé le **corps** de la fonction, dans le même
fichier, sans changer sa signature (la navigation l'appelle). Depuis l'assemblage (§12.15), il n'en reste
aucun et `EcranProvisoire` a été retiré.

**Interfaces communes** (`commun/`) :
- `CommandeLecture(action, source)` (suivante, précédente, morceau suivant/précédent, retour de lien ;
  `versNavigation()` donne la `Commande` du noyau) et `BusCommandes` (SharedFlow) : le tourne-page
  **émet** (`emettre()` rend faux si aucun lecteur n'écoute : la commande est perdue, c'est voulu), le
  lecteur **écoute** (`bus.commandes.collect`).
- `EtatScene` : `modeScene` (StateFlow, lisible partout sans attendre), `entrer()` / `sortir()` réservés
  au module scène, recopiés dans DataStore et relus au démarrage. `GardienScene` : `peutInterrompre()`
  (faux en scène : ni Toast, ni Snackbar, ni dialogue, ni demande d'autorisation) et `signaler()` (hors
  scène, message dans le bandeau ; en scène, seulement au journal).
- `SaisieEncre` (`attacher`, `activer(zone, exclusions, outil)`, `desactiver`, rappel
  `traitTermine(points, outil)`), `Rafraichisseur` (`pageTournee`, `menuFerme`, `nettoyer`) et leurs
  versions nulles ; `RecepteurTouches` (appelé par `ActivitePrincipale.dispatchKeyEvent` avant Compose).
- `PageAffichee(partie, page, position, tailleRepere, rotation, morceau)` : le contrat lecteur ↔ calque.
  `morceau` vient de `Geometrie.mettreEnPage` puis `Geometrie.dessin` (noyau) ; `versRepere(x, y)`,
  `versEcran(point)`, `matricePageVersEcran()` (à poser sur le Canvas pour dessiner en coordonnées 0–1),
  `rectangleEcran` (clip). Vérifié sur `contrats/geometrie_page.json`.
- `Partages` : l'activité **dépose** les fichiers reçus (SEND, SEND_MULTIPLE), le module imports les
  **prend** ; `navigationDemandee` (dans le Conteneur) ouvre « Partitions reçues » ou l'appairage
  (lien `partitions://appairer`), jamais en scène.
- `MoteurPdf` / `DocumentPdf` (`nombrePages`, `taille(page)` = repère des annotations en points,
  `rendre(page, bitmap, matrice)`) ; toute erreur d'ouverture devient `PdfIllisible` (texte prêt à
  afficher).

**`Conteneur`** (injection à la main, créé une fois par `AppliPartitions`, obtenu par
`LocalConteneur.current` dans Compose) : `base`, `depot` (`DepotRoom`), `ecritures`, `bibliotheque`,
`reglages` et `reglagesActuels`, `coffre`, `moteurPdf`, `dossiers`, `horloges`, `bus`, `etatScene`,
`gardien`, `partages`, `navigationDemandee`, `clientApi` (noyau, avec l'en-tête `X-Version-App`),
`recepteurTouches`, `scene` (`ControleurScene`, §12.10), `rafraichisseur`, `nouvelleSaisie()`, `declencheursSynchro`, `journal(niveau,
message)`, `panne(quoi, erreur)`, `siMemoireBasse { }`, `demarrer()`. Une erreur imprévue d'un travail de fond
(synchro, mise à jour, `portee.launch`) ne ferme jamais l'appli, où quelqu'un joue peut-être : elle va dans
logcat et, avec sa trace, dans le journal envoyé au NAS (`commun/Pannes`) ; la synchro dit « Synchronisation
impossible » dans l'écran d'état. Un service propre à un module vit dans le paquet du
module (une classe qui reçoit le Conteneur) ; on n'ajoute au Conteneur que ce qui sert à plusieurs
modules.

**Données** (`donnees/`) :
- `BaseLecteur` (Room 3, version 2, schéma exporté dans `app/schemas/`, aucune clé étrangère) : une
  table par type synchronisable (`utilisateur`, `instrument`, `ensemble`, `pupitre`, `oeuvre`,
  `repertoire`, `partie`, `choix_partie`, `lecture`, `setlist`, `annotation`, `favori`, `morceau_archive`), chacune avec
  les colonnes de synchro de §12.3 (`ColonnesSynchro`) et quelques colonnes recopiées des données pour
  les requêtes ; plus `objet_local` (index uuid → type), `etat_synchro`, `vu`, `rejet`, `envoi_import`,
  `fichier_local`, `ouverture_partie`, `journal`. **Migration 1 → 2** : crée `morceau_archive` et demande un
  tirage complet (il apporte ce que l'appli d'avant ignorait : familles des instruments, archivages déjà faits sur
  le site) ; ni les annotations en attente ni les PDF ne sont touchés.
- `DepotRoom` : implémentation complète de `Depot` (noyau) ; `transaction {}` est une vraie transaction
  Room (une page tirée et le curseur sont écrits ensemble). Les scénarios du noyau
  (`ScenariosTablettesTest`) sont rejoués dessus.
- **Écrire** un objet synchronisable : toujours par `conteneur.ecritures` (`EcrituresLocales` :
  `creer`, `modifier`, `supprimer`, `creerAnnotation`, `modifierAnnotation`, `definirFavori`,
  `choisirPartie`, `enregistrerLecture`, `creerSetlist`, `changerSetlist`, `modifierPages`,
  `modifierOrdreLecture`, `modifierRognageIndependant`, `definirArchive`), qui applique les règles du `MoteurSynchro` du
  noyau (`version_locale` incrémentée, champs fusionnés, uuid déterministes des favoris, choix,
  lectures et morceaux archivés). Jamais un DAO directement.
- **Lire** pour l'interface : `conteneur.bibliotheque` (`LectureBibliotheque`, des `Flow` : profils,
  formations, œuvres avec « ma partie » calculée par le noyau, fiche d'œuvre, liste d'une formation
  (`repertoire(ensemble, choix)` : en cours, archivés, boutons des parties), partie prête à lire, setlists résolues, annotations, favoris, positions, partitions reçues, récentes, rejets).
- Fichiers : `Dossiers` (`filesDir/fichiers/<sha256>.pdf`, `envois/`, `miniatures/`, `maj/`).

**Réglages** (`reglages/`) : `ReglagesAppareil` (classe typée de tous les réglages de l'appareil, dans
DataStore « reglages ») lue par `reglages.flux` ou `reglagesActuels.value`, écrite par
`reglages.modifier { it.copy(...) }` (valeurs bornées à l'écriture). Un module qui a besoin d'un réglage
à lui sans toucher la classe : `fluxModule("module.cle", defaut)` / `ecrireModule("module.cle",
valeur)` (clé préfixée obligatoire). Le **jeton** n'est pas dans DataStore : `CoffreJeton` le chiffre
en AES-GCM avec une clé du Keystore Android (non exportable) dans `noBackupFilesDir/jeton.bin`.
`EncryptedSharedPreferences` (androidx.security-crypto) est déprécié et n'est plus maintenu : on fait
la même chose directement avec le Keystore. Clé perdue (restauration, changement d'appareil) : le jeton
est illisible, rien n'est effacé, la tablette demande un ré-appairage.

**Interface** : `ThemePartitions(profil, sombre)` (la charte, §12.9 ; en `EINK`, 4 gris, bordures
2 dp, ni ripple, ni effet de fin de défilement, cibles de 56 dp), `LocalProfilEcran` / `estEink`,
`LocalNuancier` (les couleurs que Material n'a pas : succès, attention, fond doux, filets et cadres, page, étoile, voile ;
épaisseur de bordure), `LocalFormes` (les arrondis, par usage). L'habillage se change dans `ui/theme/` seulement. Composants :
les briques de la charte (§12.9), `EcranAvecBarre`, `BoutonPrincipal` / `BoutonSecondaire` / `BoutonTexte`, `Puce`, `BandeauInfo`
(quatre tons ; en e-ink, fond blanc, en gras pour « attention », ou fond noir), `ListeAdaptee` (défilement en classique,
deux colonnes possibles sur grand écran ; pages avec `BoutonsPages`, « Précédente / Suivante », en e-ink), `ListeInegale` (en e-ink, lignes de hauteurs différentes : une page ne coupe
jamais une ligne et ne finit jamais sur un titre), `EcranVide` (titre, explication, action), `Chargement` (texte seul
en e-ink). Navigation : routes typées (`Routes.kt`), `NavigationPartitions` (aucune transition en
e-ink, fondu de 150 ms sinon), `Navigateur` (`aller`, `retour`, `remplacerTout`) passé à chaque écran. Après une
mise à jour, l'appli repart de l'accueil (`version`) : la pile d'écrans qu'Android lui rendrait vient de l'ancienne version.

**Page d'une formation** (`PageFormation`, partagée par l'accueil et `EcranFormation`) : tout l'écran, haut compris. Elle
s'ouvre en **vignettes** ; la **liste** est à un toucher. Un morceau = le haut de sa page, le titre (l'article en retrait), le
compositeur, l'étoile **seulement** d'un favori, « ⋮ ». Toucher le morceau ouvre ma partie.
- **Vignettes** (`VignettesFormation`) : l'image n'est jamais entamée. « ⋮ » est au bout du titre, l'étoile dans un onglet au
  coin de la page ; un titre sur deux lignes prend la place du compositeur. Plusieurs parties : deux feuilles dépassent
  derrière la page et, à son pied, une barre porte les autres parties qui tiennent entières (44 dp de large au moins,
  dessinées sur 36, touchées sur 48), puis « +n » ; dessous, « **Alto 1** · Maurice Ravel ». Colonnes (`mesuresVignettes`) :
  trois au téléphone, deux avec plusieurs parties ou un texte agrandi ; jusqu'à sept en grand, cinq avec plusieurs parties. Si
  tout le répertoire tient à l'écran avec moins de colonnes, il en prend moins et montre plus de chaque page. Pas encore
  copiée : page pâlie, nuage, « à copier » ; tacet : « TACET » à la place de la page ; « Pas de partie pour moi » : cadre en
  pointillés, sauf dans une formation où l'on n'a pas de pupitre.
- **Liste**, plusieurs parties : « **Alto 1** · Maurice Ravel », les autres en pastilles (§7.4), dessinées sur 28 dp mais touchées
  sur 48. Une seule rangée, jamais une pastille coupée (`combienTiennent`) : le reste est derrière « +n », et d'abord les
  variantes (« Alto 1 (solo alto) » à côté d'« Alto 1 »). Sur grand écran, un tableau (`ColonnesInstruments`) : une colonne
  par instrument, les rares à la fin, tant que 240 dp restent au titre ; moins de trois possibles (tablette tenue droite) :
  des pastilles sous le titre. Au bout, « 13 parties › » vers la fiche. Pas encore
  copiée : pointillés et nuage ; la toucher dit quand elle arrivera, jamais une autre ne s'ouvre à sa place.
- **« ⋮ », « +n » ou appui long** : la feuille du morceau (`FeuilleMorceau`) : ses parties, « Toutes les parties » ou « Fiche
  du morceau », favori, « Setlist » (§12.11), archiver. Feuille en bas d'un téléphone, menu accroché au bouton sur une tablette, cadre sur
  liseuse. Une action est toujours aussi dans un bouton : l'appui long n'est qu'un raccourci. En scène, elle ne s'ouvre que si
  on la demande, comme partout, et n'a plus « Setlist » ni « Archiver ».
- **Haut** (`HautFormation`) : nom (qui propose les
  autres formations si l'appelant donne `surChangerFormation`), « 34 morceaux · 4 archivés », un vrai champ de recherche,
  le sélecteur d'instruments **seulement** si un morceau a plusieurs parties, liste ou vignettes. Quand la liste défile au
  téléphone, le titre s'efface : la recherche reste, avec le rond à la couleur et aux initiales de la formation
  (`sigleFormation`, la règle du site). La recherche filtre dès la première lettre, archivés compris ; l'apostrophe ne gêne pas (« l'homme »,
  « lhomme », « homme » ; « jveux », `Recherche.rang`).
- **Archivés** tout en bas, sous « Archivés 4 … pour moi seulement » : titre à l'encre secondaire, page pâlie ; en vignettes,
  dans une zone un ton plus sombre.
- **Deux colonnes** de lignes dès 680 dp (à la taille de texte normale) si chaque morceau n'a qu'une partie.
- **Retenu sur l'appareil** : les instruments montrés, par formation (`ReglageInstruments`) ; vignettes ou liste, pour
  toutes (`ReglageAffichage`, clé `formation.affichage` : « liste », ou rien).

**Archiver** et **Remettre en cours** (`changerArchive`), depuis la feuille du morceau ou la fiche : écrits dans la base tout
de suite, réseau ou non, annulables d'un toucher, absents en scène. La fiche dit, formation par formation, si le
morceau est en cours ou archivé, et range ses parties en deux groupes : ma famille, puis les autres.

**Ajouter une table** : écrire l'entité (sans clé étrangère) et son DAO, l'ajouter à `@Database`,
monter `BaseLecteur.VERSION`, écrire la `Migration(N-1, N)` dans `BaseLecteur.MIGRATIONS` et le test
`migration_de_<N-1>_a_<N>` de `MigrationBaseTest` (androidTest) qui crée la version N-1, insère des
lignes, migre et les relit ; ajouter l'empreinte de N à `SchemaBaseTest.EMPREINTES` et committer le
nouveau schéma de `app/schemas/` (jamais modifier les anciens). Pour un **type synchronisable** : en plus, une entrée
dans `tablesSynchro()` (`Conversions.kt`), et le type doit exister dans le noyau (`TypesObjet`).

**Ajouter un écran** : une route `@Serializable` dans `Routes.kt`, une ligne `composable<Route…>` dans
`NavigationPartitions`, l'écran dans le paquet du module, ses textes dans
`res/values/textes_<module>.xml` (un fichier par module, noms préfixés par le module). Une route ou une
ligne de navigation en plus est la seule modification permise dans les fichiers du socle ; la signaler.

**Tests partagés** (`src/test`) : `ConteneurEssai.creer(profil)` (base en mémoire, DataStore
temporaire, clé du jeton logicielle, `MoteurPdfImages`, horloges figées au 21 décembre 2026 à 18 h) ;
`DonneesEssai.remplir(conteneur)` (2 comptes, Camille et Sacha ; 3 formations dont une harmonie ;
12 œuvres avec les PDF de `contrats/pdf` ; 4 setlists dont une le jour même ; annotations des deux
comptes dont une en attente ; une partition reçue) ; `ProfilsCapture` (TABLETTE classique paysage,
LISEUSE e-ink portrait, pour tous les modules ; TELEPHONE 360 × 780 dp et TELEPHONE_COUCHE, pour
`EcransTelephoneTest` seulement) et `RegleCapture` (captures Roborazzi dans `src/test/screenshots/`) ;
`ReseauEssai` (Wi-Fi, posé par `ConteneurEssai`, ou données mobiles) ; `defautsDeToucher()` (boutons hors
de l'écran, rognés ou de moins de 48 dp), `motsCoupes()` (colonnes trop étroites) et `boutonsMuets()` (sans nom pour
TalkBack) : `RegleCapture.photographier` les vérifie avant chaque capture. `EcransTelephoneTest`
contrôle ainsi les écrans principaux sur le téléphone, droit et couché, avec la police normale et
agrandie (1,3) ; une quinzaine de captures de référence seulement, pour ne pas alourdir la CI. Un nouvel écran
important s'y ajoute (contrôle sans capture) ;
`MoteurPdfImages` (dessine les PNG de référence de `contrats/pdf/rendus`). `ConteneurEssai.fermer()`
laisse 100 ms à une lecture Room déjà partie sur un autre fil avant de fermer la base (sinon « connection
pool has been closed » quand un écran est encore affiché). Sur émulateur (androidTest) :
migration Room, rendu PDFium comparé aux PNG (3 % des carrés de 4 × 4), jeton chiffré par le vrai Keystore, http permis vers
le réseau local.

**Écarts assumés par rapport aux sections précédentes** :
- SDK Onyx (§12.8) : dépendances **transitives** avec deux exclusions (`com.tencent:mmkv`,
  `pub.devrel:easypermissions`, jamais publiés sur Maven Central) plutôt que `isTransitive = false`,
  configuration validée par le projet d'essai ; les permissions qu'il ajoute et dont l'appli n'a pas
  besoin (stockage externe, fenêtre par-dessus les autres applis, `DUMP`, Wi-Fi, Bluetooth) sont
  retirées du manifeste (`tools:node="remove"`).
- La variante **debug** (et la release d'essai, `-PessaiAppliPubliee`, §12.1) ajoute `x86_64` aux
  `abiFilters` pour l'émulateur de la CI ; la variante release reste `arm64-v8a` + `armeabi-v7a`.
- Pas de `FileProvider` : l'installation d'une mise à jour passe par `PackageInstaller` (session), qui
  n'en a pas besoin.
- Les classes de test du noyau (`ScenariosTablettesTest`, `ServeurSimule`, `Contrats`) sont réutilisées
  par les tests de l'appli au travers d'un jar (`jarTestsNoyau`) ; `ScenariosTablettesTest` est
  `open` avec `nouveauDepot()` à redéfinir.

### 12.14 Partitions reçues, réglages et aide (module imports, réglages, aide)

**Réception** (`imports/Reception`) : `recevoir(sources)` copie chaque fichier dans
`envois/<uuid>.reception` en calculant son SHA-256, puis le renomme en `envois/<uuid>.<ext>` et crée
la ligne `EnvoiImport` (état `a_envoyer`, `uuid_partie` tiré au hasard) ; tout se fait sous un verrou,
hors du fil de l'interface. Le type est reconnu par les premiers octets (PDF, JPEG, PNG, HEIC/HEIF),
jamais par le nom ni le type annoncé. Refusés sans rien garder (avec un message) : type inconnu, fichier
vide ou illisible, place insuffisante, même SHA-256 qu'une reçue non supprimée (motif `DEJA_RECUE` si elle
est encore dans la liste ; `DEJA_RANGEE` si elle a déjà été rangée et l'a quittée : le message parle alors
de la bibliothèque et nomme l'œuvre quand elle est sur la tablette, jamais des « partitions reçues » où
elle n'est plus). Un PDF que la tablette ne
sait pas ouvrir est gardé (`nb_pages = 0`, « Lire » grisé) et part quand même au NAS. Une image reçoit un
**PDF d'affichage** `envois/<uuid>-affichage.pdf` (`cheminAffichage`) : un JPEG y est recopié tel quel
(DCTDecode), avec l'orientation EXIF en `/Rotate` et une MediaBox tirée de la résolution JFIF (96 ppp
sinon), comme `img2pdf` côté serveur ; un PNG ou un HEIC est décodé et réencodé en JPEG (qualité 92, sur
fond blanc) pour l'affichage seulement. C'est toujours l'original qui part au NAS.

**Envoi et suivi** (`imports/SuiviRecues`, appelé par le moteur de synchro, ordre §12.3) :
- `enSuspens(ligne)` à donner au `MoteurSynchro` : une annotation (non supprimée) d'une partie reçue
  reste dans la file tant que la tablette n'a pas tiré la partie de cet uuid ;
- `envoyer(continuer)` après l'envoi des changements : `POST /api/v1/imports` un fichier à la fois ; un
  refus définitif (4xx sauf 401, 403, 408, 426, 429) passe la reçue en `a_revoir` avec le message du
  NAS ; le réseau, un 5xx ou un refus passager compte un essai et remonte l'erreur au moteur ;
- `suivre(continuer)` après le tirage : `GET /api/v1/imports?uuids=` par paquets de 200. Validé avec
  `uuid_partie` dans `parties` : reste `envoyee` ; validé autrement, écarté, doublon ou erreur :
  `a_revoir` avec le message (« Rangée sur le NAS en plusieurs parties… », « Écartée sur le NAS… »,
  « Déjà dans la bibliothèque… » avec un lien vers l'œuvre, « Le NAS n'a pas pu lire ce fichier… ») ;
  inconnu du NAS (base restaurée) : renvoyé (`a_envoyer`) ;
- `verifierRangees()` après les téléchargements : `envoyee` → `rangee` quand la partie de même uuid est
  sur la tablette avec son PDF vérifié (la reçue sort alors de la liste) ;
- `partiesRecues()` pour `Perimetre.Contexte.partiesRecues` : les parties des reçues encore dans la liste
  (`a_envoyer`, `envoyee`, `a_revoir`), la partie prévue et celles où le NAS l'a rangée. Une reçue rangée
  ou supprimée n'en garde plus. Règle unique (`SuiviRecues.partiesRecues(envois)`), reprise par la synchro
  (`PerimetreLocal.partiesRecues`) et l'estimation des réglages.

**Écran « Partitions reçues »** (`imports/EcranRecues`) : prend les partages déposés dans `Partages`,
« Importer des fichiers » (`OpenMultipleDocuments`), « Scanner » (`imports/Scanner`, ML Kit, seulement
si Google Play Services et une caméra). Par reçue : Lire (`RouteLecture(recue = uuid)`, le lecteur
ouvre `Recues.fichierAffichage`), « Ajouter à une setlist » (élément `fichier` avec `import`, titre
« <titre> (reçue) », par `ecritures.changerSetlist`), « Supprimer » après une confirmation qui donne le
nombre d'annotations et de setlists touchées. Pas de dialogue : les confirmations sont des panneaux de
l'écran. **Supprimer** (`Recues.supprimer`) : mes annotations sur la reçue supprimées par
`ecritures.supprimer` (suppressions synchronisées normalement), élément retiré des setlists, état
`supprimee` ; les copies sont effacées tout de suite si la reçue était déjà au NAS, sinon gardées jusqu'à
« Libérer de la place ». **Rangée sur le NAS = annotations gardées** (`rangeeSurNas`) : une reçue `rangee`,
ou validée par le NAS avec `uuid_partie` dans `parties` même si le PDF rangé n'est pas encore arrivé,
ne supprime aucune annotation : elles sont celles de la partie rangée de la bibliothèque (déjà parties
au NAS ou en route) ; la confirmation dit « Vos annotations restent sur la partition rangée dans la
bibliothèque ». Les annotations d'un autre compte ne sont jamais ni comptées ni supprimées (une
suppression qu'on ne peut pas envoyer resterait coincée dans la file).

**Réglages** (`ui/reglages/EcranReglages`) : un seul écran à rubriques (liste à gauche et rubrique à
droite à partir de 900 dp de large ; sinon la liste, puis la rubrique en plein écran, « retour » revenant
à la liste) : Affichage (profil d'écran, thème par défaut, mode de page et avance, nettoyage e-ink),
Tourne-page, Annotations (stylet seulement, annotations de l'autre compte : au pluriel s'il y en a plusieurs,
ligne absente si personne ne partage avec ce compte ; `nombreAutresComptes`), Mode scène (ouvre
`RouteReglagesScene`, module scène), Synchronisation (dernière synchro, état, re-appairage, périmètre,
exemption de batterie), Tablette, À propos (version, aide, mise à jour). Chaque étape du premier
lancement (sauf l'appairage) s'y retrouve. `RouteReglagesAffichage` affiche la rubrique Affichage seule.
**Périmètre** (`EcranReglagesPerimetre`) : les quatre choix avec, pour chacun, l'estimation calculée par
`Perimetre.parties` du noyau sur les données locales (`EstimationPerimetre` : nombre de PDF, taille, part
à télécharger) et un avertissement si la part à télécharger plus 500 Mo dépasse la place libre. Le choix
est écrit dans `ReglagesAppareil.perimetre` / `inclureAutreCompte` ; c'est le module synchro qui l'envoie
au NAS (`PATCH /moi`) à la synchro suivante, demandée aussitôt (`declencheursSynchro.demander()`, sans
effet en scène ou hors réseau). Les « reçues toujours gardées » de l'estimation sont celles de la synchro
(`PerimetreLocal.partiesRecues`).
**Tablette** (`GestionTablette`, sous `MoteurSynchro.VERROU_GLOBAL`, refusé pendant une synchro) :
- place utilisée (PDF, reçues, vignettes, mise à jour, base) et place libre ;
- « Libérer de la place » (action de la personne, après un aperçu) : copies des reçues rangées ou
  supprimées, APK de mise à jour déjà installés, et PDF sortis du périmètre par le retrait du module
  synchro (`RetraitFichiers.appliquer(…, liberation = true)`, §12.4 : sans le délai de 7 jours ni le
  garde-fou des 50 %, avec toutes les autres protections, dont les parties ouvertes à l'écran) ; leur
  `FichierLocal` passe à `retire` ; les annotations et les vignettes restent ;
- « Effacer les données de la tablette » (pour la donner) : dit d'abord ce qui serait perdu (changements
  pas encore envoyés, reçues pas encore envoyées, rejets non regardés), puis appelle la seule fonction
  qui vide la tablette, `EffacementTablette.effacer()` du module synchro (§12.11) : base, dossiers
  `fichiers`, `envois`, `miniatures`, `maj`, jeton ; l'appareil est oublié (`appareilUuid`) et le
  premier lancement recommence ; les réglages de l'appareil (écran, pédale, zones, périmètre…) restent.
  Refusé pendant une synchro. Rien n'est touché sur le NAS. C'est, avec « Libérer de la place », la seule suppression de PDF hors du
  plan de retrait de §12.4, et toujours sur une action explicite.

**Aide** (`aide/`) : `MarkdownAide` lit le même sous-ensemble de Markdown que `web/aide.py` (titres
`#` à `####`, paragraphes, listes, `>`, gras, italique, code, liens) ; un lien `sujet.md` ouvre
`RouteSujetAide(sujet)`, un lien vers le site ou Internet n'est que du texte (l'aide se lit hors ligne).
`SourceAide` lit `assets/aide` dans l'ordre de §8.2. Sur liseuse, une page plus haute que l'écran se lit
par sauts d'un écran (« Précédente / Suivante »), sans défilement. `BoutonAide(navigateur, sujet)` est le
bouton « ? » discret à poser dans la barre d'un écran (`sujet` null : la liste des sujets).

**Rubrique Tourne-page** (`ui/reglages/RubriqueTournePage.kt`, `ContenuTournePage(navigateur)`) : les
sections du module tourne-page (`SectionPedale(complete = false)` avec l'apprentissage pas à pas
`AssistantPedale` dans la rubrique même, `SectionAntiRebond`, `EssaiPedale`, `SectionVolume`,
`SectionZonesTactiles`, `SectionGesteTete`, `SectionTourneMinute`), une carte par bloc : sur liseuse, une
par page, chacune tient à l'écran sans défilement. Les boutons « ? » des rubriques mènent à `reglages-tablette`
(Affichage), `tablette-pleine` (Tablette : place utilisée, libérer de la place, effacer les données),
`pedale`, `annotations`, `scene`, `tablettes` (Synchronisation) et `mise-a-jour` (À propos). Le
lecteur n'a pas de « ? » (sa barre est déjà pleine, et rien ne doit s'ouvrir par erreur en scène) :
le sujet `lecture` se trouve par le lien « Aide » de la bibliothèque ; un test vérifie que chaque
page existe et que l'ordre de `SourceAide.ORDRE` est celui de `web/aide.SUJETS`.

### 12.15 Assemblage des modules (intégration)

Les modules ont été écrits en parallèle (§12.13), puis branchés entre eux. Ce qui relie quoi :

- **Lecteur ↔ annotations** : `CalqueAnnotations` est posé sur chaque page affichée (`VueLecture`). Hors
  annotation, l'écran de lecture déclare une barre externe (`ServiceAnnotations.barreExterne(true)`) :
  le calque n'affiche pas son bouton flottant « Annoter » (qui recouvrirait le repère de page) ; on entre
  dans les outils par le bouton **« Annoter »** de la barre du lecteur (absent en scène et sur une page
  pause ou texte), qui choisit le stylo et cache la barre du lecteur. Pendant qu'on annote, c'est la
  barre d'outils du calque qui s'affiche (« Terminer » rend la main). Un panneau ou un éditeur du lecteur
  ouvert coupe la saisie (`ServiceAnnotations.menu`) ; chaque commande du bus et l'entrée en scène
  coupent aussi la saisie (module annotations). En quittant la lecture, l'outil revient à « aucun ». Avec
  ce bouton en plus, la barre est étroite sur une liseuse en portrait : son titre est celui du morceau, et
  le nom de la setlist passe dans la ligne du dessous (« Concert de Noël · Clarinette en Si♭ 1 »).
- **Lecteur ↔ tourne-page** : la barre du lecteur dessine elle-même les zones tactiles T1 et ignore les
  touchers consommés par le calque ; en mode « stylet seulement », un toucher au stylet ne tourne jamais
  la page. Le tourne-page minuté T5 (`TourneMinuteLecteur`) est posé en bas à droite de la page (au-dessus
  du bandeau « Ensuite »), hors annotation et hors panneau ; il ne s'affiche que si le réglage est actif.
  Les commandes de la pédale passent par `BusCommandes`.
- **Lecteur ↔ scène** : « Scène » de la barre du lecteur et la proposition du jour du concert appellent
  `conteneur.scene.entrer()` (`ControleurScene` : « ne pas déranger », épinglage, puis `EtatScene`).
- **Lecteur ↔ synchro** : l'écran de lecture déclare ses parties ouvertes à l'orchestrateur
  (`OrchestrateurSynchro.ouvrir(cle) { … }` / `fermer(cle)` : la partie lue, ou toutes celles de la
  setlist, reçues comprises) ; le retrait de PDF (synchro et « Libérer de la place ») ne les touche
  jamais. En quittant une partie dont des annotations attendent d'être envoyées, une synchro est demandée
  (§12.3 règle 10 ; rien en scène).
- **Synchro ↔ scène** : `MoteurSynchro` reçoit `modeScene = { etatScene.enScene }` ; l'orchestrateur
  rend `SCENE` sans rien faire en scène, les déclencheurs ne lancent rien en scène et une synchro part à
  la sortie de scène (une fois que `modeScene` est faux aussi dans DataStore, écrit juste après la
  mémoire : sinon `permise()` la croirait encore en scène).
- **Synchro ↔ imports** : les reçues appartiennent au module imports. La suite de la synchro
  (`SuiteAppli`) appelle `SuiviRecues.envoyer`, `suivre` et `verifierRangees` ; la règle des annotations
  en suspens (§12.11) est `SuiviRecues.enSuspens`, et celle des reçues toujours gardées sur la tablette est
  `SuiviRecues.partiesRecues` (aussi pour `PerimetreLocal`). Un refus passager du NAS sur les imports (503…) est noté
  sur la reçue et au journal, sans arrêter la synchro ; un 401 ou un 426 remonte au moteur.
- **Synchro ↔ bibliothèque** : `SynchroBibliotheque` (module synchro) implémente
  `ServiceSynchroBibliotheque` et est branchée par `DeclencheursSynchro.demarrer()`. « Tout télécharger
  maintenant » lance une synchro dont les PDF de la setlist passent en tête des téléchargements
  (`SuiteAppli`, paramètre `setlistPrioritaire` : seulement réordonnés, le périmètre reste celui du
  noyau) ; refusé (et dit sans fenêtre) en scène, avant la fin du premier lancement ou pendant une
  synchro. La bibliothèque garde ses deux bandeaux (« annotations pas encore envoyées » et « NAS éteint ») ;
  son `BandeauEtat(annotationsEtNas = false)` ne les répète pas, et il n'est pas affiché quand l'écran vide
  « Cette tablette n'est pas encore reliée au NAS » le dit déjà.
- **Réglages ↔ synchro** : « Libérer de la place » et « Effacer les données » des réglages passent par
  `RetraitFichiers` et `EffacementTablette` (§12.14) ; un changement de périmètre demande une synchro.
- **État de la synchro ↔ garde-fou des 50 %** : le vrai écran d'état (`EcranEtatSynchro`) montre
  `BandeauGardeFou` en tête quand `gardeFou` est levé, avec sa question dans l'écran ; « Retirer de la
  tablette » passe par `OrchestrateurSynchro.confirmerRetrait()` (verrou des synchros, puis recalcul du
  périmètre, §6.3 étape 5), jamais par un `MoteurSynchro` construit à part. Un seul texte :
  `MessagesEtat.TEXTE_GARDE_FOU` est `MoteurSynchro.TEXTE_GARDE_FOU`.
- **Client du NAS ↔ réseau** : le seul `ClientApi` de l'appli (`Conteneur.clientApi`) reçoit
  `reseau = ReseauActuel(contexte)::identifiant` (§6.6) : sur un autre réseau, la preuve d'identité est
  refaite et l'adresse active oubliée.
- **Premier lancement ↔ tourne-page** : l'étape « pédale » ouvre l'apprentissage du module tourne-page
  (`RoutePedale`) ; les réglages le proposent aussi (rubrique Tourne-page).
- **Reçues ↔ lecteur et setlists** : une reçue s'ouvre dans le lecteur (`RouteLecture(recue = …)`, ses
  annotations portent l'uuid de sa future partie) et s'ajoute à une setlist (élément `fichier` avec
  `import`) ; dans une setlist, elle se lit dans le flux comme un morceau.

## 13. Jeu d'essai et recette de la reconnaissance

- `jeu-essai/` (hors image) : `generer.py` (LilyPond 2.24 pour les partitions : instrument en haut à
  gauche, titre au centre, compositeur et arrangeur à droite, en-tête courant « instrument … numéro » sur
  les pages suivantes, bémol écrit `\flat` dans la police musicale, notes tirées au hasard avec une graine
  fixe ; reportlab pour les pages de garde, listes d'instrumentation, grilles, paroles) ; `pdf/` (PDF
  vectoriels générés, commités, moins de 5 Mo au total) ; `verite/<nom>.json` (format des segments du
  §5.2, plus le type de chaque page non couverte) ; `degrader.py` (variantes calculées pendant le test,
  graine fixe : `scan300` = 300 ppp en gris, inclinaison ±1°, bruit σ 6, JPEG qualité 85 ;
  `scan200_degrade` = 200 ppp, inclinaison ±2,5°, flou 0,8, bruit σ 15, JPEG qualité 60, bord noir de
  scanner, 3 pages à 180° et 1 à 90°) ; `LICENCES.md`.
- Fichiers obligatoires : `harmonie-40p` (page de garde, liste d'instrumentation, conducteur de 4 pages à
  6 portées ou plus par système, puis 20 parties de 1 à 3 pages ; deux parties d'une page se suivent, une
  partie est en double, la moitié repart à la page 1 et l'autre suit la numérotation) ; `classeur-30`
  (30 morceaux différents pour la même partie, Trompette en Sib 2) ; `harmonie-mono` ; `pop-grille` ;
  `pop-lead-sheet` ; `pop-paroles` (paroles françaises avec « la », « si », « mi » en début de ligne) ;
  `pop-tablature` ; `scan-couche-ocr-fausse` (texte invisible erroné via reportlab
  `setTextRenderMode(3)`) ; `etiquette-illisible` (attendu : `instrument: null`, confiance < 0,6) ; une
  photo HEIC ; un PDF corrompu ; un PDF protégé par mot de passe.
- Les étiquettes viennent d'une liste écrite à la main, distincte des synonymes de la migration, avec au
  moins 30 formes absentes du dictionnaire (« 1st B♭ Clarinet », « 1. Klarinette in B », « Clarinetto I
  in Si♭ », « Sax. A. Mib 2 », « Altsaxophon in Es », « Cor en Fa 1 & 3 », « Euphonium B♭ T.C. »,
  « Trombone 2 (Ut) clé de Fa », « Basse Sib », « Bass in E♭ T.C. », « Trompa en Fa », « Timbales /
  Timpani »…).
- Facultatif et non bloquant : 2 ou 3 vrais jeux de parties du domaine public dans `jeu-essai/reels/`,
  avec leur source dans `LICENCES.md`.
- **Score** (`importation/tests/test_recette_decoupage.py`) : une partie attendue est juste si un
  segment proposé a exactement le même début, la même fin, le même instrument, la même transposition et
  le même pupitre (pupitres normalisés : « 1+2 » = « 1/2 » = « 1 & 2 »). Score = parties justes /
  parties attendues, par variante. Seuils bloquants : PDF vectoriels ≥ 95 %, `scan300` ≥ 90 % ;
  `scan200_degrade` mesuré et affiché. La clé est mesurée à part (≥ 90 %, non bloquant). Aucun segment
  `partie` ne couvre une page de garde, une liste d'instrumentation ou le conducteur. `classeur-30` donne
  30 œuvres d'une partie chacune.
- **Calibration** : sur toutes les variantes, au moins 98 % des segments de confiance ≥
  `seuil_validation_masse` (0,9) sont entièrement justes. Si le test échoue, on corrige la formule de
  confiance, pas le seuil du test.
- **En-têtes difficiles** (`importation/tests/test_entetes.py`, `test_credits.py`, `test_titres.py`) : la
  forme de ce qui trompait l'analyse sur de vraies partitions (crédits autour du titre, licence imprimée
  par-dessus l'en-tête, étiquette sur deux lignes, en-tête courant, deux parties sur une page, nom de
  fichier contradictoire), refaite par le test avec des titres et des noms inventés. Aucune vraie
  partition sous droits, ni son texte, n'entre dans le dépôt.
- **Durées** (tests marqués `@tag("lent")`) : un scan de 40 pages s'analyse en 90 s au plus sur le
  runner ; un scan de 2 pages passe de son arrivée dans `À importer/` à l'état `a_verifier` en 60 s au
  plus.
- En CI, les tests de `importation` tournent **dans l'image construite** : `docker run --rm -v
  $PWD/jeu-essai:/jeu-essai:ro -e PARTITIONS_JEU_ESSAI=/jeu-essai <image> python manage.py test
  importation`. Quand `CI=true`, un test qui a besoin de Tesseract ou du jeu d'essai **échoue** au lieu de
  sauter. `python manage.py evaluer_import <dossier> <verite>` affiche le score de chaque fichier (pour
  mesurer ses propres PDF, non commités).

## 14. Connecteur Claude (MCP)

Adresse `https://<domaine>/mcp`, OAuth 2.1 repris de triphotos ; `/mcp` est `csrf_exempt` et n'accepte
que le jeton OAuth. Outils (noms figés, paramètres indicatifs) :

| Outil | Rôle |
| --- | --- |
| `etat_bibliotheque()` | Compteurs, imports à vérifier, prochaines setlists, alertes, tâches en erreur. |
| `chercher_oeuvres(texte?, ensemble?, instrument?, statut?, limite?, decalage?)` | Recherche (`limite` 20 par défaut, 100 au plus ; `total` et, si la liste est coupée, une remarque qui dit comment voir la suite, sans proposer d'augmenter une limite déjà au maximum). |
| `voir_oeuvre(uuid)` | Fiche, parties (avec « ma partie » de chaque compte), répertoires. Remarque d'une œuvre sans partie courante : à la corbeille (« … on peut la restaurer depuis la page Corbeille de l'appli (Claude ne peut pas la restaurer). »), parties seulement à la corbeille (les restaurer ou en numériser de nouvelles), sinon « à numériser », avec « Il me manque » de <compte> seulement si `web.manquants.oeuvres_manquantes` la donne pour ce compte. |
| `modifier_oeuvre(uuid, champs)`, `modifier_partie(uuid, champs)` | Corrections de fiches (partie : type, instrument, transposition, clé, pupitre, tonalité, libellé, ordre de lecture, rotation). `rotation` : 0, 90, 180 ou 270 (sens horaire, l'orientation **finale**) pour toutes les pages, ou `{"<page à partir de 0>": angle}` pour certaines ; écrite par `parties.modifier_partie` (§9), page par page. Comme « Pivoter la page » du lecteur web, elle ne touche ni au rognage (il tourne avec la page) ni à la coupure. La réponse donne `rotations`, l'angle de chaque page ; `voir_page` montre le résultat. |
| `lister_ensembles()`, `voir_ensemble(uuid)`, `modifier_repertoire(ensemble, oeuvre, statut?, archive_pour_moi?, confirmer?)` | Formations, membres et pupitres (avec leur uuid dans `voir_ensemble`), répertoire. `archive_pour_moi` archive le morceau pour le compte connecté seulement (`ecritures.archiver_morceau`), ou le remet en cours ; il se lit aussi dans `voir_ensemble`, `voir_oeuvre` et `chercher_oeuvres` (présent seulement s'il est vrai), et `lister_ensembles` en donne le nombre. « retirer » répond `a_confirmer`, sans rien faire, si quelqu'un y perd un morceau d'une setlist à venir (`bibliotheque.pertes`) ; `confirmer=true` après l'accord de la personne. |
| `enregistrer_ensemble(uuid?, nom?, type?, couleur?, description?, archivee?)` | Sans `uuid` : crée une formation (nom obligatoire). Avec `uuid` (ou nom exact) : modifie seulement les champs donnés. Nom déjà pris : rien n'est créé (ci-dessous). |
| `enregistrer_pupitre(ensemble, compte, instrument, transposition?, cle?, pupitre?, principal?, uuid?, retirer?)` | Ajoute un pupitre à un compte existant ; avec `uuid`, modifie ce pupitre ; `retirer=true` le retire (corbeille, comme le site). |
| `lister_imports(etat?, depuis?, decalage?)`, `voir_import(uuid)` | Imports et propositions (§5.2), analyse résumée. 50 par appel, du plus ancien au plus récent (`valide`, `ecarte` : l'inverse) ; `depuis` (AAAA-MM-JJ) : reçus ce jour-là ou après ; `decalage` ≥ 0 ; quand la liste est coupée, la remarque dit comment voir la suite. |
| `voir_entetes(uuid, pages = "debuts" | [..])` | Par défaut les débuts de segments et les pages dont la confiance d'étiquette est < 0,6 : image JPEG de la bande d'en-tête (1000 px de large, niveaux de gris, qualité 70 ou moins, 60 Ko au plus, gardée dans `cache/entetes/<sha256>/<page>-r<rotation>-h<hauteur en %>.jpg`, la rotation et la hauteur de bande venant de l'analyse) et blocs déjà lus. 12 images au plus par appel. |
| `voir_page(uuid, page, largeur = 800)`, `lire_texte_page(uuid, page, forcer_ocr?)` | Image réduite d'une page d'un import ou d'une partie (300 Ko au plus) ; texte de la page : celui du PDF s'il est fiable, sinon OCR pleine page à la demande ; d'une page coupée en deux, seulement ce qu'elle montre (`source_texte: "ocr_page"`, gardé dans `cache/textes/<sha256>/<page>-r<rotation>.json`). |
| `corriger_import(uuid, proposition)` | Même format que §5.2. |
| `couper_pages_doubles(oeuvre, parties?, confirmer = false)` | Parties rangées dont chaque feuille montre deux pages (§5.6.8) : les coupe en deux. Sans `parties`, celles que `a_couper` propose (`voir_oeuvre` les annonce dans `pages_doubles`, avec l'état de la dernière découpe) ; `parties` : celles-là, même sans feuille reconnue. Au-delà d'une partie, répond d'abord ce qu'elle ferait. |
| `valider_imports(uuids, confirmer = false)`, `ecarter_import(uuid)` | Validation : au-delà d'un import, répond d'abord ce qu'elle ferait, dans l'ordre et en tenant compte des fichiers précédents (`connecteur/apercu.py` : « complète l'œuvre créée par… », `a_choisir` pour la même partie deux fois, totaux `en_tout`) ; `confirmer=true` seulement après l'accord explicite de la personne. |
| `lister_setlists(a_venir?, texte?, depuis?, jusqu_a?, decalage?)`, `voir_setlist(uuid)`, `enregistrer_setlist(uuid?, revision?, ...)` | Setlists, avec l'état « ma partie » de chaque compte. `lister_setlists` : 50 par appel avec `total` et une remarque quand la liste est coupée ; par défaut celles à venir, sauf si `texte` (mots du titre, du lieu, de la formation ou de la date, normalisés), `depuis` ou `jusqu_a` est donné (alors toutes, les plus récentes d'abord). `voir_setlist` donne la `revision`, que `enregistrer_setlist` exige pour modifier, et une `remarque` si la setlist attend d'être confirmée (§4.7 ; l'enregistrer la confirme). `enregistrer_setlist` répond `a_confirmer`, sans rien faire, si quelqu'un y perd un morceau d'une **autre** setlist à venir ; `confirmer=true` après l'accord de la personne. |
| `manquants(utilisateur?)` | La liste « Il me manque », calculée une seule fois pour la page et l'outil (`web.manquants.oeuvres_manquantes`, que `connecteur.lectures.manquants_de` met en forme) : répertoire actuel ou à travailler des formations où le compte a un pupitre (sauf archivées), et setlists à venir ou sans date qui le concernent (d'une de ces formations ; sans formation : son propriétaire, ou tout le monde si elle n'en a pas). |
| `historique(depuis?, limite?, objet?)` | Historique (30 lignes par défaut, 200 au plus ; `objet` : uuid). |
| `lister_instruments(texte?, desactives?)`, `enregistrer_instrument(uuid?, nom?, famille?, groupe?, transposition?, cle?, synonymes?, ordre?, actif?)` | Le dictionnaire des instruments (`bibliotheque/instruments.py`), avec le `groupe` dont les parties se montrent ensemble (§7.4). Création ou modification ; un nom ou un synonyme déjà pris (forme normalisée, §15) est refusé en nommant l'instrument qui l'a ; un mot que portent toutes les étiquettes (« solo », « 1 », « sib », « partie », « conducteur ») aussi. Renommer garde toujours l'ancien nom en synonyme. La réponse dit si une écriture ne serait pas reconnue à l'import. |
| `importer_liens(fichiers, ensemble?)`, `lister_liens(etat?, decalage?)` | Fichiers Google Drive partagés par lien, 50 au plus par appel, téléchargés par le worker (§14.1) ; leur état. |
| `preparer_envoi(nombre, ensemble?)` | Ouvre une adresse d'envoi pour 30 minutes et donne la commande `curl` à lancer (§14.1). |

Règles communes (`connecteur/mcp_outils.py`) : les pages sont numérotées à partir de 0 (comme
`debut`/`fin` des segments), **sauf** `ordre_lecture` (`voir_oeuvre`, `modifier_partie`), écrit comme
dans l'appli avec des pages à partir de 1, sans conversion (les consignes du serveur MCP le disent, et
`voir_oeuvre` l'accompagne d'un champ `ordre_lecture_pages` qui le rappelle) ; un objet se désigne par
son uuid (une formation aussi par son nom exact) ; `manquants` couvre le répertoire « actuel » et « à
travailler » des formations du compte (sauf archivées) et les setlists à venir ou sans date qui le
concernent (même liste que la page « Il me manque »). `enregistrer_setlist` : « elements » accepte la liste de
`voir_setlist` telle quelle (champs de lecture `numero`, `duree`, `duree_cumulee`, `parties`, `etat`
ignorés, `oeuvre` ramenée à son uuid ; une œuvre à la corbeille ou effacée déjà présente dans la setlist
y reste) ; « oeuvres » remplace toute la liste : sur une setlist existante, chaque morceau déjà présent
garde son élément (clé, note, `enchainer`), un nouveau reçoit une clé jamais prise dans cette setlist,
et l'outil refuse si la setlist contient une pause, un texte ou une partition reçue (ils seraient
effacés). Les éléments retirés (morceaux, pauses, textes, partitions reçues, comparés par leur clé) sont
annoncés dans « fait ». **Modifier une setlist exige la révision lue** (`revision`, donnée par
`voir_setlist` et par la fiche que renvoie chaque écriture), passée en `revision_attendue` à
`setlists.enregistrer_setlist` (§9) : entre la lecture de Claude et son écriture, il y a au moins le
temps de la réponse de la personne, pendant lequel l'autre compte, le site ou une tablette peut changer
la setlist. Si elle a changé, rien n'est écrit et l'outil répond « La setlist « … » a été modifiée
depuis votre lecture (par <compte>, <d'où>, le <date>) : rien n'a été enregistré. La relire avec
voir_setlist, puis refaire le changement sur la liste à jour. » (verrou optimiste plutôt que fusion :
Claude relit et refait, rien ne se perd). Sans `revision` : « Pour modifier une setlist, donner
« revision » telle que voir_setlist l'a renvoyée. ».

**Formations et pupitres** : `enregistrer_ensemble` et `enregistrer_pupitre` passent par les formulaires de la page
Formations (`web.formulaires.FormulaireEnsemble`, `FormulairePupitre` : mêmes contrôles, mêmes valeurs par défaut)
et par ses fonctions d'écriture (`web.ecritures.creer_ensemble`, `modifier`, `ajouter_pupitre`, `retirer_pupitre`,
avec `via="claude"`) ; l'écriture et sa révision (§4.0.1) sont dans une seule transaction, que les tablettes tirent
comme le reste (§6.2). Ce que les outils ajoutent, parce que Claude peut redemander ou se tromper de mot :
- une formation active (archivée comprise) qui porte déjà ce nom, sans tenir compte des majuscules, des accents ni
  des espaces, n'est pas créée une seconde fois : la réponse donne son uuid. La ponctuation et les symboles comptent
  (« 1+1 » n'est pas « 11 ») ; l'apostrophe courbe vaut la droite. À la corbeille : refus, qui renvoie à la
  page Corbeille. La recherche et la création sont dans la même transaction. Renommer une formation comme une
  autre reste permis, comme sur le site ; la réponse le signale ;
- la couleur s'écrit « #RRGGBB », ce que produit le choix de couleur du site ;
- le compte se désigne par son nom affiché ou son identifiant ; aucun n'est créé ; un nom porté par deux comptes est
  refusé, avec l'uuid de profil de chacun, que l'outil accepte aussi ;
- l'instrument se désigne par son nom, sinon par un synonyme du dictionnaire ; inconnu, synonyme de plusieurs
  instruments, ou synonyme de l'un et mot du nom d'un autre (« alto » : saxophone alto, alto à cordes, clarinette
  alto... ; « basse ») : refus, avec les choix proches. Un synonyme accepté est annoncé dans « remarque » ;
- sans `uuid`, un pupitre identique à un autre de la même personne (même instrument, même transposition effective,
  même clé, même pupitre au sens de §7.1) n'est pas ajouté ; seul « principal », s'il est donné, est mis à jour. Un
  second pupitre du même instrument est ajouté, comme sur le site, et la réponse donne l'uuid de l'autre au cas où
  ce serait un remplacement. Pour changer d'instrument : retirer, puis ajouter ;
- `retirer=true` sans `uuid` : refus s'il y a plusieurs candidats, avec leurs uuid. Comme sur le site, un pupitre se
  retire même si son compte ou son instrument a été désactivé depuis ;
- les réponses complètent le libellé du pupitre (§15) par ce qu'il ne montre pas (transposition « ut » ou « autre »,
  clé habituelle de l'instrument, « principal ») : la phrase d'une modification montre toujours ce qui a changé.
Rien d'autre n'est contrôlé : plusieurs pupitres « principal » restent possibles, comme sur le site.

Aucune transaction n'entoure un outil (§4.0.2) : chaque écriture a la sienne, par les fonctions partagées (§9)
ou `Synchronisable.save()` + `historique.tracer(via="claude")`.
Une modification de titre ou de libellé planifie `renommer_fichiers` par la même fonction que le web
(`bibliotheque.taches.planifier_rangement`) : une seule tâche en attente à la fois, puisqu'elle range tout.
Les adresses absolues (découverte OAuth, `WWW-Authenticate`) viennent de la première adresse `https://`
de `PARTITIONS_ADRESSES` ; sans elle, en production, la découverte répond 503 (sur un poste de
développement, l'adresse de la requête sert aux essais). `/mcp` refuse (403) une requête dont l'en-tête
`Origin` n'est ni une adresse de `PARTITIONS_ADRESSES` ni une appli Claude. Mode d'emploi :
[`connecteur-claude.md`](connecteur-claude.md) ; essai de bout en bout : `connecteur/tests/faux_claude.py`.

### 14.1 Fichiers apportés par Claude

Deux chemins, une seule porte : tout entre dans Import par `connecteur/reception.py` (§3.4), y attend la
vérification, et **rien n'est validé d'office**. Chaque fichier peut porter des indications (§5.2.1). Les descriptions
des outils et les consignes MCP disent à Claude de ne donner `verifie: true` qu'après avoir regardé l'image de la
page ; la commande `curl` de `preparer_envoi` ne le contient pas, pour qu'il ne soit jamais recopié d'office.

**Liens Google Drive** (`importer_liens`, `connecteur/drive.py`, `connecteur/liens.py`). Le serveur ne suit
jamais une adresse reçue (demande détournée, « SSRF ») :
- liens acceptés : `https://drive.google.com/file/d/ID…`, `/open?id=ID`, `/uc?id=ID`, avec `resourcekey` au
  besoin. Le serveur en tire l'identifiant, contrôle sa forme et construit **lui-même**
  `https://drive.usercontent.google.com/download?id=…&export=download&confirm=t`. Tout autre hôte est refusé.
  Un lien de dossier aussi : lister le dossier est le travail de Claude, qui donne ensuite les liens des fichiers ;
- redirections suivies une par une (5 au plus), chacune contrôlée avant : https, port 443,
  `drive.google.com`, `drive.usercontent.google.com` ou `doc-…-docs.googleusercontent.com` ;
- l'hôte est résolu au moment de se connecter et la connexion est ouverte vers l'adresse vérifiée : jamais une
  adresse du réseau local, de la machine ou réservée. Certificat contrôlé ; ni cookie, ni identifiant, ni proxy ;
- 15 s pour se connecter, 30 s sans réponse, 15 min en tout, en-têtes et redirections compris ;
  `PARTITIONS_TAILLE_MAX_FICHIER` appliquée pendant la lecture ; contenu reconnu à sa signature. Une page web
  à la place du fichier : fichier non partagé par lien (refusé), ou limite de téléchargement de Google
  (retenté). La page « êtes-vous un robot ? » (`…google.com/sorry/`) compte comme une limite ; elle n'est
  jamais demandée ;
- une ligne `LienDrive` par fichier Google et une tâche `importer_lien` par demande. Le même lien redemandé :
  en attente, il n'est pas doublé (nom, dossier et indications sont mis à jour, même pendant le
  téléchargement) ; reçu, il renvoie son import, avec une remarque si les nouvelles indications arrivent trop
  tard ; il est téléchargé de nouveau si cet import a été écarté, effacé ou est en erreur ; refusé, il est retenté. Un échec passager est retenté après 1 min, 10 min, 1 h
  et 6 h, puis refusé : la tâche suivante porte sa date, donc rien ne se perd quand le NAS s'éteint ;
- la page Import montre les fichiers attendus et les refus de moins de 7 jours ; `lister_imports` les compte.
- Le réseau est derrière `drive.RESEAU` : les essais le remplacent par un faux Google local en https
  (`connecteur/tests/faux_google.py`), sans réglage de production qui permettrait de le détourner.

**Adresse d'envoi** (`preparer_envoi`, `connecteur/envois.py`), pour ce que Claude a dans son espace de
travail. `POST /oauth/envois/` (multipart : `fichier`, `dossier?`, `indications?` en JSON), un fichier par
demande, et rien d'autre : ni lecture, ni autre écriture.
- Ouverte seulement si une adresse `https://` est déclarée ; refusée hors https (sauf poste de développement).
- Secret de 256 bits montré une seule fois, dans l'en-tête `Authorization: Bearer` de la commande `curl`,
  jamais dans l'adresse (que les journaux d'accès gardent) ; seule son empreinte est gardée ; ni
  l'historique ni les journaux ne le contiennent.
- 30 minutes, 100 fichiers et 1 Go au plus. Une nouvelle adresse ferme la précédente de la même connexion.
- Rattachée au jeton OAuth de la connexion qui l'a ouverte : la retirer, désactiver le compte, laisser
  expirer la connexion ou appuyer sur **Fermer** (page « Connexions de Claude ») la ferme aussitôt.
- Secret faux, périmé ou fermé : même réponse 403. Après 10 essais ratés en 10 minutes depuis une adresse
  réelle (`comptes.reseau.adresse_ip`) : 429. Secret, taille annoncée et nombre sont contrôlés avant de garder
  le fichier. Un envoi refusé est lu jusqu'au bout sans rien garder (20 Mo au plus sans bon secret, 60 s) :
  fermer la connexion plus tôt donnerait une coupure au lieu du message. Au bout des 60 s, la lecture est
  coupée même si l'envoi arrive au compte-gouttes : il n'occupe pas un fil du serveur plus longtemps.
- Réponse : `{"etat": "recu" | "deja_recu" | "refuse", "message", "fichier"?, "import"?, "encore_possibles"?}` ;
  201 reçu, 200 déjà reçu, 400/409/413/415/422 refusé, avec la raison et ce qu'on peut faire.

Ce que ces outils ne permettent pas : suivre un lien autre que Google Drive, lister un dossier Drive,
lire ou effacer un fichier du NAS, choisir où un fichier est rangé, valider.

## 15. Contrats partagés (`contrats/`)

Copiés dans l'image (aucune donnée personnelle) et dans l'APK quand l'appli en a besoin. Chaque fichier
est passé par tous les côtés qui l'utilisent (Python, Kotlin, JavaScript).

| Fichier | Contenu |
| --- | --- |
| `correspondance.json` | §7.1 et §7.2, égalités comprises, `ChoixPartie` et tacet |
| `ordre_lecture.json` | syntaxe « 1-3, 1-2, 4 » ↔ liste, erreurs |
| `modes_de_page.json` | une page, deux pages (avance 1 ou 2), demi-page, défilement, liens et retour, changement de mode |
| `setlist.json` | préparation des éléments (états, motifs, numéros) et flux de setlist (enchaînement, précédente, pages spéciales, bandeau, repère, tous les modes) |
| `minutage.json`, `gestes_tete.json` | T5 (filage, validité, délai, barre, déroulé) et T4 (machine à états) |
| `geometrie_page.json`, `reperes.json`, `pdf/` (`reperes.pdf`, PDF d'essai décrits par `essais.json`, `rendus/*.png`) | §5.3, §5.5 |
| `symboles/*.svg`, `polices/NotoSans-Regular.ttf` | dessin des annotations |
| `normalisation.json` | normalisation des textes (recherche, synonymes, `titre_tri`) |
| `libelles.json` | libellé automatique d'une partie (« Clarinette en Si♭ 1 », « Grille – Sol ») |
| `familles.json` | parties montrées dans une formation : familles, sélecteur, ordre, libellés courts (§7.4) |
| `couleurs.json` | couleur calmée d'une formation : la couleur choisie (`Ensemble.couleur`, jamais modifiée) → l'accent clair, l'accent la nuit et le fond du sigle la nuit ; vide ou illisible : l'accent de l'appli. Site : `web/couleurs.py`, posé dans un attribut `style` par `{% couleurs_formation ensemble.couleur %}` (`--f-clair`, `--f-nuit`, `--f-sigle-nuit`) ; appli : `ui/theme/CouleursFormation.kt` |
| `uuid.json` | espaces uuid5 et vecteurs (§4.0.4) |
| `adresses.json`, `appairage.json` | §6.6 (politique et normalisation des adresses ; les deux codes, lien du QR, ordre des essais, preuve d'identité) |
| `erreurs.json` | liste fermée `{code, statut_http, message, action}` : `jeton_invalide` (401), `session_expiree` (401), `csrf_invalide` (403), `code_invalide` (422), `code_expire` (422), `appairage_hors_maison` (403), `appairage_sans_https` (403), `trop_d_essais` (429), `fichier_introuvable` (404), `fichier_altere` (409), `fichier_trop_gros` (413), `requete_trop_grosse` (413), `fichier_indisponible` (503), `serveur_occupe` (503), `version_trop_ancienne` (426) ; codes par changement : `changement_invalide`, `proprietaire`, `parent_efface`, `objet_efface`, `erreur_serveur` |
| `synchro/*.json` | scénarios de synchro (§6.2 à §6.5, §12.3) |
| `api_v1/*.json` | réponses de référence (§6.7) |

Le socle livre `correspondance.json`, `normalisation.json`, `uuid.json`, `ordre_lecture.json`,
`libelles.json`, `erreurs.json`, `symboles/` (25 dessins tirés de la police Bravura, SIL OFL 1.1 :
nuances pp à fff et sfz, soufflets, respiration, point d'orgue, accent, regard, flèches, cercle,
doigtés 1 à 5, dièse, bémol, bécarre ; `viewBox="0 0 100 100"`, uniquement des chemins `M L Q C Z`
absolus, remplissage noir) et `polices/NotoSans-Regular.ttf` (SIL OFL 1.1). `contrats/outils/` contient
les scripts qui ont produit les fichiers générés. Corps d'une erreur de l'API :
`{"erreur": <code>, "message": <phrase>, "detail": <facultatif>}` ; `erreurs.json` donne pour chaque code
`message` (ce qui s'est passé) et `action` (ce que la personne peut faire). Les autres contrats sont
ajoutés par les modules qui les utilisent. `bibliotheque/tests/test_contrats.py` parcourt tous les cas.

Contrats du lecteur (géométrie, navigation, setlist, tourne-page, appairage) : chaque fichier commence
par une description et ses « regles » (qui font foi pour les cas limites), puis des listes de cas
`{nom, entree, attendu, explication facultative}`. Ils sont écrits par les scripts de
`contrats/outils/contrats_lecteur/` (valeurs attendues tapées à la main, ou calculées par des formules
indépendantes de l'implémentation) ; un test vérifie que les fichiers versionnés sont exactement ce
qu'ils produisent. Implémentations Python de référence : `bibliotheque/geometrie.py`,
`bibliotheque/navigation.py` et `bibliotheque/appairage.py` (tests `bibliotheque/tests/test_geometrie*.py`
et `test_navigation*.py`). Les PDF de `contrats/pdf/` viennent de `contrats/outils/generer_pdf_essai.py`
et leurs rendus de `ci/generer_rendus.py` ; les tests vérifient les deux à l'octet ou au pixel près.
