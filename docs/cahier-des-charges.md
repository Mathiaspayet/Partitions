# Cahier des charges – Partitions (bibliothèque sur le NAS, lecteur sur tablette)

Version du 21 décembre 2026 · Mathias

## 1. Contexte et objectifs

Mathias et sa compagne jouent dans plusieurs formations : une **harmonie** (une partie séparée par
pupitre : « Clarinette en Si♭ 1 », « Trompette 2 »…) et des **groupes pop, rock et jazz** (grilles
d'accords, lead sheets, paroles, parfois des tablatures). Ils ont beaucoup de partitions papier et
des PDF dispersés, et veulent passer au numérique.

**Objectifs.**

1. **Centraliser** toutes les partitions sur le NAS Synology, rangées et lisibles même sans l'appli.
2. **Importer vite** : déposer des dizaines de PDF ou de scans d'un coup ; l'appli lit les pages,
   propose le titre, le compositeur, l'instrument, la transposition et le pupitre, découpe les gros
   PDF d'harmonie en parties, et on n'a plus qu'à vérifier.
3. **Lire sur tablette**, y compris sans réseau (le NAS est éteint de 20 h à 8 h, les répétitions et
   les concerts ont lieu le soir) : affichage rapide, tourne-page fiable (pédale, zones tactiles,
   demi-page, gestes, tourne-page minuté), annotations au stylet, modes répétition et scène.
4. **Supporter deux familles de tablettes** : liseuses e-ink Android (Boox…), en noir et blanc et à
   rafraîchissement lent, et tablettes Android classiques. Un **iPad** doit pouvoir dépanner.
5. **Préparer les programmes** (setlists) de chaque formation et les retrouver enchaînés sur la
   tablette.
6. **Piloter avec Claude** : « range les partitions importées hier », « prépare la setlist du concert
   de samedi », comme avec les autres applis du NAS.

**Hors périmètre de la première version.** Le suivi de la musique par le micro (tourne-page qui
« écoute ») : très difficile sur des PDF scannés, il est noté comme évolution possible. Pas
d'édition des notes de musique (ce n'est pas un logiciel de gravure). Pas d'application iPhone/iPad
native : l'iPad passe par le lecteur web. Pas d'accès pour d'autres musiciens (deux comptes
seulement, mais le modèle permettra de l'ouvrir plus tard).

## 2. Principes non négociables

Ces règles priment sur toute fonctionnalité ; une évolution qui en viole une est refusée.

1. **Un fichier reçu n'est jamais modifié ni perdu.** Tout fichier importé est gardé tel quel dans
   `Originaux/`. Les PDF rangés dans `Bibliothèque/` sont des extraits sans perte. Les annotations,
   rotations et rognages sont enregistrés à part et ne touchent jamais au PDF.
2. **Aucune suppression automatique.** Supprimer met à la corbeille ; la vider est une action
   humaine explicite, et l'original reste dans `Originaux/`.
3. **Les partitions restent lisibles sans l'appli** : arborescence claire et index CSV.
4. **La tablette marche sans réseau** pour tout ce qui est dans son périmètre.
5. **Rien ne se perd à la synchronisation** : règles de conflit déterministes, tracées.
6. **Sur scène, rien ne doit surprendre.**
7. **Accès extérieur en HTTPS avec authentification.** Tablettes appairées par un jeton révocable.
8. **Pas de code sans test**, et des tests de bout en bout entre la tablette et le serveur.
9. **Aucune donnée personnelle dans le code ni dans l'image** publiée.

## 3. Besoins fonctionnels

