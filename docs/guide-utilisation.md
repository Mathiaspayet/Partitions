# Guide d'utilisation de Partitions

Ce guide est fait pour vous deux, musiciens : il explique comment ranger vos partitions, préparer un
concert et jouer sur la tablette, du premier import jusqu'à la scène. Il se lit une fois en entier,
puis se garde sous la main : chaque partie renvoie à une page d'aide plus détaillée.

L'installation sur le NAS est décrite à part, dans [`installation-nas.md`](installation-nas.md) :
ce guide commence quand elle est finie.

Quelques conventions :

- Les libellés des boutons, des menus et des réglages sont écrits en **gras**, exactement comme vous
  les verrez à l'écran. Les textes entre « guillemets » sont des messages affichés par Partitions.
- « Le site » désigne Partitions ouvert dans un navigateur (ordinateur, iPad, téléphone). « L'appli »
  désigne l'appli Android installée sur les tablettes.
- Dans les exemples, les comptes s'appellent Sacha et Camille. Remplacez par vos prénoms.
- L'aide est aussi dans l'appli et sur le site : sur le site, l'icône **?** en haut de chaque page
  ouvre l'aide de cette page ; dans l'appli, touchez **Plus**, puis **Aide**. Les mêmes
  pages sont dans le dossier [`aide/`](../aide/) du projet.

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Premiers pas après l'installation](#2-premiers-pas-après-linstallation)
3. [Ajouter des partitions](#3-ajouter-des-partitions)
4. [Les setlists](#4-les-setlists)
5. [La tablette](#5-la-tablette)
6. [L'iPad](#6-lipad)
7. [Claude](#7-claude)
8. [Sauvegardes, NAS éteint la nuit, et que faire si…](#8-sauvegardes-nas-éteint-la-nuit-et-que-faire-si)
9. [Conseils de matériel](#9-conseils-de-matériel)
10. [Ce qui reste à essayer sur les vrais appareils](#10-ce-qui-reste-à-essayer-sur-les-vrais-appareils)

---

## 1. Vue d'ensemble

Partitions, c'est quatre morceaux qui travaillent ensemble.

**Le NAS, la maison des partitions.** Il garde la bibliothèque : tous vos PDF, rangés dans un dossier
du NAS que vous pouvez ouvrir avec File Station, même sans l'appli. Il fait aussi tourner le **site**,
qui sert à tout organiser : importer, vérifier, créer les formations et les setlists, suivre les
tablettes. Le site s'ouvre à la maison à l'adresse `http://<IP du NAS>:8050`, et de partout à
l'adresse `https://partitions.<votre domaine>` (installation, étape 7). Son menu principal :
**Bibliothèque**, **Import**, **Formations**, **Setlists**, **Tablettes**, **Réglages**. Sur un téléphone, une barre en bas de
l'écran : **Accueil**, **Formations**, **Setlists**, **Morceaux**, et **Plus** pour le reste.

**Les tablettes Android, pour jouer.** L'appli copie sur chaque tablette tout ce qu'il vous faut :
vos parties, celles des setlists à venir, vos annotations. Elle lit, tourne les pages et annote
**sans réseau**. Elle marche sur une tablette classique comme sur une liseuse à encre électronique
(e-ink).

**L'iPad (ou un ordinateur), pour dépanner.** Il n'y a pas d'appli pour iPad : on y lit les
partitions dans le navigateur (le « lecteur web »), quand le NAS est joignable, ou dans un livret PDF
téléchargé à l'avance pour jouer sans réseau.

**Claude, pour gagner du temps.** Branché sur Partitions par un connecteur, Claude peut vérifier vos
imports, préparer une setlist ou dire ce qui vous manque, quand vous le lui demandez.

### Ce qui marche sans réseau

Le NAS est **éteint de 20 h à 8 h**, et une salle de concert n'a pas toujours de Wi-Fi. C'est prévu.

| Sur la tablette, sans réseau ni NAS | Il faut le NAS allumé et joignable |
| --- | --- |
| Ouvrir une partition, tourner les pages (doigt ou pédale) | Importer et vérifier des partitions sur le site |
| Annoter au stylet ou au doigt | Synchroniser les tablettes |
| Jouer une setlist d'un bout à l'autre, en mode scène | Le lecteur web sur l'iPad |
| Créer ou modifier une setlist | Fabriquer un livret PDF |
| Scanner ou recevoir une nouvelle partition, et la lire tout de suite | Demander quelque chose à Claude |

Tout ce que vous faites hors ligne sur la tablette part au NAS à la synchronisation suivante, quand
elle retrouve le Wi-Fi et que le NAS est allumé.

### Ce qui ne se perd jamais

- **Le fichier que vous donnez n'est jamais modifié.** Chaque fichier reçu est gardé tel quel dans le
  dossier **Originaux** du NAS, même si vous écartez l'import ensuite. Les PDF de la bibliothèque sont
  des copies exactes des pages, sans perte de qualité.
- **Vos annotations ne sont jamais écrites dans le PDF.** Chaque trait, texte ou symbole est
  enregistré à part. Les rotations, les rognages et les ordres de lecture aussi.
- **Rien ne s'efface tout seul.** « Supprimer » met à la corbeille ; seule une personne peut la vider,
  et même alors le PDF reste rangé dans le dossier **Corbeille** du NAS, et le fichier d'origine dans
  **Originaux**.
- **Rien ne se perd à la synchronisation.** Si vous annotez la même page sur deux tablettes, les deux
  annotations sont gardées. Si vous modifiez tous les deux la même setlist, l'une des deux versions
  devient une copie, par exemple « Concert de Noël (version de Liseuse de Camille) » : vous choisissez
  ensuite laquelle garder.
- **Une tablette ne perd rien** quand on la déconnecte, qu'on la relie de nouveau ou qu'on restaure
  une sauvegarde du NAS : ce qu'elle n'avait pas encore envoyé repart au NAS.
- **Vos partitions restent lisibles sans l'appli** : dans le dossier du NAS, sous **Bibliothèque**,
  un dossier par morceau (« Titre (Compositeur) ») et un PDF par partie. Le fichier
  `index-bibliotheque.csv`, refait chaque jour, en donne la liste complète (il s'ouvre dans un
  tableur).

---

## 2. Premiers pas après l'installation

Le premier compte a été créé pendant l'installation (étape 6). Il reste cinq étapes ; l'aide du site
(**Bien démarrer**) les résume aussi.

### 2.1 Les comptes

Chacun a son compte : ses parties, ses annotations, ses réglages et ses tablettes. Il y a deux rôles :

| | Administrateur | Utilisateur |
| --- | --- | --- |
| Voit | tout, sauf les annotations de qui ne partage pas avec lui | les groupes cochés pour lui, et ce qu'il ajoute |
| Ajoute partitions, formations, setlists | oui | oui |
| Supprime, remplace un PDF | tout | ce qu'il a ajouté |
| Comptes, réglages, sauvegardes, Claude, vider la corbeille | oui | non |

1. Sur le site, cliquez sur **Réglages**, puis sur **Comptes**, puis sur **Ajouter un utilisateur**.
2. Remplissez **Identifiant**, **Nom affiché** (le prénom montré sur les tablettes), **Couleur** (celle de ses
   annotations) et **Mot de passe provisoire**, choisissez son **Rôle**, cochez ses **Groupes visibles** et, s'il y a
   lieu, les personnes avec qui il **Partage ses annotations**.
3. Cliquez sur **Créer le compte**.
4. Donnez l'identifiant et le mot de passe provisoire à la personne : elle en choisira un nouveau à sa première
   connexion, puis choisira son instrument en ouvrant le groupe.

Pour changer ses droits plus tard : touchez son nom dans la page **Comptes**. Vous pouvez
aussi partir d'une formation, avec **Qui voit cette formation ?**. Si ce changement enlève un morceau d'une setlist à
venir, à cette personne ou à une autre, la page dit d'abord laquelle, quel morceau et pour qui (« Marche du soir » ne sera
plus visible pour Dominique et Sacha) ; rien ne change avant votre accord. Pour que tout le monde garde ce morceau,
annulez, puis mettez-le au répertoire d'une formation que ces personnes voient. Le groupe retiré quitte le site et ses tablettes à la synchronisation
suivante, sauf les morceaux qui sont aussi au répertoire d'un autre groupe qu'elle voit ; ses annotations sont gardées et reviennent si vous le lui rendez. **Désactiver le compte** l'empêche de se connecter sans rien effacer ; faites
d'abord synchroniser sa tablette. 12 comptes actifs au plus.

**Partage des annotations** : sans case cochée, un nouveau compte ne partage les siennes avec personne. Deux comptes cochés ensemble
voient les annotations, les favoris et les choix de partie l'un de l'autre.

**Mode jeu** : un utilisateur a un site plus court (prochaine setlist, formations, morceaux, **Mon compte**). Un
administrateur y passe avec le bouton **Mode jeu**, en haut de la page (sur un téléphone, dans
**Plus**), et revient avec **Administration** ; chaque appareil garde son choix. La fiche d'un morceau y montre seulement ce
que vous jouez ; le reste est replié sous **Modifier ce morceau**. Sur un iPad, ajoutez Partitions à l'écran d'accueil depuis Safari (voir
[Sur iPad, iPhone ou ordinateur](../aide/ipad.md)).

Pour changer votre nom ou votre couleur : **Réglages**, **Mon profil**, puis **Enregistrer**.
Pour changer votre mot de passe : **Réglages**, **Mot de passe** (en mode jeu : **Mon compte**).

### 2.2 Les formations

Une **formation**, c'est un groupe où vous jouez : l'harmonie, le big band, le groupe pop…

1. Cliquez sur **Formations**, puis sur **Nouvelle formation**.
2. Donnez un **Nom** (« Harmonie municipale »), un **Type de formation** (**Harmonie**,
   **Big band**, **Pop / rock**, **Jazz**…) et une **Couleur**.
3. Cliquez sur **Créer la formation**.

Une formation que vous avez quittée se range avec **Archiver la formation** (en bas de sa page) :
elle sort des listes, sans rien effacer.

### 2.3 Instruments et pupitres

Le **pupitre**, c'est ce que vous jouez dans une formation : « Trompette en Si♭, 2 ». C'est grâce à
lui que Partitions ouvre directement **votre** partie, sur la tablette comme sur le site.

1. Ouvrez la formation, cliquez sur **Gérer la formation**, puis sur **Ajouter un pupitre**.
2. Choisissez **Qui** (un utilisateur n'ajoute que lui-même), l'**Instrument**, la **Transposition** (Si♭, Mi♭,
   Ut…), éventuellement la **Clé**, et le **Pupitre** (« 2 » pour la deuxième trompette, « solo »…).
3. Vous jouez de plusieurs instruments dans cette formation (flûte et piccolo) ? Ajoutez un pupitre
   pour chacun, et cochez **Instrument principal dans cette formation** pour celui que vous jouez le
   plus souvent.
4. Cliquez sur **Ajouter**.

Faites-le pour chacun, dans chaque formation. Sans pupitre, la tablette ne sait pas quelle partie
vous ouvrir. Voir aussi [Formations et pupitres](../aide/formations.md).

### 2.4 Le répertoire

Le répertoire d'une formation, ce sont les morceaux qu'elle joue. Il sert à deux choses : la tablette
copie les morceaux du répertoire, et la page **Il me manque** vous dit pour lesquels vous n'avez pas
encore de partie.

- Depuis la formation : dans **Gérer la formation**, sous **Répertoire**, choisissez un morceau dans **Ajouter un morceau**, un
  **Statut**, puis cliquez sur **Ajouter**.
- Depuis la fiche d'un morceau (**Bibliothèque**, puis le titre) : dans **Répertoire des formations**,
  choisissez **Actuel** ou **À travailler** en face de la formation, ou **Retirer du répertoire**. Si quelqu'un ne
  pouvait alors plus voir ce morceau dans une setlist à venir, la page vous le dit avant de le faire ; même chose
  quand vous mettez une formation, un morceau ou une setlist à la corbeille.
- Pendant la vérification d'un import (partie 3), la case **Ajouter au répertoire de** le fait en
  même temps.

**Jouer depuis la formation.** Sa page montre d'abord les morceaux en cours : un bouton par partie, la vôtre
en premier, puis celles des instruments de la même famille (tous les saxophones). **Parties affichées**
permet d'en voir d'autres, et ce choix est retenu pour chaque formation, sur chaque appareil. Un morceau que
vous ne jouez plus : **Archiver** (ici ou sur sa fiche) le range sous les autres, pour vous seulement ;
**Annuler** ou **Remettre en cours** le ramène.

### 2.5 « Ma partie »

Partitions trouve tout seul votre partie d'après votre pupitre. Si ce n'est pas la bonne pour un
morceau :

1. Ouvrez la fiche du morceau sur le site (**Bibliothèque**, puis le titre).
2. Dans **Ma partie**, une ligne par formation (et **Partout**) dit votre partie : « Auto : … » est celle
   que Partitions a trouvée.
3. Prenez-y la bonne partie, ou **Je ne joue pas ce morceau** (on dit « tacet » : la tablette affichera
   une page « Tacet » dans les setlists), ou **Auto** pour revenir au choix de Partitions. Cliquez sur la
   coche.

Sur la tablette, c'est la même chose depuis la fiche du morceau (« ⋮ », puis **Toutes les parties**) : cochez le
rond devant la partie voulue, ou **Je ne joue pas ce morceau**. Le choix suit vos deux appareils.

La page **Il me manque** (bouton en haut de **Bibliothèque**) liste les morceaux de vos répertoires
(actuels et à travailler) et de vos setlists à venir pour lesquels vous n'avez pas de partie : c'est
votre liste de choses à scanner ou à demander au chef.

---

## 3. Ajouter des partitions

Partitions accepte les **PDF** (un morceau ou tout un classeur), les **photos** (JPEG, PNG, et HEIC,
le format des photos d'iPhone) et les scans. Il lit l'en-tête de chaque page, propose un découpage
(quels morceaux, quelles parties, quel instrument), puis **vous** vérifiez avant que rien n'entre dans
la bibliothèque.

### 3.1 Depuis le site : un ou plusieurs fichiers

1. Cliquez sur **Import**, puis sur **Déposer**.
2. Glissez vos fichiers dans la zone **Choisir des fichiers**, ou cliquez (touchez) dessus. L'envoi commence aussitôt.
3. Plusieurs photos d'une même partie ? Cochez **Ces photos forment une seule partition** avant de
   les déposer. Si vous oubliez, le site vous demande « Ces 3 photos forment-elles une seule
   partition ? » : répondez **Oui, une seule partition** ou **Non, des partitions séparées**.
4. Quand le site affiche « Tout est reçu. », cliquez sur **Voir les imports**.

L'analyse prend de quelques secondes à une minute et demie selon le nombre de pages. L'import passe
ensuite dans **À vérifier**.

Bon à savoir : chaque photo devient une page A4 sans perte de qualité. Une photo prise en mode
« 200 Mpx » est trop grande : reprenez-la en 12 ou 50 Mpx. Un PDF protégé contre la copie s'importe
aussi ; seul un PDF qui demande un mot de passe pour s'ouvrir est refusé.

### 3.2 Depuis le site : un dossier qui existe déjà sur le NAS

Vous avez déjà des partitions rangées à votre façon dans un dossier partagé ? Partitions en fait une
**copie**, sans toucher au dossier d'origine.

1. Cliquez sur **Import**, puis sur **Dossier du NAS**.
2. Ouvrez les dossiers jusqu'au bon, ou collez son chemin tel que File Station le montre dans **Aller
   directement à un dossier**, puis cliquez sur **Ouvrir**.
3. Cliquez sur **Importer ce dossier**, puis confirmez avec **Importer**.

Les dossiers partagés visibles ici sont ceux donnés à l'installation. Le dossier de Partitions
lui-même apparaît grisé : ses partitions y sont déjà.

### 3.3 Le dossier « À importer » du NAS

C'est le plus pratique pour un scanner réseau, ou pour copier beaucoup de fichiers depuis
l'ordinateur.

1. Ouvrez le dossier des partitions dans **File Station** (ou depuis l'ordinateur).
2. Copiez vos fichiers dans le dossier **À importer** (les sous-dossiers sont acceptés ; le nom d'un
   sous-dossier sert de titre si l'en-tête de la partition n'en donne pas).
3. Attendez une minute : Partitions les prend tout seul et les range dans **Originaux**.

Un fichier illisible est mis de côté dans **À importer/_erreurs**, avec une petite note qui explique
pourquoi. Un fichier déjà dans la bibliothèque n'est pas importé deux fois.

### 3.4 Scanner avec le téléphone ou la tablette

**Avec le navigateur du téléphone (iPhone ou Android).** Ouvrez le site, puis **Import**, **Déposer**, et touchez la zone de dépôt : le téléphone propose de prendre une photo ou d'en
choisir dans la galerie. Pour plusieurs pages d'une même partie, cochez d'abord **Ces photos forment
une seule partition**. Hors de la maison, il faut l'adresse en `https://`.

**Avec l'appli (tablette ou téléphone Android).** Pas besoin de réseau :

1. Dans l'appli, touchez **Plus**, puis **Partitions reçues**.
2. Touchez **Scanner** : le scanner de documents de Google s'ouvre (cadrage et redressement
   automatiques). Photographiez les pages, puis validez.
3. Ou touchez **Importer des fichiers** pour choisir un PDF ou une photo déjà sur l'appareil.
4. Ou, depuis une autre appli (courriel, WhatsApp, Fichiers…), touchez **Partager** puis
   **Partitions**.

Le bouton **Scanner** n'apparaît que si l'appareil a un appareil photo et les services Google Play
(beaucoup de liseuses n'en ont pas). Un téléphone Android peut servir seulement à scanner : à
l'installation, choisissez alors **Aucune partition** comme partitions gardées.

La partition scannée ou reçue se lit et s'annote **tout de suite**, même sans réseau, et peut déjà
entrer dans une setlist. Elle part au NAS à la prochaine synchronisation, où vous la vérifiez comme
les autres ; vos annotations la suivent sur la partie rangée.

Conseils pour un bon scan : la feuille bien à plat, une lumière franche sans ombre, toute la page dans
le cadre. Pour un scanner réseau, 300 ppp en noir et blanc ou en niveaux de gris suffisent.

### 3.5 Vérifier un import (la reconnaissance et sa correction)

1. Cliquez sur **Import**. Les imports prêts sont dans **À vérifier** ; ceux que Partitions a bien
   reconnus portent la mention **Sûr**. Ouvrez-en un.
2. À gauche, les miniatures des pages ; à droite, les parties proposées. Pour chaque morceau,
   vérifiez **Titre**, **Compositeur** et **Arrangeur**. Pour chaque partie, vérifiez
   **Instrument**, **Transposition** et **Pupitre**.
3. Une coupure mal placée ? Ouvrez la page (clic sur sa miniature) et cliquez sur **Couper avant
   cette page (C)**. Une coupure en trop ? Cliquez sur le bouton « ✂ Coupure entre les pages 4 et 5 ·
   Réunir » placé entre les deux parties, ou ouvrez la première page de la seconde partie et cliquez
   sur **Réunir avec la page précédente (C)**.
   Des feuilles A3 avec deux pages côte à côte ? La case **Couper les pages doubles en deux** est déjà cochée :
   elles seront rangées en pages A4. Décochez-la pour les garder entières. Partitions ne l'a pas vu ? La case est là,
   décochée, pour toute page en largeur : cochez-la. Une feuille dont la musique traverse le milieu reste entière.
4. Une page en trop (page de garde, liste des instruments) ? Cliquez sur **Écarter** sur cette
   partie : ses pages ne seront pas rangées.
5. Le morceau existe déjà dans la bibliothèque ? Partitions le propose (**Déjà dans la
   bibliothèque**). Sinon, **Rattacher à un morceau existant…** (ou **Un autre morceau…**) permet de le choisir.
   Si c'est en fait un autre arrangement, cliquez sur **Créer plutôt un nouveau morceau**.
6. C'est une nouvelle édition d'une partie que vous avez déjà ? Choisissez-la dans **Nouvelle version
   d'une partie existante ?** : l'ancienne reste lisible, avec ses annotations. Si vous venez de ranger la
   même partie depuis un autre fichier, Partitions la propose tout seul ; pour garder les deux, choisissez
   **Non : une partie de plus**.
7. Quand tout est juste, cliquez sur **Valider** : les parties sont rangées dans la bibliothèque en
   quelques secondes, et l'import suivant s'ouvre.

Sur l'ordinateur, la touche **?** affiche les raccourcis clavier ; **Ctrl + Entrée** valide et passe
à l'import suivant.

Quand Partitions est très sûr de lui, **Valider les imports sûrs** range d'un coup tous les imports
qui dépassent le seuil de confiance (réglable dans **Réglages**, **Imports sûrs**). Un import qui
remplacerait une partie existante n'est jamais validé ainsi : il se vérifie toujours à l'œil.

Un import ne vous convient pas ? **Écarter l'import** : rien n'est rangé, l'original reste dans
**Originaux**, et le bouton **Reprendre cet import** permet d'y revenir plus tard.

Détails : [Importer des partitions](../aide/importer.md) et [Vérifier un import](../aide/verifier.md).

### 3.6 Corriger après coup

Sur la fiche d'un morceau, chaque partie a ses boutons :

- **Modifier cette partie** : instrument, pupitre, **Libellé affiché**, et l'**Ordre de lecture** pour
  les reprises (« 1-3, 2, 4 »), puis **Enregistrer la partie** ;
- **Remplacer le PDF** : pour une meilleure version (**Envoyer la nouvelle version**). L'ancienne est
  gardée avec ses annotations, et le bouton **Reprendre mes N annotations de l'ancienne version** les
  recopie sur la nouvelle ;
- **Versions précédentes** : la liste des anciennes versions, avec leur date. **Remettre en premier** redonne sa place à
  l'une d'elles ; l'autre passe dans la liste, rien n'est effacé ;
- **Export annoté** : la partie en PDF avec vos annotations, pour l'imprimer ou l'envoyer ;
- les flèches **Placer avant** et **Placer après** changent l'ordre des parties.

**Modifier la fiche** corrige le titre, le compositeur, la durée, les étiquettes…

**Un morceau rangé au format A3, deux pages par feuille ?** En haut de sa fiche, le bouton **Couper les pages doubles
en deux** traite toutes ses parties d'un coup (quelques dizaines de secondes pour une harmonie entière) ; l'avancement
s'affiche sur la fiche. Les annotations de chacun et l'ordre de lecture suivent, une moitié toute blanche n'est pas gardée
(le résultat dit combien), et les feuilles entières restent dans **Versions précédentes**, d'où l'on peut revenir en arrière. Les tablettes reçoivent
les pages coupées à la synchronisation suivante.

### 3.7 Les partitions reçues

Une partition scannée ou partagée sur une tablette s'appelle une **partition reçue** tant que le NAS
ne l'a pas rangée. Dans l'appli, elle est dans **Plus**, **Partitions reçues**, avec son état : « Pas encore
envoyée au NAS », puis « Envoyée au NAS : elle attend d'être vérifiée sur la page Import du NAS »,
puis « Rangée sur le NAS » ; elle quitte la liste dès que la partition rangée est sur la tablette. Sur
le site, elle apparaît dans **Import**, à vérifier comme les autres.

Si le NAS avait déjà ce fichier (le chef a renvoyé le même PDF), l'appli l'indique : « Déjà dans la
bibliothèque : le NAS avait déjà cette partition. » Vos annotations sur cette copie restent sur la
tablette tant que vous ne la supprimez pas.

### 3.8 La corbeille et l'historique

- Sur le site, rien ne s'efface : **Mettre à la corbeille** (tout le morceau), **Mettre cette partie à la
  corbeille**, **Mettre la setlist à la corbeille**… la placent dans la **Corbeille** (**Réglages**,
  puis **Corbeille** ; en mode jeu, **Mon compte**, puis **Corbeille**). **Restaurer** la remet en place, avec ses parties et ses annotations.
- **Vider la corbeille** n'est jamais fait tout seul : c'est vous qui le décidez. Même alors, les PDF
  restent dans le dossier **Corbeille** du NAS et les fichiers reçus dans **Originaux**.
- L'**Historique** (**Réglages**, puis **Historique**) note chaque changement : qui, quand, depuis où
  (site, tablette, Claude, dossier de dépôt) et ce qui a changé. Les filtres **Qui**, **Depuis** et
  **Chercher** aident à retrouver une modification.

---

## 4. Les setlists

Une **setlist**, c'est la liste des morceaux d'un concert ou d'une répétition, dans l'ordre. Sur la
tablette, elle se joue comme un seul livre : après la dernière page d'un morceau, la page suivante
est le début du morceau suivant, avec **votre** partie.

### 4.1 Créer une setlist (sur le site)

1. Cliquez sur **Setlists**, puis sur **Nouvelle setlist**.
2. Remplissez **Titre**, **Formation**, **Type** (**Concert**, **Répétition** ou **Autre**),
   **Date**, **Heure** et **Lieu**, puis cliquez sur **Créer la setlist**.
3. Sous la liste, écrivez le début d'un titre, choisissez le morceau, puis cliquez sur **Ajouter**.
   Recommencez pour chaque morceau.

Depuis une formation, c'est encore plus court : « ⋮ » à côté d'un morceau, puis **Setlist** (aussi sur sa fiche).
Touchez la setlist, ou **Nouvelle setlist** : il se met à la fin. **Annuler** le retire.

### 4.2 L'ordre, les pauses et les textes

- **L'ordre** : faites glisser chaque ligne par sa poignée, ou utilisez les flèches **Monter** et
  **Descendre**. **Retirer de la setlist** (la croix) enlève une ligne.
- **Une pause** : écrivez « Entracte », puis cliquez sur **Pause**.
- **Un texte** : écrivez « Présentation des musiciens », puis cliquez sur **Texte**.

  Sur la tablette, une pause ou un texte s'affiche en grand, sur une page à part, qu'on passe d'une
  pression sur la pédale.
- **Une note ou un enchaînement** : sur un morceau, cliquez sur **Modifier**, écrivez une **Note**
  (« reprise au signe ») ou cochez **Enchaîner avec le suivant**, puis **Enregistrer**. La tablette
  l'affiche en bas de la dernière page (« → enchaîner »).

La page de la setlist montre, pour chaque morceau, votre partie et sa durée, puis la durée totale et l'état
de chaque tablette. Un encadré prévient s'il manque une partie à l'un de vous deux (« Pas de partie pour
Camille sur 5 morceaux », ou leurs titres s'il y en a trois au plus). Pendant les 7 jours qui
précèdent la date, l'accueil du site le rappelle aussi.

Le même programme revient l'an prochain ? Ouvrez l'ancienne setlist, cliquez sur **Dupliquer**,
donnez le nouveau titre et la nouvelle date, puis **Dupliquer**.

### 4.3 Le livret à imprimer (ou pour l'iPad)

- **Livret de Sacha** (une ligne par compte, sous **À imprimer**) : un seul PDF avec toutes les
  parties de Sacha dans l'ordre, un sommaire cliquable, les pages « Tacet » et « Entracte », et
  l'en-tête « 3/14 · Titre · Partie » en haut de chaque page.
  1. Cliquez sur **Livret de** et votre nom.
  2. Laissez allumé (ou éteignez) **Avec les annotations**.
  3. Cliquez sur **Fabriquer le PDF**, attendez quelques secondes, puis cliquez sur son nom pour le télécharger.
- **Feuille A4** : la liste des morceaux en gros caractères, à poser au sol ou sur le pupitre. Elle
  s'ouvre prête à imprimer, et une copie est rangée sur le NAS dans **Exports/Feuilles**.

Le livret est votre roue de secours : gardez-le sur un téléphone ou sur papier les soirs de concert.
Pour un seul morceau, le bouton **Livret PDF** est sur sa fiche.

### 4.4 Les setlists sur la tablette

Dans l'appli, **Setlists** (à gauche sur une tablette, en bas sur un téléphone), ou la grande carte en
haut de l'accueil, qui montre la prochaine :

- en haut de la setlist, « Prête hors ligne » (tout est sur la tablette) ou « 2 problèmes » (ce qui
  manque est marqué en face de chaque morceau). **Tout télécharger maintenant** récupère ce qui manque,
  si le NAS répond ;
- **Jouer la setlist** ouvre le premier morceau ;
- **Modifier** permet de changer la setlist même sans réseau : **Ajouter un morceau**, **Ajouter une
  pause**, **Ajouter un texte**, **Ajouter une partition reçue**, puis **Enregistrer** ;
- **Nouvelle setlist** (dans la liste des setlists) en crée une.

![La setlist sur la tablette : « Prête hors ligne », les morceaux, une pause, un texte et une partition reçue](images/guide/tablette-setlist.png)

Si vous modifiez tous les deux la même setlist avant qu'elle soit synchronisée, rien n'est perdu :
l'une des deux versions devient une setlist à part, nommée d'après la tablette ou le site d'où elle
vient, par exemple « Concert de Noël (version de Sacha, site web) ». Gardez celle qui vous convient et
mettez l'autre à la corbeille.

Une setlist montre ses morceaux à ceux qui la voient. Sur le site, si vous en retirez un, si vous changez sa
formation ou si vous la jetez, et que quelqu'un perdait ainsi un morceau d'une **autre** setlist à venir, la page vous
le dit d'abord et attend votre accord. Depuis une tablette, le changement se fait sans question :
l'**Historique** du site (administrateur) dit alors ce qui n'est plus visible, et pour qui.

Détails : [Préparer une setlist](../aide/setlists.md).

---

## 5. La tablette

### 5.1 Installer l'appli

À faire une fois par tablette ou téléphone. Quand l'appareil est relié au NAS (5.2), les mises à jour
arrivent toutes seules. Si l'appli est déjà installée mais que l'appareil n'est pas encore relié,
installez d'abord la dernière version par-dessus l'ancienne, de la même façon.

1. Sur l'ordinateur, cliquez sur **Tablettes**, puis sur **Installer l'appli**, et scannez le QR code
   avec l'appareil photo de la tablette ou du téléphone. Il marche à la maison comme ailleurs, sans se
   connecter au site, pendant 30 minutes (rechargez la page pour en avoir un nouveau).
   Sans appareil photo : ouvrez Chrome à l'adresse écrite sous le QR code. À la maison, c'est
   `http://<IP du NAS>:8050/tablettes/installer/`, et la page s'ouvre sans se connecter.
2. Touchez **Télécharger l'appli**, puis ouvrez le fichier téléchargé.
3. Android demande l'autorisation d'installer une appli venue du navigateur : acceptez (selon la
   marque, **Paramètres**, puis **Autoriser cette source**), revenez, puis touchez **Installer**.

### 5.2 Relier la tablette au NAS (appairage)

Relier la tablette, c'est la présenter au NAS une fois pour toutes. Cela marche à la maison comme
ailleurs (autre Wi-Fi, 4G), si l'accès depuis l'extérieur est en place
([`installation-nas.md`](installation-nas.md), étape 7) ; sinon, seulement sur le Wi-Fi de la maison. Un
téléphone Android se relie de la même façon.

1. Sur l'ordinateur, cliquez sur **Tablettes**, puis sur **Ajouter**, puis sur
   **Afficher un code**. La page montre un QR code, valable 10 minutes et une seule fois.
2. Sur la tablette, ouvrez l'appli. L'écran « Bienvenue dans Partitions » s'affiche : touchez
   **Commencer**.
3. À l'étape **Relier la tablette au NAS**, touchez **Scanner le QR code**. Sans appareil photo (beaucoup
   de liseuses), tapez l'adresse et le code affichés à côté du QR code, puis touchez **Relier la
   tablette**. Prenez les deux dans le même cadre, car ils vont ensemble :
   - **Ailleurs qu'à la maison** : l'adresse en `https://` et le code long (16 caractères) ;
   - **À la maison** : l'adresse locale et le code court (8 caractères).

   Le code court ne marche que sur le réseau de la maison, et le code long seulement en `https://` :
   ainsi, personne ne peut intercepter un code sur un Wi-Fi inconnu.
4. Répondez aux étapes suivantes. Chacune se change plus tard dans **Plus**, et
   **Plus tard** permet de passer :
   - **Votre écran** : **Tablette ou téléphone**, ou **Liseuse** ;
   - **Partitions gardées** : **Mes parties** (conseillé) suffit presque toujours. Laissez allumé
     **Parties de l'autre compte** (c'est le réglage de départ) : vous pourrez dépanner l'autre si sa
     tablette tombe en panne ;
   - « Couper les notifications sur scène ? » : touchez **Autoriser « Ne pas déranger »** et activez
     Partitions dans l'écran d'Android qui s'ouvre. C'est maintenant que l'autorisation se donne,
     jamais au moment de monter sur scène ;
   - « Synchroniser quand l'appli est fermée ? » : touchez **Autoriser en arrière-plan** ;
   - « Une pédale tourne-page ? » : **Apprendre ma pédale** (voir 5.7), ou passez.
5. Touchez **Lancer la première synchronisation**. La première copie prend quelques minutes :
   laissez l'appli ouverte, la tablette branchée si possible. À « C'est prêt », touchez **Ouvrir la
   bibliothèque**. Cela marche aussi en 4G ; pour économiser votre forfait, voir 5.3.

Si l'appli répond qu'une tablette se relie « seulement depuis la maison », ou n'accepte qu'un code de
8 caractères, c'est une ancienne version : installez la dernière (5.1), puis affichez un nouveau code.

![L'étape « Relier la tablette au NAS » de l'appli : on y tape l'adresse et le code affichés par le site](images/guide/tablette-relier.png)

Sur le site, la page **Tablettes** montre ensuite pour chaque tablette la dernière synchronisation
réussie, le nombre de partitions copiées, la place libre et l'état des setlists à venir.
**Renommer** lui donne un nom clair (« Liseuse de Camille ») ; **Déconnecter** lui coupe l'accès au
NAS (tablette perdue ou vendue) sans rien effacer dessus. Détails : [Relier une tablette](../aide/tablettes.md).

### 5.3 La synchronisation, et ce que la tablette garde

La synchronisation se fait toute seule quand la tablette a du réseau et que le NAS est allumé : à
l'ouverture de l'appli, puis régulièrement. **Jamais en mode scène.** Hors de la maison, elle passe
par l'adresse en `https://` si elle a été configurée.

Pour la voir ou la lancer : touchez **Plus**, puis **Synchronisation**. Cet écran montre la dernière
synchronisation réussie et ce qui attend d'être envoyé ; **Synchroniser** la lance tout de suite.

Ce que la tablette garde (**Plus**, **Partitions gardées**) :

- **Mes parties** (conseillé) : pour les morceaux de vos formations, de vos setlists et de vos
  favoris, vos parties, celles de votre famille d'instruments (tous les saxophones, par exemple), les grilles et
  les paroles ;
- **Mes formations** : tous les instruments des mêmes morceaux ;
- **Toute la bibliothèque** : il faut de la place ;
- **Aucune partition** : pour un téléphone qui sert seulement à scanner.

S'y ajoutent toujours les partitions reçues sur la tablette et celles ouvertes ces 30 derniers jours.
Les fiches, les setlists et les annotations arrivent toujours toutes.

**En 4G et 5G**, les partitions se téléchargent comme en Wi-Fi. Pour économiser votre forfait, coupez
**Télécharger en 4G et 5G** (**Plus**, **Synchronisation**) : hors du Wi-Fi, seules les fiches, les
setlists et vos annotations se synchronisent alors. La bibliothèque l'indique, par exemple « Données
mobiles : 12 partitions (45 Mo) attendent le Wi-Fi. » S'il vous les faut avant : touchez **Voir**, puis
**Télécharger maintenant** ; ou, pour une seule setlist, ouvrez-la et touchez **Tout télécharger
maintenant**.

**Synchroniser tout de suite** : dans la bibliothèque, une formation, une setlist ou la fiche d'un morceau,
posez le doigt et **tirez l'écran vers le bas**, puis relâchez.

Deux règles de prudence : une partition n'est **jamais retirée juste après une synchronisation** (elle
reste encore 7 jours) et **jamais** si elle sert dans une setlist à venir. Et si le NAS a tout à coup
beaucoup moins de partitions que la tablette (après une restauration, par exemple), la tablette ne
retire rien et affiche « Le NAS a beaucoup moins de partitions que la tablette : rien n'a été
retiré. » : voir [En cas de problème](../aide/probleme.md).

Le soir, quand le NAS est éteint, l'accueil dit simplement « NAS éteint ou hors de portée : tout
est disponible hors ligne. » C'est normal.

### 5.4 La bibliothèque

![L'accueil de l'appli : la prochaine setlist, les morceaux à reprendre et les setlists à venir](images/guide/tablette-bibliotheque.png)

- La barre du bas a cinq entrées : **Accueil**, **Formations**, **Setlists**, **Morceaux** et **Plus**. Sur une
  tablette à l'horizontale, elle est debout à gauche, avec vos formations dedans.
- **Morceaux** montre tout, ou seulement les **Favoris**, les **Récents** ou les **Reçues** (pas encore rangées).
- **Plus** réunit la synchronisation, les partitions reçues, les réglages et l'aide ; chaque ligne dit sa valeur
  actuelle. Un point sur **Plus** : quelque chose vous attend.
- En haut, **Chercher un morceau** (la loupe, sur un téléphone) : quelques lettres suffisent ; les accents et les
  majuscules ne comptent pas.
- L'**Accueil** montre la prochaine setlist et ses pages (**Jouer la setlist** ; touchez la carte pour la voir en
  entier), les derniers morceaux ouverts (**Reprendre**), vos formations et les setlists à venir.
- **Formations** : chaque morceau montre la première page de votre partie ; touchez-la pour jouer. Dessous, un bouton
  par autre partie de votre famille d'instruments. Une page pâle avec un nuage n'est pas encore copiée sur la tablette.
  En haut : le nom de la formation (sur un téléphone, touchez-le pour en changer), **Chercher** (dans
  cette formation), la famille d'instruments (une autre, ou **Tous les instruments**), et le choix entre vignettes
  et liste.
- « ⋮ » à côté d'un morceau ouvre sa feuille : votre partie, les autres, **Toutes les parties** (la fiche),
  **Favori**, **Setlist** et **Archiver**. Un favori n'est jamais retiré de la tablette pour faire de la place.
  **Setlist** ajoute le morceau à la fin d'une setlist, sans quitter la page.
- **Archiver** fait descendre le morceau tout en bas, avec les **Archivés**. C'est **pour vous seulement**, cela marche
  sans réseau, et rien n'est retiré de la tablette. Une erreur ? **Annuler** dans le message, ou **Remettre en
  cours** quand vous voulez.
- Le geste « retour » d'Android referme d'abord la feuille ouverte, puis efface la recherche, puis revient à
  l'**Accueil**.

### 5.5 Lire une partition

Touchez un morceau : votre partie s'ouvre. Dans une setlist, touchez **Jouer la setlist**.

**Tourner les pages** : touchez le bord droit de la page pour avancer, le bord gauche pour reculer, ou
balayez du doigt comme dans un livre, ou utilisez une pédale (5.7).

**La barre du lecteur** : touchez le **milieu** de la page. Elle propose :

- la flèche en haut à gauche, pour fermer la partition ;
- **Aller à** (dans une setlist) : la liste des morceaux, pour sauter directement à l'un d'eux ;
- **Parties** : les autres parties de la même œuvre (la grille, la 1re trompette…). Celle de votre
  pupitre est marquée « mon pupitre » ;
- **Affichage** : les **Pages** (**Une page**, **Deux pages** en avançant d'une ou de deux, **Demi-page**,
  **Défilement**) et le **Papier** (sépia, noir, contraste élevé…) ;
- **Page** : les réglages de la page affichée (voir plus bas) ;
- **Annoter** (5.6) et **Scène** (5.9).

![La barre du lecteur dans une setlist de concert du jour, avec la proposition de passer en mode scène](images/guide/tablette-barre-lecteur.png)

**Sur un téléphone**, tout marche pareil. Tenu droit, une page entière tient dans la largeur, en petit, au
milieu de l'écran : la barre ne cache pas le haut de la page.
Couché, la partition prend toute la largeur et avance d'un écran à chaque fois, quel que soit le mode de
page choisi ; votre choix revient quand vous redressez le téléphone.

**Agrandir la page** : écartez deux doigts sur la page, jusqu'à quatre fois. Un doigt déplace alors la page
agrandie ; touchez toujours les bords (ou la pédale) pour tourner : la page suivante arrive agrandie, par le
haut. En bas, la pastille « 150 % · Page entière » remet la page entière. Sans pincer, ou sur une liseuse :
**Page**, puis « + » et « − » à côté d'**Agrandir**. En mode scène, la page reste toujours entière.

**Le menu Page** règle la page affichée, pour vous deux et sur tous vos appareils, sans jamais toucher
au PDF :

- **Tourner cette page d'un quart de tour** : pour une page scannée de travers ou à l'envers ;
- **Rogner cette page…** : faites glisser les bords du cadre pour ne garder que la musique, puis
  **Enregistrer** (**Rognage automatique** revient au rognage fait par l'appli) ;
- **Ordre de lecture…** : pour les reprises. Écrivez les pages dans l'ordre où vous les jouez, par
  exemple `1-3, 1-2, 4` (pages 1 à 3, puis 1 et 2 de nouveau, puis 4). Laissez vide pour revenir à
  l'ordre du PDF. La pédale et les bords de l'écran suivent ensuite cet ordre.

**La demi-page** : en mode **Demi-page**, vous voyez déjà le haut de la page suivante pendant que
vous lisez le bas de la page en cours. Si la coupure tombe au milieu d'une portée, faites glisser la
petite poignée ⇕ posée sur la ligne de coupure jusqu'à l'espace entre deux portées : la place est
gardée pour cette page.

![La demi-page : le haut de la page suivante est déjà affiché, avec la poignée de la coupure](images/guide/tablette-demi-page.png)

**Dans une setlist** : la fin d'un morceau affiche en bas « Ensuite : … » avec le morceau suivant ;
une pause, un texte ou un morceau où vous êtes tacet devient une page à part (les outils d'annotation s'y
ferment : il n'y a rien à annoter).

Détails : [Lire une partition sur la tablette](../aide/lecture.md).

### 5.6 Annoter au stylet

1. Ouvrez la partition (pas en mode scène), touchez le milieu de la page, puis **Annoter**.
2. Choisissez un outil : **Stylo**, **Surligneur**, **Gomme**, **Sélection** (pour déplacer ou
   supprimer), **Texte**, **Symboles** (nuances, respiration, point d'orgue, lunettes « regarder le
   chef »…) ou **Lien**.
3. Choisissez une couleur et une épaisseur (**Fin**, **Moyen**, **Épais**), puis écrivez.
   **Annuler** et **Rétablir** corrigent un geste.
4. Touchez **Terminer** pour revenir à la lecture.

![La barre d'annotation : outils, couleurs et épaisseurs](images/guide/tablette-annoter.png)

- **Le stylet** : dans **Plus**, **Annotations**, activez **Stylet seulement**. Le stylet écrit,
  le doigt tourne les pages, et la main posée sur l'écran est ignorée. Sans ce réglage, le doigt écrit
  aussi : la main posée est reconnue presque toujours, mais elle peut laisser une trace (**Annuler** l'enlève).
- **Au doigt** (téléphone, ou tablette sans stylet) : écrivez directement sur la page, un trait fin montre où
  elle s'arrête. Tant que les outils sont ouverts, le doigt ne tourne plus les pages : touchez **‹** ou
  **›**, près de **Terminer**. Pour finir, touchez **Terminer** ; le bouton « retour » du téléphone (barre à
  trois boutons) fait la même chose, sans fermer la partition. Avec la navigation par gestes, un glissé
  depuis le bord de la page est pris pour un trait : passez par **Terminer**.
- **Agrandir pour écrire petit** : écartez deux doigts sur la page, les outils restent ouverts. Deux doigts
  agrandissent et déplacent la page sans rien écrire ; un doigt (ou le stylet) écrit.
- **Les liens de saut** (D.S., coda, reprise) : avec l'outil **Lien**, tracez un rectangle sur
  « D.S. », puis choisissez la page d'arrivée (**Mène à la page**) et **Créer le lien**. En concert,
  un toucher sur le lien saute au bon endroit ; un bouton « ← retour » ramène d'où vous venez.
- **Les annotations de l'autre** : le bouton à son nom (« Sacha »), dans la barre, les affiche ou les
  cache. Elles sont plus pâles et en lecture seule : la **Gomme** n'efface que les vôtres. Pour les
  voir par défaut : **Plus**, **Annotations**, **Annotations de l'autre compte**.
- Une partie a été remplacée par une nouvelle version ? À l'ouverture, l'appli propose de reprendre vos
  annotations de l'ancienne.

Détails : [Annoter une partition](../aide/annotations.md).

### 5.7 Le tourne-page : pédale, zones tactiles, autres gestes

**Associer la pédale à la tablette** (une fois) :

1. Mettez la pédale en mode **clavier** (flèches, ou page suivante / page précédente), selon sa
   notice, puis en mode appairage (souvent un appui long sur son bouton).
2. Dans les **Paramètres** d'Android, ouvrez **Bluetooth** et touchez le nom de la pédale.

**Apprendre la pédale à l'appli** :

1. Dans l'appli, ouvrez **Plus**, puis **Tourne-page**.
2. Touchez **Apprendre pas à pas**, puis appuyez sur la pédale qui doit avancer, puis sur celle qui
   doit reculer, quand l'appli le demande.
3. Une 3e ou une 4e pédale ? Elle peut servir à **Morceau suivant**, **Morceau précédent** ou
   **Retour de lien** (bouton **Apprendre** sur la ligne voulue).
4. Vérifiez dans le bloc **Essai** : chaque appui affiche l'action reçue.

Les boutons de page d'une liseuse s'apprennent de la même façon. Si votre pédale tourne parfois deux
pages d'un coup, augmentez le **Délai entre deux appuis**.

![Plus, Tourne-page : chaque action de la pédale et le bouton « Apprendre pas à pas »](images/guide/tablette-pedale.png)

**Les zones tactiles** (même écran, bloc **Toucher**) : **Toucher les bords** (**Gauche et droite**, ou
**Haut et bas**), la **Taille des zones** et **Balayer la page**. Le milieu de l'écran reste libre pour
ouvrir la barre.

**« Pédale seulement »** (**Plus**, puis **Mode scène**) : en scène, toucher l'écran ne tourne plus
les pages, pour qu'un frôlement ne change rien. Si la pédale se déconnecte, un voyant rouge
« Pédale déconnectée » s'allume et le toucher reprend le relais le temps de la rallumer (elle se
reconnecte seule).

**Les autres gestes**, éteints au départ (même écran, bloc **Autres gestes**) :

- **Boutons de volume** : « Volume − » avance, « Volume + » recule ;
- **Geste de la tête** : tournez franchement la tête à droite pour avancer, à gauche pour reculer, puis
  revenez de face avant le geste suivant (**Inverser la droite et la gauche**, si vous préférez).
  L'appareil photo de devant suit la tête : il lui faut un peu de lumière. Rien n'est enregistré ni
  envoyé ;
- **Tourne-page minuté** : les pages tournent au rythme d'un filage (5.8).

Détails : [Utiliser une pédale tourne-page](../aide/pedale.md).

### 5.8 Le mode répétition

C'est le mode normal de l'appli, celui où tout est permis : annoter, choisir une autre partie, régler
la coupure de la demi-page, l'ordre de lecture et le rognage, modifier une setlist. L'écran reste
allumé pendant la lecture.

En répétition, vous pouvez aussi faire un **Filage** pour que l'appli apprenne le rythme d'un morceau
(si **Tourne-page minuté** est allumé, 5.7) : ouvrez la partition à la première page,
touchez **Filage**, jouez jusqu'au bout sans vous arrêter en tournant les pages comme d'habitude,
puis touchez **Terminer le filage**.

### 5.9 Le mode scène

Le mode scène est fait pour le concert : **rien ne doit vous surprendre**.

**Ce qui est coupé** : aucune fenêtre, aucun message, aucune mise à jour ni synchronisation ; les
annotations sont verrouillées ; le geste « retour » d'Android ne fait pas sortir ; les notifications
sont coupées (si vous l'avez autorisé au premier lancement). L'écran reste allumé, en plein écran,
avec l'heure et la batterie en petit.

**Ce qui reste** : tourner les pages (pédale ou toucher), les liens de saut et leur retour, et
**Aller à** pour sauter à un morceau de la setlist.

**Entrer en scène** :

- Jouez une setlist de concert datée du jour : le lecteur propose « Concert aujourd'hui : passer en
  mode scène ? ». Touchez **Entrer en scène** (ou **Pas maintenant**).
- Sinon, touchez le milieu de la page, puis **Scène**.

**Sortir de la scène** : appuyez **2 secondes** sur la petite icône **Quitter la scène**, en haut à
gauche. Un simple toucher ne suffit pas (« Maintenez 2 secondes pour quitter la scène ») : c'est voulu,
pour ne jamais sortir par erreur. La synchronisation reprend ensuite.

![Le mode scène : l'icône pour quitter en haut à gauche, l'heure, la batterie et le voyant « Pédale déconnectée »](images/guide/tablette-scene.png)

**« Reprendre »** : si l'appli s'est fermée pendant le concert (batterie vide, tablette redémarrée),
elle se rouvre dans la scène pendant 6 heures. La bibliothèque affiche en haut « Mode scène » et un
bouton **Reprendre : …** (par exemple « Reprendre : Concert de Noël – 3/5 Carmen – Prélude, p. 2 ») :
touchez-le pour retrouver le morceau et la page où vous étiez. Pour revenir à la normale, maintenez
2 secondes l'icône à gauche de ce bandeau.

![Après une fermeture en plein concert : le bandeau « Mode scène » et le bouton « Reprendre »](images/guide/tablette-reprendre.png)

**Les options** (**Plus**, **Mode scène**) : **Ne pas déranger**,
**Épingler l'écran** (aucune autre appli ne peut s'ouvrir par erreur ; Android demande une
confirmation en entrant en scène) et **Pédale seulement**.

**Avant un concert** : la veille, à la maison, ouvrez la setlist sur la tablette et vérifiez « Prête
hors ligne » ; chargez la tablette et la pédale ; gardez le livret PDF sur un téléphone ou sur papier.
Détails : [Le mode scène](../aide/scene.md).

### 5.10 Les thèmes

Dans **Plus**, **Lecture**, **Papier** : **Original**, **Sépia**, **Gris clair**,
**Anthracite**, **Noir** et **Contraste élevé**. Le contraste élevé rend nets les scans pâles ; le
noir repose les yeux dans une salle sombre. Pendant la lecture, touchez **Affichage** dans la barre
du lecteur pour changer de **Papier** à tout moment.

Ces thèmes sont ceux des partitions. L'appli elle-même est claire ou sombre comme votre appareil ; pour
choisir, **Plus**, **Apparence** : **Comme l'appareil**, **Claire** ou **Sombre** (pas
sur une liseuse). Le site a le même choix, dans **Réglages** (en mode jeu : **Mon compte**), **Apparence** ;
chaque appareil garde le sien.

### 5.11 La liseuse e-ink

Une liseuse à encre électronique fatigue moins les yeux et se lit en plein soleil. L'appli s'y adapte
quand **Écran** vaut **Liseuse** (**Plus**, **Apparence**) :
noir et blanc, aucune animation, un seul rafraîchissement par page tournée, des listes qui avancent
page par page au lieu de défiler.

![L'accueil sur une liseuse : noir et blanc, gros caractères, sans animation](images/guide/liseuse-bibliotheque.png)

Conseils :

- Choisissez le thème **Contraste élevé** pour les scans pâles.
- L'ombre de la page précédente (la rémanence) est effacée par un bref clignement toutes les 5 pages.
  Réglez **Nettoyer l'écran** si ce clignement vous gêne, ou si des traces restent.
- Évitez **Défilement continu** : sur e-ink, préférez **Une page** ou **Demi-page**.
- Sans appareil photo, reliez la liseuse en tapant l'adresse et le code.
- Sur une Boox, le stylet écrit sans délai : activez **Stylet seulement**.
- Les boutons de page de la liseuse s'apprennent comme une pédale (5.7).

Détails : [Sur une liseuse](../aide/liseuse.md).

### 5.12 Mettre à jour l'appli

Le NAS reçoit tout seul les nouvelles versions, et la tablette les télécharge pendant la
synchronisation (en Wi-Fi seulement, sauf si vous le demandez). Vous n'avez rien à chercher.

1. Un bandeau « Mise à jour disponible » apparaît dans la bibliothèque (jamais pendant la lecture ni
   en scène). Touchez **Voir** quand vous avez un moment, à la maison.
2. Touchez **Installer la mise à jour**. L'appli envoie d'abord au NAS tout ce qui n'est pas encore
   parti ; si l'envoi échoue, elle n'installe rien et dit pourquoi.
3. La première fois, Android demande d'autoriser Partitions à installer des applis : acceptez, puis
   revenez. Touchez **Installer** dans la fenêtre d'Android. L'appli redémarre.

Vos partitions, annotations et réglages restent en place. **Ne désinstallez jamais l'appli pour la
réinstaller** : vous perdriez ce qui n'a pas encore été envoyé au NAS. Et pas de mise à jour le jour
d'un concert : faites-la la veille.

La version installée est dans **Plus**, **À propos** (où **Mise à jour** permet aussi
de vérifier à la main). Détails : [Mettre à jour l'appli](../aide/mise-a-jour.md).

### 5.13 « Libérer de la place »

Quand la place manque, un bandeau le dit dans l'appli, avec un bouton **Libérer** qui mène au bon écran.
Les partitions déjà copiées restent lisibles ; seules les nouvelles n'arrivent plus.

1. Ouvrez **Plus**, puis **Tablette**. Le bloc **Place utilisée** montre ce que prend l'appli et
   la place libre.
2. Touchez **Libérer de la place**. L'appli annonce ce qu'elle va retirer et attend votre accord :
   touchez le bouton « Libérer », suivi de la taille, ou **Annuler**.

Elle ne retire que les partitions qui ne sont plus gardées et les copies devenues inutiles. Elle ne
retire **jamais** une partition d'une setlist à venir, un favori, ni une partition ouverte ces 30
derniers jours. Vos annotations restent toujours, et le NAS garde tout : une partition retirée revient
à la synchronisation si vous en avez de nouveau besoin.

Si l'appli répond « Rien à retirer », gardez moins de partitions (**Plus**, **Partitions gardées**).

Attention : **Effacer la tablette**, dans le même écran, n'est pas fait pour gagner de la place.
Il efface tout ce qui est sur la tablette (pour la donner ou la revendre). Détails : [La tablette est
pleine](../aide/tablette-pleine.md).

---

## 6. L'iPad

Il n'y a pas d'appli Partitions pour iPad ni pour iPhone. L'iPad sert de **dépannage**, de deux
façons.

### 6.1 Le lecteur web (NAS allumé)

1. Ouvrez l'adresse de Partitions dans Safari et connectez-vous.
2. Sur la fiche d'un morceau, cliquez sur **Ouvrir ma partie** (ou sur une autre partie) ;
   sur une setlist, cliquez sur **Jouer** (le bouton apparaît dès qu'elle contient quelque chose).
3. Touchez à droite pour avancer, à gauche pour reculer, en haut pour ouvrir le menu.

Le menu propose **Page précédente**, **Page suivante**, l'**Affichage** (dont **Demi-page**), le
**Papier**, **Pivoter la page** (un quart de tour, pour une page de travers), **Plein écran**,
**Aller à** (un morceau de la setlist), **Autres parties** et **Annoter**. Une pédale associée à l'iPad
marche aussi (comme un clavier) ; N et P passent au morceau suivant ou précédent, R revient après un lien, F
met en plein écran.

**Pour agrandir la partition**, pincez avec deux doigts (jusqu'à 4 fois). Un doigt qui glisse déplace alors
la page ; toucher à droite ou à gauche, ou appuyer sur la pédale, la tourne toujours, sans perdre
l'agrandissement. La pastille **Page entière**, en haut à droite, remet la page en entier. Sans pincer :
les boutons − et + du menu, ou Ctrl et la molette sur un ordinateur.

### 6.2 Annoter, au doigt ou à l'Apple Pencil

Les outils sont ceux de l'appli (5.6), avec les mêmes couleurs et les mêmes tailles.

1. Touchez le haut de l'écran, puis **Annoter**.
2. Choisissez un outil, puis sa couleur et sa taille :
   - **Stylo**, **Surligneur** et **Gomme** ;
   - **Sélection** : entourez des annotations, puis glissez le cadre pour les déplacer, ou touchez
     **Supprimer** ;
   - **Texte** : touchez l'endroit et écrivez. Toucher un de vos textes le modifie ;
   - **Symboles** : choisissez une nuance, une respiration, un doigté…, puis touchez la partition ;
   - **Lien** : tracez un rectangle, choisissez la page où il mène, puis **Créer le lien**. Toucher un
     de vos liens avec cet outil le modifie ou le supprime.
3. **Annuler** et **Rétablir**, les deux flèches courbes, corrigent vos derniers gestes sur ce morceau.
4. Pour écrire petit, agrandissez la page avec deux doigts : ils n'écrivent jamais, et le trait suit
   exactement le stylet ou le doigt.
5. Touchez **Terminer**.

Dès que l'Apple Pencil a servi, le doigt tourne les pages au lieu d'écrire, et la main posée sur l'écran
est ignorée. Le bouton **Options** de la palette change cela (**Dessiner au doigt**), montre ou cache les
**Annotations partagées avec vous** (celles des personnes qui partagent avec vous, plus pâles et jamais
modifiables), et déplace la palette.

![Le lecteur web sur iPad, en train d'annoter : la palette en bas de l'écran](images/guide/ipad-annoter.png)

La palette se met en haut en paysage et en bas en portrait. Vos annotations arrivent sur les tablettes à
leur synchronisation suivante, et celles des tablettes arrivent sur l'iPad à l'ouverture du morceau.

### 6.3 Hors ligne et limites

- Le lecteur web a besoin du NAS. Si le réseau coupe, seules les pages déjà affichées restent
  lisibles (le navigateur garde les quatre derniers morceaux ouverts). Une page qui n'a pas pu venir
  le dit et revient toute seule avec le réseau.
- Hors ligne, on lit mais on n'annote plus (« Hors ligne : lecture seule »). Une annotation faite juste
  avant la coupure n'est pas perdue : elle attend dans le navigateur et part dès le retour du réseau ;
  gardez la page ouverte jusqu'à ce que le bandeau qui les compte disparaisse.
- À la maison, avec l'adresse en `http://`, l'iPad se verrouille au bout de quelques minutes, même au
  milieu d'un morceau. Avant de jouer : **Réglages** de l'iPad, **Luminosité et affichage**,
  **Verrouillage automatique**, **Jamais** (et remettez votre réglage après). Avec l'adresse en
  `https://`, l'écran reste allumé tout seul.
- Le lecteur web n'a pas de mode scène.
- **Pour jouer sans réseau, utilisez le livret PDF** (4.3) : téléchargez-le dans la journée, ouvrez-le
  dans **Fichiers** ou **Livres**, il reste lisible en mode avion.

![Le lecteur web sans réseau : la page qui n'a pas pu venir le dit, et renvoie au livret](images/guide/ipad-hors-ligne.png)

Détails : [Sur iPad, iPhone ou ordinateur](../aide/ipad.md).

---

## 7. Claude

### 7.1 Brancher le connecteur

Le branchement se fait une fois par personne, chacun avec son compte Partitions. Il faut que
Partitions s'ouvre en `https://` (installation, étape 7). Toutes les étapes sont dans
[Brancher Claude sur Partitions](connecteur-claude.md) : en résumé, sur claude.ai, **Paramètres**,
**Connecteurs**, **Ajouter un connecteur personnalisé**, avec l'adresse donnée par la page
**Réglages**, **Claude** de Partitions, puis vous autorisez Claude avec votre
identifiant.

Claude agit au nom du compte qui l'a autorisé. Il ne peut **jamais** effacer une partition, vider la
corbeille, toucher aux fichiers reçus ni gérer les comptes ou les tablettes. Chaque modification qu'il
fait est notée dans l'**Historique**, avec la mention « Claude ». Avant de ranger plusieurs imports
d'un coup, il demande votre accord ; le guide du connecteur propose aussi un texte d'instructions à
lui donner pour qu'il ne modifie rien sans vous.

Pour lui retirer l'accès : **Réglages**, **Claude**, **Retirer**.

### 7.2 Dix demandes utiles

1. « Qu'est-ce qui attend dans Partitions ? »
2. « Vérifie les imports d'hier et dis-moi ce qui te semble faux, sans rien valider. »
3. « Dans l'import *Harmonie – Printemps.pdf*, la page 7 est une partie de cor en fa, pas de
   trompette. Corrige, puis montre-moi ce que la validation va ranger. »
4. « Prépare la setlist du concert de samedi à 20 h 30 à la salle des fêtes, avec l'harmonie :
   *Marche de Radetzky*, *Le Beau Danube bleu*, un entracte, puis *Carmen – Prélude*. »
5. « Qu'est-ce qui me manque pour le concert de samedi ? »
6. « Quelle est la durée totale de la setlist du concert de Noël, et qui n'a pas de partie ? »
7. « Mets *Africa* à travailler dans le répertoire du groupe pop. »
8. « Pour ma partie de trompette de *Libertango*, l'ordre de lecture est 1-3, 1-2, 4. »
9. « Trouve toutes les marches que nous avons pour l'harmonie, avec leur durée. »
10. « Qui a modifié la fiche de *Maple Leaf Rag* cette semaine, et qu'est-ce qui a changé ? »

Claude peut aussi apporter les fichiers : « Voici un dossier Google Drive partagé, importe tout », ou
« Importe les pièces jointes de cet e-mail ». Ils arrivent dans **Import** et attendent votre vérification
([mode d'emploi](connecteur-claude.md#faire-importer-des-fichiers-par-claude)).

Le NAS est éteint de 20 h à 8 h : pendant ce temps, Claude ne peut pas joindre Partitions.

---

## 8. Sauvegardes, NAS éteint la nuit, et que faire si…

### 8.1 Les sauvegardes

Partitions sauvegarde **sa base** tout seul, chaque jour à 8 h 45, et vérifie chaque sauvegarde. Si le
NAS était éteint à l'heure prévue, elle se fait à son démarrage suivant. Au moins 14 jours de
sauvegardes sont gardés.

- **Réglages**, puis **Sauvegardes** : la liste, leur date et le résultat de leur vérification.
  **Sauvegarder** en fait une tout de suite (avant une grosse réorganisation, par exemple).
- Ces sauvegardes restent sur le NAS. Pour être à l'abri d'une panne de disque, le dossier des
  partitions et celui de l'appli doivent aussi être dans **Hyper Backup**, entre 9 h et 19 h
  (installation, étape 8).

### 8.2 Restaurer une sauvegarde

En cas de grosse erreur, on peut remettre la base dans l'état d'une sauvegarde : **Réglages**,
**Sauvegardes**, **Restaurer…** sur la bonne ligne, puis **Copier la commande** et suivez les étapes
affichées (une tâche à lancer une fois dans le **Planificateur de tâches** de DSM). Le détail est
dans [Sauvegardes](../aide/sauvegardes.md) et dans la partie « Restaurer une sauvegarde de la base »
de [`installation-nas.md`](installation-nas.md).

Une restauration ne touche pas aux PDF du NAS, et **ne fait perdre aucune annotation présente sur une
tablette** : elles repartent au NAS à la synchronisation suivante.
Un seul cas demande un coup d'œil : une annotation **corrigée sur le site ou l'iPad** après la sauvegarde,
et que votre propre tablette n'avait pas encore reçue, peut revenir telle qu'elle était avant sa correction.

Vos setlists reviennent aussi, à votre nom, même si c'est la tablette de quelqu'un d'autre qui les rend la première.
Une setlist marquée **À confirmer** attend juste votre tablette, ou un clic sur **Confirmer la setlist** dans sa page :
d'ici là, les autres peuvent ne pas voir tous ses morceaux.

### 8.3 Le NAS éteint la nuit

Le NAS s'éteint de 20 h à 8 h. Pendant ce temps :

- les tablettes marchent normalement, hors ligne, et rattrapent la synchronisation le lendemain ;
- le site, le lecteur web et Claude ne répondent pas : préparez livrets et setlists dans la journée ;
- les tâches automatiques (sauvegarde à 8 h 45, vérification de la bibliothèque et index CSV à 13 h)
  se font dans la journée, et se rattrapent au démarrage si le NAS était éteint.

### 8.4 Que faire si…

| Ce qui arrive | Où regarder |
| --- | --- |
| Une partition a disparu | **Réglages**, **Corbeille**, **Restaurer** ; sinon [En cas de problème](../aide/probleme.md) |
| La tablette ne se synchronise plus | [En cas de problème](../aide/probleme.md), partie « La tablette ne se synchronise plus » |
| « Le NAS a beaucoup moins de partitions que la tablette » | [En cas de problème](../aide/probleme.md) |
| La pédale ne tourne plus les pages | [Utiliser une pédale tourne-page](../aide/pedale.md), partie « La pédale ne tourne plus les pages » |
| La tablette est pleine | [La tablette est pleine](../aide/tablette-pleine.md) |
| Tablette perdue, volée ou cassée, le soir d'un concert | [Tablette perdue ou cassée](../aide/tablette-cassee.md) : jouez avec le livret |
| Le lecteur web propose **Se reconnecter** | Cliquez dessus, puis revenez au lecteur : voir [En cas de problème](../aide/probleme.md) |
| Un import reste « En cours » longtemps | [En cas de problème](../aide/probleme.md), puis **Réglages**, **État du serveur** |
| Le tableau de bord signale une alerte | [En cas de problème](../aide/probleme.md), partie « Le tableau de bord signale une alerte » |
| Qui a changé quoi ? | **Réglages**, **Historique** |
| Mot de passe oublié | Un administrateur : **Réglages**, **Comptes**, **Réinitialiser le mot de passe** ; sinon [`installation-nas.md`](installation-nas.md), « Mot de passe oublié » |
| Le disque du NAS a lâché | [Sauvegardes](../aide/sauvegardes.md), partie « Après une panne de disque » |

La page **Réglages**, **État du serveur** résume la santé de l'ensemble : les tâches automatiques (le « worker »,
qui analyse les imports), la dernière sauvegarde, la vérification de la bibliothèque et la place sur le
NAS. Un bandeau vert « Tout va bien. » en haut, c'est que tout est en ordre.

---

## 9. Conseils de matériel

Rien n'est encore acheté : voici ce qui compte pour choisir. Les modèles changent souvent, et les noms
cités plus bas ne sont que des exemples connus : **vérifiez la fiche du modèle exact avant d'acheter**
(version d'Android, taille, stylet fourni ou non, Bluetooth), et lisez des avis de musiciens.

### 9.1 Ce que demande l'appli

- **Android 9 au minimum** (l'appli ne s'installe pas en dessous). Préférez un appareil récent, qui
  reçoit encore des mises à jour d'Android.
- Un processeur ARM (c'est le cas de presque toutes les tablettes et liseuses Android).
- Du Bluetooth, pour la pédale.
- Pour le bouton **Scanner** : un appareil photo et les services Google Play. Sans eux, l'appli marche
  quand même ; on importe alors les fichiers autrement.
- De la place : un PDF de partition pèse en général de quelques centaines de Ko à quelques Mo, et
  l'appli garde toujours 500 Mo libres pour le reste de la tablette. 64 Go de stockage laissent une
  bonne marge, même pour toute la bibliothèque.

### 9.2 Une tablette classique

- **La taille de l'écran** compte plus que tout. Une page A4 mesure 36 cm de diagonale (un peu plus de
  14 pouces) : sur un écran de 12 à 14 pouces, la partition s'affiche presque à taille réelle ; sur
  10 ou 11 pouces, elle est plus petite (la demi-page et le rognage aident).
- **Le format** : un écran au format 4:3 ou 3:2 est plus proche d'une page A4 qu'un écran très allongé
  (16:10), et perd moins de place en hauteur.
- **Un stylet actif** (reconnu comme stylet par Android, avec rejet de la paume) pour annoter. Un
  simple stylet à embout caoutchouc se comporte comme un doigt : l'option **Stylet seulement** ne le
  reconnaît pas.
- **L'autonomie** : un concert de deux heures, écran allumé en permanence, doit laisser de la marge.
- **Un écran lumineux et, si possible, mat** (ou un film anti-reflet) pour les projecteurs.

Exemple connu : les tablettes **Samsung** de la gamme **Galaxy Tab S**, vendues pour la plupart avec
leur stylet (le S Pen) ; les grands modèles approchent la taille d'une page A4. Vérifiez que le stylet
est bien dans la boîte du modèle choisi.

### 9.3 Une liseuse e-ink

- **Android avec Google Play** (Android 11 ou plus de préférence) : c'est ce qui permet d'installer
  l'appli et d'utiliser le scanner. Une liseuse « fermée » (Kindle, Kobo…) ne convient pas.
- **Grand écran** : 10 pouces au minimum ; 13 pouces se rapprochent de l'A4.
- **Écran noir et blanc** plutôt que couleur : les écrans e-ink couleur sont moins contrastés, et la
  couleur ne sert à rien pour une partition.
- **Un stylet** pour annoter, et un **éclairage** intégré pour les scènes sombres.
- Des **boutons de page** physiques sont un plus : ils s'apprennent comme une pédale.
- Beaucoup de liseuses n'ont pas d'appareil photo : ce n'est pas grave (on relie en tapant l'adresse
  et le code, on scanne avec un autre appareil).

Exemple connu : les liseuses **Onyx Boox**. L'appli intègre le kit de développement d'Onyx : sur une
Boox, le stylet écrit sans délai, et au premier lancement l'appli propose d'elle-même le profil
liseuse. Les Boox existent en plusieurs tailles (dont des modèles de 10 et 13 pouces) et certaines ont
Google Play : vérifiez-le sur le modèle choisi.

### 9.4 Une pédale Bluetooth

- **Un mode « clavier »** (Bluetooth HID) : la pédale envoie des flèches ou des touches page suivante /
  page précédente, comme un clavier. C'est indispensable : l'appli ne comprend pas les pédales qui ne
  marchent qu'avec leur propre appli, ni le MIDI.
- **Deux pédales** au minimum (avancer, reculer) ; trois ou quatre si vous voulez aussi passer au
  morceau suivant ou revenir après un lien de saut.
- **Silencieuse** (pas de « clic » entendu dans un passage calme), stable au sol, assez robuste pour
  être transportée.
- **Autonomie et recharge** : piles faciles à trouver ou batterie rechargeable par USB ; une pédale
  qui se reconnecte seule après une mise en veille.

Exemples connus : les marques **AirTurn** et **PageFlip**, spécialisées dans les tourne-pages pour
musiciens ; d'autres marques (Donner…) existent à plus petit prix. Vérifiez que le modèle choisi a
bien un mode clavier compatible Android.

Une pédale peut servir aux deux : elle s'associe à la tablette, ou à l'iPad pour le lecteur web.

---

## 10. Ce qui reste à essayer sur les vrais appareils

Tout ce qui peut s'essayer automatiquement l'est à chaque version : la vraie appli contre un vrai
serveur, l'import, l'appairage, la lecture hors ligne, les setlists, le mode scène, la restauration
d'une sauvegarde… Mais une machine d'essai n'a ni vraie pédale, ni vrai stylet, ni écran e-ink, ni
batterie. Ces points-là se vérifient une fois, à la main, avec vos appareils : la liste est dans
l'**étape 11** du guide d'installation, [Essai sur appareils réels](installation-nas.md#étape-11--essai-sur-appareils-réels).
Comptez une soirée à la maison et une répétition.

Si quelque chose ne marche pas, notez ce que vous avez fait et ce que vous avez vu (une photo de
l'écran aide beaucoup), et transmettez-le à Claude.
