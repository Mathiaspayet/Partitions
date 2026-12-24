# Brancher Claude sur Partitions

Ce guide se suit **une seule fois par personne** (chacun branche Claude avec son propre compte
Partitions). Il est **réservé aux administrateurs** : Claude peut lire et changer toute la bibliothèque. Un compte
qui n'est plus administrateur, ou désactivé, perd aussitôt son accès. Ensuite, depuis n'importe quelle conversation Claude (site, téléphone, ordinateur), vous
pouvez demander par exemple :

- « Qu'est-ce qui attend dans Partitions ? »
- « Range les partitions importées hier. »
- « Vérifie l'import *Harmonie – Printemps 2027.pdf* : les instruments sont-ils bien reconnus ? »
- « La page 7 de cet import est une partie de cor en fa, pas de trompette. Corrige. »
- « Prépare la setlist du concert de samedi avec *Marche des Volontaires*, *Valse lente* et *Africa*. »
- « Qu'est-ce qui me manque pour le concert de samedi ? »
- « Mets *Africa* à travailler dans le répertoire du big band. »
- « Crée la formation *Quintette du Lac*. J'y joue de la clarinette, premier pupitre. »
- « Qui a modifié la fiche de *Libertango* ? »
- « Voici un dossier Google Drive partagé : importe toutes les partitions dans Partitions. »
- « Importe dans Partitions les pièces jointes de cet e-mail. »

Ce que Claude **ne peut jamais faire** par ce connecteur : effacer une partition, vider la corbeille,
toucher aux fichiers reçus (gardés tels quels dans `Originaux/`), mettre une formation à la corbeille,
gérer les comptes ou les tablettes.
Chaque modification qu'il fait est notée dans l'**Historique** de Partitions avec la mention
« Claude ».

## Avant de commencer

Partitions doit déjà s'ouvrir à l'adresse `https://partitions.<votre domaine>`, avec le cadenas du
navigateur : c'est l'**étape 7** du guide [`installation-nas.md`](installation-nas.md). Claude
n'accepte que les adresses en HTTPS.

Pour vérifier : dans Partitions, ouvrez **Réglages**, puis **Claude**. La page affiche
l'adresse exacte à donner à Claude (elle se termine par `/mcp`). Si elle dit « Partitions n'a pas
encore d'adresse https », reprenez l'étape 7 du guide d'installation.

## Étape 1 — Ajouter le connecteur dans Claude

C'est le même parcours que pour vos autres connecteurs (gestion locative, Menus famille, triphotos).

1. Sur `claude.ai`, ouvrez **Paramètres**, puis **Connecteurs**.
2. Cliquez sur **Ajouter un connecteur personnalisé**.
3. Remplissez :
   - **Nom** : `Partitions`
   - **URL** : `https://partitions.<votre domaine>/mcp` (celle de la page **Connexions de Claude**)
   - Laissez vides les **paramètres avancés** (identifiant client) : Claude s'enregistre tout seul.
