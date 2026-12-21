# Architecture technique – Partitions

Ce document est **le contrat** entre les modules. Tout agent qui code un module le suit à la lettre ;
s'il doit s'en écarter, il le modifie ici dans le même commit et le signale.

## 1. Arborescence du dépôt

```
Partitions/
  CLAUDE.md
  docs/                      cahier des charges, architecture, installation, guide (hors image)
  contrats/                  vecteurs de test partagés Python ↔ Kotlin (JSON)
  serveur/                   projet Django (dossier copié dans l'image sous /app)
    manage.py
    config/                  settings.py, urls.py, wsgi.py
    bibliotheque/            modèles partagés, révisions, sérialisation/échanges, rangement des fichiers,
                             instruments, correspondance « ma partie », historique, file de tâches
    comptes/                 connexion, création des comptes, verrouillage, page Réglages > Comptes
    importation/             modèle Import, réception, analyse (texte, OCR, en-têtes), découpage,
                             validation, dossier de dépôt, import d'un dossier, pages web d'import
    synchro/                 modèles Appareil/CodeAppairage, API v1 des tablettes, fichiers, APK,
                             pages web « Tablettes »
    web/                     tableau de bord, bibliothèque, œuvres, formations, setlists, réglages,
                             corbeille, historique ; gabarit de base et feuille de style
    lecteur/                 lecteur web (pdf.js), son API JSON (session), mode hors ligne (PWA)
    connecteur/              OAuth 2.1 et serveur MCP
    exploitation/            worker (boucle), tâches planifiées, sauvegardes, vérification,
                             index CSV, santé, commande preparer-installation
  android/                   projet Gradle
    noyau/                   Kotlin pur (JVM) : modèles, client API, moteur de synchro, règles
    app/                     appli Android (Compose, Room, WorkManager, PdfRenderer…)
  docker/                    docker-entrypoint.sh, scripts de santé
  ci/                        essais d'intégration (faux NAS), lancement du serveur de test
  e2e/                       tests Playwright de l'interface web
  Dockerfile, requirements.txt, .github/workflows/ci.yml
```

Chaque application Django possède **ses** modèles, migrations, vues, `urls.py` (avec `app_name`),
gabarits (`<app>/templates/<app>/…`), statiques (`<app>/static/<app>/…`) et tests
(`<app>/tests/`). Le socle (`config/`, `bibliotheque/`, `comptes/`, gabarit de base) est écrit en
premier ; les autres modules ne modifient pas les fichiers des autres, sauf pour brancher une URL
déjà prévue ici.

## 2. Réglages (variables d'environnement)

| Variable | Exemple | Rôle |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | (aléatoire) | Obligatoire. |
| `PARTITIONS_DONNEES` | `/donnees` | Base SQLite (`base.sqlite3`), `cache/`, `apk/`. |
| `PARTITIONS_BIBLIOTHEQUE` | `/bibliotheque` | Racine de la bibliothèque (dossier partagé du NAS). |
| `PARTITIONS_SAUVEGARDES` | `/sauvegardes` | Sauvegardes de la base. |
| `PARTITIONS_ADRESSES` | `https://partitions.exemple.fr,http://192.168.1.10:8050` | Adresses données aux tablettes (dans l'ordre d'essai). La première en `https` sert aussi à `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS`. |
| `PARTITIONS_HOTES` | `partitions.exemple.fr,192.168.1.10,localhost` | `ALLOWED_HOSTS` en plus. |
| `PARTITIONS_DEBUG` | `0` | `1` seulement en développement. |
| `PARTITIONS_ROLE` | `app` ou `worker` | Lu par l'entrée Docker. |
| `TZ` | `Europe/Paris` | |

En développement et en test, sans variables : tout va dans `serveur/.local/` (ignoré par Git).

## 3. Arborescence de la bibliothèque (sur le NAS)

