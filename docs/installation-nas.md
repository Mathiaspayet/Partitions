# Installer Partitions sur le NAS

Ce guide se suit **une seule fois**. Ensuite, chaque nouvelle version arrive toute seule sur le NAS
(Watchtower), environ 5 minutes après la fusion d'une pull request dans `main`. Il n'y a jamais de
commande à relancer pour une mise à jour.

Durée : deux heures environ, dont 20 minutes pour la clé de l'appli Android et deux attentes de trois
quarts d'heure pendant que GitHub prépare l'appli (étape 2 ; vous pouvez faire les étapes 3 et 4 en
attendant). Pas de SSH : tout se fait dans DSM, sur GitHub et, une seule fois, dans le terminal de
votre ordinateur (étapes 1 et 2b).

Dans les commandes, remplacez :

- `<votre domaine>` par votre domaine DDNS Synology (celui de vos autres applis, par exemple
  `monnas.synology.me`) ;
- `<IP du NAS>` par l'adresse du NAS à la maison (étape 3), par exemple `192.168.1.10`.

Une fois l'installation finie, le [guide d'utilisation](guide-utilisation.md) explique comment
importer vos partitions, préparer une setlist et jouer sur la tablette.

> **Ce que l'installation touche sur le NAS**
> - Elle crée le dossier `/volume1/docker/partitions` : fichiers de l'appli, mots de passe internes
>   (`.env`), base de données (`donnees/`) et sauvegardes de la base (`sauvegardes/`).
> - Elle écrit dans le **dossier de la bibliothèque**, que vous créez à l'étape 4 : vos partitions
>   rangées, les fichiers reçus tels quels (`Originaux/`) et l'index CSV.
> - Les dossiers partagés que vous lui indiquez (pour « importer un dossier ») lui sont montrés **en
>   lecture seule** : l'appli ne peut rien y modifier.
> - Elle n'efface jamais une partition : « Supprimer » met à la corbeille, et le fichier reçu reste
>   toujours dans `Originaux/`.

---

## Étape 1 — Créer la clé de signature de l'appli Android (une seule fois, sur l'ordinateur)

L'appli Android est « signée » par une clé qui prouve aux tablettes que chaque mise à jour vient bien
de vous. **Cette clé ne doit jamais changer ni se perdre** : sans elle, une mise à jour de l'appli
serait refusée par la tablette, et il faudrait la désinstaller, donc perdre les annotations pas encore
synchronisées.

### 1a. Installer Java (si `keytool` n'est pas déjà là)

1. Sur l'ordinateur, ouvrez `https://adoptium.net`, puis téléchargez **Temurin 21 (LTS)** pour votre
   système (Windows : fichier `.msi` ; Mac : fichier `.pkg`).
2. Installez-le en gardant les choix proposés (sous Windows, laissez cochée l'option **Set JAVA_HOME
   variable** et **Add to PATH**).

### 1b. Créer la clé

1. Ouvrez le **Terminal** (Mac : Applications, puis Utilitaires) ou **PowerShell** (Windows : menu
   Démarrer, tapez « PowerShell »).
2. Allez dans vos documents :

   ```
   cd ~/Documents
   ```

3. Copiez-collez cette commande, puis Entrée :

   ```
   keytool -genkeypair -v -keystore partitions.jks -alias partitions -keyalg RSA -keysize 4096 -validity 36500
   ```

4. `keytool` pose des questions :
   - **mot de passe du fichier de clés** : choisissez un mot de passe long (au moins 12 caractères),
     tapez-le deux fois (rien ne s'affiche pendant la saisie, c'est normal) ;
   - **prénom et nom**, **unité**, **organisation**, **ville**, **région**, **code pays** : tapez
     `Partitions` à la première question et appuyez sur Entrée pour les autres (ces informations
     ne servent à rien d'autre) ;
   - à la question « Est-ce … correct ? », tapez `oui` (ou `yes`).
   Le fichier `partitions.jks` est créé dans vos documents. Le mot de passe de la clé est le même
   que celui du fichier.

5. **Mettez tout de suite à l'abri** le fichier `partitions.jks` **et** son mot de passe dans votre
   gestionnaire de mots de passe (en pièce jointe), et si possible une copie sur une clé USB rangée
   à part.

### 1c. Donner la clé à GitHub (secrets)

GitHub construit l'appli : il a besoin de la clé, mais la garde secrète (personne ne peut la relire,
pas même vous).

1. Transformez le fichier en texte et copiez-le dans le presse-papiers :
   - Mac (Terminal) :

     ```
     base64 -i partitions.jks | pbcopy
     ```

   - Windows (PowerShell) :

     ```
     [Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD\partitions.jks")) | Set-Clipboard
     ```

2. Sur github.com, ouvrez le dépôt `partitions`, puis **Settings** (onglet en haut), puis dans la
   colonne de gauche **Secrets and variables**, puis **Actions**.
3. Cliquez **New repository secret** et créez ces quatre secrets, un par un (**Name**, puis
   **Secret**, puis **Add secret**) :

   | Name | Secret |
   | --- | --- |
   | `ANDROID_KEYSTORE_B64` | le texte copié au point 1 (collez-le) |
   | `ANDROID_KEYSTORE_MDP` | le mot de passe choisi en 1b |
   | `ANDROID_CLE_ALIAS` | `partitions` |
   | `ANDROID_CLE_MDP` | le même mot de passe |

Sur `main`, GitHub **refuse** de publier une version si l'un de ces secrets manque : une appli
signée avec une autre clé ne doit jamais arriver sur les tablettes.

## Étape 2 — Mettre l'appli dans `main`, puis rendre l'image publique (une seule fois)

Tout le code de Partitions attend dans une **pull request** (une demande de fusion) sur GitHub. Tant
qu'elle n'est pas fusionnée, la branche principale du dépôt, `main`, ne contient presque rien et rien
n'est publié pour le NAS. Faites cette étape **après** l'étape 1 : sans les secrets, GitHub refuserait
de publier.

### 2a. Fusionner la pull request dans `main`

1. Sur github.com, ouvrez le dépôt `partitions`, puis l'onglet **Pull requests** (en haut, à côté de
   **Code**).
2. Cliquez sur le titre de la pull request ouverte.
3. Descendez en bas de la page (onglet **Conversation**) : GitHub y montre ses vérifications. Si une
   ligne est encore jaune, attendez qu'elle finisse. Si une ligne a une **croix rouge**, ne fusionnez
   pas : faites une capture de la page et transmettez-la à Claude.
4. Cliquez sur le bouton vert **Merge pull request**, puis sur **Confirm merge**. La pull request
   passe en violet, « Merged ». Le bouton **Delete branch** qui apparaît ensuite n'est pas utile :
   laissez-le.
5. Ouvrez l'onglet **Actions** du dépôt. En haut de la liste, une ligne porte le titre de la fusion,
   avec un rond jaune : GitHub teste tout, construit l'appli Android, l'essaie sur un émulateur (une
   tablette simulée), puis construit l'image et la publie. Comptez **trois quarts d'heure** environ.