4. Cliquez sur **Ajouter**, puis sur **Se connecter** à côté de `Partitions`.
5. Une page de Partitions s'ouvre : connectez-vous avec **votre** identifiant et votre mot de passe
   (après 5 essais ratés, la connexion est bloquée 15 minutes, comme d'habitude).
6. La page **« Autoriser Claude ? »** explique ce que Claude pourra faire. Cliquez sur **Autoriser**.
7. Vous revenez dans Claude : le connecteur `Partitions` est marqué connecté.

Claude reçoit un jeton valable 1 heure, qu'il renouvelle tout seul ; sans usage pendant 90 jours, il
faudra se reconnecter. Votre mot de passe ne lui est jamais donné. Claude agit **au nom du compte qui
l'a autorisé** : « ma partie » et « il me manque » sont ceux de ce compte.

**Pour retirer l'accès** : dans Partitions, **Réglages**, puis **Claude**, puis
**Retirer** sur la ligne voulue. Claude devra se reconnecter (étapes 4 à 6) pour s'en servir de
nouveau.

## Étape 2 — Le projet « Partitions »

Un projet garde les consignes pour toutes les conversations sur les partitions.

1. Dans Claude, ouvrez **Projets**, puis **Créer un projet**.
2. **Nom** : `Partitions`.
3. Dans **Instructions du projet**, collez :

   ```text
   Tu m'aides à ranger et à préparer mes partitions avec le connecteur Partitions.
   Commence toujours par etat_bibliotheque.
   Pour vérifier un import, regarde voir_import puis voir_entetes ; n'ouvre une page entière
   (voir_page) qu'en cas de doute.
   N'invente jamais un titre, un compositeur ou un instrument : lis-le sur la partition ou demande-moi.
   Pour une nouvelle formation, demande-moi ce que chacun y joue avant d'ajouter les pupitres.
   Ne valide, n'écarte et ne modifie rien sans mon accord explicite ; pour plusieurs imports,
   montre-moi d'abord ce qui serait fait.
   Après chaque modification, dis ce qui a changé.
   ```

4. Vérifiez que le connecteur `Partitions` est activé pour ce projet (le bouton des outils, sous la
   zone de saisie).
5. Essai : demandez « Qu'est-ce qui attend dans Partitions ? ». Claude répond avec le nombre
   d'œuvres, les imports à vérifier, les prochaines setlists et ce qu'il reste à faire.

## Comment Claude vérifie un import

Quand vous déposez des PDF (page Import, dossier « À importer », scanner, tablette), Partitions les
analyse et **propose** un découpage : quelles pages forment quelle partie, de quel instrument, de
quelle œuvre. Avec Claude :

1. `lister_imports` : la liste des fichiers à vérifier, avec pour chacun la confiance la plus basse
   et s'il est « sûr » (toutes les étiquettes lues avec une bonne confiance). Elle va du plus ancien au
   plus récent, 50 à la fois : pour « les partitions importées hier », Claude demande ceux reçus
   depuis hier (`depuis`), et il peut voir la suite d'une longue liste (`decalage`).
2. `voir_import` : la proposition complète, ce que la validation rangerait, ce que l'analyse a lu sur
   chaque page, et les pages à regarder en priorité.
3. `voir_entetes` : une image réduite de **l'en-tête** de ces pages (le haut de la page, là où sont
   écrits l'instrument, le titre et le compositeur), à côté de ce que l'analyse y a lu. Claude
   compare et repère les erreurs.
4. Si besoin, `voir_page` (la page entière, réduite) ou `lire_texte_page` (le texte de la page, lu
   par OCR à la demande pour un scan).
5. `corriger_import` enregistre la proposition corrigée **sans rien ranger** et dit ce que la
   validation fera. Claude vous le montre.
6. Après votre accord, `valider_imports` confie le rangement au NAS, qui le fait en quelques
   secondes. **Pour plusieurs imports**, Claude doit d'abord vous dire ce qu'il ferait ; il ne
   confirme qu'après votre « oui ».

Les pages sont numérotées **à partir de 0** dans les outils (la page 1 du document est la page 0) :
Claude fait la conversion quand il vous parle. Seule exception : l'**ordre de lecture** d'une partie
(« 1-3, 1-2, 4 » pour les reprises) s'écrit comme dans l'appli, avec des pages à partir de 1, sans
conversion.

## Faire importer des fichiers par Claude

Claude peut faire entrer lui-même des fichiers dans la page **Import**. Ils y attendent votre
vérification, comme ceux que vous déposez : **rien n'est rangé sans vous**.

**Un dossier Google Drive partagé par lien** (un sous-dossier par morceau, un PDF par instrument) :

1. Donnez le lien du dossier à Claude, avec le connecteur **Google Drive** activé dans Claude : c'est avec
   lui que Claude lit la liste des fichiers. Partitions, lui, ne sait pas lire un dossier.
2. Claude donne à Partitions le lien de chaque fichier, avec ce qu'il a lu dans les noms (titre,
   compositeur, instrument, pupitre). Le NAS les télécharge un par un, même si vous fermez la conversation.
   S'il s'éteint à 20 h, il reprend à l'allumage.
3. Demandez « Où en sont les fichiers ? ». Un fichier refusé est expliqué. Le plus fréquent : il n'est pas
   **partagé par lien**. Dans Google Drive, son propriétaire choisit **Partager**, puis **Tous les
   utilisateurs disposant du lien**, et Claude redonne le lien.

**Des pièces jointes, ou des fichiers donnés dans la conversation** : Claude demande à Partitions une
adresse d'envoi, valable 30 minutes, et y envoie chaque fichier. Cette adresse ne sert qu'à déposer des
fichiers dans Import. Elle apparaît dans **Réglages**, **Claude**, **Envois ouverts** ; le bouton
**Fermer** l'arrête tout de suite. Il faut que l'espace de travail de Claude ait le droit de joindre votre
adresse : s'il répond que l'accès au réseau est bloqué, cherchez dans les **Paramètres** de Claude les
domaines autorisés pour l'exécution de code (rubrique **Capacités** ; le nom peut changer) et ajoutez-y
`partitions.<votre domaine>`. Sinon, déposez les fichiers vous-même dans la page Import.

**À la vérification**, ce que Claude a lu dans les noms complète ce que la page ne dit pas. Si la page dit
autre chose, Partitions montre les deux et propose ce qui est lu sur la page.

