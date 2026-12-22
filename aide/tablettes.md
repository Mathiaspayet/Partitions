# Relier une tablette

L'appli Partitions garde sur la tablette **tout ce qu'il faut pour jouer, même sans réseau** : vos
parties, celles de vos setlists à venir et vos annotations.

## 1. Installer l'appli

Faites-le à la maison, en Wi-Fi :

1. Sur la tablette, ouvrez le navigateur (Chrome) à l'adresse de Partitions à la maison
   (elle est affichée sur la page **Tablettes**, par exemple `http://192.168.1.10:8050/tablettes/installer/`).
   À la maison, pas besoin de vous connecter pour cette page.
2. Touchez **Télécharger l'appli**.
3. Ouvrez le fichier téléchargé. Android demande l'autorisation d'installer des applis venant du
   navigateur : touchez **Paramètres**, activez **Autoriser cette source**, puis revenez et touchez
   **Installer**.

## 2. Relier la tablette au NAS

Faites-le à la maison, sur le Wi-Fi de la maison : le NAS refuse de relier une tablette depuis un
autre réseau (salle de répétition, 4G), pour que personne ne puisse intercepter le code.

1. Sur l'ordinateur, cliquez sur **Tablettes**, puis sur **Ajouter une tablette**, puis sur
   **Afficher un code**. La page montre une adresse, un code de 8 caractères (valable 10 minutes) et
   un QR code.
2. Sur la tablette, ouvrez l'appli. Au premier lancement, touchez **Commencer**.
3. À l'étape **Relier la tablette au NAS**, touchez **Scanner le QR code**, ou tapez l'adresse et le
   code (les liseuses n'ont souvent pas d'appareil photo), puis touchez **Relier la tablette**.
4. Suivez les étapes suivantes : liseuse ou non, partitions à garder, pédale. Tout se retrouve plus
   tard dans les réglages de l'appli.

La première synchronisation copie vos partitions : comptez quelques minutes.

## La synchronisation

Elle se fait toute seule quand la tablette est en Wi-Fi et que le NAS est allumé : à l'ouverture de
l'appli, puis toutes les 15 minutes. Jamais en mode scène. Le soir, quand le NAS est éteint, c'est
normal : la tablette continue de marcher et rattrape le lendemain.

Un morceau n'est jamais retiré de la tablette juste après une synchronisation (il faut 7 jours), et
jamais s'il est dans une setlist à venir.

## Suivre ses tablettes

La page **Tablettes** montre, pour chacune : la dernière synchronisation réussie, les annotations
reçues, l'état des setlists à venir, et si son horloge est fausse.

- **Renommer** : pour reconnaître chaque tablette (« Tablette de Camille », « Liseuse »).
- **Déconnecter** : la tablette ne peut plus parler au NAS, mais elle garde ses partitions et ses
  annotations. Voir [Tablette perdue ou cassée](tablette-cassee.md).

Chaque compte de la maison peut renommer ou déconnecter toutes les tablettes, y compris celles de
l'autre. C'est noté dans l'**Historique**, au nom de la personne qui l'a fait.

## Les annotations

Chaque trait, texte ou symbole est enregistré à part : rien n'est écrit dans le PDF. Si vous annotez
le même morceau sur deux tablettes, les deux annotations sont gardées. Voir
[Annoter une partition](annotations.md).
