# En cas de problème

## Une partition a disparu

1. Ouvrez **Réglages**, puis **Corbeille** (en mode jeu : **Mon compte**, puis **Corbeille**) : tout ce qui est
   supprimé y va d'abord. Un utilisateur y trouve ce qu'il a ajouté ; pour le reste, demandez à l'administrateur.
2. Cliquez sur **Restaurer** : le morceau revient avec ses parties et ses annotations.

Même après avoir vidé la corbeille, le PDF reste dans le dossier **Corbeille** du NAS, et le fichier
reçu à l'origine reste dans **Originaux**. Pour retrouver la partition dans la bibliothèque, copiez
l'un des deux dans le dossier **À importer** : elle est importée de nouveau, comme une nouvelle
partition à vérifier.

## Qui a changé quoi ?

Ouvrez **Réglages**, puis **Historique** : chaque modification y est notée, avec qui, quand, depuis
où (web, tablette, Claude, dossier de dépôt) et ce qui a changé. En mode jeu, l'historique est dans
**Mon compte** ; un utilisateur y voit ce qu'il a changé lui-même.

Une fiche (morceau, partie, formation) restée ouverte longtemps ne remet jamais en arrière ce que
quelqu'un d'autre a changé entre-temps : seuls les champs que vous avez modifiés sont enregistrés. Si
vous avez changé le même champ que lui, c'est votre saisie qui est gardée, la page vous le dit, et
l'ancienne valeur reste écrite dans l'**Historique** (ligne « Conflit sur… ») : recopiez-la si c'était
elle la bonne.

## Le tableau de bord signale une alerte

Ce tableau de bord est pour l'administrateur. Un administrateur en mode jeu y revient avec le bouton
**Administration**.

- **Pas de partie pour quelqu'un** dans une setlist : ouvrez la setlist, regardez la ligne en
  orange, puis importez la partie ou choisissez-en une sur la fiche du morceau.
- **Tâche en erreur** : ouvrez **Réglages**, puis **État du serveur**, et cliquez sur **Relancer**.
- **Fichier manquant ou altéré** : un fichier a été déplacé ou abîmé sur le NAS. Un fichier
  simplement déplacé dans le dossier des partitions (même depuis un Mac), ou dont un autre PDF a pris
  le nom (après la restauration d'une sauvegarde), est retrouvé tout seul à la vérification suivante,
  puis remis à sa place. Un PDF de la bibliothèque glissé par erreur dans
  **À importer** est remis à sa place tout de suite. Sinon, remettez-le à sa place, ou remplacez la
  partie depuis la fiche du morceau.
- **Sauvegarde trop ancienne** : le NAS était peut-être éteint. Ouvrez **Réglages**, puis
  **Sauvegardes**, et cliquez sur **Sauvegarder maintenant**.
- **PDF sans partie** sur la page **État du serveur** : un PDF du dossier des partitions ne
  correspond à aucune partie (une validation interrompue, ou un fichier posé à la main). Partitions
  ne le touche pas. S'il vous sert, glissez-le dans **À importer** ; sinon, déplacez-le hors du
  dossier **Bibliothèque** avec File Station.
- **Le disque du NAS est presque plein** : les imports et les sauvegardes risquent d'échouer.
  Libérez de la place sur le NAS (videz la **Corbeille** de DSM, retirez des fichiers inutiles), puis
  relancez ce qui a échoué (bouton **Valider** de l'import, ou **Relancer** sur la page **État du
  serveur**). Ne réimprimez pas le PDF : cela ajouterait encore un fichier.
- **Adresse refusée** sur la page **État du serveur** : une adresse donnée aux tablettes est mal
  écrite dans la configuration du NAS. Le message dit laquelle et quoi corriger.

## La tablette ne se synchronise plus

1. Vérifiez qu'elle a du réseau (le Wi-Fi de la maison ; ailleurs, un Wi-Fi ou la 4G, si le NAS a une
   adresse en `https://`) et que le NAS est allumé (il s'éteint de 20 h à 8 h : le soir, c'est normal).
   En 4G, si les partitions attendent le Wi-Fi, activez **Télécharger aussi en 4G et 5G** dans
   **Réglages**, **Synchronisation**.
2. Sur l'ordinateur, ouvrez **Tablettes** (en mode jeu : **Mon compte**, puis **Tablettes**) : regardez la date de la dernière synchronisation réussie.
3. Si la page dit **Appli trop ancienne**, mettez l'appli à jour : voir
   [Mettre à jour l'appli](mise-a-jour.md).
4. Si la tablette a été déconnectée, reliez-la de nouveau avec un nouveau code : rien n'est perdu.
5. Si elle dit « Place insuffisante », voir [La tablette est pleine](tablette-pleine.md).

## La tablette dit « Le NAS a beaucoup moins de partitions que la tablette »

Par prudence, la tablette n'a rien retiré. Cela arrive après une restauration du NAS, ou quand
beaucoup de partitions ont été supprimées d'un coup sur le site.

1. Sur l'ordinateur, vérifiez la bibliothèque : ces partitions ont-elles vraiment été supprimées ?
2. Si oui, sur la tablette, ouvrez **Synchronisation** (en bas de la bibliothèque), touchez
   **Retirer quand même…**, puis **Retirer de la tablette**.

Les changements pas encore envoyés partent d'abord au NAS : ils ne sont jamais retirés.

## Le lecteur web dit « Votre session a expiré »

Cliquez sur **Se reconnecter**, dans le bandeau en bas de la page : une fois votre mot de passe tapé,
le lecteur revient et les annotations pas encore envoyées partent toutes seules.

## Un import reste « En cours » longtemps

Un gros PDF scanné peut prendre quelques minutes. Si rien ne bouge après 10 minutes, prévenez l'administrateur.
Il ouvre **Réglages**, puis **État du serveur** : le « worker » (le programme qui analyse les imports) doit avoir donné signe de vie
récemment. Sinon, il redémarre Partitions :

1. Dans DSM, ouvrez **Container Manager**, puis **Projet** : sélectionnez **partitions**, puis
   **Action** et **Redémarrer** (ou **Démarrer**, s'il est arrêté).
2. Attendez deux minutes, puis rouvrez Partitions : l'import reprend tout seul.

> N'utilisez jamais **Supprimer** ni **Nettoyer** sur ce projet : **Redémarrer** suffit.