```
<PARTITIONS_BIBLIOTHEQUE>/
  À importer/                 dossier de dépôt (surveillé par le worker)
    _erreurs/                 fichiers non lisibles (déplacés ici avec un .txt explicatif)
  Bibliothèque/
    <Titre> (<Compositeur>)/
      <Titre> - <Libellé de la partie>.pdf
  Originaux/
    AAAA-MM/<nom d'origine>   fichier reçu, tel quel (suffixe « (2) » en cas de collision)
  Exports/                    PDF annotés, livrets de setlist
  Corbeille/                  fichiers des parties dont la corbeille a été vidée (jamais effacés)
  index-bibliotheque.csv
```

- Noms de fichiers : caractères interdits sous Windows (`\/:*?"<>|`) remplacés par `-`, espaces et
  points finaux retirés, longueur ≤ 120 caractères par élément, « ♭ » écrit « b » (`Clarinette en
  Sib 1`). Compositeur vide → `<Titre>` seul. Collision → suffixe ` (2)`, ` (3)`…
- Écritures **atomiques** : écrire dans `…tmp` à côté puis `os.replace`. Jamais d'écrasement d'un
  fichier existant ; les fichiers de `Originaux/` sont créés en lecture seule (`chmod 0o444`).
- Toute écriture passe par `bibliotheque/fichiers.py` qui vérifie que le chemin est sous la racine et
  refuse toute écriture sur un fichier existant de `Originaux/` (test permanent, recette n° 8).

## 4. Modèles (serveur)

Conventions : tous les modèles **synchronisables** héritent de `bibliotheque.models.Synchronisable` :

```python
class Synchronisable(models.Model):
    uuid = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    revision = models.BigIntegerField(default=0, db_index=True)   # attribuée à chaque enregistrement
    modifie_le = models.DateTimeField(auto_now=True)                # horloge du serveur
    supprime = models.BooleanField(default=False, db_index=True)   # corbeille / pierre tombale
    supprime_le = models.DateTimeField(null=True, blank=True)
    class Meta: abstract = True
```

`save()` attribue `revision = bibliotheque.revisions.prochaine()` (compteur unique, incrémenté dans
la transaction). Les requêtes « normales » utilisent le gestionnaire `objets_actifs` (non supprimés) ;
`objects` voit tout.

### 4.1 `bibliotheque`