Claude peut aussi **regarder la première page** de chaque fichier avant de l'envoyer (demandez-le-lui :
« regarde chaque page avant d'envoyer »). Il le signale alors à Partitions, et c'est ce qu'il a vu qui est proposé,
même si Partitions a cru lire autre chose : vous n'avez plus qu'à contrôler. Seule exception : quand Partitions trouve
plusieurs parties dans le fichier, il ne sait pas de laquelle Claude parle, et montre seulement ce qu'il a indiqué.
Claude peut dire en plus :

- qu'un fichier est **une seule partie** (un conducteur, une partie de plusieurs pages) : Partitions ne le découpe
  pas ;
- le **libellé** d'une partie quand le nom habituel ne suffit pas, comme « Percussions (cymbales, triangle) ».

Dès qu'une valeur vient de Claude, ou que la page et lui ne disent pas la même chose, l'import n'est jamais compté
comme « sûr » : regardez l'image, puis validez ou corrigez.

**Plusieurs fichiers du même morceau** : le premier que vous validez crée le morceau, les autres fichiers du
même dossier le complètent. Pour en faire un morceau à part, cliquez sur **Créer plutôt une nouvelle œuvre**.
Si deux fichiers contiennent la même partie, le second attend votre réponse à **Nouvelle version d'une partie
existante ?** : la remplacer, ou **Non : une partie de plus**.

## Les outils, pour mémoire

