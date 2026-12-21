# Contrats partagés

Fichiers lus par tous les côtés qui appliquent une même règle : le serveur (Python), l'appli
Android (Kotlin, module `noyau`) et le lecteur web (JavaScript). Chaque côté a des tests qui
parcourent **tous** les cas d'un contrat (architecture §15). Aucune donnée personnelle ici : ces
fichiers sont copiés dans l'image Docker et dans l'APK.

| Fichier | Règle | Python |
| --- | --- | --- |
| `correspondance.json` | « ma partie » (§7.1, §7.2) | `bibliotheque/correspondance.py` |
| `normalisation.json` | recherche, synonymes, titre de tri | `bibliotheque/normalisation.py` |
| `uuid.json` | uuid déterministes (§4.0.4) | `bibliotheque/identifiants.py` |
| `ordre_lecture.json` | « 1-3, 1-2, 4 » (§5.3) | `bibliotheque/ordre_lecture.py` |
| `libelles.json` | libellé automatique d'une partie | `bibliotheque/libelles.py` |
| `erreurs.json` | liste fermée des erreurs de l'API | `synchro`, `lecteur` |
| `synchro/*.json` | scénarios de synchronisation : tirage, envoi, corbeille, tablettes (§6, §4.0.5, §12.3) | `bibliotheque/echanges.py`, `corbeille.py` |
| `symboles/*.svg` | dessins des annotations « symbole » (§5.5) | export annoté |
| `polices/NotoSans-Regular.ttf` | police des annotations « texte » | export annoté |

Les autres contrats de §15 (modes de page, setlist, synchro, adresses…) sont ajoutés par les modules
qui les utilisent. `outils/` contient les scripts qui ont produit les fichiers générés.
