# Importer des partitions

Vous pouvez donner à Partitions des **PDF**, des **photos** (JPEG, PNG, ou HEIC, le format des photos
d'iPhone) et des scans. Un PDF peut contenir un seul morceau ou tout un classeur : Partitions sait le
découper.

> Chaque fichier reçu est gardé tel quel dans le dossier **Originaux** du NAS. Rien n'est jamais
> modifié ni perdu, même si vous écartez l'import ensuite.

## Depuis l'ordinateur, l'iPad ou le téléphone

1. Cliquez sur **Import** (**Ajouter** en mode jeu), puis sur **Déposer**.
2. Plusieurs photos d'une même partie ? Cochez d'abord **Ces photos forment une seule partition**. Si
   vous l'oubliez, la page pose la question avant l'envoi.
3. Glissez vos fichiers dans la zone, ou touchez-la pour les choisir.
4. L'envoi commence tout seul. Quand le site affiche **Tout est reçu.**, cliquez sur **Voir les
   imports**.

Chaque photo devient une page A4 (en largeur si la photo est en largeur), sans perte de qualité.
Une photo prise en mode « 200 Mpx » (certains téléphones) est trop grande pour le NAS : l'import le
dit ; reprenez-la en 12 ou 50 Mpx, ou réduisez-la.
Un PDF protégé contre la copie ou l'impression s'importe aussi ; seul un PDF qui demande un mot
de passe pour s'ouvrir est refusé, avec ce qu'il faut faire.

L'analyse prend de quelques secondes à une minute et demie selon le nombre de pages. Quand elle est
finie, l'import passe dans **À vérifier**. Vous voyez vos imports ; l'administrateur voit et vérifie aussi ceux
des autres.

## Depuis le dossier « À importer » du NAS

C'est pratique pour un scanner réseau ou une grosse copie depuis l'ordinateur.

1. Ouvrez le dossier partagé des partitions dans **File Station** (ou depuis l'ordinateur).
2. Copiez vos fichiers dans le dossier **À importer** (les sous-dossiers sont acceptés ; le nom d'un sous-dossier
   sert de titre si l'en-tête de la partition n'en donne pas).
3. Attendez une minute : Partitions les prend tout seul, puis les range dans **Originaux**.

Le NAS doit être allumé. Un fichier illisible est mis de côté dans **À importer/_erreurs**, avec une
petite note qui explique pourquoi. Un fichier déjà dans la bibliothèque n'est pas importé une
seconde fois : la page **Import** (**Ajouter** en mode jeu) dit où il est déjà.

## Depuis un dossier qui existe déjà sur le NAS

Vous avez déjà un dossier de partitions rangé à votre façon ? Partitions peut en faire une **copie**,
sans toucher au dossier d'origine. C'est réservé à l'administrateur (hors du mode jeu).

1. Cliquez sur **Import**, puis sur **Dossier du NAS** (sur un téléphone : **Import**, **Déposer**, **Dossier du NAS**).
2. Ouvrez les dossiers jusqu'au bon. Vous pouvez aussi coller son chemin tel que File Station le
   montre (par exemple « /musique/Harmonie ») dans **Aller directement à un dossier**.
3. Cliquez sur **Importer ce dossier**.

Le dossier de Partitions lui-même apparaît grisé, « Bibliothèque de Partitions (non importable) » :
ses partitions y sont déjà.

## Depuis la tablette

Dans l'appli, ouvrez **Plus**, puis **Partitions reçues** :

- **Scanner** : photographiez les pages (le bouton n'apparaît que si la tablette a un appareil photo) ;
- **Importer des fichiers** : choisissez un PDF ou une photo de la tablette ;
- ou, depuis une autre appli (e-mail, WhatsApp…), touchez **Partager** puis **Partitions**.

La partition est lisible et annotable **tout de suite**, même sans réseau. Elle part au NAS à la
prochaine synchronisation, où vous la vérifiez comme les autres. Vos annotations la suivent.

Une fois rangée dans la bibliothèque, elle quitte la liste **Partitions reçues** dès que la
partition rangée est sur la tablette. La supprimer de la liste avant ce moment ne fait rien perdre :
vos annotations restent sur la partition rangée. Si vous recevez de nouveau le même fichier (le chef
renvoie le même PDF), l'appli vous dit dans quel morceau de la bibliothèque il est déjà rangé.

## Pour que Partitions se trompe moins

- Un nom de fichier clair l'aide quand une page se lit mal : le titre, un tiret, puis l'instrument, la
  tonalité, le numéro et la clé, par exemple « Danse du phare - Trombone Sib 1 (clé de sol).pdf » ou
  « Danse du phare - Conducteur.pdf ». Ce qui est écrit sur la page passe toujours avant.
- Créez d'abord vos formations (page **Formations**) : leur nom, imprimé ou tamponné sur les
  partitions, n'est alors pas pris pour un compositeur ou pour un titre.

## Et ensuite ?

Partitions propose un découpage (quels morceaux, quelles parties) que vous vérifiez : voir
[Vérifier un import](verifier.md).

La page **Il me manque** (dans **Bibliothèque** ; en mode jeu, dans **Mon compte**) liste les morceaux de vos répertoires et de vos
setlists à venir pour lesquels vous n'avez pas encore de partie : c'est votre liste de choses à
scanner.
