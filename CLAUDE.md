# Partitions – consignes pour Claude Code

Système de partitions numériques pour Mathias et sa compagne, musiciens dans plusieurs formations
(harmonie, groupes pop/rock/jazz). Trois pièces :

1. **Le serveur** (`serveur/`, Django) tourne sur le NAS Synology : bibliothèque des PDF, import et
   reconnaissance des partitions, interface web, lecteur web de dépannage (iPad, ordinateur),
   synchronisation des tablettes, connecteur Claude (MCP).
2. **L'appli Android** (`android/`, Kotlin) : lecteur hors ligne pour tablettes classiques et liseuses
   e-ink, annotations au stylet, tourne-page, modes répétition et scène, scan des partitions.
3. **La documentation** (`docs/`) : cahier des charges, architecture (les contrats techniques),
   installation sur le NAS, guide d'utilisation.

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
   ré-encodées). Annotations, rotations et rognages sont stockés à part, jamais écrits dans le PDF.
2. **Aucune suppression automatique.** Supprimer met à la corbeille ; seule une action humaine
   explicite la vide, et l'original reste dans `Originaux/`.
3. **Les partitions restent lisibles sans l'appli** : arborescence claire dans `Bibliothèque/` et
   index CSV régénéré chaque jour.
4. **La tablette marche sans réseau.** Tout ce qui est dans son périmètre est copié dessus ; lire,
   tourner les pages et annoter ne dépendent jamais du NAS (éteint de 20 h à 8 h).
5. **Rien ne se perd à la synchronisation.** Chaque annotation est un objet séparé ; un conflit est
   résolu par une règle déterministe et tracé dans l'historique.
6. **Sur scène, rien ne doit surprendre** : pas de fenêtre surgissante, pas de mise à jour ni de
   synchronisation visible, écran toujours allumé.
7. **Rien n'est exposé sur Internet sans HTTPS et authentification.** Les tablettes ont un jeton
   révocable ; Claude passe par OAuth 2.1.
8. **Pas de code sans test.**
9. **Aucune donnée personnelle dans le code ni dans l'image Docker** (prénoms, chemins réels du NAS,
   adresses, domaine) : elles vivent dans la base ou dans le `.env`. `docs/` n'entre pas dans l'image.

## Environnement cible (aligné sur les autres applis de Mathias)

- NAS Synology **DS1522+** (8 Go de RAM, pas de carte graphique), DSM 7, **Container Manager**.
- **Éteint de 20 h à 8 h** : toute tâche automatique se fait dans la journée et se rattrape au
  démarrage.
- **Pas de SSH** : installation par une commande unique dans le **Planificateur de tâches** de DSM
  (utilisateur root), sur le modèle de triphotos (`preparer-installation`, à blanc par défaut).
- **Déploiement** : push sur `main` → GitHub Actions (tests, APK, image) → `ghcr.io/mathiaspayet/partitions`
  → le **Watchtower partagé** (portée `gestion-locative`, étiquette
  `com.centurylinklabs.watchtower.scope=gestion-locative`) l'installe en 5 minutes environ. Ne jamais
  créer de second Watchtower.
- **Ports déjà pris** : 3001, 8000, 8010, 8020, 8040, 8080, 8081, 8095, 8100, 8930.
  **Port de Partitions : 8050.**
- Accès extérieur prévu : `partitions.<domaine DDNS Synology>` par le proxy inversé de DSM
  (Let's Encrypt). Le domaine n'apparaît jamais dans le code : il vient du `.env`.
- Connecteur Claude : OAuth 2.1 intégré à l'appli Django, repris de triphotos (`coeur/oauth.py`).
- Python 3.11, Django 5.2, versions épinglées dans `requirements.txt` ; SQLite (WAL) sauvegardée
  chaque jour par l'appli elle-même.

## Conventions

- Noms métier **en français** (modèles, champs, outils MCP, réglages, classes Kotlin métier) :
  `Oeuvre`, `Partie`, `Ensemble`, `chercher_oeuvres`… Sans accents dans les identifiants de code,
  avec accents dans tout ce qui est affiché.
- Commits petits et clairs, en français.
- Secrets dans `.env`, jamais dans Git ; fournir `.env.exemple`.
- Les vecteurs de test partagés entre Python et Kotlin sont dans `contrats/` : les deux côtés
  doivent passer les mêmes cas.

## Définition de « terminé »

1. Le code et ses tests sont écrits, et tous les tests passent (`serveur` : `python manage.py test` ;
   `android` : `./gradlew test`).
2. Le comportement a été essayé pour de vrai (serveur lancé, page ouverte, capture d'écran regardée,
   ou test d'intégration de bout en bout).
3. La documentation est à jour si une décision a changé.