| Outil | Ce qu'il fait |
| --- | --- |
| `etat_bibliotheque` | Vue d'ensemble : compteurs, imports à vérifier (et combien sont sûrs), prochaines setlists avec les morceaux sans partie, alertes, tâches en erreur, état du NAS, ce qu'il reste à faire. |
| `chercher_oeuvres` | Recherche par titre ou compositeur (fautes de frappe tolérées), formation, statut au répertoire, instrument. |
| `voir_oeuvre` | La fiche d'une œuvre, ses parties, ses formations, ses setlists, et « ma partie » de chaque compte. Pour une œuvre mise à la corbeille, Claude vous dit de la restaurer depuis la page Corbeille plutôt que de la scanner de nouveau. |
| `modifier_oeuvre` | Corrige la fiche (titre, compositeur, arrangeur, durée, tonalité, étiquettes…). |
| `modifier_partie` | Corrige une partie (instrument, transposition, clé, pupitre, libellé, ordre de lecture avec reprises) et redresse les pages affichées couchées ou à l'envers, toutes ou certaines (« tourne la page 2 »). Le PDF n'est jamais modifié. |
| `couper_pages_doubles` | Pour des partitions A3 avec deux pages par feuille : en fait des pages A4, pour tout un morceau ou quelques parties. Au-delà d'une partie, montre d'abord ce qui sera coupé et demande votre accord. Les annotations suivent, l'ancienne version reste. |
| `lister_ensembles`, `voir_ensemble` | Les formations, leurs membres et pupitres, leur répertoire. |
| `enregistrer_ensemble` | Crée une formation (nom, type, couleur, description) ou modifie sa fiche ; l'archive ou la ressort des archives. Si une formation porte déjà ce nom (majuscules, accents et espaces mis à part), elle n'est pas créée une seconde fois : Claude vous le dit. Si elle est à la corbeille, il vous dit de la restaurer depuis la page Corbeille. |
| `enregistrer_pupitre` | Ajoute ce que joue une personne dans une formation (instrument, transposition, clé, pupitre, instrument principal), le modifie ou le retire. La personne doit déjà avoir son compte. Si l'instrument n'est pas précis (« saxophone », « alto »), Claude vous donne les choix au lieu de deviner. |
| `modifier_repertoire` | Ajoute une œuvre au répertoire d'une formation, change son statut (actuel, à travailler), l'archive pour vous seulement (« archive ce morceau », et l'inverse) ou la retire du répertoire (elle reste dans la bibliothèque ; pour l'y remettre, il suffit de l'ajouter de nouveau). Si quelqu'un perdait ainsi un morceau d'une setlist à venir, Claude vous le dit d'abord et attend votre accord. |
| `lister_imports`, `voir_import` | Les fichiers reçus à ranger (50 à la fois, avec ceux reçus depuis une date et la suite d'une longue liste) et le détail de la proposition. |
| `voir_entetes` | Images réduites des bandes d'en-tête (12 au plus par appel). |
| `voir_page`, `lire_texte_page` | Une page entière réduite ; le texte d'une page (OCR à la demande). |
| `corriger_import` | Enregistre une proposition corrigée (rien n'est encore rangé), y compris « couper en deux les pages doubles ». |
| `valider_imports` | Range les imports vérifiés ; au-delà d'un import, montre d'abord ce qui sera créé ou complété, et demande votre accord. |
| `ecarter_import` | Écarte un import (le fichier reçu reste gardé ; l'import se reprend dans l'appli). |
| `lister_setlists`, `voir_setlist` | Les setlists (à venir, ou retrouvées par un mot du titre, du lieu ou par dates : « le concert de Noël 2024 »), la partie de chacun pour chaque morceau, les durées, l'état des tablettes. |
| `enregistrer_setlist` | Crée ou modifie une setlist (titre, formation, date, heure, lieu, morceaux, pauses). Pour modifier une setlist existante, Claude renvoie la liste complète lue par `voir_setlist` : les pauses, les textes, les partitions reçues, les notes et « enchaîner » sont gardés. Si quelqu'un a changé la setlist entre-temps (sur le site ou une tablette), rien n'est écrit : Claude la relit et refait le changement sur la liste à jour, sans rien effacer de ce qui a été ajouté. Sa réponse cite ce qu'il a retiré de la liste. Si quelqu'un perdait ainsi un morceau d'une autre setlist à venir, Claude vous le dit d'abord et attend votre accord. |
| `manquants` | La liste « Il me manque » d'un compte : les morceaux à numériser ou à demander. |
| `historique` | Les dernières actions (qui, quand, d'où). |
| `lister_instruments`, `enregistrer_instrument` | La liste des instruments que Partitions reconnaît ; en ajoute un ou le corrige (nom, synonymes, transposition, clé, groupe comme « Saxophones »). Un nom déjà pris est refusé, comme un mot que portent toutes les partitions (« solo », « 1 », « partie »). |
| `importer_liens`, `lister_liens` | Fait télécharger par le NAS des fichiers Google Drive partagés par lien (50 par appel), puis dit où ils en sont : en attente, reçu, refusé et pourquoi. Le même lien donné deux fois n'est importé qu'une fois. |
| `preparer_envoi` | Ouvre pour 30 minutes l'adresse où Claude envoie les fichiers qu'il a dans la conversation (100 au plus). |

Avec chaque fichier envoyé par ces deux outils, Claude peut joindre des **indications** : titre, compositeur, arrangeur,
type, instrument, transposition, clé, pupitre, libellé, et « vérifié » (il a regardé la page) ou « une seule partie ».

Les tablettes reçoivent les changements faits par Claude à leur prochaine synchronisation, comme
ceux faits dans l'appli web.

## En cas de souci

- **Claude dit que le connecteur n'est pas joignable** : ouvrez `https://partitions.<votre domaine>`
  dans le navigateur. Si la page ne s'ouvre pas, vérifiez le proxy inversé (étape 7 du guide
  d'installation). Le NAS est éteint de 20 h à 8 h : Claude ne peut rien faire pendant ce temps.
- **La page de Partitions dit « Connexion impossible »** pendant l'étape 1 : suivez le message
  affiché. Le plus souvent, il suffit de retirer le connecteur dans Claude (**Paramètres →
  Connecteurs**) puis de l'ajouter à nouveau.
- **« Connexion à Partitions nécessaire »** au bout de plusieurs mois : 90 jours sans usage sont
  passés, ou l'accès a été retiré. Dans **Paramètres → Connecteurs**, cliquez sur **Se connecter** à
  côté de `Partitions` et refaites les étapes 5 et 6.
- **Une modification de Claude ne vous plaît pas** : chaque modification est dans l'**Historique**
  de Partitions (avec les valeurs avant et après) ; corrigez la fiche dans l'appli, ou demandez à
  Claude de remettre l'ancienne valeur. Une œuvre retirée d'un répertoire reste dans la
  bibliothèque (elle n'est pas dans la **Corbeille**) : remettez-la depuis la fiche de la formation,
  ou demandez à Claude de l'ajouter de nouveau au répertoire.
- **Claude n'arrive pas à se connecter et parle de « trop d'enregistrements récents »** : Partitions
  limite les demandes de connexion venues d'Internet (pour qu'un robot ne remplisse pas le NAS).
  Attendez une heure, puis reconnectez le connecteur. La page **Connexions de Claude** montre
  aussi, s'il y en a, les **Connexions abandonnées** (commencées puis laissées, ou essais venus d'Internet) :
  elles ne donnent aucun accès, et le bouton **Effacer** les retire sans toucher aux applis autorisées.
- **Une validation reste « en cours »** : c'est le NAS (le conteneur `partitions-worker`) qui range
  les partitions. Ouvrez la page **État** de Partitions : si le worker ne répond pas, suivez la
  rubrique « En cas de souci » du guide d'installation.