| Modèle | Champs |
| --- | --- |
| `Compteur` | singleton `valeur` (BigInteger) |
| `Profil` | `utilisateur` (O2O User), `uuid`, `nom_affiche`, `couleur` (#RRGGBB) — synchronisé sous le type `utilisateur` |
| `Instrument` (Sync.) | `nom` (unique, ex. « Clarinette »), `famille` (`bois`, `cuivres`, `percussions`, `claviers`, `cordes`, `rythmique`, `voix`, `autre`), `transposition_defaut`, `cle_defaut`, `synonymes` (JSON liste de chaînes, minuscules sans accents), `ordre` (ordre de conducteur), `actif`. Liste initiale par migration de données (≥ 60 instruments). |
| `Ensemble` (Sync.) | `nom`, `type` (`harmonie`, `orchestre`, `big_band`, `pop_rock`, `jazz`, `chorale`, `musique_chambre`, `autre`), `couleur`, `description`, `archive` (bool) |
| `Pupitre` (Sync.) | `ensemble` FK, `utilisateur` FK User, `instrument` FK, `transposition`, `pupitre` (texte : « 1 », « 2 », « 1 & 2 », « solo », vide), `principal` (bool) |
| `Oeuvre` (Sync.) | `titre`, `sous_titre`, `compositeur`, `arrangeur`, `parolier`, `genre`, `tonalite`, `tempo`, `duree_secondes` (null), `annee` (null), `editeur`, `reference`, `niveau`, `etiquettes` (JSON liste), `notes`, `titre_tri` (titre normalisé pour tri/recherche, calculé) |
| `Repertoire` (Sync.) | `ensemble` FK, `oeuvre` FK, `statut` (`actuel`, `a_travailler`, `archive`), unique (ensemble, oeuvre) |
| `Fichier` | `sha256` (unique), `chemin` (relatif à la racine, unique), `taille`, `nb_pages`, `cree_le`, `import_origine` (FK `importation.Import`, null) — non synchronisé seul |
| `Partie` (Sync.) | `oeuvre` FK, `fichier` FK (PROTECT), `type` (`partie`, `conducteur`, `grille`, `lead_sheet`, `paroles`, `tablature`, `autre`), `instrument` FK null, `transposition` (`""`, `ut`, `sib`, `mib`, `fa`, `la`, `re`, `sol`, `autre`), `cle` (`""`, `sol`, `fa`, `ut3`, `ut4`, `percussion`, `tablature`), `pupitre`, `libelle` (calculé si vide), `ordre`, `pages` (JSON, §5.3), `notes` |
| `Setlist` (Sync.) | `titre`, `ensemble` FK null, `type` (`concert`, `repetition`, `autre`), `date` (null), `heure` (null), `lieu`, `notes`, `elements` (JSON, §5.4), `proprietaire` FK User null |
| `Annotation` (Sync.) | `utilisateur` FK, `partie` FK, `page` (int, 0 = première), `type` (`trait`, `surligneur`, `texte`, `symbole`, `lien`), `donnees` (JSON, §5.5), `cree_le_client`, `modifie_le_client` |
| `Favori` (Sync.) | `utilisateur` FK, `oeuvre` FK, unique (utilisateur, oeuvre) |
| `Historique` | `quand`, `utilisateur` FK null, `via` (`web`, `tablette`, `claude`, `depot`, `systeme`), `action`, `objet_type`, `objet_uuid`, `resume` (phrase en français), `details` (JSON) |
| `Tache` | `type`, `parametres` (JSON), `etat` (`attente`, `en_cours`, `terminee`, `erreur`), `priorite`, `tentatives`, `cree_le`, `debut`, `fin`, `message`, `resultat` (JSON) |
| `Reglage` | `cle` (unique), `valeur` (JSON) — petits réglages modifiables dans l'appli |

Supprimer une `Oeuvre` = `supprime=True` sur l'œuvre **et** ses parties, répertoires, annotations
(même date `supprime_le`) ; restaurer remet tout ce qui avait cette date. Vider la corbeille déplace
les fichiers de ces parties dans `Corbeille/` puis supprime les lignes (les pierres tombales des
objets restent connues des tablettes par le mécanisme du §6.3).

### 4.2 `importation`

| Modèle | Champs |
| --- | --- |
| `Import` | `uuid`, `utilisateur` FK null, `source` (`web`, `depot`, `dossier`, `appli`, `claude`), `nom_origine`, `chemin_original` (relatif, dans `Originaux/`), `chemin_pdf` (PDF analysé : l'original, ou sa conversion si c'était une image, rangée à côté), `sha256` (de l'original), `taille`, `nb_pages`, `etat` (`recu`, `analyse`, `a_verifier`, `valide`, `ecarte`, `erreur`), `analyse` (JSON §5.1), `proposition` (JSON §5.2), `doublon_de` FK `bibliotheque.Fichier` null, `oeuvre` FK null (résultat), `message`, `cree_le`, `analyse_le`, `valide_le`, `valide_par` FK null |

### 4.3 `synchro`

| Modèle | Champs |
| --- | --- |
| `Appareil` | `uuid`, `utilisateur` FK, `nom`, `modele`, `jeton_empreinte` (SHA-256, unique), `cree_le`, `vu_le`, `version_app`, `perimetre` (`tout`, `mes_ensembles`, `mes_parties`), `revision_vue` (dernière révision tirée), `actif` |
| `CodeAppairage` | `code_empreinte`, `utilisateur` FK, `expire_le` (10 min), `utilise` |

### 4.4 `connecteur`

`ClientOAuth`, `CodeOAuth`, `JetonOAuth` : repris de triphotos (`coeur/models.py`), mêmes champs.

## 5. Formats JSON

### 5.1 `Import.analyse`

```json
{
  "version": 1,
  "duree_ms": 5321,
  "pages": [
    {
      "index": 0,
      "source_texte": "pdf",            // "pdf" | "ocr" | "aucun"
      "texte": "Clarinet in Bb 1 ...",   // texte complet de la page (tronqué à 4000 caractères)
      "entete": "Bolero  Clarinet in Bb 1  M. Ravel",  // texte du haut de page (≈ 20 %)
      "rotation": 0,                     // rotation détectée à appliquer pour lire (0/90/180/270)
      "rognage": [0.04, 0.03, 0.97, 0.95], // boîte du contenu, normalisée (x0, y0, x1, y1)
      "instrument": {"nom": "Clarinette", "transposition": "sib", "pupitre": "1", "cle": "sol",
                      "texte": "Clarinet in Bb 1", "confiance": 0.92},   // ou null
      "type": "partie",                  // type de partie deviné pour la page
      "titre": "Bolero",                 // titre lu sur la page (ou null)
      "numero_page": 1,                  // numéro imprimé lu (ou null)
      "accords": 0.0                     // densité de symboles d'accords (0..1) → grille / lead sheet
    }
  ]
}
```

### 5.2 `Import.proposition`

```json
{
  "oeuvre": {
    "existante": null,                   // uuid d'une Oeuvre existante ou null
    "titre": "Bolero", "sous_titre": "", "compositeur": "Maurice Ravel", "arrangeur": "",
    "parolier": "", "genre": "", "tonalite": "", "annee": null, "editeur": "",
    "confiance": {"titre": 0.9, "compositeur": 0.7}
  },
  "segments": [
    {"debut": 0, "fin": 1, "type": "partie", "instrument": "Clarinette", "transposition": "sib",
     "cle": "sol", "pupitre": "1", "libelle": "", "confiance": 0.92}
  ],
  "ensembles": [],                        // uuids d'ensembles où ajouter l'œuvre au répertoire
  "candidats": [{"uuid": "…", "titre": "Boléro", "compositeur": "Ravel", "score": 0.88}]
}
```

`debut`/`fin` : index de pages **inclus** (0 = première page). Les segments couvrent des pages
distinctes ; une page non couverte est ignorée (page blanche, page de garde).

### 5.3 `Partie.pages`

Liste de longueur `nb_pages`, un objet par page :
`{"rotation": 0, "rognage": null, "rognage_auto": [x0, y0, x1, y1] | null}`.
`rognage` (choix manuel) prime sur `rognage_auto` ; `null` partout = page entière.

### 5.4 `Setlist.elements`

```json
[
  {"cle": "e1", "type": "oeuvre", "oeuvre": "<uuid>", "note": "enchaîner"},
  {"cle": "e2", "type": "pause", "texte": "Entracte"},
  {"cle": "e3", "type": "texte", "texte": "Présentation des musiciens"}
]
```

`cle` : identifiant stable de l'élément dans la liste (chaîne libre unique dans la setlist).

### 5.5 `Annotation.donnees`

Coordonnées **normalisées** dans la page telle que le moteur PDF la rend (après la rotation propre au
PDF, **avant** la rotation et le rognage d'affichage choisis par l'utilisateur) : (0, 0) en haut à
gauche, (1, 1) en bas à droite. Les tailles sont des fractions de la **largeur** de la page.

| `type` | `donnees` |
| --- | --- |
| `trait`, `surligneur` | `{"points": [[x, y, pression], …], "couleur": "#RRGGBB", "epaisseur": 0.003, "opacite": 1.0}` (surligneur : opacité 0.35 par défaut) |
| `texte` | `{"x": 0.5, "y": 0.2, "texte": "rit.", "taille": 0.025, "couleur": "#000000"}` |
| `symbole` | `{"x": …, "y": …, "symbole": "<nom>", "taille": 0.04, "couleur": "#000000"}` ; noms : `pp`, `p`, `mp`, `mf`, `f`, `ff`, `fff`, `sfz`, `crescendo`, `decrescendo`, `respiration`, `point_orgue`, `accent`, `regard`, `fleche_haut`, `fleche_bas`, `cercle`, `doigte_1` … `doigte_5`, `diese`, `bemol`, `becarre` |
| `lien` | `{"x": …, "y": …, "largeur": …, "hauteur": …, "cible_page": 3, "cible_y": 0.4, "libelle": "D.S."}` |

## 6. API v1 des tablettes (`/api/v1/…`, application `synchro`)

Authentification : en-tête `Authorization: Bearer <jeton d'appareil>` (sauf `appairage`). Réponses
JSON UTF-8. Erreurs : `{"erreur": "<code>", "message": "<phrase en français>"}` avec le bon statut
HTTP (401 jeton absent/révoqué, 404, 409, 413, 422, 429).

| Méthode et chemin | Rôle |
| --- | --- |
| `POST /api/v1/appairage` | Corps `{"code", "nom", "modele", "version_app"}` → `{"jeton", "appareil": {"uuid", "nom", "perimetre"}, "utilisateur": {"uuid", "nom_affiche"}, "adresses": [...]}`. 5 essais ratés par adresse IP et par 10 min, puis 429. |
| `GET /api/v1/moi` | `{"utilisateur", "appareil", "serveur": {"version", "revision"}, "adresses"}` |
| `PATCH /api/v1/moi` | `{"nom"?, "perimetre"?, "version_app"?}` |
| `GET /api/v1/synchro?depuis=N&limite=L` | Changements de révision > N (voir §6.2) |
| `POST /api/v1/synchro` | Envoi des changements de la tablette (§6.4) |
| `GET /api/v1/fichiers/<sha256>` | Le PDF ; `ETag: "<sha256>"`, prise en charge de `Range` (reprise) |
| `GET /api/v1/fichiers/<sha256>/pages/<n>.jpg?largeur=L` | Miniature d'une page (cache serveur) |
| `POST /api/v1/imports` | Multipart, champ `fichiers` (un ou plusieurs) → `{"imports": [{"uuid", "etat", "nom"}]}` (source `appli`) |
| `GET /api/v1/application` | `{"version_code", "version_nom", "sha256", "taille", "url"}` ou 404 si pas d'APK |
| `GET /api/v1/application/partitions.apk` | L'APK |
| `POST /api/v1/journal` | `{"evenements": [{"quand", "niveau", "message", "details"}]}` : journal de la tablette, gardé 30 jours |

### 6.2 Tirage (`GET /api/v1/synchro`)

```json
{
  "revision": 1250,              // plus grande révision incluse dans cette réponse
  "revision_serveur": 1400,      // révision courante du serveur
  "encore": true,                 // il reste des changements : rappeler avec depuis=revision
  "reinitialiser": false,         // vrai si depuis < plus_ancienne_revision_conservee (§6.3)
  "objets": [
    {"type": "oeuvre", "uuid": "…", "revision": 1201, "supprime": false, "donnees": { … }}
  ]
}
```

Types et `donnees` (les références sont des **uuid**) :

| `type` | `donnees` |
| --- | --- |
| `utilisateur` | `uuid`, `nom_affiche`, `couleur` |
| `instrument` | `nom`, `famille`, `transposition_defaut`, `cle_defaut`, `synonymes`, `ordre`, `actif` |
| `ensemble` | `nom`, `type`, `couleur`, `description`, `archive` |
| `pupitre` | `ensemble`, `utilisateur`, `instrument`, `transposition`, `pupitre`, `principal` |
| `oeuvre` | tous les champs de §4.1 sauf `titre_tri` |
| `repertoire` | `ensemble`, `oeuvre`, `statut` |
| `partie` | `oeuvre`, `type`, `instrument`, `transposition`, `cle`, `pupitre`, `libelle`, `ordre`, `pages`, `notes`, `fichier`: `{"sha256", "taille", "nb_pages"}` |
| `setlist` | `titre`, `ensemble`, `type`, `date` (AAAA-MM-JJ), `heure` (HH:MM), `lieu`, `notes`, `elements`, `proprietaire` |
| `annotation` | `utilisateur`, `partie`, `page`, `type`, `donnees`, `cree_le_client`, `modifie_le_client` |
| `favori` | `utilisateur`, `oeuvre` |

Les objets sont triés par révision croissante ; `limite` ≤ 1000 (défaut 500). Un objet supprimé est
envoyé avec `"supprime": true` et ses `donnees` (la tablette sait ainsi quoi retirer).

### 6.3 Pierres tombales

Quand la corbeille est vidée, les lignes disparaissent ; le serveur garde dans
`Reglage("plus_ancienne_revision_conservee")` la révision la plus haute des objets effacés.
Une tablette dont `depuis` est plus petit reçoit `"reinitialiser": true` et des objets complets :
elle retire alors localement tout objet absent de la liste complète.

### 6.4 Envoi (`POST /api/v1/synchro`)

```json
{"changements": [
  {"type": "annotation", "uuid": "…", "supprime": false, "base_revision": null,
   "modifie_le": "2026-12-21T20:15:03Z", "donnees": { … }}
]}
```
→ `{"resultats": [{"uuid": "…", "statut": "applique" | "conflit" | "refuse", "revision": 1401,
"message": "", "objet": { … objet serveur au format §6.2, si conflit ou refus }}]}`

Types modifiables par une tablette : `annotation` (création, modification, suppression, seulement
les siennes), `setlist` (création, modification, suppression), `partie` (seul le champ `pages`),
`favori` (création, suppression, seulement les siens). Tout autre champ ou type → `refuse`.

**Règle de conflit** (déterministe, dans `bibliotheque/echanges.py`) : si l'objet serveur a une
révision > `base_revision` (quelqu'un l'a modifié depuis), alors
- suppression contre modification : la **suppression d'une annotation** gagne, la **modification
  d'une setlist** gagne (on ne perd pas un programme) ;
- modification contre modification : la date `modifie_le` client la plus récente gagne ; égalité →
  le serveur garde la sienne ;
- le perdant est noté dans `Historique` (`action = "conflit"`, avec les deux versions dans `details`).
Un objet inconnu avec `base_revision = null` est créé avec l'uuid fourni (idempotent : renvoyer le
même changement deux fois ne crée pas de doublon).

## 7. Correspondance « ma partie »

Fonction partagée (Python `bibliotheque/correspondance.py`, Kotlin `noyau`), mêmes cas de test dans
`contrats/correspondance.json`. Une `Partie` correspond à un `Pupitre` si :
1. même instrument, **et**
2. transposition compatible (vide d'un côté ou égale), **et**
3. pupitre compatible : vide d'un côté, égal, ou contenu dans une partie combinée
   (« 1 & 2 », « 1+2 », « 1/2 », « I-II » contiennent « 1 » et « 2 »).
Les parties sans instrument de type `grille`, `lead_sheet`, `paroles` correspondent à tout membre
de l'ensemble. Classement quand plusieurs correspondent : pupitre exact > combiné > vide.

Périmètre d'une tablette (fichiers à télécharger) :
- `tout` : toutes les parties non supprimées ;
- `mes_ensembles` : parties des œuvres au répertoire (statut ≠ `archive`) des ensembles où
  l'utilisateur a un pupitre, plus les œuvres des setlists à venir ou datées de moins de 30 jours ;
- `mes_parties` : dans ces œuvres, les parties qui correspondent à un de ses pupitres, plus les
  grilles, lead sheets et paroles ; si aucune ne correspond, toutes les parties de l'œuvre.

## 8. Lecteur web et pages web

- Gabarit de base `web/templates/web/base.html` : en-tête (Bibliothèque, Import, Formations,
  Setlists, Tablettes, Réglages), messages, contenu ; feuille de style `web/static/web/partitions.css`
  (variables CSS, thème clair/sombre automatique, contraste AA, zones tactiles ≥ 44 px).
- Noms d'URL réservés (chaque module les implémente) :
  - `web:accueil`, `web:bibliotheque`, `web:oeuvre` (uuid), `web:ensembles`, `web:ensemble`,
    `web:setlists`, `web:setlist`, `web:reglages`, `web:corbeille`, `web:historique` ;
  - `comptes:connexion`, `comptes:deconnexion`, `comptes:premiere_connexion`, `comptes:comptes` ;
  - `importation:liste`, `importation:verifier` (uuid), `importation:deposer` ;
  - `synchro:tablettes`, `synchro:ajouter_tablette`, `synchro:installer_appli` ;
  - `lecteur:partie` (uuid), `lecteur:setlist` (uuid) ;
  - `connecteur:connexions` (réglages des connexions Claude).
- Le lecteur web lit et écrit les annotations par `/lecteur/api/…` (session Django), en appelant les
  mêmes fonctions `bibliotheque.echanges` que l'API des tablettes.
- Fichiers PDF pour le web : `/fichiers/<sha256>.pdf` (session), miniatures
  `/fichiers/<sha256>/pages/<n>.jpg`.

## 9. Worker et tâches

- Boucle (`exploitation/worker.py`) : toutes les 5 s, prend la `Tache` en attente de plus haute
  priorité ; toutes les 60 s, regarde `À importer/` (un fichier est pris quand sa taille n'a pas
  changé depuis 30 s) ; tâches du jour (avec rattrapage au démarrage si l'heure est passée) :
  sauvegarde à 8 h 45, vérification de la bibliothèque et index CSV à 13 h, nettoyage du cache et
  des journaux à 13 h 30.
- Types de tâches : `analyser_import`, `valider_import`, `importer_dossier`, `miniatures`,
  `renommer_fichiers`, `exporter_annote`, `livret_setlist`, `sauvegarde`, `verification`.
- Une tâche en échec est retentée 3 fois (1 min, 10 min, 1 h), puis reste en `erreur` avec son
  message, visible sur le tableau de bord.

## 10. Appli Android

- `minSdk 28`, `targetSdk`/`compileSdk` = dernière version stable disponible ; Kotlin, Jetpack
  Compose (Material 3), Room, WorkManager, OkHttp, kotlinx.serialization, CameraX + ML Kit (scan,
  visage), `android.graphics.pdf.PdfRenderer`.
- **`noyau`** (Kotlin JVM, sans Android) : modèles §6.2, client API (OkHttp), moteur de synchro
  (tirage paginé, envoi de la file d'attente, téléchargement reprenable et vérifié), interface
  `Depot` (stockage), règles « ma partie » et périmètre (§7), calcul des modes de page (une page,
  deux pages, demi-page, défilement), minutage du tourne-page, géométrie des annotations
  (lissage, gomme, sélection), correspondance des touches de pédale. Testé sur JVM, y compris contre
  un vrai serveur Django lancé par `ci/serveur_de_test.sh`.
- **`app`** : Room implémente `Depot` ; WorkManager lance la synchro (au démarrage, toutes les 15 min,
  sur demande ; jamais en mode scène) ; rendu PDF en tâche de fond avec cache de bitmaps (page
  courante ± 2) ; thèmes par `ColorMatrix` (contraste élevé : seuil adaptatif calculé une fois par
  page) ; mode e-ink proposé si le fabricant est Onyx/Boox, Bigme, Meebook, Hisense e-ink… ;
  captures d'écran de vérification par Robolectric + Roborazzi.
- Stockage local : `filesDir/fichiers/<sha256>.pdf` ; un fichier n'est utilisé qu'une fois son
  empreinte vérifiée ; les fichiers qui ne sont plus dans le périmètre sont retirés après la synchro.