### 3.1 Bibliothèque (serveur)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| B1 | Œuvres | Titre, sous-titre, compositeur, arrangeur, parolier, genre, tonalité, tempo, durée, année, éditeur, référence, niveau, étiquettes, notes. |
| B2 | Parties | Chaque œuvre a des parties : partie d'instrument (instrument, transposition, clé, pupitre), conducteur, grille d'accords, lead sheet, paroles, tablature. Une partie = un PDF. Libellé automatique (« Clarinette en Si♭ 1 ») modifiable. |
| B3 | Instruments | Liste de référence (bois, cuivres, percussions, rythmique, claviers, cordes, voix) avec les synonymes français, anglais, allemands, italiens, espagnols et les abréviations des partitions (« Cl. », « Tpt », « Sax. A. », « Pos. »…). |
| B4 | Formations | Chaque formation (harmonie, big band, groupe pop…) a son répertoire (actuel, à travailler, archivé) et ses membres avec leurs pupitres (« Mathias : Trompette en Si♭ 2 »). C'est ce qui permet d'ouvrir directement **ma partie**. |
| B5 | Recherche | Par titre, compositeur, étiquette, formation, genre, instrument ; tri ; filtre « où j'ai une partie ». |
| B6 | Rangement NAS | `Bibliothèque/<Titre> (<Compositeur>)/<Titre> - <Partie>.pdf`, renommé quand la fiche change. `Originaux/` garde les fichiers reçus. Un index CSV lisible sans l'appli est régénéré chaque jour. Un fichier déplacé à la main est retrouvé par son empreinte. |
| B7 | Doublons | Un fichier déjà importé (même empreinte) est signalé, pas réimporté. Une œuvre au titre proche est proposée au lieu d'en créer une nouvelle. |
| B8 | Corbeille et historique | Chaque action est tracée (qui, quand, d'où : web, tablette, Claude, dossier de dépôt). Supprimer = corbeille, restaurable. |

### 3.2 Import et reconnaissance

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| I1 | Dépôt web | Glisser-déposer de plusieurs fichiers (PDF, JPG, PNG, HEIC) depuis l'ordinateur, le téléphone ou l'iPad. |
| I2 | Dossier de dépôt | Un dossier `À importer/` sur le NAS : tout ce qui y arrive (scanner réseau, copie depuis l'ordinateur) est importé tout seul. |
| I3 | Import d'un dossier existant | Choisir un dossier du NAS et en importer tous les PDF, **par copie** (le dossier d'origine n'est pas touché). |
| I4 | Scan au téléphone | Dans l'appli Android (téléphone ou tablette avec caméra) : scanner une partition (détection des bords, plusieurs pages) et l'envoyer au NAS. Partager un PDF depuis une autre appli vers Partitions. |
| I5 | Lecture des pages | Texte du PDF quand il existe ; sinon reconnaissance de texte (OCR) sur le NAS. Détection de l'orientation (pages scannées à l'envers ou de côté) et des marges blanches (rognage automatique à l'affichage). |
| I6 | Propositions | Titre, compositeur, arrangeur, genre, instrument, transposition, clé, pupitre et type de partie, avec un indice de confiance, à partir de l'en-tête des pages, du nom du fichier et des œuvres déjà connues. |
| I7 | Découpage | Un gros PDF contenant toutes les parties d'une harmonie est découpé en parties : l'appli propose les coupures (changement d'instrument dans l'en-tête), on les corrige d'un clic. |
| I8 | Vérification | Une file « À vérifier » : miniatures des pages, coupures, fiches proposées, correction rapide au clavier, validation une par une ou en masse quand la confiance est bonne. |
| I9 | Claude | Le connecteur permet à Claude de lire les imports en attente (texte et, à la demande, images réduites des pages), de compléter les fiches et de les valider avec l'accord de la personne. |

### 3.3 Lecteur (appli Android)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| L1 | Hors ligne | Tout le périmètre de la tablette est copié en local (fiches, PDF, annotations, setlists). |
| L2 | Rapidité | Pages préparées à l'avance : tourner une page est instantané sur une tablette classique, et le plus rapide possible sur e-ink. |
| L3 | Modes de page | Une page ; deux pages côte à côte (paysage) ; **demi-page** (on voit le haut de la page suivante pendant qu'on lit le bas de la page en cours) ; défilement vertical continu. |
| L4 | Rognage | Marges blanches retirées automatiquement pour grossir la musique ; réglable page par page ; rotation par page. |
| L5 | Thèmes de lecture | Original, sépia, gris clair, anthracite, noir pur (inversé), contraste élevé (noir et blanc net, idéal pour les scans et l'e-ink). |
| L6 | Mode e-ink | Interface noir et blanc sans animation, grandes zones tactiles, rafraîchissement complet réglable contre la rémanence. Proposé automatiquement sur une liseuse. |
| L7 | Répétition / scène | **Répétition** : outils d'annotation à portée, enregistrement des temps de page. **Scène** : annotations verrouillées, rien d'autre que tourner les pages, écran toujours allumé, mode « ne pas déranger », heure et batterie discrètes, aucune synchronisation visible. |
| L8 | Setlists | Ouvrir un programme : ses morceaux s'enchaînent avec **ma partie** de chacun ; liste pour sauter à un morceau ; annonce du morceau suivant. |
| L9 | Liens de saut | Zones posées sur la partition (reprise, D.S., coda) : un toucher saute à la page et à l'endroit voulus, un autre revient. |
| L10 | Bibliothèque sur tablette | Mes formations, leur répertoire, mes setlists à venir, récents, favoris, recherche. Ouvre directement ma partie ; les autres parties restent accessibles. |
| L11 | Reprise | Chaque partie rouvre à la dernière page lue. |

### 3.4 Tourne-page

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| T1 | Zones tactiles | Toucher à droite/en bas = suivante, à gauche/en haut = précédente ; tailles réglables ; balayage. |
| T2 | Pédale Bluetooth | Toute pédale qui se comporte comme un clavier (AirTurn, PageFlip, Donner…). Les touches s'apprennent en appuyant sur la pédale. |
| T3 | Boutons de volume | En option. |
| T4 | Gestes de la tête | En option, sur les tablettes à caméra frontale : tourner la tête à droite ou à gauche. Traitement sur la tablette, aucune image enregistrée. |
| T5 | Tourne-page minuté | En répétition, l'appli note le temps passé sur chaque page ; ensuite, elle tourne seule au même rythme (réglable en %), avec une barre de progression discrète. La pédale et le toucher restent prioritaires. |
| T6 | Suivi audio | Hors première version (voir section 1). |

### 3.5 Annotations

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| A1 | Outils | Stylo (épaisseurs, couleurs ; noir et gris sur e-ink), surligneur, gomme, texte, tampons musicaux (nuances pp à fff, respiration, point d'orgue, crescendo/decrescendo, accent, lunettes « regarder le chef », doigtés, flèches, cercle), sélection pour déplacer ou supprimer, annuler/rétablir. |
| A2 | Stylet | Option « stylet seulement » : le doigt tourne les pages, le stylet écrit, la paume est ignorée. |
| A3 | Personnelles | Chaque personne a ses annotations ; celles de l'autre peuvent être affichées en lecture seule. |
| A4 | Export | PDF annoté à la demande (impression, envoi à un musicien), sans toucher au PDF d'origine. |
| A5 | Synchro | Les annotations faites sur une tablette apparaissent sur les autres appareils et sur le lecteur web. |

### 3.6 Synchronisation et appareils

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| S1 | Appairage | Dans l'appli web, « Ajouter une tablette » affiche un QR code et un code court ; la tablette le scanne ou on tape le code. |
| S2 | Synchro automatique | Dès que le NAS est joignable (à la maison ou par l'adresse extérieure) : au démarrage, toutes les 15 minutes, et sur demande. Jamais pendant le mode scène. |
| S3 | Périmètre | Par tablette : tout, mes formations, ou seulement mes parties (plus les grilles, lead sheets et paroles). |
| S4 | Téléchargements sûrs | Reprise après coupure, empreinte vérifiée, place disponible contrôlée. |
| S5 | État visible | Dernière synchro, éléments en attente, erreurs, place utilisée. |
| S6 | Mise à jour de l'appli | Le NAS fournit la dernière version de l'appli ; la tablette la propose (jamais en mode scène). |

### 3.7 Interface web (serveur)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| W1 | Tableau de bord | Imports à vérifier, prochaines setlists, derniers ajouts, état des tablettes et des sauvegardes. |
| W2 | Bibliothèque | Liste et fiches des œuvres, parties, miniatures, ouverture dans le lecteur web. |
| W3 | Import | Dépôt, suivi, vérification (I1 à I8). |
| W4 | Formations et setlists | Répertoires, pupitres, programmes (glisser-déposer pour l'ordre), livret PDF d'un programme pour un musicien. |
| W5 | Lecteur web | Sur iPad ou ordinateur : mêmes thèmes, demi-page, pédale (clavier), affichage des annotations et annotation simple au stylet ou à la souris ; un programme peut être gardé hors ligne sur l'iPad. |
| W6 | Tablettes | Appairer, renommer, révoquer, voir la dernière synchro ; télécharger l'appli. |
| W7 | Réglages | Comptes (deux), connexions Claude, sauvegardes, corbeille, historique. |

L'interface web est en français, lisible sur ordinateur, tablette et téléphone, sobre et contrastée.

### 3.8 Connecteur Claude

Même principe que les connecteurs déjà en place (gestion locative, Menus famille, triphotos) :
adresse `https://<domaine>/mcp`, connexion OAuth 2.1 avec le compte de la personne. Outils en
français : état de la bibliothèque, recherche et fiches d'œuvres, formations et répertoires, imports
à vérifier (avec images réduites à la demande), correction et validation des imports, setlists,
historique. Toute validation en masse demande d'abord ce qu'elle ferait, puis l'accord explicite.

### 3.9 Exploitation

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| E1 | Installation | Une commande unique dans le Planificateur de tâches, à blanc d'abord, puis pour de vrai. |
| E2 | Mises à jour | Automatiques par le Watchtower partagé ; l'image contient aussi la dernière version de l'appli Android. |
| E3 | Sauvegardes | Chaque jour (dans la journée, rattrapée au démarrage) : copie de la base dans `sauvegardes/`, 14 jours gardés, restauration vérifiée automatiquement. Le dossier de la bibliothèque et `docker/partitions` vont dans Hyper Backup. |
| E4 | Vérification | Chaque jour : chaque fichier de la base existe et a la bonne empreinte ; un fichier déplacé est retrouvé ; un fichier manquant est signalé. |
| E5 | Santé | Page d'état et contrôles de santé des conteneurs. |

## 4. Interfaces, en bref

- **Appli web** : `https://partitions.<domaine>` (ou `http://IP-DU-NAS:8050` à la maison).
  Identifiant + mot de passe, verrouillage 15 minutes après 5 essais ratés.
- **Appli Android** « Partitions » : installée une fois depuis l'appli web (page Tablettes), puis
  mise à jour depuis le NAS. Fonctionne sur tablette e-ink, tablette classique et téléphone (le
  téléphone sert surtout à scanner).
- **Connecteur Claude** : `https://partitions.<domaine>/mcp`.

## 5. Architecture, en bref

Le détail technique (modèles, formats, API, arborescence) est dans [`architecture.md`](architecture.md).

- Deux conteneurs sur le NAS, la même image : `partitions-app` (site web, API des tablettes,
  connecteur Claude) et `partitions-worker` (import, OCR, découpage, miniatures, dossier de dépôt,
  sauvegardes, vérifications).
- Base SQLite dans `/volume1/docker/partitions/donnees`, sauvegardée par l'appli elle-même.
- Bibliothèque dans un dossier partagé choisi à l'installation, par exemple
  `/volume1/musique/Partitions` :
  - `À importer/` : le dossier de dépôt ;
  - `Bibliothèque/` : les parties rangées par œuvre ;
  - `Originaux/` : les fichiers reçus, tels quels ;
  - `Exports/` : PDF annotés et livrets ;
  - `index-bibliotheque.csv` : l'index lisible sans l'appli.
- Tablette : base locale et PDF dans le stockage privé de l'appli ; synchronisation par l'API v1 ;
  la même logique de synchronisation est testée sur l'ordinateur contre un vrai serveur.

## 6. Choix techniques

| Sujet | Choix | Pourquoi |
| --- | --- | --- |
| Serveur | Python 3.11 + Django 5.2, SQLite | Comme les autres applis du NAS ; deux utilisateurs, peu d'écritures. |
| Lecture des PDF (serveur) | pypdfium2 (rendu, texte), pypdf (extraction sans perte) | Rapide, licences permissives, déjà utilisé dans la gestion locative. |
| OCR | Tesseract (français, anglais, allemand, italien), sur le NAS | Hors ligne, rien n'est envoyé dehors. |
| Interface web | Pages Django, un peu de JavaScript sans étape de construction, pdf.js pour le lecteur | Simple à maintenir, rapide sur le NAS. |
| Appli tablette | Android natif en Kotlin (Jetpack Compose, Room, WorkManager, PdfRenderer d'Android) | La plus fiable hors ligne et la plus réactive au stylet, surtout sur e-ink. |
| Logique partagée de l'appli | Module Kotlin pur (`noyau`) : synchro, règles « ma partie », modes de page, minutage | Testable sur l'ordinateur, y compris contre un vrai serveur. |
| Scan | ML Kit Document Scanner (Google, sur l'appareil) | Détection des bords et nettoyage de qualité, sans service externe. |
| Gestes de la tête | ML Kit Face Detection (sur l'appareil) | Aucune image ne sort de la tablette. |
| Distribution de l'appli | APK construit par GitHub Actions, inclus dans l'image Docker, servi par le NAS | Pas de Play Store ; mises à jour sans manipulation. |
| Reconnaissance « intelligente » | Règles et dictionnaire sur le NAS, puis Claude par le connecteur | Pas de clé d'API à gérer, la personne garde la main. |

## 7. Organisation du travail

Pas de lots ni de réceptions intermédiaires : Claude développe et teste l'ensemble, puis présente un
produit terminé. Les seules actions de Mathias sont à la fin : fusionner dans `main`, lancer
l'installation sur le NAS, installer l'appli sur les tablettes.

Le développement est orchestré par des équipes d'agents : un socle commun d'abord (modèles, contrats,
squelettes), puis des modules en parallèle (import, synchro, interface web, lecteur web, connecteur,
exploitation, appli Android), puis des revues croisées qui cherchent les bugs et les vérifient avant
correction.

## 8. Critères de recette (vérifiés par des tests automatiques)

1. Un PDF de 40 pages contenant 20 parties d'harmonie est découpé en 20 parties correctement
   étiquetées (instrument, transposition, pupitre) dans au moins 90 % des cas sur le jeu d'essai ;
   le fichier d'origine est intact dans `Originaux/`.
2. Un scan sans texte (image) est lu par OCR et son instrument reconnu.
3. Un fichier déposé dans `À importer/` apparaît dans « À vérifier » en moins de deux minutes.
4. Une tablette appairée télécharge son périmètre, puis lit, tourne les pages et annote **sans
   réseau** ; ses annotations remontent au NAS à la synchro suivante et apparaissent dans le lecteur
   web.
5. Deux appareils annotent la même page hors ligne : après synchro, les deux jeux d'annotations sont
   présents, rien n'est perdu.
6. Une coupure pendant un téléchargement reprend sans corruption (empreinte vérifiée).
7. Supprimer une œuvre la met à la corbeille ; la restaurer rend tout, annotations comprises ;
   aucun fichier n'est effacé du NAS.
8. Une écriture dans `Originaux/` sur un fichier existant échoue toujours (test permanent).
9. La sauvegarde quotidienne se fait et se restaure ; elle est rattrapée si le NAS était éteint.
10. Le connecteur Claude passe le parcours OAuth complet et ses outils fonctionnent.
11. L'appli Android : modes une page, deux pages, demi-page et défilement ; thèmes ; pédale ;
    mode scène ; e-ink — vérifiés par tests et captures d'écran.
12. L'installation à blanc puis réelle fonctionne sur un « faux NAS » dans la CI.

## 9. Points ouverts

- **Dossier de la bibliothèque sur le NAS** : à choisir avec Mathias au moment de l'installation.
- **Tablettes** : pas encore achetées ; recommandations données avec la présentation finale.
- **Pédale** : recommandations données avec la présentation finale.
- Évolutions possibles : suivi audio, pédales MIDI, partage avec d'autres musiciens, nettoyage
  avancé des scans (redressement).