6. Attendez la **coche verte** devant cette ligne. Avec une **croix rouge**, rien n'est publié (le NAS
   n'est jamais touché par une version ratée) :
   - cliquez sur la ligne, puis en haut à droite sur **Re-run jobs**, puis **Re-run failed jobs**, et
     confirmez par **Re-run jobs** : un échec passager (l'émulateur est parfois lent) se règle ainsi,
     et l'image est publiée dès que tout est vert ;
   - si la croix reste rouge, faites une capture de la page et transmettez-la à Claude.

### 2b. Déposer l'empreinte de la clé

Cette empreinte (non secrète) permet à GitHub de vérifier, à chaque version, que l'appli est bien
signée par **votre** clé. À faire juste après la fusion : le dossier `android` n'existe dans `main`
qu'à partir de là.

> **Déjà fait ?** Si vous avez donné l'empreinte à Claude avant la fusion, le fichier
> `android/certificat-attendu.txt` est déjà dans `main` : vérifiez-le sur github.com (onglet **Code**,
> dossier `android`), puis passez à 2c.

1. Dans le terminal (rouvrez-le si besoin, puis tapez `cd ~/Documents`) :

   ```
   keytool -list -v -keystore partitions.jks -alias partitions
   ```

   Tapez le mot de passe. Repérez la ligne qui commence par `SHA256:` (ou `SHA 256:`, avec une
   espace, si votre ordinateur est en français) et copiez-la en entier : elle se termine par 32 paires
   de chiffres et de lettres séparées par « : ». Ne prenez pas la ligne `SHA1:` juste au-dessus, plus
   courte.
2. Sur github.com, ouvrez le dépôt `partitions` (onglet **Code**). En haut à gauche, le bouton des
   branches doit afficher `main` ; sinon, cliquez dessus et choisissez `main`.
3. Ouvrez le dossier `android`, puis **Add file**, puis **Create new file**.
4. Nom du fichier : `certificat-attendu.txt`. Contenu : collez la ligne copiée au point 1.
5. **Commit changes…**, laissez **Commit directly to the main branch**, puis **Commit changes**.
6. Onglet **Actions** : une nouvelle ligne démarre. Attendez la coche verte, comme en 2a. Si elle est
   rouge et que la page du job dit « n'est pas celui attendu » ou « ne contient pas d'empreinte
   SHA-256 », c'est la ligne recopiée qui ne va pas : ouvrez `android/certificat-attendu.txt` sur
   github.com, cliquez sur le crayon (**Edit this file**), recollez la ligne, puis **Commit changes…**
   comme au point 5.

Autre façon de faire, si vous préférez : l'empreinte n'est pas secrète, vous pouvez coller la ligne
dans la conversation avec Claude, qui ajoutera le fichier par une pull request (à fusionner comme en
2a).

### 2c. Rendre l'image publique

L'image est le « paquet » qui contient l'appli (le serveur et la dernière version de l'appli
Android). Elle ne contient aucune donnée personnelle : ni partition, ni chemin du NAS, ni mot de
passe, ni domaine. Elle doit être publique pour que le NAS puisse la télécharger sans identifiant.
Elle n'existe qu'une fois la première coche verte de l'étape 2a obtenue.

1. Sur github.com, cliquez sur votre photo de profil (en haut à droite), puis **Your profile**.
2. Onglet **Packages**, puis cliquez sur **partitions**.
3. À droite, **Package settings**.
4. Tout en bas, zone **Danger Zone**, puis **Change visibility**.
5. Choisissez **Public**, tapez `partitions` pour confirmer, puis **I understand the consequences,
   change package visibility**.

Le dépôt de code, lui, reste **privé**.

## Étape 3 — Fixer l'adresse IP du NAS (box)

Les tablettes retrouvent le NAS à la maison par son adresse IP : elle ne doit plus changer.

1. Dans DSM : **Panneau de configuration**, puis **Réseau**, puis **Interface réseau**. Cliquez sur
   **LAN 1** (celle qui est « Connecté ») pour la déplier : notez son **adresse IP** et son **adresse
   MAC** (six groupes de deux caractères, par exemple `00:11:32:AB:CD:EF`).
2. Ouvrez l'interface de votre box (Freebox : `mafreebox.freebox.fr` ; Livebox :
   `192.168.1.1` ; Bbox : `mabbox.bytel.fr` ; SFR : `192.168.1.1`), puis la partie **DHCP**.
