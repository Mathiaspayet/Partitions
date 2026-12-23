# Réponses de référence de l'API v1

Une réponse figée par route de l'API des tablettes (architecture §6 et §6.7). Elles servent à deux
choses :

- côté serveur, `serveur/synchro/tests/test_contrats_api.py` rejoue un scénario fixe et vérifie que
  chaque réponse **contient** toutes les clés de sa référence, avec le même type JSON (texte, nombre,
  booléen, null, liste, objet). L'API n'évolue que par ajouts : une clé nouvelle est permise, une clé
  disparue ou un type changé fait échouer le test ;
- côté appli, le noyau Kotlin lit chaque `reponse` avec ses propres classes (champs inconnus ignorés) :
  une référence qui ne se lit plus signale une rupture de l'API.

## Forme d'un fichier

```json
{"version": 1,
 "description": "…",
 "requete": {"methode": "POST", "chemin": "/api/v1/…", "entetes": {…}, "corps": {…}},
 "statut": 201,
 "reponse": {…}}
```

Les valeurs qui changent d'un essai à l'autre sont remplacées : uuid → `00000000-0000-4000-8000-00000000000N`
(dans l'ordre d'apparition, le même uuid garde le même remplaçant dans un fichier), date et heure →
`2026-12-21T19:00:00Z`, jeton → texte fixe, numéro de détail → `4F2A`. Les uuid choisis par la tablette
(`a0000000-…`) sont gardés tels quels.

| Fichier | Route |
| --- | --- |
| `appairage.json` | `POST /api/v1/appairage` (201) |
| `identite.json` | `POST /api/v1/identite` (vecteur « jeton 1, défi 1 » de `appairage.json`) |
| `moi.json`, `moi_modifier.json` | `GET` et `PATCH /api/v1/moi` |
| `synchro_tirage.json` | `GET /api/v1/synchro`, réduit au premier objet de chaque type (les 13 types) |
| `synchro_envoi.json` | `POST /api/v1/synchro` (une annotation) |
| `imports_envoi.json`, `imports_etat.json` | `POST` et `GET /api/v1/imports` |
| `application.json` | `GET /api/v1/application` |
| `journal.json` | `POST /api/v1/journal` |
| `erreur.json` | corps d'une erreur (ici 401 `jeton_invalide`) |

Les fichiers sont écrits par le test lui-même, après un ajout voulu (depuis `serveur/`) :

```
PARTITIONS_ECRIRE_CONTRATS_API=1 python manage.py test synchro.tests.test_contrats_api
```

Relire ensuite le `git diff` : seules des clés **ajoutées** sont acceptables.
