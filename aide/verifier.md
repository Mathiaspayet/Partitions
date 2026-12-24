# Vérifier un import

Après l'analyse, Partitions vous montre ce qu'il a compris : les morceaux trouvés et, pour chacun,
les pages de chaque partie (« Clarinette en Si♭ 1 : pages 3 à 4 »). Rien n'entre dans la
bibliothèque tant que vous n'avez pas validé.

## Vérifier pas à pas

1. Cliquez sur **Import** (**Ajouter** en mode jeu) : les imports prêts sont dans **À vérifier**.
2. Ouvrez un import. Les miniatures des pages sont à gauche, les parties proposées à droite.
3. Pour chaque partie, regardez le titre du morceau, l'instrument, la transposition et le numéro de
   pupitre. Corrigez ce qui est faux.
4. Si une coupure est mal placée, choisissez la page et cliquez sur **Couper avant cette page**
   (touche C), ou réunissez deux parties.
   Une vignette marquée **Deux parties ?** porte deux parties, l'une sous l'autre (deux demi-pages) ou côte à
   côte (page double). Une page ne se range que dans une partie : vérifiez que c'est la vôtre qui est proposée.
   Dans un recueil, chaque grand titre commence un morceau : si c'est un mouvement du morceau d'avant, réunissez
   les deux.
   Deux pages côte à côte sur chaque feuille (une partition au format A3) ? La case **Couper les pages doubles en
   deux** est déjà cochée : vous obtiendrez des pages A4, dans l'ordre. Décochez-la pour garder les feuilles entières.
   Partitions ne les a pas reconnues ? La case est là, décochée, dès qu'une page est en largeur : cochez-la.
5. Une partie en trop (page de garde, liste des instruments) ? Écartez-la : ses pages ne seront pas rangées.
   Une page que Partitions n'a pas su lire vous est proposée quand même, à vérifier, plutôt que laissée de côté
   sans rien dire.
6. Quand tout est juste, cliquez sur **Valider**. Les parties sont rangées dans la bibliothèque.

Si le morceau existe déjà dans la bibliothèque, Partitions vous le propose : rattachez la partie à
ce morceau plutôt que d'en créer un second. Un arrangeur différent de celui du morceau connu n'est
jamais rattaché tout seul : Partitions vous laisse choisir.

Un champ vide veut dire que Partitions n'a pas trouvé, ou n'était pas assez sûr de lui : un nom d'arrangeur écrit
sans « arr. » reste vide, par exemple. Et « Basse Si♭ » peut être un euphonium ou un tuba : regardez la clé.

## Un fichier envoyé par Claude

Claude peut joindre à un fichier ce qu'il en sait : le titre, l'instrument, le pupitre… Un encadré en haut de la page
vous le dit :

- **Complété d'après ce qu'a indiqué Claude** : la page ne le disait pas, ou elle était mal lisible.
- **La page ne dit pas la même chose que ce qu'a indiqué Claude** : il s'est fié au nom du fichier. C'est ce qui est lu
  sur la page qui est proposé.
- **Partitions et Claude ne sont pas d'accord sur ce fichier** : Claude a indiqué que tout le fichier est une seule
  partie, alors que Partitions l'avait découpé. Il n'y a qu'une partie dans ce qui est proposé ; l'encadré rappelle le
  découpage que Partitions avait fait.
- **Claude a regardé la page et n'y a pas lu la même chose que Partitions.** C'est ce qu'il a vu qui est proposé, sauf
  si le fichier contient plusieurs parties.

Quand Partitions et Claude ne disent pas la même chose, les deux valeurs sont montrées : comparez avec l'image,
corrigez s'il le faut, puis validez. Quand vous rouvrez la page, l'encadré tient compte de vos corrections. Un tel import
n'est jamais rangé d'un coup avec les imports sûrs.

## Nouvelle version d'une partie

S'il s'agit d'une nouvelle édition d'une partie que vous avez déjà, choisissez-la dans
**Nouvelle version d'une partie existante ?** : l'ancienne reste lisible. Si c'est en fait un autre
arrangement du même morceau, cliquez sur **Créer plutôt un nouveau morceau** : les parties
existantes ne sont alors pas touchées.