3. Ajoutez un **bail statique** (ou « réservation d'adresse », « adresse IP fixe ») avec l'adresse MAC
   du NAS et l'adresse IP notée au point 1. Enregistrez.

C'est cette adresse qui remplace `<IP du NAS>` dans la suite.

## Étape 4 — Le dossier de la bibliothèque (File Station)

La bibliothèque est un **sous-dossier** d'un dossier partagé (jamais le dossier partagé entier), par
exemple `Partitions` dans le dossier partagé `musique` : `/volume1/musique/Partitions`.

1. Ouvrez **File Station**, puis le dossier partagé choisi.
2. **Créer**, puis **Créer un dossier**, nom `Partitions`, puis **OK**.
3. Créez-le avec **votre compte habituel** : tous les fichiers rangés par l'appli appartiendront à ce
   compte, vous pourrez donc les ouvrir et les copier dans File Station.

L'appli y crée elle-même ses sous-dossiers au premier démarrage :

- `À importer/` : tout ce que vous y déposez (ou que le scanner y écrit) est importé tout seul ;
- `Bibliothèque/` : les partitions rangées, un dossier par œuvre (tenu par l'appli : n'y rangez rien
  à la main) ;
- `Originaux/` : chaque fichier reçu, tel quel ;
- `Exports/`, `Corbeille/` et `index-bibliotheque.csv` (la liste de toutes les parties, lisible dans
  un tableur, refaite chaque jour ; un titre qui commence par `=`, `+`, `-` ou `@` y est précédé d'une
  apostrophe, pour que le tableur l'affiche tel quel au lieu de le calculer).

Accents, espaces et apostrophes dans les noms ne posent pas de problème (c'est vérifié par les tests
automatiques, avec un nom encore plus piégé).

## Étape 5 — Installer : la tâche planifiée, puis le projet

L'installation se fait en deux temps :

- une **tâche planifiée** écrit les fichiers de l'appli dans `docker/partitions` (5a à 5c) ;
- un **projet** dans **Container Manager** démarre l'appli à partir de ces fichiers (5d).

Partitions, ce sont deux conteneurs qui vont ensemble. Le projet les regroupe : on les démarre et on les
arrête d'un seul geste, et on les retrouve tous les deux, avec leurs journaux, au même endroit.

### 5a. Créer la tâche

1. **Panneau de configuration**, puis **Planificateur de tâches**.
2. **Créer**, puis **Tâche planifiée**, puis **Script défini par l'utilisateur**.
3. Onglet **Général** :
   - **Tâche** : `Partitions – installation`
   - **Utilisateur** : `root`
   - **Décochez** la case **Activé** : la tâche ne doit pas tourner toute seule, on la lance à la
     main.
4. Onglet **Paramètres de tâche**, champ **Script défini par l'utilisateur** : collez la commande
   ci-dessous, après y avoir remplacé le dossier de la bibliothèque, `<votre domaine>` et
   `<IP du NAS>`.

```bash
mkdir -p /volume1/docker/partitions && cd /volume1/docker/partitions && { docker run --rm --pull always -v /volume1/docker/partitions:/installation -v /volume1:/hote/volume1:ro ghcr.io/mathiaspayet/partitions:latest preparer-installation --bibliotheque "/volume1/musique/Partitions" --partages "/volume1/musique" --adresses "https://partitions.<votre domaine>,http://<IP du NAS>:8050" ; } > installation.log 2>&1
```

   - `--bibliotheque` : le dossier créé à l'étape 4, entre guillemets.
   - `--partages` (facultatif) : les dossiers partagés où vous avez déjà des partitions, séparés par
     des virgules, pour pouvoir les « importer d'un dossier » depuis l'appli. Ils sont montrés en
     **lecture seule**. Pour n'en mettre aucun, retirez `--partages "…"`. Si un de ces dossiers
     contient la bibliothèque (comme `/volume1/musique` ci-dessus, qui contient
     `/volume1/musique/Partitions`), c'est prévu : l'appli montre le dossier `Partitions` grisé,
     « Bibliothèque de Partitions (non importable) », et ne le réimporte jamais (ni ses livrets, ni
     sa corbeille).
   - `--adresses` : l'adresse extérieure (étape 7) d'abord, puis l'adresse à la maison. Les
     tablettes les essaient dans cet ordre.
   - **Si la bibliothèque ou un dossier partagé est sur un autre volume** que `volume1` (son chemin
     commence par `/volume2`, `/volume3` ou `/volumeUSB1`, par exemple), la commande doit aussi montrer
     ce volume : juste après ` -v /volume1:/hote/volume1:ro`, ajoutez ` -v /volume2:/hote/volume2:ro`
     (avec le bon numéro ; un ajout par volume). Sans cela, `installation.log` dit « ERREUR : … Le
     volume /volume2 n'est pas montré à l'installation » et donne la ligne exacte à ajouter. Faites le
     même ajout dans la commande de l'étape 5c.

5. **OK**. DSM peut afficher un avertissement sur les scripts lancés en `root` : c'est normal,
   confirmez.

Cette première version est **à blanc** : elle vérifie tout et montre ce qu'elle ferait, sans rien
écrire. Seul le compte rendu `installation.log` est créé.

### 5b. Essai à blanc

1. Sélectionnez la tâche, puis **Exécuter**, et confirmez.
2. Attendez une minute (le premier téléchargement de l'image prend du temps).
3. Dans **File Station**, ouvrez `docker`, puis `partitions`, puis `installation.log` (clic droit,
   puis **Ouvrir avec l'éditeur de texte**).
4. Vous devez y lire « À BLANC : rien n'a été écrit », le dossier de la bibliothèque, les dossiers
   partagés montrés en lecture seule et les adresses. Si vous lisez « ERREUR », le message dit quoi
   corriger (par exemple : la bibliothèque est un dossier partagé entier, ou elle n'existe pas, ou
   elle est sur un volume que la commande ne montre pas encore : voir l'étape 5a).
   Une « Remarque : le dossier partagé … n'existe pas sur ce NAS, il est ignoré » veut dire que ce
   dossier ne sera pas proposé à l'import : vérifiez son nom dans File Station (majuscules, accents),
   corrigez `--partages`, puis relancez l'essai.

### 5c. Écrire les fichiers pour de vrai

1. Sélectionnez la tâche, puis **Modifier**, onglet **Paramètres de tâche**.
2. Juste avant ` ; } > installation.log 2>&1`, à la fin de la commande, ajoutez ` --appliquer`. Elle
   devient (avec votre dossier, votre domaine et l'IP du NAS) :

```bash
mkdir -p /volume1/docker/partitions && cd /volume1/docker/partitions && { docker run --rm --pull always -v /volume1/docker/partitions:/installation -v /volume1:/hote/volume1:ro ghcr.io/mathiaspayet/partitions:latest preparer-installation --bibliotheque "/volume1/musique/Partitions" --partages "/volume1/musique" --adresses "https://partitions.<votre domaine>,http://<IP du NAS>:8050" --appliquer ; } > installation.log 2>&1
```

3. **OK**, puis **Exécuter**.
4. Après une minute, rouvrez `docker/partitions/installation.log` dans File Station : il dit « Fichiers
   écrits dans /volume1/docker/partitions », puis « ÉTAPE SUIVANTE : créer le projet ». Le dossier
   contient maintenant `docker-compose.yml`, la « recette » des deux conteneurs. Rien ne tourne
   encore : c'est normal.

### 5d. Créer le projet dans Container Manager

> Selon la version de Container Manager, un mot peut différer un peu de ce qui est écrit ici. L'idée
> reste la même : **un projet nommé `partitions`, dans le dossier `docker/partitions`, à partir du
> fichier `docker-compose.yml` qui s'y trouve déjà.**

1. Dans DSM, ouvrez **Container Manager**, puis **Projet** (colonne de gauche), puis **Créer**.
2. **Nom du projet** : `partitions`, tout en minuscules et sans rien ajouter. C'est le nom écrit dans
   le fichier : avec un autre nom, les commandes de ce guide (restauration, changement d'adresse) ne
   retrouveraient pas le projet.
3. **Chemin** : choisissez le dossier **existant** `docker/partitions` (`docker`, puis `partitions`). Ne
   créez pas de nouveau dossier.
4. Dès que le dossier est choisi, un message dit qu'un `docker-compose.yml` s'y trouve déjà et propose
   de **l'utiliser** : acceptez (**OK** ou **Oui**). Son texte s'affiche dans la fenêtre : n'y changez
   rien. Dans **Source**, vous n'avez rien à charger ni à créer. Si aucun message n'apparaît et que la
   fenêtre reste vide, le dossier choisi n'est sans doute pas le bon : revenez au point 3.
5. **Suivant**. L'écran sur le **portail Web** (**Web Station**) ne sert pas ici : ne cochez rien, puis
   **Suivant**. L'adresse de l'appli se règle à l'étape 7.
6. Le dernier écran résume le projet. Si une case propose de **démarrer le projet** une fois créé,
   laissez-la cochée. Puis **Terminé**.
7. Une fenêtre montre le démarrage, ligne par ligne. Attendez la fin (la dernière ligne est
   « Exit Code: 0 » quand tout s'est bien passé), puis fermez-la.
8. Vérifiez : dans **Projet**, `partitions` est « En cours d'exécution » (pastille verte). Ouvrez-le
   (double-clic, ou **Action**, puis **Détails**) : il contient deux conteneurs, `partitions-app` (le
   site) et `partitions-worker` (le travail de fond : imports, sauvegardes, vérifications). Leur état
   passe à « Sain » au bout de deux ou trois minutes.

**Si quelque chose ne va pas**

- **Le projet est créé, mais arrêté ou en erreur** : sélectionnez-le, puis **Action**, puis
  **Construire** (cette action démarre aussi l'appli, selon les versions), puis **Démarrer** s'il est
  toujours arrêté. Si la fenêtre finit encore par une erreur, copiez son texte et transmettez-le à Claude.
- **Container Manager dit que le nom `partitions-app` ou `partitions-worker` est déjà pris** (« already
  in use » : les conteneurs ont déjà été démarrés autrement) : dans **Conteneur**, arrêtez puis supprimez
  ces deux conteneurs, et eux seulement. Puis, dans **Projet**, faites **Construire** sur `partitions` (ou
  créez-le s'il n'est pas dans la liste). Rien n'est perdu : la base, les sauvegardes et les partitions
  sont dans des dossiers du NAS, pas dans les conteneurs.
- **Vous avez donné un autre nom que `partitions` au projet** : corrigez-le tout de suite. Un projet ne se
  renomme pas, et DSM n'accepte pas deux projets dans le même dossier : il faut l'enlever, puis le
  recréer.
  1. Sélectionnez le projet mal nommé, puis **Action**, puis **Arrêter**.
  2. Seulement si vous avez déjà créé un compte ou importé des partitions : dans File Station, copiez
     d'abord les dossiers `donnees` et `sauvegardes` de `docker/partitions` ailleurs, par précaution.
  3. **Action**, puis **Supprimer** (c'est le seul cas où ce guide vous le demande).
  4. Dans File Station, vérifiez que `docker/partitions` contient toujours `docker-compose.yml`. Sinon,
     relancez la tâche de l'étape 5c. Si vous aviez copié `donnees` et `sauvegardes` et qu'ils ont
     disparu, remettez-les à leur place.
  5. Reprenez au point 1 ci-dessus, avec le bon nom.

C'est fini pour l'installation. Gardez la tâche planifiée (désactivée) : elle ne sert plus qu'à changer
un réglage (5f).

### 5e. Se servir du projet

Tout se passe dans **Container Manager**, puis **Projet** : sélectionnez `partitions`, puis **Action**.

- **Arrêter**, **Démarrer**, **Redémarrer** : agissent sur les deux conteneurs à la fois. Attention, un
  projet arrêté à la main le reste, même après l'extinction du NAS la nuit : pensez à le démarrer.
- **Détails** : les deux conteneurs et la mémoire qu'ils utilisent. Pour lire un **journal**, ouvrez
  l'un des conteneurs, puis son onglet **Journal** (on y arrive aussi par **Conteneur**).
- N'utilisez jamais **Supprimer** sur ce projet : l'aide de Synology dit que cette action supprime les
  conteneurs **et les données** du projet, et c'est dans son dossier que sont la base et ses sauvegardes.
  **Nettoyer** est à éviter aussi : il supprime les conteneurs, qu'il faudrait ensuite reconstruire.
- Si vous l'avez fait par erreur : dans File Station, regardez si `docker/partitions` contient toujours
  `donnees` et `sauvegardes`. Si oui, rien n'est perdu : après **Nettoyer**, faites **Action**, puis
  **Construire** ; après **Supprimer**, recréez le projet (5d ; s'il manque `docker-compose.yml`, relancez
  d'abord la tâche d'installation). Sinon, suivez « Après une panne de disque », plus bas.
- Ne modifiez pas le fichier dans **Configurations YAML** : la tâche planifiée le récrit. Pour changer un
  réglage, voir 5f.
- Les **mises à jour** ne passent pas par là : elles arrivent toutes seules (voir « Les mises à jour »).

### 5f. Changer une adresse ou un dossier partagé (plus tard)

Rien à faire ici à la première installation. Pour changer ensuite une adresse (`--adresses`) ou les
dossiers partagés (`--partages`) :

1. **Panneau de configuration**, puis **Planificateur de tâches** : sélectionnez
   `Partitions – installation`, puis **Modifier**, onglet **Paramètres de tâche**.
2. Corrigez l'adresse ou le dossier dans la commande.
3. Ajoutez ` && docker compose up -d` juste après ` --appliquer` (s'il n'y est pas déjà). La commande se
   termine alors par :

   ```bash
   --appliquer && docker compose up -d ; } > installation.log 2>&1
   ```

4. **OK**, puis **Exécuter**. La tâche récrit les fichiers, puis recrée les conteneurs du projet
   `partitions` avec les nouveaux réglages. L'appli s'arrête une à deux minutes ; la base, les comptes et
   les mots de passe internes sont conservés. Si `installation.log` contient « ERREUR », rien n'a été
   changé et l'appli continue avec ses anciens réglages : corrigez ce que dit le message, puis relancez.
5. Dans **Container Manager**, puis **Projet**, `partitions` est de nouveau « En cours d'exécution ».

Pourquoi pas le bouton **Redémarrer** du projet ? Il relance les conteneurs avec leurs **anciens**
réglages : les nouveaux ne seraient pas pris en compte.

## Étape 6 — Créer les comptes

### Le premier compte (le vôtre)

1. Depuis un ordinateur ou un téléphone **à la maison** (même réseau que le NAS), ouvrez
   `http://<IP du NAS>:8050`.
2. La page « Création du premier compte » s'affiche : choisissez un **identifiant**, le **nom
   affiché** (le prénom qui apparaîtra sur les tablettes) et un **mot de passe** d'au moins
   10 caractères, puis **Créer mon compte**.

Si la page ne s'ouvre pas et que le pare-feu de DSM est activé : **Panneau de configuration**, puis
**Sécurité**, puis **Pare-feu**, puis **Modifier les règles**, et autorisez le port `8050` pour le
réseau de la maison.

**Si vous n'êtes pas à la maison**, créez-le par l'adresse en `https://` (étape 7). La page demande
alors en plus un **code de création**, qui prouve que vous êtes bien l'administrateur du NAS :

1. Ouvrez `https://partitions.<votre domaine>`.
2. Dans DSM : **Container Manager**, puis **Conteneur**, puis `partitions-app`, puis **Détails**,
   onglet **Journal**. Cherchez la ligne « Code pour créer le compte depuis l'extérieur » et notez le
   code.
3. Recopiez-le dans la page avec votre identifiant et votre mot de passe, puis **Créer mon compte**.

### Les autres comptes

Le premier compte est **administrateur** : il ajoute les autres.

1. Dans l'appli, cliquez sur votre nom (en haut à droite), puis **Comptes**.
2. Partie **Ajouter un utilisateur** : identifiant, couleur des annotations, **mot de passe
   provisoire**, **groupes visibles**, puis **Créer le compte**.
3. Donnez l'identifiant et le mot de passe provisoire à la personne : elle en choisira un autre à sa
   première connexion.

Douze comptes actifs au plus. Après 5 mots de passe faux, la connexion est bloquée
15 minutes pour cet identifiant et pour l'appareil qui s'est trompé.

Ensuite, le sujet **Bien démarrer** de l'aide vous guide : formations et pupitres, premier import,
première tablette.

## Étape 7 — Accès depuis l'extérieur : proxy inversé et certificat

Pour ouvrir l'appli à l'adresse `https://partitions.<votre domaine>`, depuis la maison comme de
l'extérieur. Grâce à elle, on ajoute une tablette ou un téléphone de n'importe où (4G, autre Wi-Fi), et
les tablettes se synchronisent aussi hors de la maison. C'est aussi l'adresse du connecteur Claude.

1. **Panneau de configuration**, puis **Portail de connexion**, onglet **Avancé**, puis **Proxy
   inversé**, puis **Créer**.
2. Onglet **Général** :
   - **Nom du proxy inversé** : `partitions`
   - **Source** : protocole **HTTPS**, nom d'hôte `partitions.<votre domaine>`, port **443**,
     cochez **Activer HSTS**.
   - **Destination** : protocole **HTTP**, nom d'hôte `localhost`, port **8050**.
   - Rien à ajouter dans **En-tête personnalisé** : DSM transmet déjà l'adresse de l'appareil et le
     fait que la page est en HTTPS.
3. **Enregistrer**.
4. **Panneau de configuration**, puis **Sécurité**, puis **Certificat** : comme pour vos autres
   applis, le nom `partitions.<votre domaine>` doit être couvert par un certificat Let's Encrypt.
   - Si votre certificat couvre déjà tous les sous-domaines (`*.<votre domaine>`), il n'y a rien à
     créer.
   - Sinon : **Ajouter**, **Ajouter un nouveau certificat**, **Obtenir un certificat auprès de
     Let's Encrypt**, nom de domaine `partitions.<votre domaine>`, votre adresse e-mail, puis
     **Terminé**.
   Puis **Paramètres** : pour le service `partitions.<votre domaine>`, choisissez ce certificat,
   puis **OK**.
5. Box : **rien à ouvrir de plus** que le port 443, déjà utilisé par vos autres applis. **N'ouvrez
   jamais le port 8050** sur Internet : sans HTTPS, les mots de passe circuleraient en clair.
6. Ouvrez `https://partitions.<votre domaine>` : la page de connexion s'affiche avec le cadenas du
   navigateur.
7. Vérifiez que Partitions connaît cette adresse : elle doit être dans `--adresses` (étape 5a), car c'est
   elle que le QR code donne aux tablettes et aux téléphones. Dans l'appli, ouvrez **Réglages**, puis
   **État du serveur** : elle est dans la liste « Adresses de l'appli », avec « depuis partout ». Sinon,
   ajoutez-la comme à l'étape 5f.

Si la connexion affiche « Le formulaire a expiré » à chaque essai, vérifiez que l'adresse en
`https://` de `--adresses` est exactement celle-ci ; sinon, corrigez-la comme à l'étape 5f.

Une fois cette adresse en place, vous pouvez brancher Claude sur Partitions : le pas à pas est dans
[`connecteur-claude.md`](connecteur-claude.md) (adresse à donner à Claude dans **Réglages**, puis
**Claude**).

## Étape 8 — Ajouter Partitions à Hyper Backup

Chaque jour à 8 h 45, l'appli copie proprement sa base dans `docker/partitions/sauvegardes`, la
restaure à l'essai pour s'assurer qu'elle est bonne, et garde au moins 14 jours de sauvegardes (et
toujours les 14 plus récentes). Si le NAS était
éteint à 8 h 45, la sauvegarde est faite dès son démarrage. Ces sauvegardes sont sur le NAS lui-même :
pour survivre à une panne de disque, Hyper Backup doit les copier ailleurs.

1. Ouvrez **Hyper Backup**, sélectionnez votre tâche de sauvegarde habituelle, puis **Modifier**.
2. Partie **Dossier** :
   - cochez le dossier de la bibliothèque (par exemple `musique`, puis `Partitions`) ;
   - cochez `docker`, puis `partitions`, puis **décochez** son sous-dossier `donnees`.
3. Partie **Paramètres de sauvegarde** (ou **Planification**) : la sauvegarde doit se faire **entre
   9 h et 19 h** (le NAS est éteint de 20 h à 8 h), par exemple à 12 h 15.
4. **Appliquer**.

Pourquoi sans `donnees` : c'est la base « vivante », qui change pendant la copie ; copiée telle
quelle, elle peut être incohérente. Ce sont les fichiers de `sauvegardes/` qui la protègent. Le fichier
`.env` (dans `docker/partitions`) est bien sauvegardé : ses mots de passe internes servent en cas de
réinstallation.

## Étape 9 — Le scanner réseau

Le scanner (ou le copieur) peut déposer ses PDF directement dans `À importer/` : ils sont importés
tout seuls, en moins d'une minute.

### 9a. Un compte pour le scanner

1. **Panneau de configuration**, puis **Services de fichiers**, onglet **SMB** : la case **Activer
   le service SMB** doit être cochée (c'est le partage de fichiers de Windows, qu'utilisent les
   scanners).
2. **Panneau de configuration**, puis **Utilisateur et groupe**, onglet **Utilisateur**, puis
   **Créer** : nom `scanner`, un mot de passe, puis **Suivant**.
3. Groupes : laissez **users** seulement. **Suivant**.
4. Permissions des dossiers partagés : cochez **Lecture seule** pour le dossier partagé de la
   bibliothèque (par exemple `musique`) et **Pas d'accès** pour les autres. Passez les écrans
   suivants (**Suivant**), puis **Terminé**.

### 9b. Le droit d'écrire dans « À importer » seulement

1. Dans **File Station**, ouvrez le dossier de la bibliothèque, clic droit sur `À importer`, puis
   **Propriétés**, onglet **Permission**, puis **Créer**.
2. **Utilisateur ou groupe** : `scanner`. **Type** : Autoriser. **S'applique à** : Ce dossier, les
   sous-dossiers et les fichiers. Cochez **Lecture** et **Écriture** (toutes les cases de ces deux
   parties).
3. **Terminé**, puis **Enregistrer**.

### 9c. Régler le scanner

Dans l'interface web du scanner (ouverte depuis l'ordinateur, plus pratique que son écran pour taper
« À »), créez une destination **Numériser vers un dossier réseau** (« Scan to Network Folder »,
« SMB ») :

- **Hôte** : `<IP du NAS>` ;
- **Chemin** : le dossier partagé, puis le chemin jusqu'à `À importer`, par exemple
  `\\<IP du NAS>\musique\Partitions\À importer` (copiez-collez le « À ») ;
- **Utilisateur** : `scanner`, et son mot de passe ;
- **Format** : PDF, plusieurs pages dans un seul fichier ; **300 ppp** ; gris ou noir et blanc.

Faites un essai : la page apparaît dans **Import** de l'appli, puis passe « À vérifier ».

Écrivez directement dans `À importer`, pas dans un sous-dossier : le nom d'un sous-dossier est proposé
comme titre de l'œuvre (pratique quand on copie à la main un dossier `Sous le ciel de Paris`, gênant
pour un dossier `Scanner`).

## Étape 10 — Vérifier que tout va bien

Dans l'appli : **Réglages**, puis **État du serveur** (ou directement `http://<IP du NAS>:8050/etat/`).

Ce que montre la page dépend de l'heure : chaque jour, la sauvegarde de la base se fait à 8 h 45, la
vérification de la bibliothèque (et l'index CSV) à 13 h, le nettoyage des fichiers techniques à
13 h 30. Une tâche dont l'heure est passée se fait dans les minutes qui suivent l'installation ; celle
dont l'heure n'est pas encore venue attend son heure. La liste **Chaque jour**, sous **Tâches automatiques**,
le rappelle.

Chaque ligne en ordre porte un point vert ; touchez une ligne pour voir le détail.

- **Tâches automatiques** : « En marche ». « Arrêté » pendant les deux premières minutes : attendez, puis
  rechargez la page.
- **Sauvegarde** : la date de la dernière, avec un point vert (et « faite aujourd'hui » dans la liste
  **Chaque jour**). Si vous installez **avant 8 h 45**, la ligne dit « Aucune » et le bandeau du haut est
  orange : « Aucune sauvegarde récente de la base. » C'est normal : cliquez sur **Sauvegarder maintenant**
  (sous la ligne), attendez une minute, puis rechargez la page.
- **Bibliothèque** : « Pas encore faite » tant que 13 h n'est pas passé : c'est normal. Après 13 h, le point
  vert arrive quelques minutes après l'installation. Pour ne pas attendre : **Vérifier maintenant**, sous la
  ligne, puis rechargez la page quelques minutes plus tard.
- **Place sur le NAS** : la place libre, avec un point vert. « Presque plein » : libérez de la place avant d'importer.
- Le bandeau du haut est **vert** : « Tout va bien. » (orange avant la première sauvegarde, voir
  plus haut).

Ce qui n'a pas pu se faire à l'heure (NAS éteint) se fait dès le démarrage du NAS.

L'étape suivante, installer l'appli sur les tablettes, se fait depuis l'appli web : menu
**Tablettes**, puis **Installer l'appli** : un QR code à scanner avec la tablette ou le téléphone. Puis
**Ajouter** pour relier l'appareil au NAS. Avec l'accès depuis l'extérieur
(étape 7), les deux marchent aussi hors de la maison.

## Étape 11 — Essai sur appareils réels

C'est la seule vérification qui vous est demandée. Tout le reste est essayé automatiquement à chaque
version : un essai de bout en bout fait tourner la vraie appli contre un vrai serveur (import,
appairage, lecture, pédale, annotations hors ligne, setlist, restauration d'une sauvegarde du NAS,
seconde tablette, garde-fou, mode scène, déconnexion puis nouvelle liaison). Mais une machine
d'essai n'a ni vraie pédale, ni vrai stylet, ni écran e-ink, ni batterie : ces points-là se vérifient
à la main, une fois, avec les vrais appareils. Cochez-les dans l'ordre (une soirée de répétition
suffit pour les points 13 à 15).

**À la maison, en Wi-Fi**

1. **Installer l'appli** sur chaque tablette (aide de l'appli : « Relier une tablette », partie 1).
   Elle s'installe sans message d'erreur.
2. **Relier** chaque tablette (**Tablettes**, puis **Ajouter** sur l'ordinateur) : une fois avec le QR code sur la tablette classique, une fois en tapant l'adresse et le
   code du cadre « À la maison » sur la liseuse. Si vous avez un téléphone Android, coupez son Wi-Fi et
   reliez-le en 4G avec le QR code : c'est l'essai de l'accès depuis l'extérieur.
3. Au premier lancement, à l'étape **Synchroniser aussi en arrière-plan ?**, touchez **Autoriser en
   arrière-plan** et acceptez. Puis dans les **Paramètres** d'Android : **Applications**,
   **Partitions**, **Batterie**, choisissez **Non restreinte** (le nom varie un peu selon la marque).
4. **Première synchronisation de toute la bibliothèque** (environ 1 Go) : elle va jusqu'au bout sans
   bloquer la tablette (on peut lire pendant ce temps) ; notez combien de temps elle prend. Sur
   l'ordinateur, la page **Tablettes** montre ensuite « dernière synchronisation réussie » pour
   chacune.
5. Sur la liseuse : **Réglages**, **Affichage**, **Liseuse à encre électronique (e-ink)** est
   choisi ; les changements d'écran se font d'un coup, sans animation ni clignotement inutile.

**La pédale et le stylet**

6. **Pédale Bluetooth** : associez-la dans les réglages Bluetooth d'Android, puis dans l'appli
   **Réglages**, **Tourne-page** (aide de l'appli : « Utiliser une pédale tourne-page »). Chaque appui
   tourne exactement une page (jamais deux) ; le premier appui marche aussi juste après avoir touché
   l'écran, et après 10 minutes sans s'en servir. Éteignez puis rallumez la pédale :
   elle se reconnecte seule et l'indicateur « Pédale déconnectée » disparaît.
7. **Boutons de page de la liseuse** (s'il y en a) : ils s'apprennent comme une pédale et tournent les
   pages.
8. **Stylet** : ouvrez une partie, **Annoter**, écrivez. Le trait suit la pointe sans retard visible
   (sur la liseuse Boox aussi). Activez ensuite **Stylet seulement** (**Réglages**, **Annotations**), conseillé
   dès qu'on a un stylet : le stylet écrit, le doigt tourne les pages, et la paume posée sur l'écran ne laisse
   aucune trace.
   **Sur un téléphone**, au doigt : écrivez dix petits signes, dont deux ou trois en partant du bord de
   l'écran. Tous s'affichent (un trait pris par le geste « retour » s'écrit au second essai).
9. **Gomme du stylet** (si le stylet en a une) : retourner le stylet efface.
10. **Rémanence** sur la liseuse : tournez 20 pages. Les traces de la page précédente disparaissent au
    nettoyage (un bref clignement toutes les 5 pages) ; si elles gênent, réglez **Nettoyage de
    l'écran** dans **Réglages**, **Affichage**.

**Sans le NAS**

11. **NAS éteint** (après 20 h, ou Wi-Fi coupé sur la tablette) : ouvrez une partie, tournez les pages,
    annotez, créez une setlist. Tout marche ; la bibliothèque dit seulement « NAS éteint ou hors de
    portée ».
12. Le lendemain, NAS rallumé, ouvrez l'appli : les annotations de la veille arrivent sur le NAS (page
    **Tablettes**, colonne des annotations reçues) et sur l'autre tablette.

**En répétition (ou une soirée d'essai)**

13. **Deux heures en mode scène** sur une setlist : l'écran ne s'éteint jamais, aucune fenêtre ni
    notification ne s'affiche, la pédale tourne les pages du premier au dernier morceau, le geste
    « retour » ne fait pas sortir de la scène. Sortie : appui de 2 secondes sur « Quitter la scène ».
14. **Batterie** après ces deux heures (écran allumé tout du long) : notez le pourcentage perdu, pour
    savoir s'il faut brancher la tablette pendant un long concert.
15. Pendant la scène, aucun téléchargement ni synchronisation ne démarre (le NAS peut rester allumé) ;
    elle se fait après la sortie de scène.

**Mises à jour et autres appareils**

16. **Mise à jour de l'appli** : après la fusion d'une nouvelle version dans `main`, la tablette
    affiche dans la bibliothèque « Mise à jour disponible » ; elle s'installe par-dessus, sans
    désinstaller, et **les annotations sont toujours là**.
17. **Livret sur l'iPad** : sur la page d'une setlist, **Livret de** et votre nom ; le PDF s'ouvre dans
    l'iPad et se lit sans réseau (mode avion).
18. **Lecteur web sur l'iPad** : ouvrez une partie depuis le site, tournez les pages au doigt et à la
    pédale (si elle est associée à l'iPad).
19. **Tablette déconnectée** : sur l'ordinateur, **Tablettes**, **Déconnecter** une tablette. Elle
    garde toutes ses partitions et annotations ; reliez-la de nouveau avec un nouveau code : rien n'a
    disparu, et ce qui avait été annoté entre-temps arrive sur le NAS.
20. **Restauration d'une sauvegarde** (facultatif, si vous voulez la voir une fois) : suivez « Restaurer
    une sauvegarde de la base » plus bas, puis synchronisez les tablettes : rien n'est perdu sur
    elles.

Si un point ne marche pas, notez ce que vous avez fait et ce que vous avez vu (une photo de l'écran
aide beaucoup), et transmettez-le à Claude.

---

## Et maintenant ? Lisez le guide

L'installation est finie. Pour la suite, ouvrez le [guide d'utilisation](guide-utilisation.md) : les
premiers pas (comptes, formations, pupitres), l'import des partitions, les setlists, la
tablette (pédale, annotations, mode scène), l'iPad, Claude, les sauvegardes et des conseils pour
choisir le matériel. Gardez-le sous la main : chaque partie renvoie à l'aide détaillée.

---

## En cas de souci

- **Compte rendu de l'installation** : `docker/partitions/installation.log` dans File Station.
- **Journal d'un conteneur** : **Container Manager**, puis **Conteneur**, puis `partitions-worker`
  (ou `partitions-app`), puis **Détails**, onglet **Journal**. On y arrive aussi par **Projet**, puis
  `partitions`, qui montre les deux.
- **Redémarrer Partitions** : **Container Manager**, puis **Projet** : sélectionnez `partitions`, puis
  **Action**, puis **Redémarrer** (ou **Démarrer**, s'il est arrêté). L'appli revient en deux minutes
  environ, rien ne se perd.
- **`partitions` n'est pas dans l'onglet Projet**, alors que l'appli marche : les conteneurs ont été
  démarrés par une commande et non par Container Manager. Créez le projet comme à l'étape 5d.
- **« already in use »** dans `installation.log` ou `restauration.log`, à propos de `partitions-app` ou de
  `partitions-worker` : le projet a sans doute été créé sous un autre nom que `partitions`. Voir « Si
  quelque chose ne va pas », à la fin de l'étape 5d.
- **« Les tâches automatiques ne répondent plus »** (ou **« Les tâches automatiques n'ont pas encore
  démarré »**) sur la page État : le worker redémarre peut-être après une mise à jour. Attendez deux
  minutes, puis rechargez la page. Sinon, redémarrez Partitions (ci-dessus).
- **« Le serveur s'est arrêté brutalement »** sur la page État : le worker a été coupé sans qu'on
  le lui demande (le plus souvent un fichier trop gros pour sa mémoire, ou abîmé ; parfois une coupure
  de courant). Il a redémarré tout seul. La tâche coupée est réessayée plus tard (les autres continuent
  en attendant), puis passe « en erreur » si cela recommence ; s'il s'agit d'un import, supprimez-le
  et envoyez une version plus légère (un scan à 300 ppp). Un fichier déposé dans `À importer` qui l'a
  fait tomber est mis de côté dans `À importer/_erreurs`, avec une note.
- **Un fichier « introuvable » ou « modifié »** sur la page État : un fichier de `Bibliothèque/` a
  été déplacé, renommé ou abîmé. Un fichier simplement déplacé dans la bibliothèque est retrouvé tout
  seul à la vérification suivante (bouton **Vérifier maintenant**). Un fichier abîmé se remplace par
  son original, toujours intact dans `Originaux/`.
- **Place insuffisante** : libérez de la place sur le volume (la page État dit combien il reste).
- **Un téléphone se relie à la maison, mais pas en 4G** : ouvrez `https://partitions.<votre domaine>` dans
  son navigateur, Wi-Fi coupé. Si la page ne s'ouvre pas, reprenez l'étape 7. Si elle s'ouvre, mais que
  la page « Ajouter une tablette ou un téléphone » dit que l'appareil doit être à la maison, l'adresse
  manque dans `--adresses` : ajoutez-la (étape 5f). Sinon, c'est l'appli qui dit quoi corriger :
  - « Une tablette se relie au NAS seulement depuis la maison » : c'est une ancienne version de l'appli.
    Installez la dernière par-dessus (page **Tablettes**, puis **Installer l'appli**).
  - « Ce code long ne marche qu'avec l'adresse du NAS en https:// » : le proxy inversé ne dit pas à
    Partitions que la demande est en HTTPS. À l'étape 7, dans **En-tête personnalisé**, ajoutez
    `X-Forwarded-Proto` avec la valeur `https`, puis enregistrez.

### Mot de passe oublié

Un administrateur peut le réinitialiser : nom en haut à droite, puis **Comptes**, puis
**Réinitialiser le mot de passe**. Si aucun administrateur ne peut se connecter :

1. **Panneau de configuration**, puis **Planificateur de tâches**, puis **Créer**, puis **Tâche
   planifiée**, puis **Script défini par l'utilisateur**.
2. Onglet **Général** : tâche `Partitions – mot de passe`, utilisateur `root`, décochez **Activé**.
3. Onglet **Paramètres de tâche** (remplacez `<identifiant>`) :

   ```bash
   cd /volume1/docker/partitions && docker compose exec -T app python manage.py reinitialiser_mot_de_passe "<identifiant>" > mot-de-passe.log 2>&1
   ```

4. **OK**, sélectionnez la tâche, **Exécuter**. Le mot de passe provisoire est dans
   `docker/partitions/mot-de-passe.log` (File Station). Connectez-vous avec, choisissez-en un nouveau,
   puis supprimez le fichier `mot-de-passe.log` et la tâche.

**Plus personne n'est administrateur**, ou le compte de l'administrateur est désactivé ? Faites la même chose
en ajoutant ` --administrateur` juste après l'identifiant : le compte redevient administrateur et actif, avec un
mot de passe provisoire.

### Restaurer une sauvegarde de la base

À faire seulement si la base a un vrai problème (erreur de manipulation importante, base abîmée).
Les fichiers PDF ne sont jamais touchés par une restauration, et **rien n'est effacé sur les
tablettes** : leurs annotations reviennent toutes seules à la synchronisation suivante.
Ce qui a été changé sur une tablette depuis la sauvegarde (setlists, rotations et rognages de pages)
repart aussi vers le NAS tout seul. Si la même setlist a été changée des deux côtés (sur une tablette
avant la restauration, et sur le site après), le changement le plus récent l'emporte et l'autre
version est gardée à côté, sous le nom « <titre> (version de Tablette de …) » : supprimez-la si vous
n'en avez pas besoin. L'ordre dans lequel les tablettes se synchronisent n'a pas d'importance. Une setlist marquée « À confirmer » est revenue par la tablette de quelqu'un d'autre : la
synchronisation de la tablette de son auteur la confirme, ou le bouton **Confirmer la setlist** de sa page.

1. Dans l'appli : **Réglages**, puis **Sauvegardes**.
2. Sur la ligne de la sauvegarde voulue, **Restaurer…** : la fenêtre donne la commande exacte et les
   étapes du Planificateur de tâches (tâche `root`, désactivée, exécutée une fois). Cette commande
   arrête le projet `partitions`, restaure la base, puis le redémarre : rien à faire dans Container
   Manager.
3. Le compte rendu est dans `docker/partitions/restauration.log` : il doit contenir « RESTAURATION
   TERMINÉE » (suivi des lignes du redémarrage des conteneurs). La base d'avant a d'abord été
   sauvegardée : on peut revenir en arrière de la même façon.
4. Ouvrez **Réglages**, **Comptes** : chacun a retrouvé le rôle et les groupes visibles qu'il avait le jour de
   la sauvegarde. Corrigez au besoin, puis **Les comptes sont vérifiés**.

**Si `restauration.log` dit que la base actuelle est abîmée** (« La base actuelle n'a pas pu être
sauvegardée … Rien n'a été changé »), c'est souvent la raison même de la restauration. Le compte rendu
donne alors, sur une ligne à part, une nouvelle commande : la même, avec ` --forcer` juste après le nom
du fichier, à l'intérieur des accolades, par exemple :

```bash
cd /volume1/docker/partitions && { docker compose stop app worker && docker compose run --rm --no-deps worker python manage.py restaurer_sauvegarde "partitions_base_AAAA-MM-JJ_HHhMMmSS.sqlite3" --forcer ; docker compose up -d ; } > restauration.log 2>&1
```

1. Copiez cette ligne depuis `restauration.log` (avec le vrai nom du fichier).
2. Planificateur de tâches : sélectionnez la tâche de restauration, **Modifier**, onglet **Paramètres
   de tâche** : effacez l'ancienne commande, collez la nouvelle **en entier**, puis **OK**.
3. **Exécuter**, puis relisez `restauration.log` : il doit contenir « RESTAURATION TERMINÉE ».

N'ajoutez pas `--forcer` vous-même au bout de l'ancienne ligne : après `2>&1`, c'est une erreur de
syntaxe, la tâche échoue sans rien écrire dans `restauration.log`. La base abîmée n'est pas perdue :
elle est d'abord copiée telle quelle dans `docker/partitions/donnees/base-abimee_….sqlite3` (le compte
rendu donne le nom).

### Après une panne de disque

La base (le dossier `donnees`) n'est pas dans Hyper Backup (étape 8) : après une panne, on remet
d'abord les fichiers, puis on remet la base à partir de sa dernière sauvegarde. Tant que ce n'est pas
fait, **ne créez pas encore le projet** dans Container Manager (le créer démarre l'appli) et **ne créez
pas de compte** : l'appli partirait d'une base vide.

1. **Notez le jour et l'heure de la panne** (même approximatifs) : ils servent à l'étape 4.
2. Réparez le volume (**Gestionnaire de stockage**) ; si le volume a été recréé, réinstallez
   **Container Manager** et **Hyper Backup** depuis le **Centre de paquets**. Puis restaurez les
   fichiers avec **Hyper Backup** : sélectionnez votre tâche de sauvegarde, puis **Restaurer**, puis
   **Données**. Choisissez la version la plus récente, cochez le dossier de la bibliothèque (par
   exemple `musique`, puis `Partitions`) et `docker`, puis `partitions`, puis **Suivant** et
   **Appliquer**. Attendez la fin.
3. Réinstallez Partitions **sans démarrer les conteneurs** :
   1. **Panneau de configuration**, puis **Planificateur de tâches**. Si la tâche
      `Partitions – installation` a disparu avec la panne, recréez-la comme à l'étape 5a.
   2. Sélectionnez-la, puis **Modifier**, onglet **Paramètres de tâche**. La commande doit contenir
      ` --appliquer`, et ne rien démarrer : si elle a servi à changer un réglage (étape 5f),
      **effacez** ` && docker compose up -d` (gardez ` --appliquer`). Elle devient (avec votre dossier,
      votre domaine, l'IP du NAS et, s'il y en a, les volumes ajoutés à l'étape 5a) :

      ```bash
      mkdir -p /volume1/docker/partitions && cd /volume1/docker/partitions && { docker run --rm --pull always -v /volume1/docker/partitions:/installation -v /volume1:/hote/volume1:ro ghcr.io/mathiaspayet/partitions:latest preparer-installation --bibliotheque "/volume1/musique/Partitions" --partages "/volume1/musique" --adresses "https://partitions.<votre domaine>,http://<IP du NAS>:8050" --appliquer ; } > installation.log 2>&1
      ```

   3. **OK**, puis **Exécuter**. Après une minute, `docker/partitions/installation.log` ne doit pas
      contenir « ERREUR » ; il rappelle de restaurer une sauvegarde avant de créer le projet. La tâche
      garde le fichier `.env` restauré à l'étape 2 (les mots de passe internes).
4. Choisissez la sauvegarde de la base : dans **File Station**, ouvrez `docker`, puis `partitions`,
   puis `sauvegardes`. Prenez le fichier `.sqlite3` **le plus récent daté d'avant la panne** (la date
   et l'heure sont dans son nom : `partitions_base_AAAA-MM-JJ_HHhMMmSS.sqlite3`). Si des fichiers sont
   datés d'après la panne (les conteneurs ont déjà redémarré), ignorez-les.
5. Restaurez-la : créez une tâche `Partitions – restauration` comme pour le mot de passe (utilisateur
   `root`, **Activé** décoché), avec cette commande, où vous remplacez le nom du fichier par celui de
   l'étape 4 :

   ```bash
   cd /volume1/docker/partitions && { docker compose stop app worker && docker compose run --rm --no-deps worker python manage.py restaurer_sauvegarde "partitions_base_AAAA-MM-JJ_HHhMMmSS.sqlite3" ; docker compose up -d ; } > restauration.log 2>&1
   ```

   **OK**, puis **Exécuter**. Après deux minutes, `docker/partitions/restauration.log` doit contenir
   « RESTAURATION TERMINÉE » (les lignes suivantes sont celles du démarrage des conteneurs : c'est
   cette commande qui les démarre, sur la base restaurée). S'il dit que la base actuelle est abîmée,
   voir « Restaurer une sauvegarde de la base » ci-dessus.
6. Connectez-vous avec votre compte habituel : œuvres, setlists et réglages sont revenus.
7. **Maintenant seulement**, retrouvez le projet : **Container Manager**, puis **Projet**. Si `partitions`
   n'y est plus (il a disparu avec la panne), recréez-le comme à l'étape 5d. Il reprend les conteneurs
   que la restauration vient de démarrer, avec la base restaurée. S'il y est encore, mais arrêté ou en
   erreur : **Action**, puis **Construire**.

Les tablettes n'ont rien à faire : à leur synchronisation suivante, elles renvoient d'elles-mêmes ce
que la sauvegarde n'avait pas encore (annotations, changements de la veille), sans rien effacer. Une
tablette rend aussi les annotations de l'autre compte qu'elle était seule à avoir (par exemple une
annotation faite sur le lecteur web après la sauvegarde) : elles reviennent au nom de leur auteur, et
l'**Historique** le note.

Si les conteneurs ont démarré avant la restauration (projet créé trop tôt, étape 3 faite avec
` && docker compose up -d`, ou NAS redémarré entre-temps), rien n'est perdu : l'appli voit que sa base
est vide alors que des sauvegardes ont du contenu. Elle ne sauvegarde pas cette base vide et garde
l'ancien `index-bibliotheque.csv`. Reprenez simplement à l'étape 4.

## Les mises à jour

Rien à faire. Quand une pull request est fusionnée dans `main` (comme à l'étape 2a), GitHub teste la
nouvelle version (dont une installation complète sur un « faux NAS »), construit l'appli Android
signée avec votre clé, l'essaie sur un émulateur, publie l'image, et le **Watchtower partagé** du NAS
l'installe en 5 minutes environ. Si un test échoue (croix rouge dans l'onglet **Actions**), rien n'est
publié : le NAS et les tablettes gardent la version d'avant ; relancez ou transmettez à Claude comme
à l'étape 2a. C'est le même Watchtower que pour vos autres applis (celui de la gestion locative) : les
deux conteneurs du projet `partitions` portent son étiquette, et restent dans le projet après une mise à
jour. **Ne créez jamais un second Watchtower** : deux Watchtower se disputeraient les mêmes conteneurs.

Pendant une mise à jour, le worker ne prend plus de nouvelle tâche ; une tâche interrompue reprend
toute seule au redémarrage, rien ne se perd. Les tablettes téléchargent la nouvelle version de l'appli
Android à leur synchronisation suivante et l'annoncent par un bandeau discret dans l'écran
Bibliothèque, jamais en mode scène.

GitHub ne refait que les tests dont les fichiers ont changé : une fusion déjà testée est publiée en une
dizaine de minutes, au lieu de quarante. Pour tout refaire quand même : onglet **Actions**, **CI**, puis
**Run workflow**.

Quand seule la documentation change (ce guide, par exemple), GitHub ne fait qu'un contrôle d'une minute
et ne publie rien : ni le NAS ni les tablettes ne se mettent à jour, puisque l'appli est la même.

Le numéro de version, en bas de chaque page de l'appli, correspond au début du numéro du dernier commit
de `main` qui a changé l'appli.
