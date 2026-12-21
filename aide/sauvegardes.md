# Sauvegardes

Partitions sauvegarde **sa base** tout seul, chaque jour, et vérifie chaque sauvegarde en la
restaurant à l'essai. Ces sauvegardes restent sur le NAS : pour être à l'abri d'une panne de disque,
il faut aussi une copie ailleurs, avec **Hyper Backup**.

## Ajouter Partitions à Hyper Backup

1. Ouvrez **Hyper Backup** dans DSM.
2. Ouvrez votre tâche de sauvegarde (ou créez-en une vers un disque USB ou un autre NAS).
3. Dans **Dossiers**, cochez le dossier partagé des **partitions** et le dossier de l'appli
   Partitions, **sans** son sous-dossier `donnees` (la base y change sans cesse ; ses sauvegardes
   propres sont dans `sauvegardes`).
4. Programmez la sauvegarde **entre 9 h et 19 h** : le NAS est éteint la nuit.
5. Revenez au tableau de bord et cliquez sur **C'est fait**.

## Revenir en arrière

La page **Sauvegardes** (dans Réglages) liste les sauvegardes et donne la commande exacte à
coller dans le **Planificateur de tâches** de DSM pour en restaurer une.
Les annotations présentes sur les tablettes ne sont jamais perdues par une restauration.
