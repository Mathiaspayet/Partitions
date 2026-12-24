# Relier une tablette

L'appli Partitions garde sur la tablette **tout ce qu'il faut pour jouer, même sans réseau** : vos
parties, celles de vos setlists à venir et vos annotations.

## 1. Installer l'appli

1. Sur l'ordinateur, cliquez sur **Tablettes** (en mode jeu : **Mon compte**, puis **Tablettes**), puis sur
   **Installer l'appli**. Avec l'appareil photo de
   la tablette ou du téléphone, scannez le QR code : la page de téléchargement s'ouvre, à la maison comme
   ailleurs, sans se connecter. Ce QR code marche 30 minutes ; rechargez la page pour en avoir un
   nouveau.
   Sans appareil photo, ouvrez le navigateur (Chrome) à l'adresse écrite à côté du QR code (à la maison,
   par exemple `http://192.168.1.10:8050/tablettes/installer/`).
2. Touchez **Télécharger l'appli**.
3. Ouvrez le fichier téléchargé. Android demande l'autorisation d'installer des applis venant du
   navigateur : touchez **Paramètres**, activez **Autoriser cette source**, puis revenez et touchez
   **Installer**.

L'appli est déjà sur l'appareil, mais il n'est pas encore relié au NAS ? Installez quand même la dernière
version, par-dessus l'ancienne : les mises à jour n'arrivent toutes seules qu'une fois l'appareil relié.

## 2. Relier l'appareil au NAS

Cela marche à la maison comme ailleurs (autre Wi-Fi, 4G). Si le NAS n'a pas d'adresse en `https://`, la
page le dit : l'appareil doit alors être à la maison, sur le même Wi-Fi que le NAS.

1. Sur l'ordinateur, de nouveau dans **Tablettes**, cliquez sur **Ajouter**, puis sur
   **Afficher un code**. La page montre un QR code, valable 10 minutes et une seule fois.
2. Sur la tablette, ouvrez l'appli. Au premier lancement, touchez **Commencer**.
3. À l'étape **Relier la tablette au NAS**, touchez **Scanner le QR code**. Sans appareil photo (beaucoup
   de liseuses), tapez l'adresse et le code affichés à côté, puis touchez **Relier la tablette**.
4. Suivez les étapes suivantes : liseuse ou non, partitions à garder, pédale. Tout se retrouve plus
   tard dans les réglages de l'appli.

La première synchronisation copie vos partitions : comptez quelques minutes. Cela marche aussi
en 4G ; pour économiser votre forfait, voir [Régler la tablette](reglages-tablette.md).

Si l'appli répond qu'une tablette se relie « seulement depuis la maison », ou n'accepte qu'un code de
8 caractères, c'est une ancienne version : refaites l'étape 1, puis affichez un nouveau code.

## Quelle adresse, quel code ?

Le QR code contient tout : il n'y a rien à choisir. À la main, l'adresse et le code vont ensemble,
prenez-les dans le même cadre :

- **Ailleurs qu'à la maison** : l'adresse en `https://` et le code long (16 caractères).
- **À la maison** : l'adresse locale (`http://192.168…`) et le code court (8 caractères).

Le code court est refusé hors de la maison, et le code long est refusé sans `https://` : ainsi, personne
ne peut intercepter un code sur un Wi-Fi inconnu. Un code qui a servi, ou qui a plus de 10 minutes, ne
marche plus : affichez-en un nouveau, rien n'est perdu.

## La synchronisation

Elle se fait toute seule quand la tablette a du réseau (Wi-Fi ou 4G) et que le NAS est allumé : à
l'ouverture de l'appli, puis toutes les 15 minutes. Jamais en mode scène. Hors de la maison, il faut que
le NAS ait une adresse en `https://`. Le soir, quand le NAS est éteint, c'est normal : la
tablette continue de marcher et rattrape le lendemain.

Pour synchroniser tout de suite : dans la bibliothèque, posez le doigt sur l'écran, tirez vers le bas, puis
relâchez. Cela marche aussi dans une formation, une setlist ou la fiche d'un morceau.

Un morceau n'est jamais retiré de la tablette juste après une synchronisation (il faut 7 jours), et
jamais s'il est dans une setlist à venir.

## Les morceaux d'une formation

Dans l'appli, touchez **Formations**. Chaque morceau montre la première page de **votre** partie : touchez-la pour
jouer. Dessous, un bouton par autre partie de votre famille d'instruments. Une page pâle avec un nuage : elle n'est
pas encore copiée sur la tablette.

- Pour changer de formation, touchez son nom, en haut.
- **Mes instruments** : le bouton à côté de la recherche (« Saxophones », par exemple) montre une autre famille, ou
  **Tous les instruments**. Le choix est retenu pour cette formation, sur cet appareil.
- Pour voir une liste au lieu des vignettes, le bouton en haut à droite.
- **Archiver** : touchez « ⋮ » à côté du morceau. Il descend tout en bas, avec les **Archivés**. C'est pour vous
  seulement, cela marche sans réseau, et rien n'est retiré de la tablette. Touchez **Annuler** si c'était une
  erreur, ou **Remettre en cours** plus tard.

## Suivre ses tablettes

La page **Tablettes** (dans **Mon compte** en mode jeu) montre chaque appareil : la dernière synchronisation réussie, la
place libre, et ce qui demande une action (horloge fausse, appli trop ancienne…). Touchez son nom pour voir l'état
des setlists à venir, les annotations reçues, et pour :

- **Renommer** : pour reconnaître chaque tablette (« Tablette de Camille », « Liseuse »).
- **Déconnecter** : la tablette ne peut plus parler au NAS, mais elle garde ses partitions et ses
  annotations. Voir [Tablette perdue ou cassée](tablette-cassee.md).

Vous voyez vos tablettes ; l'administrateur voit celles de tout le monde et peut en déconnecter une qui est
perdue. C'est noté dans l'**Historique**, au nom de la personne qui l'a fait.

## Les annotations

Chaque trait, texte ou symbole est enregistré à part : rien n'est écrit dans le PDF. Si vous annotez
le même morceau sur deux tablettes, les deux annotations sont gardées. Voir
[Annoter une partition](annotations.md).
