# Partitions – consignes pour Claude Code

Système de partitions numériques pour Mathias et sa compagne, musiciens dans plusieurs formations
(harmonie, groupes pop/rock/jazz). Trois pièces :

1. **Le serveur** (`serveur/`, Django) tourne sur le NAS Synology : bibliothèque des PDF, import et
   reconnaissance des partitions, interface web, lecteur web de dépannage (iPad, ordinateur),
   synchronisation des tablettes, connecteur Claude (MCP).
2. **L'appli Android** (`android/`, Kotlin) : lecteur hors ligne pour tablettes classiques et liseuses
   e-ink, annotations au stylet, tourne-page, modes répétition et scène, scan des partitions.
3. **La documentation** (`docs/`) : cahier des charges, architecture (les contrats techniques),
   installation sur le NAS, guide d'utilisation. L'aide affichée dans l'appli vit à part, dans `aide/`.

À côté : `contrats/` (vecteurs de test et ressources partagés Python ↔ Kotlin ↔ JavaScript) et
`jeu-essai/` (partitions d'essai de la reconnaissance, hors image).

Le détail est dans [`docs/cahier-des-charges.md`](docs/cahier-des-charges.md) (le quoi) et
[`docs/architecture.md`](docs/architecture.md) (le comment : modèles, formats, API, arborescence).
**Relis l'architecture avant de toucher au code** : c'est elle qui permet à plusieurs agents de
travailler en parallèle sans se marcher dessus.

## Avec qui tu travailles

- Mathias est ingénieur en génie électrique, **débutant en développement**. Il connaît bien son NAS et
  DSM, moins Git, Python, Kotlin et Docker.
- Parle-lui **en français**, de façon didactique : ce que tu fais et pourquoi, en phrases simples.
- Quand il doit agir lui-même (DSM, GitHub, tablette), donne des étapes numérotées avec les noms
  exacts des menus et les commandes à copier-coller.
- Il veut un **produit fini**, développé et testé de bout en bout sans réception intermédiaire.
  Avance seul ; ne demande son avis que pour une décision qui lui revient vraiment.

## Règles d'or (jamais d'exception)

1. **Un fichier reçu n'est jamais modifié ni perdu.** Chaque fichier importé est gardé tel quel dans
   `Originaux/`. Les PDF de la bibliothèque sont des extraits sans perte (pages copiées, jamais
   ré-encodées ; seule exception : une photo HEIC convertie en JPEG). Annotations, rotations,
   rognages et ordres de lecture sont stockés à part, jamais écrits dans le PDF (seule exception : une
   feuille double coupée en deux y est montrée moitié par moitié, elle y reste entière ;
   architecture §5.6.8). Aucune écriture
   n'écrase un fichier existant (`os.link`, jamais `os.replace`, architecture §3.2).
2. **Aucune suppression automatique.** Supprimer met à la corbeille ; seule une action humaine
   explicite la vide, et l'original reste dans `Originaux/`. Seules exceptions : la liste fermée de
   l'architecture §3.6 (vieilles sauvegardes, caches, fichiers temporaires de l'appli, journaux).
3. **Les partitions restent lisibles sans l'appli** : arborescence claire dans `Bibliothèque/` et
   index CSV régénéré chaque jour.
4. **La tablette marche sans réseau.** Tout ce qui est dans son périmètre est copié dessus ; lire,
   tourner les pages et annoter ne dépendent jamais du NAS (éteint de 20 h à 8 h). Un PDF n'est
   jamais retiré de la tablette juste après une synchro (délai de 7 jours, jamais pour une setlist à
   venir).
5. **Rien ne se perd à la synchronisation.** Chaque annotation est un objet séparé ; un conflit est
   résolu par une règle déterministe et tracé dans l'historique. Toute écriture d'un objet
   synchronisable reçoit sa révision dans la même transaction ; une révocation, un ré-appairage ou une
   restauration de sauvegarde n'effacent jamais rien sur la tablette (architecture §4.0, §6, §12.3).
