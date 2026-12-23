# Cahier des charges – Partitions (bibliothèque sur le NAS, lecteur sur tablette)

Version du 21 décembre 2026 · Mathias (révisée après relecture croisée)

## 1. Contexte et objectifs

Mathias et sa compagne jouent dans plusieurs formations : une **harmonie** (une partie séparée par
pupitre : « Clarinette en Si♭ 1 », « Trompette 2 »…) et des **groupes pop, rock et jazz** (grilles
d'accords, lead sheets, paroles, parfois des tablatures). Ils ont beaucoup de partitions papier et
des PDF dispersés, et veulent passer au numérique.

**Objectifs.**

1. **Centraliser** toutes les partitions sur le NAS Synology, rangées et lisibles même sans l'appli.
2. **Importer vite** : déposer des dizaines de PDF ou de scans d'un coup (y compris tout un classeur
   « Trompette 2 » passé dans le scanner) ; l'appli lit les pages, propose le titre, le compositeur,
   l'instrument, la transposition et le pupitre, découpe les gros PDF en parties et en œuvres, et on
   n'a plus qu'à vérifier.
3. **Lire sur tablette**, y compris sans réseau (le NAS est éteint de 20 h à 8 h, les répétitions et
   les concerts ont lieu le soir) : affichage rapide, tourne-page fiable (pédale, zones tactiles,
   demi-page, ordre de lecture avec reprises, gestes, tourne-page minuté), annotations au stylet,
   modes répétition et scène.
4. **Supporter deux familles de tablettes** : liseuses e-ink Android (Boox…), en noir et blanc et à
   rafraîchissement lent, et tablettes Android classiques. Un **téléphone Android** reçoit la même appli
   complète, pour consulter, travailler ou dépanner. Un **iPad** doit pouvoir dépanner : en
   ligne par le lecteur web, hors ligne par le livret PDF.
5. **Préparer les programmes** (setlists) de chaque formation et les retrouver enchaînés sur la
   tablette, y compris les changements de dernière minute faits le soir, hors ligne.
6. **Piloter avec Claude** : « range les partitions importées hier », « prépare la setlist du concert
   de samedi », comme avec les autres applis du NAS.

**Hors périmètre de la première version.** Le suivi de la musique par le micro (tourne-page qui
« écoute ») : très difficile sur des PDF scannés, il est noté comme évolution possible. Pas
d'édition des notes de musique (ce n'est pas un logiciel de gravure). Pas d'application iPhone/iPad
native : l'iPad passe par le lecteur web (en ligne) et le livret PDF (hors ligne). Pas de mode hors
ligne du lecteur web (il exigerait HTTPS en permanence et Safari efface ces données). Pas d'accès pour
des inconnus : douze comptes actifs au plus, créés par l'administrateur.

## 2. Principes non négociables

Ces règles priment sur toute fonctionnalité ; une évolution qui en viole une est refusée.

