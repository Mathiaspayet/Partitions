# Sauvegardes

Partitions sauvegarde **sa base** tout seul, chaque jour, et vérifie chaque sauvegarde. Si le NAS
était éteint à l'heure prévue, la sauvegarde se fait à son prochain démarrage. Au moins 14 jours de
sauvegardes sont gardés (et toujours les 14 dernières).

Ces sauvegardes restent sur le NAS. Pour être à l'abri d'une panne de disque, il faut aussi une copie
ailleurs, avec **Hyper Backup**.

## Ajouter Partitions à Hyper Backup

1. Dans DSM, ouvrez **Hyper Backup**.
2. Ouvrez votre tâche de sauvegarde, ou créez-en une vers un disque USB ou un autre NAS.
3. Dans **Dossiers**, cochez le dossier des **partitions** et le dossier de l'appli
   (`docker/partitions`), **sans** son sous-dossier `donnees` : la base y change sans cesse, et ses
   copies propres sont dans `sauvegardes`.
4. Programmez la sauvegarde **entre 9 h et 19 h** : le NAS est éteint la nuit.

## Voir l'état des sauvegardes

Cliquez sur **Réglages**, puis sur **Sauvegardes** : la liste des sauvegardes, leur date et le
résultat de leur vérification. Le bouton **Sauvegarder** en fait une tout de suite (avant
une grosse modification, par exemple).

## Revenir en arrière

En cas de grosse erreur, on peut remettre la base dans l'état d'une sauvegarde.

1. Ouvrez **Réglages**, puis **Sauvegardes**, cliquez sur **Restaurer…** à côté de la
   sauvegarde choisie, puis sur **Copier la commande**.
2. Dans DSM, ouvrez **Panneau de configuration**, puis **Planificateur de tâches**, puis **Créer**,
   **Tâche planifiée** et **Script défini par l'utilisateur**.
3. Onglet **Général** : utilisateur **root**, et décochez **Activé** (la tâche ne doit jamais se
   lancer toute seule).
4. Onglet **Paramètres de tâche** : collez la commande, puis cliquez sur **OK**.
5. Sélectionnez la tâche, cliquez sur **Exécuter** et confirmez. La commande arrête Partitions,
   restaure la base, puis redémarre tout : rien à faire dans Container Manager. Attendez 2 minutes,
   puis rouvrez Partitions.
6. Une fois la restauration réussie, supprimez la tâche du Planificateur.
7. Ouvrez **Réglages**, puis **Comptes** : les rôles et les groupes visibles de chacun sont ceux du jour
   de la sauvegarde. Refermez ce que vous aviez fermé depuis, puis cliquez sur
   **Les comptes sont vérifiés**. L'accueil vous le rappelle jusque-là.

La page **Sauvegardes** redonne ces étapes en détail, avec l'endroit où lire le compte rendu.

Les annotations présentes sur les tablettes ne sont jamais perdues par une restauration : elles
repartent au NAS à la synchronisation suivante. C'est vrai aussi pour celles de l'autre personne :
si vous aviez annoté sur l'iPad après la sauvegarde et que seule la tablette de votre partenaire avait
reçu l'annotation, c'est sa tablette qui la rend au NAS, à votre nom.
Un seul cas demande un coup d'œil : une annotation corrigée sur le site ou l'iPad après la sauvegarde,
et que votre propre tablette n'avait pas encore reçue, peut revenir telle qu'elle était avant sa correction.

Une setlist marquée **À confirmer** est revenue par la tablette de quelqu'un d'autre : voir
[Préparer une setlist](setlists.md).

> Une restauration ne touche pas aux PDF du NAS. Et une partition supprimée part d'abord à la
> corbeille ; le fichier reçu à l'origine reste toujours dans **Originaux**.

## Après une panne de disque

La page Sauvegardes n'est plus accessible (la base est perdue, et votre compte avec elle) : suivez le
guide d'installation, partie **Après une panne de disque**. Restaurez la sauvegarde la plus récente
**datée d'avant la panne**, et ne créez pas de compte avant : votre compte revient avec la base.