6. **Sur scène, rien ne doit surprendre** : pas de fenêtre surgissante (les autorisations Android se
   demandent au premier lancement, jamais à l'entrée en scène), pas de mise à jour ni de
   synchronisation visible, écran toujours allumé, geste « retour » intercepté.
7. **Rien n'est exposé sur Internet sans HTTPS et authentification.** Les tablettes ont un jeton
   révocable ; Claude passe par OAuth 2.1.
8. **Pas de code sans test.**
9. **Aucune donnée personnelle dans le code ni dans l'image Docker** (prénoms, chemins réels du NAS,
   adresses, domaine) : elles vivent dans la base ou dans le `.env`. L'image est construite sur une
   liste blanche (`serveur/`, `docker/`, `aide/`, `contrats/`, l'APK) : `docs/`, `android/`,
   `jeu-essai/`, `e2e/` et `ci/` n'y entrent jamais.

## Environnement cible (aligné sur les autres applis de Mathias)

- NAS Synology **DS1522+** (8 Go de RAM, pas de carte graphique), DSM 7, **Container Manager**.
- **Éteint de 20 h à 8 h** : toute tâche automatique se fait dans la journée et se rattrape au
  démarrage.
- **Pas de SSH** : une commande unique dans le **Planificateur de tâches** de DSM (utilisateur root)
  écrit les fichiers, sur le modèle de triphotos (`preparer-installation`, à blanc par défaut) ; puis un
  **projet `partitions`** créé dans Container Manager à partir de ces fichiers démarre les deux
  conteneurs ensemble (architecture §11).
- **Déploiement** : push sur `main` → GitHub Actions (tests, APK, image) → `ghcr.io/mathiaspayet/partitions`
  → le **Watchtower partagé** (portée `gestion-locative`, étiquette
  `com.centurylinklabs.watchtower.scope=gestion-locative`) l'installe en 5 minutes environ. Ne jamais
  créer de second Watchtower. Un envoi qui ne touche que `docs/`, `README.md` ou `CLAUDE.md` ne passe
  qu'un contrôle d'une minute et ne publie rien (architecture §11.5) : l'envoyer seul, sans code.
  Le reste ne refait que ce qui a changé depuis un contrôle réussi (`ci/deja_controle.py`) : regrouper les
  commits en un seul envoi, et ne fusionner dans `main` qu'une branche verte, pour ne rien refaire deux fois.
- **Une livraison = un seul déploiement**, quand tout est prêt. Le dépôt est public depuis le 23/12/2026 : les
  contrôles y sont gratuits, et tout ce qu'on y envoie est visible par tous, historique compris (règle d'or 9).
  S'il redevient privé, les minutes sont comptées (forfait mensuel commun à toutes les applis de Mathias ; un
  contrôle complet en coûte environ 90, une fusion dans `main` environ 15). Dans les deux cas, un envoi fait
  seulement pour sauvegarder le travail porte `[skip ci]` dans le message de son dernier commit ; jamais sur le
  commit qu'on veut fusionner.
- **Ports déjà pris** : 3001, 8000, 8010, 8020, 8040, 8080, 8081, 8095, 8100, 8930.
  **Port de Partitions : 8050.**
- Accès extérieur prévu : `partitions.<domaine DDNS Synology>` par le proxy inversé de DSM
  (Let's Encrypt). Le domaine n'apparaît jamais dans le code : il vient du `.env`.
- Connecteur Claude : OAuth 2.1 intégré à l'appli Django, repris de triphotos (`coeur/oauth.py`).
- Python 3.11, Django 5.2, versions épinglées dans `requirements.txt` ; SQLite (WAL, transactions
  `IMMEDIATE`, réglages imposés en architecture §2.2) partagée par les conteneurs `app` et `worker`,
  sauvegardée chaque jour par l'appli elle-même (API de sauvegarde de SQLite, jamais une simple copie).
- Conteneurs : les deux en `user: "0:0"` ; `app` voit la bibliothèque **en lecture seule**, seul le
  worker y écrit, et chaque fichier créé est redonné au compte du NAS (`PARTITIONS_PUID`/`PGID`, jamais
  de chmod). Détail en architecture §11.
- Android : versions figées dans `android/gradle/libs.versions.toml` (écrit par le socle seulement) ;
  `applicationId` `fr.partitions.lecteur` ; APK toujours signé avec la même clé de publication (secrets
  GitHub), jamais avec une clé de debug sur `main` : sinon les mises à jour échouent et il faudrait
  désinstaller, donc perdre les annotations non synchronisées.

## Conventions

- Noms métier **en français** (modèles, champs, outils MCP, réglages, classes Kotlin métier) :
  `Oeuvre`, `Partie`, `Ensemble`, `chercher_oeuvres`… Sans accents dans les identifiants de code,
  avec accents dans tout ce qui est affiché.
- Commits petits et clairs, en français.
- Secrets dans `.env`, jamais dans Git ; fournir `.env.exemple`.
- Les vecteurs de test partagés entre Python, Kotlin et JavaScript sont dans `contrats/` : tous les
  côtés concernés doivent passer les mêmes cas.
- Toute écriture métier côté serveur passe par les fonctions partagées (architecture §9) : corbeille,
  historique, échanges de synchro, fichiers, validation d'import. Jamais de `QuerySet.update()` ni de
  `bulk_create()` sur un modèle synchronisable.
- Messages affichés : ce qui s'est passé, puis ce que la personne peut faire, sans jargon ; codes
  d'erreur de l'API pris dans la liste fermée `contrats/erreurs.json`.

## Définition de « terminé »

1. Le code et ses tests sont écrits, et tous les tests passent (`serveur` : `python manage.py test`,
   les tests d'`importation` dans l'image Docker avec le jeu d'essai ; `android` : `./gradlew test`,
   captures Roborazzi vérifiées sous Linux, et le petit jeu de tests sur émulateur de la CI). En CI, un
   test qui a besoin de Tesseract ou du jeu d'essai échoue au lieu de sauter.
2. Le comportement a été essayé pour de vrai (serveur lancé, page ouverte, capture d'écran regardée,
   ou test d'intégration de bout en bout).
3. La documentation est à jour si une décision a changé.