Deux fichiers contiennent la même partie ? Le premier validé est rangé. Pour le second, Partitions vous
propose de remplacer la première : pour garder les deux, choisissez **Non : une partie de plus**.

## Aller plus vite au clavier

Sur un ordinateur, la touche **?** affiche les raccourcis : flèches pour changer de page ou de
partie, **C** pour couper, **Ctrl + Entrée** pour valider et passer à l'import suivant.

## Valider plusieurs imports d'un coup

Quand Partitions est très sûr de lui, le bouton **Valider les imports sûrs** range d'un coup tous
ceux qui dépassent le seuil de confiance. L'administrateur règle ce seuil dans **Réglages**, **Imports sûrs**. Avec le seuil
habituel, un fichier dont le nom contredit la page (autre instrument, autre titre) reste à vérifier.
Un import qui remplacerait une partie déjà dans la bibliothèque (une nouvelle version) n'est jamais
validé d'un coup : ce choix se vérifie toujours à l'œil. En cas de doute, vérifiez un par un : c'est
plus long, mais rien ne vous échappe.

## Un import ne vous convient pas

- **Écarter l'import** : il sort de la liste, le fichier reste dans **Originaux**. Vous pourrez le
  reprendre plus tard (bouton **Reprendre cet import**).
- Un fichier déjà dans la bibliothèque est signalé comme **doublon** : il n'est pas importé deux
  fois.

## Après coup

Sur la fiche d'un morceau, vous pouvez toujours corriger une partie : son libellé, son instrument,
sa place dans la liste (flèches « Placer avant » et « Placer après »), son ordre de lecture avec les
reprises (« 1-3, 2, 4 »). Vous pouvez aussi **remplacer son PDF** par une meilleure version.
L'ancienne version est gardée avec ses annotations, et un bouton vous propose de **reprendre vos
annotations** sur la nouvelle. Sur le NAS, la nouvelle version prend le nom habituel du fichier ;
l'ancienne est rangée dans le sous-dossier **Anciennes versions** du morceau.

## Plusieurs versions d'une même partie

À la vérification, sous **Nouvelle version d'une partie existante ?**, Partitions écrit la date des deux fichiers : le
nouveau et celui qui est déjà rangé. Si le nouveau semble plus ancien, la page le dit. C'est vous qui choisissez :

- « Oui, remplace… » : le nouveau passe en premier, l'ancien est gardé ;
- « Non : une partie de plus » : les deux restent côte à côte.

Deux dates peuvent être montrées : celle du fichier (pour un fichier téléchargé, c'est le jour du téléchargement) et celle
de la création du PDF, souvent plus parlante. Si aucune n'est connue, Partitions écrit le jour où il a reçu le fichier.

Pour remettre une ancienne version en premier : ouvrez la fiche du morceau, puis **Versions précédentes** sous la
partie, et touchez **Remettre en premier**. L'autre version prend sa place dans la liste : rien n'est effacé, chacune garde
ses annotations, et vous pouvez revenir en arrière de la même façon. Les tablettes suivent à la synchronisation d'après.

## Couper en deux des pages doubles déjà rangées

Un morceau a été rangé au format A3, avec deux pages par feuille ? Ouvrez sa fiche : le bouton **Couper les pages
doubles en deux** le fait pour toutes ses parties d'un coup. Pour une seule partie, ouvrez **Modifier cette partie**,
puis **Couper ses pages doubles en deux**.

- Les annotations de chacun et l'ordre de lecture passent sur les nouvelles pages.
- Une moitié de feuille toute blanche n'est pas gardée, et le résultat vous dit combien il y en avait. Une page qui ne
  porte qu'un mot (« TACET », « V.S. ») est gardée.
- Une feuille dont la musique traverse le milieu reste entière.
- Rien n'est perdu : la feuille entière reste dans **Versions précédentes**, avec le bouton **Revenir aux feuilles
  entières (avant la découpe)**. Ce que vous aurez écrit sur les pages coupées ira alors à la corbeille avec elles.
- La tablette reçoit les pages coupées à la synchronisation suivante.

Le bouton n'apparaît que si Partitions a reconnu des pages doubles : un petit carnet en largeur, d'une seule page,
n'est jamais coupé.