1. **Un fichier reçu n'est jamais modifié ni perdu.** Tout fichier importé est gardé tel quel dans
   `Originaux/`. Les PDF rangés dans `Bibliothèque/` sont des extraits sans perte (seule exception :
   une photo HEIC est convertie en JPEG pour fabriquer son PDF, l'original restant dans `Originaux/`).
   Les annotations, rotations, rognages et ordres de lecture sont enregistrés à part et ne touchent
   jamais au PDF.
2. **Aucune suppression automatique.** Supprimer met à la corbeille ; la vider est une action
   humaine explicite, et l'original reste dans `Originaux/`. Seules exceptions, en liste fermée : les
   sauvegardes de plus de 14 jours, les caches, les fichiers temporaires de l'appli elle-même et les
   journaux techniques (architecture §3.6).
3. **Les partitions restent lisibles sans l'appli** : arborescence claire et index CSV.
4. **La tablette marche sans réseau** pour tout ce qui est dans son périmètre, y compris les
   partitions reçues le soir même et les setlists modifiées hors ligne.
5. **Rien ne se perd à la synchronisation** : règles de conflit déterministes, tracées ; une
   restauration de sauvegarde, une révocation ou un ré-appairage n'effacent rien sur la tablette.
6. **Sur scène, rien ne doit surprendre.**
7. **Accès extérieur en HTTPS avec authentification.** Tablettes appairées par un jeton révocable.
8. **Pas de code sans test**, et des tests de bout en bout entre la tablette et le serveur.
9. **Aucune donnée personnelle dans le code ni dans l'image** publiée.

## 3. Besoins fonctionnels

### 3.1 Bibliothèque (serveur)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| B1 | Œuvres | Titre, sous-titre, compositeur, arrangeur, parolier, genre, tonalité, tempo, durée, année, éditeur, référence, niveau, étiquettes, notes. Une œuvre peut exister sans partie (liste de titres à numériser). |
| B2 | Parties | Chaque œuvre a des parties : partie d'instrument (instrument, transposition, clé, pupitre), conducteur, grille d'accords, lead sheet, paroles, tablature. Une partie = un PDF. Tonalité facultative (« Grille – Sol »). Libellé automatique (« Clarinette en Si♭ 1 ») modifiable. **Nouvelle version** d'une partie (« prenez la version 2 ») : une nouvelle partie remplace l'ancienne, qui reste lisible dans « Anciennes versions » avec ses annotations ; on peut reprendre ses annotations sur la nouvelle. |
| B3 | Instruments | Liste de référence (bois, cuivres, percussions, rythmique, claviers, cordes, voix) avec les synonymes français, anglais, allemands, italiens, espagnols et les abréviations des partitions (« Cl. », « Tpt », « Sax. A. », « Pos. »…). |
| B4 | Formations | Chaque formation (harmonie, big band, groupe pop…) a son répertoire (actuel, à travailler) et ses membres avec leurs pupitres (« Camille : Trompette en Si♭ 2 », avec transposition et clé). C'est ce qui permet d'ouvrir directement **ma partie**. Chacun peut archiver un morceau **pour lui seul** dans une formation. Pour un morceau, on peut mémoriser « pour ce morceau, ma partie est celle-ci » (dans une formation ou partout) ou « je ne joue pas ce morceau » (tacet). |
| B5 | Recherche | Par titre, compositeur, étiquette, formation, genre, instrument ; tri ; filtre « où j'ai une partie ». |
| B6 | Rangement NAS | `Bibliothèque/<Titre> (<Compositeur>)/<Titre> - <Partie>.pdf`, tenu par l'appli et renommé quand la fiche change ; on n'y range rien à la main (un fichier déplacé à la main est retrouvé par son empreinte et remis à sa place). `Originaux/` garde les fichiers reçus. Un index CSV lisible sans l'appli est régénéré chaque jour. Les fichiers créés appartiennent au compte DSM propriétaire du dossier. |
| B7 | Doublons | Un fichier déjà importé (même empreinte) est signalé, pas réimporté. Une œuvre au titre proche est proposée au lieu d'en créer une nouvelle. |
| B8 | Corbeille et historique | Chaque action est tracée (qui, quand, d'où : web, tablette, Claude, dossier de dépôt). Supprimer = corbeille, restaurable avec tout ce qui en dépendait. |

### 3.2 Import et reconnaissance

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| I1 | Dépôt web | Glisser-déposer de plusieurs fichiers (PDF, JPG, PNG, HEIC) depuis l'ordinateur, le téléphone (y compris un iPhone) ou l'iPad. Case « Ces photos forment une seule partition ». |
| I2 | Dossier de dépôt | Un dossier `À importer/` sur le NAS : tout ce qui y arrive (scanner réseau, copie depuis l'ordinateur), sous-dossiers compris, est importé tout seul puis **déplacé** dans `Originaux/`. Les fichiers parasites du NAS et des Mac (`@eaDir`, `#recycle`, `._*`…) sont ignorés. |
| I3 | Import d'un dossier existant | Choisir un dossier du NAS (parmi les dossiers partagés déclarés à l'installation) et en importer tous les PDF, **par copie** (le dossier d'origine n'est pas touché). |
| I4 | Scan et partage sur la tablette | Dans l'appli Android : scanner une partition (détection des bords, plusieurs pages) quand l'appareil a une caméra et les services Google ; sinon « Importer des fichiers ». Partager un PDF ou une photo depuis une autre appli (WhatsApp, e-mail) vers Partitions. |
| I4 bis | Lecture immédiate | Une partition reçue sur la tablette (partage, scan, import) est lisible, annotable et ajoutable à une setlist **tout de suite, hors ligne**, dans « Reçues (non rangées) ». L'envoi au NAS attend la prochaine synchro ; une fois rangée sur le NAS, elle rejoint la bibliothèque avec ses annotations. |
| I5 | Lecture des pages | Texte du PDF quand il est fiable (les polices musicales sont écartées) ; sinon reconnaissance de texte (OCR) sur les en-têtes et pieds de page, sur le NAS. Détection des portées, de l'orientation (pages scannées à l'envers ou de côté), des marges blanches (rognage automatique à l'affichage) et de l'endroit où couper une page en deux (demi-page). |
| I6 | Propositions | Titre, compositeur, arrangeur, genre, instrument, transposition, clé, pupitre et type de partie, avec un indice de confiance, à partir de l'en-tête des pages, du nom du fichier et des œuvres déjà connues. |
| I7 | Découpage | Un gros PDF est découpé en parties **et en œuvres** : toutes les parties d'une harmonie, un classeur scanné (une partie de 30 morceaux), un recueil, un Real Book. L'appli propose les coupures (changement d'instrument ou de titre, début de partie, table des matières du PDF), écarte page de garde et liste d'instrumentation, regroupe le conducteur, repère les exemplaires en double ; on corrige d'un clic, et un segment peut être rattaché à une autre œuvre ou à une nouvelle. Une feuille double (A3 avec deux pages côte à côte) est coupée en deux pages A4, sauf si on décoche la case ; pour un morceau déjà rangé, un bouton de sa fiche le fait pour toutes ses parties, en gardant les annotations et l'ancienne version. |
| I8 | Vérification | Une file « À vérifier » : miniatures des pages, coupures, fiches proposées, correction rapide au clavier, validation une par une ou en masse quand la confiance est bonne (seuil réglable, 0,9 par défaut, calibré par test). Option « nouvelle version de… » pour remplacer une partie existante. |
| I9 | Claude | Le connecteur permet à Claude de lire les imports en attente (texte, images réduites des en-têtes et des pages à la demande), de compléter les fiches et de les valider avec l'accord de la personne. |

### 3.3 Lecteur (appli Android)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| L1 | Hors ligne | Tout le périmètre de la tablette est copié en local (fiches, PDF, annotations, setlists). Un PDF qui sort du périmètre n'est retiré qu'après 7 jours, jamais s'il sert à une setlist à venir. |
| L2 | Rapidité | Pages préparées à l'avance : tourner une page est instantané sur une tablette classique, et le plus rapide possible sur e-ink (un seul rafraîchissement par tourne). |
| L3 | Modes de page | Une page ; deux pages côte à côte (paysage), en avançant d'une ou de deux pages (réglage) ; **demi-page** (on voit le haut de la page suivante pendant qu'on lit le bas de la page en cours, coupé entre deux systèmes, ligne de coupure déplaçable au doigt) ; défilement vertical continu. |
| L4 | Rognage | Marges blanches retirées automatiquement pour grossir la musique, à la **même échelle sur toutes les pages** d'une partie (les portées ne changent pas de taille d'une page à l'autre) ; réglable page par page ; rotation par page. Ces réglages valent pour les deux personnes. |
| L5 | Thèmes de lecture | Original, sépia, gris clair, anthracite, noir pur (inversé), contraste élevé (noir et blanc net, idéal pour les scans et l'e-ink). |
| L6 | Mode e-ink | Interface noir et blanc sans animation, grandes zones tactiles, nettoyage complet de l'écran toutes les N pages contre la rémanence, stylet sans latence. Proposé automatiquement sur une liseuse. |
| L7 | Répétition / scène | **Répétition** : outils d'annotation à portée, réglage de la coupure, de l'ordre de lecture, choix de ma partie, « filage » pour apprendre le minutage (T5), écran toujours allumé. **Scène** : plein écran, annotations verrouillées ; restent actifs les tourne-pages, les liens de saut et le retour, la liste de la setlist ; retour Android intercepté (sortie par appui long) ; option « pédale seulement » ; indicateur « pédale déconnectée » ; écran toujours allumé ; mode « ne pas déranger » si autorisé à l'installation (jamais de fenêtre à l'entrée en scène) ; heure et batterie discrètes ; aucun message ni synchronisation. Une setlist de concert du jour propose d'entrer en scène. |
| L8 | Setlists | Ouvrir un programme : ses pages forment un seul flux — après la dernière page d'un morceau, la pédale affiche directement la première page du suivant, avec **ma partie** de chacun ; une pause, un texte ou un tacet devient une page plein écran passée d'une pression ; bandeau « Ensuite : 5/14 Africa – Trompette en Sib 2 » et « → enchaîner » ; repère n°/total ; liste pour sauter à un morceau. À l'ouverture, état « Prête hors ligne » ou « N problèmes » (pas de partie pour moi, fichier pas téléchargé…) avec « Tout télécharger maintenant ». |
| L8 bis | Setlists hors ligne | Sur la tablette, hors ligne, en répétition : créer, dupliquer, ajouter un morceau ou une partition reçue, retirer, réordonner, insérer une pause ou un texte. Si les deux tablettes modifient la même setlist le soir, rien n'est perdu : la version perdante devient une setlist « (version de <tablette>) ». |
| L9 | Ordre de lecture et liens de saut | **Ordre de lecture** par partie (reprises, D.S., D.C. : « 1-3, 1-2, 4 »), suivi par la pédale dans tous les modes. **Liens** posés sur la partition (reprise, D.S., coda) : un toucher saute à la page et à l'endroit voulus ; un bouton « ← retour » reste affiché jusqu'au changement de page, et la première pression « précédente » ramène au point de départ. Actifs en scène. |
| L10 | Bibliothèque sur tablette | Mes formations, leur répertoire, mes setlists à venir, récents, favoris, reçues, recherche. Ouvre directement ma partie ; s'il n'y en a pas, l'appli n'en ouvre jamais une autre d'elle-même : elle affiche « Pas de partie pour <pupitre> », la liste des parties, et propose « Toujours celle-ci pour ce morceau » ou « Je ne joue pas ce morceau ». Sélecteur rapide des autres parties qui correspondent (Trompette 2 ↔ Grille ↔ Paroles) ; les parties non copiées sont grisées « pas sur la tablette ». |
| L11 | Reprise | Hors setlist, chaque partie rouvre à la dernière page lue, aussi sur une autre tablette. |

### 3.4 Tourne-page

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| T1 | Zones tactiles | Toucher à droite/en bas = suivante, à gauche/en haut = précédente ; tailles réglables ; balayage ; désactivables en scène. |
| T2 | Pédale Bluetooth | Toute pédale qui se comporte comme un clavier (AirTurn, PageFlip, Donner…), ainsi que les boutons de page des liseuses. Les touches s'apprennent en appuyant sur la pédale. Une 3e ou 4e touche peut servir à : morceau suivant, morceau précédent, retour de lien. La connexion ou la déconnexion de la pédale ne perturbe jamais l'affichage. |
| T3 | Boutons de volume | En option. |
| T4 | Gestes de la tête | En option, désactivé par défaut, sur les tablettes à caméra frontale : tourner nettement la tête à droite ou à gauche. Traitement sur la tablette, aucune image enregistrée, pastille « caméra active ». |
| T5 | Tourne-page minuté | En option : on lance un « filage » en répétition (joué sans arrêt jusqu'au bout), l'appli note le temps passé sur chaque page ; ensuite, elle tourne seule au même rythme (réglable en %), avec une barre de progression discrète. La pédale et le toucher restent prioritaires. |
| T6 | Suivi audio | Hors première version (voir section 1). |

### 3.5 Annotations

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| A1 | Outils | Stylo (épaisseurs, couleurs ; noir et gris sur e-ink), surligneur, gomme, texte, tampons musicaux (nuances pp à fff, respiration, point d'orgue, crescendo/decrescendo, accent, lunettes « regarder le chef », doigtés, flèches, cercle), sélection pour déplacer ou supprimer, annuler/rétablir. Dessin identique sur la tablette, le web et les PDF exportés. |
| A2 | Stylet | Option « stylet seulement » : le doigt tourne les pages, le stylet écrit, la paume est ignorée. Latence minimale, y compris sur liseuse Boox. |
| A3 | Personnelles | Chaque personne a ses annotations ; celles de l'autre peuvent être affichées en lecture seule. |
| A4 | Export | PDF annoté à la demande (impression, envoi à un musicien), sans toucher au PDF d'origine. |
| A5 | Synchro | Les annotations faites sur une tablette apparaissent sur les autres appareils et sur le lecteur web. |

### 3.6 Synchronisation et appareils

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| S1 | Appairage | Dans l'appli web, « Ajouter une tablette ou un téléphone » affiche un QR code qui marche partout : à la maison, sur un autre Wi-Fi ou en 4G. Pour les appareils sans caméra (beaucoup de liseuses), on tape une adresse et un code : ailleurs, l'adresse extérieure en `https://` et un code long (16 caractères) ; à la maison, l'adresse locale et un code court (8 caractères). Un bouton permet d'appairer l'appareil sur lequel la page est ouverte. Le code court ne marche qu'à la maison et le code long seulement en https, pour qu'aucun des deux ne puisse être intercepté. Sans accès extérieur, l'ajout se fait à la maison. |
| S2 | Synchro automatique | Dès que le NAS est joignable (à la maison ou par l'adresse extérieure) : à l'ouverture de l'appli, toutes les 15 minutes tant qu'elle est ouverte, à la sortie du mode scène, et sur demande (un bouton, ou en tirant l'écran vers le bas dans la bibliothèque) ; en arrière-plan quand le système le permet. Jamais pendant le mode scène. |
| S3 | Périmètre | Par tablette : tout, mes formations, mes parties (avec les autres parties de mon instrument, les grilles, lead sheets et paroles, et par défaut celles de l'autre compte, pour dépanner si une tablette tombe en panne), ou aucun (téléphone qui sert seulement à scanner). |
| S4 | Téléchargements sûrs | Reprise après coupure, empreinte vérifiée, place disponible contrôlée, priorité aux setlists à venir. |
| S4 bis | Données mobiles | Les partitions et les mises à jour de l'appli se téléchargent aussi en 4G et 5G. Un réglage de l'appareil permet de couper ces téléchargements pour économiser un forfait : les fiches, les setlists et les annotations se synchronisent alors quand même, l'appli dit combien de partitions attendent le Wi-Fi et leur taille, et un bouton permet de les télécharger quand même ; « Tout télécharger maintenant » d'une setlist marche aussi. |
| S5 | État visible | Dernière synchro, éléments en attente (annotations non envoyées depuis plus de 24 h signalées), erreurs, place utilisée, état de chaque setlist à venir. NAS injoignable le soir = état normal, jamais affiché comme une erreur. |
| S6 | Mise à jour de l'appli | Le NAS fournit la dernière version de l'appli ; la tablette la propose dans la bibliothèque (jamais dans le lecteur ni en scène) et envoie d'abord ses changements en attente. |
| S7 | Tablette perdue ou révoquée | Une tablette révoquée continue de lire hors ligne et n'efface rien ; on la ré-appaire. Une tablette cassée se remplace : on appaire la nouvelle et tout revient, sauf ce qui n'avait pas été synchronisé. Une restauration de sauvegarde du NAS ne fait perdre aucune annotation présente sur une tablette. |

### 3.7 Interface web (serveur)

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| W1 | Tableau de bord | Imports à vérifier, prochaines setlists, alertes (« Concert de samedi : pas de partie pour <compte> sur 2 morceaux », 7 jours avant), derniers ajouts, état des tablettes et des sauvegardes. |
| W2 | Bibliothèque | Liste et fiches des œuvres, parties, miniatures, ouverture dans le lecteur web, remplacement du PDF d'une partie (nouvelle version). |
| W3 | Import | Dépôt, suivi, vérification (I1 à I8), import d'un dossier du NAS. |
| W4 | Formations et setlists | Répertoires, pupitres, choix de partie par morceau, programmes (glisser-déposer pour l'ordre), durée totale et cumulée ; pour chaque compte, la partie trouvée de chaque morceau et les manques, et l'état de chaque tablette (« prête » ou « N fichiers manquants ») ; **livret PDF** d'un programme pour un compte (sommaire, ma partie de chaque morceau dans l'ordre avec mes annotations, pages « Tacet » et « Entracte », en-tête « 3/14 · Titre · Partie · p. 1/2 ») ; **feuille de setlist** A4 en gros caractères. |
| W5 | Lecteur web | Sur iPad ou ordinateur, en ligne : mêmes thèmes, même rognage, ordre de lecture, demi-page, pédale (clavier), affichage des annotations et mêmes outils d'annotation que l'appli (au doigt, au stylet ou à la souris). Hors ligne, l'iPad (ou un iPhone) utilise le livret PDF téléchargé dans la journée. |
| W6 | Tablettes | Les siennes (toutes pour l'administrateur) : appairer, renommer, révoquer, voir la dernière synchro réussie, les annotations reçues, l'état des setlists, l'écart d'horloge ; télécharger l'appli. |
| W7 | Réglages | Comptes, pour l'administrateur : rôle (administrateur ou utilisateur), groupes visibles, partage des annotations, mot de passe, désactivation (jamais d'effacement), douze actifs au plus ; un utilisateur ne voit que ses groupes, partout (site, tablettes, documents), ajoute ce qu'il veut et ne supprime que ce qu'il a ajouté ; mode jeu, présentation courte pour jouer, connexions Claude, sauvegardes, corbeille, historique. |
| W8 | Il me manque | Œuvres du répertoire actuel et des setlists à venir sans partie qui me corresponde : la liste de numérisation. |
| W9 | Aide intégrée | Aide en français consultable depuis chaque page web (« ? ») et dans l'appli, hors ligne (démarrer, importer, setlists, tablettes, lecture sur la tablette, pédale, scène, tablette pleine, tablette cassée, iPad, sauvegardes, problème). |

L'interface web est en français, lisible sur ordinateur, tablette et téléphone (dès 375 px de large),
sobre et contrastée. Les messages disent ce qui s'est passé puis ce que la personne peut faire, sans
jargon.

### 3.8 Connecteur Claude

Même principe que les connecteurs déjà en place (gestion locative, Menus famille, triphotos) :
adresse `https://<domaine>/mcp`, connexion OAuth 2.1 avec le compte de la personne. Outils en
français : état de la bibliothèque, recherche et fiches d'œuvres, formations (créer, modifier),
pupitres et répertoires, imports à vérifier (avec images réduites des en-têtes et des pages à la
demande), correction et validation des imports, setlists, liste « il me manque », historique. Toute
validation en masse demande d'abord ce qu'elle ferait, puis l'accord explicite.

Claude peut aussi apporter les fichiers lui-même : ceux d'un dossier Google Drive partagé par lien (le NAS les
télécharge) et ceux qu'il a dans la conversation (adresse d'envoi temporaire). Il joint ce qu'il a lu dans
leurs noms (titre, instrument, pupitre…) et complète au besoin la liste des instruments. Tout attend la
vérification dans Import : rien n'est rangé sans la personne.

### 3.9 Exploitation

| Réf | Besoin | Ce qui est attendu |
| --- | --- | --- |
| E1 | Installation | Une commande unique dans le Planificateur de tâches, à blanc d'abord, puis pour de vrai : elle écrit les fichiers. Puis un projet `partitions` créé dans Container Manager à partir de ces fichiers, qui démarre les deux conteneurs ensemble. La commande refuse une bibliothèque à la racine d'un dossier partagé. |
| E2 | Mises à jour | Automatiques par le Watchtower partagé ; l'image contient aussi la dernière version de l'appli Android, toujours signée avec la même clé. |
| E3 | Sauvegardes | Chaque jour (dans la journée, rattrapée au démarrage) : copie cohérente de la base dans `sauvegardes/`, vérifiée (intégrité, nombre de lignes), 14 jours gardés. Hyper Backup sauvegarde le dossier de la bibliothèque et `docker/partitions` **sans** `donnees/` (la base vivante), planifié entre 9 h et 19 h. Restauration par une commande du Planificateur, donnée par la page Sauvegardes. |
| E4 | Vérification | Chaque jour : chaque fichier de la base existe et a la bonne empreinte ; un fichier déplacé est retrouvé ; un fichier manquant ou altéré est signalé. |
| E5 | Santé | Page d'état (sauvegardes, vérification, worker, tâches en erreur, place libre) et contrôles de santé des conteneurs. |

## 4. Interfaces, en bref

- **Appli web** : `https://partitions.<domaine>` (ou `http://IP-DU-NAS:8050` à la maison).
  Identifiant + mot de passe, verrouillage 15 minutes après 5 essais ratés (par identifiant et par
  adresse, l'adresse réelle étant lue derrière le proxy de DSM). Création du premier compte libre
  depuis la maison, avec un code lu dans le journal du conteneur depuis l'extérieur.
- **Appli Android** « Partitions » : installée une fois depuis l'appli web (page « Installer l'appli » :
  un QR code valable 30 minutes, qui marche aussi hors de la maison et n'ouvre que le téléchargement),
  puis mise à jour depuis le NAS. Fonctionne sur tablette e-ink, tablette classique et
  téléphone : tous les écrans s'adaptent, droit ou couché (couché, la partition prend toute la largeur et
  avance par écran). Pour jouer, une tablette reste bien plus confortable.
- **Connecteur Claude** : `https://partitions.<domaine>/mcp`.

## 5. Architecture, en bref

Le détail technique (modèles, formats, API, arborescence) est dans [`architecture.md`](architecture.md).

- Un projet `partitions` dans Container Manager, qui regroupe deux conteneurs de la même image :
  `partitions-app` (site web, API des tablettes, connecteur Claude ; voit la bibliothèque **en lecture
  seule**) et `partitions-worker` (import, OCR, découpage, miniatures, dossier de dépôt, sauvegardes,
  vérifications ; seul à écrire dans la bibliothèque ; voit en lecture seule les dossiers partagés
  déclarés pour I3).
- Base SQLite dans `/volume1/docker/partitions/donnees`, partagée par les deux conteneurs, sauvegardée
  par l'appli elle-même dans `/volume1/docker/partitions/sauvegardes`.
- Bibliothèque dans un sous-dossier d'un dossier partagé choisi à l'installation, par exemple
  `/volume1/musique/Partitions` :
  - `À importer/` : le dossier de dépôt ;
  - `Bibliothèque/` : les parties rangées par œuvre ;
  - `Originaux/` : les fichiers reçus, tels quels ;
  - `Exports/` : PDF annotés, livrets et feuilles de setlist ;
  - `Corbeille/` : fichiers des parties dont la corbeille a été vidée ;
  - `index-bibliotheque.csv` : l'index lisible sans l'appli.
- Tablette : base locale et PDF dans le stockage privé de l'appli ; synchronisation par l'API v1 ;
  la même logique de synchronisation est testée sur l'ordinateur contre un vrai serveur.

## 6. Choix techniques

| Sujet | Choix | Pourquoi |
| --- | --- | --- |
| Serveur | Python 3.11 + Django 5.2, SQLite (WAL, transactions immédiates) | Comme les autres applis du NAS ; deux utilisateurs, peu d'écritures. |
| Lecture des PDF (serveur) | pypdfium2 (rendu, texte, polices), pypdf (extraction sans perte, signets) | Même moteur (PDFium) que la tablette ; licences permissives. |
| Analyse des pages | numpy et scipy (portées, orientation, rognage, coupure) | Rapide sur le processeur du NAS, sans OpenCV. |
| OCR | Tesseract (français, anglais, allemand, italien, espagnol), sur les bandes d'en-tête et de pied, sur le NAS | Hors ligne, rien n'est envoyé dehors ; quelques dixièmes de seconde par page. |
| Images | img2pdf (JPEG inséré sans ré-encodage), pillow-heif (photos d'iPhone) | Pas de perte inutile. |
| Interface web | Pages Django, un peu de JavaScript sans étape de construction, pdf.js pour le lecteur, segno pour les QR codes | Simple à maintenir, rapide sur le NAS. |
| Appli tablette | Android natif en Kotlin (Jetpack Compose, Room, WorkManager, PdfRenderer d'Android) | La plus fiable hors ligne et la plus réactive au stylet, surtout sur e-ink. |
| Stylet | SDK Onyx sur les liseuses Boox, Jetpack Ink ailleurs, derrière une même interface | Seul moyen d'écrire sans latence sur e-ink ; l'appli marche sans le SDK. |
| Logique partagée de l'appli | Module Kotlin pur (`noyau`) : synchro, règles « ma partie », ordre de lecture, modes de page, setlist, minutage | Testable sur l'ordinateur, y compris contre un vrai serveur. |
| Scan | ML Kit Document Scanner (Google, sur l'appareil), seulement si les services Google sont présents | Détection des bords de qualité, sans service externe ; sinon import de fichiers. |
| QR d'appairage | ML Kit Barcode (modèle embarqué) | Marche sans services Google. |
| Gestes de la tête | ML Kit Face Detection (modèle embarqué) | Aucune image ne sort de la tablette. |
| Distribution de l'appli | APK construit et signé (clé unique) par GitHub Actions, inclus dans l'image Docker, servi par le NAS | Pas de Play Store ; mises à jour sans manipulation. |
| Reconnaissance « intelligente » | Règles et dictionnaire sur le NAS, puis Claude par le connecteur | Pas de clé d'API à gérer, la personne garde la main. |

## 7. Organisation du travail

Pas de lots ni de réceptions intermédiaires : Claude développe et teste l'ensemble, puis présente un
produit terminé.

Le développement est orchestré par des équipes d'agents : un socle commun d'abord (modèles, contrats,
squelettes, versions figées), puis des modules en parallèle (import, synchro, interface web, lecteur
web, connecteur, exploitation, appli Android), puis des revues croisées qui cherchent les bugs et les
vérifient avant correction. **Ordre de construction interne** (tout est livré ; l'ordre garantit que
l'essentiel est solide en premier) : 1) import avec vérification, bibliothèque, rangement sur le NAS,
appairage, synchro, lecture hors ligne (une page, deux pages, demi-page, ordre de lecture), pédale,
zones tactiles, mode scène, annotations stylo, surligneur et gomme ; 2) setlists (flux, édition hors
ligne, état), choix de partie, partitions reçues, mode e-ink, scan, livret et export annoté,
connecteur Claude, liens de saut ; 3) le reste (défilement continu, thèmes, tourne-page minuté,
gestes de la tête…).

**Actions de Mathias**, chacune décrite pas à pas dans le guide d'installation :
1. Avant l'essai sur appareils réels : choisir et acheter les tablettes et la pédale sur les
   recommandations de Claude (section 9). L'appli est développée pour les deux familles de tablettes
   sans attendre cet achat.
2. Créer la clé de signature de l'appli et l'enregistrer dans les secrets GitHub (et une copie dans son
   gestionnaire de mots de passe).
3. Fusionner dans `main` ; rendre public le paquet `ghcr.io/mathiaspayet/partitions` la première fois.
4. Réserver l'adresse IP du NAS dans la box (bail DHCP fixe).
5. Créer le dossier de la bibliothèque dans File Station, avec son compte habituel.
6. Lancer la tâche d'installation à blanc, puis pour de vrai, puis créer le projet `partitions` dans
   Container Manager.
7. Régler le proxy inversé de DSM et le certificat pour `partitions.<domaine>`.
8. Créer les comptes, les formations et les pupitres (aide « Bien démarrer »).
9. Ajouter la bibliothèque et `docker/partitions` (sans `donnees/`) à Hyper Backup, entre 9 h et 19 h.
10. Donner au scanner réseau le droit d'écrire dans `À importer/`.
11. Installer l'appli sur les tablettes et régler la batterie (« non restreinte ») selon le guide.
12. Faire l'**essai sur appareils réels** : une liste d'une vingtaine de points à cocher (appairage,
    synchro de 1 Go, pédale, 2 h en mode scène sans extinction, stylet, rémanence, batterie, mise à
    jour de l'appli, livret sur l'iPad). C'est la seule réception demandée.

## 8. Critères de recette (vérifiés par des tests automatiques)

1. Sur le jeu d'essai (décrit dans l'architecture §13), un PDF de 40 pages contenant 20 parties
   d'harmonie, une page de garde, une liste d'instrumentation et un conducteur est découpé en
   20 parties dont **au moins 95 %** ont exactement les bonnes pages, le bon instrument, la bonne
   transposition et le bon pupitre (PDF vectoriels), et au moins 90 % sur sa version scannée à
   300 ppp ; aucune partie ne couvre la page de garde, la liste d'instrumentation ou le conducteur ;
   le fichier d'origine est intact dans `Originaux/`.
2. Un scan de 60 pages contenant 30 morceaux pour la même partie (Trompette en Sib 2) donne 30 œuvres
   ayant chacune cette partie.
3. Un scan sans texte (image) est lu par OCR et son instrument reconnu.
4. Un fichier déposé dans `À importer/` apparaît dans la liste des imports en moins de 30 secondes ; un
   scan de 2 pages est « À vérifier » en moins d'une minute, un scan de 40 pages en moins de
   90 secondes (sur la machine de test).
5. Les segments que l'appli juge assez sûrs pour la validation en masse sont justes dans au moins 98 %
   des cas.
6. Une tablette appairée télécharge son périmètre, puis lit, tourne les pages et annote **sans
   réseau** ; ses annotations remontent au NAS à la synchro suivante et apparaissent dans le lecteur
   web.
7. Deux appareils annotent la même page hors ligne : après synchro, les deux jeux d'annotations sont
   présents, rien n'est perdu. Deux tablettes modifient la même setlist hors ligne : aucune version
   n'est perdue.
8. Une coupure pendant un téléchargement reprend sans corruption (empreinte vérifiée). Une coupure
   pendant un envoi ne crée aucun doublon.
9. Supprimer une œuvre la met à la corbeille ; la restaurer rend tout, annotations comprises, y compris
   celles faites hors ligne entre-temps ; aucun fichier n'est effacé du NAS.
10. Une écriture dans `Originaux/` sur un fichier existant échoue toujours (test permanent).
11. La sauvegarde quotidienne se fait, se vérifie et se restaure ; elle est rattrapée si le NAS était
    éteint. Restaurer la sauvegarde du matin ne fait perdre aucune annotation présente sur une tablette.
12. Le connecteur Claude passe le parcours OAuth complet et ses outils fonctionnent.
13. L'appli Android : modes une page, deux pages, demi-page et défilement ; ordre de lecture et liens ;
    flux de setlist ; « ma partie » et choix de partie ; thèmes ; pédale ; mode scène ; e-ink —
    vérifiés par tests et captures d'écran, et le rendu réel des PDF par un émulateur dans la CI.
14. Une partition partagée sur la tablette hors ligne est lisible et annotable aussitôt ; une fois
    rangée sur le NAS, ses annotations sont sur la partie rangée.
15. L'installation à blanc puis réelle fonctionne sur un « faux NAS » dans la CI.

## 9. Points ouverts

- **Dossier de la bibliothèque sur le NAS** : à choisir avec Mathias au moment de l'installation
  (un sous-dossier d'un dossier partagé).
- **Tablettes et pédale** : pas encore achetées ; Claude donne ses recommandations avec la
  présentation du produit (un modèle e-ink de référence avec Android 11 ou plus, Google Play et stylet ;
  un modèle classique ; une pédale), pour que l'essai sur appareils réels puisse se faire. L'appli prend
  en charge les deux familles dès le départ (SDK Onyx derrière une interface, caméra et services Google
  facultatifs).
- **Gestes de la tête (T4) et tourne-page minuté (T5)** : gardés en option, construits en dernier ;
  Mathias peut décider de les retirer de la première version.
- Évolutions possibles : suivi audio, pédales MIDI, partage avec d'autres musiciens, nettoyage
  avancé des scans (redressement), mode hors ligne du lecteur web. (Le découpage automatique des pages
  doubles, d'abord noté ici, est fait : voir I7.)
