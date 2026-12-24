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
| `familles.json` | parties d'une famille d'instruments : sélecteur, ordre, libellés courts (§7.4) | `bibliotheque/familles.py` · noyau `Familles` |
| `couleurs.json` | couleur calmée d'une formation : accent clair, accent la nuit, fond du sigle la nuit (§15) | `web/couleurs.py` · appli `CouleursFormation` |
| `erreurs.json` | liste fermée des erreurs de l'API | `synchro`, `lecteur` |
| `synchro/*.json` | scénarios de synchronisation : tirage, envoi, corbeille, tablettes (§6, §4.0.5, §12.3) | `bibliotheque/echanges.py`, `corbeille.py` |
| `symboles/*.svg` | dessins des annotations « symbole » (§5.5) | export annoté |
| `polices/NotoSans-Regular.ttf` | police des annotations « texte » | export annoté |
| `geometrie_page.json` | repères PDF → annotations → lecture, mise en page, dessin, point touché (§5.3, §5.5) | `bibliotheque/geometrie.py` |
| `reperes.json`, `pdf/reperes.pdf` | repère des annotations sur un vrai PDF (/Rotate, CropBox, héritage) | `bibliotheque/geometrie.py` |
| `pdf/partie-essai.pdf`, `pdf/tailles-mixtes.pdf`, `pdf/essais.json` | PDF d'essai du lecteur et leurs réglages | `outils/generer_pdf_essai.py` |
| `pdf/rendus/*.png`, `pdf/rendus/index.json` | rendus de référence à 100 ppp (pypdfium2) | `ci/generer_rendus.py` |
| `modes_de_page.json` | une page, deux pages, demi-page, défilement, liens et retour (§12.6) | `bibliotheque/navigation.py` |
| `setlist.json` | préparation des éléments et flux de setlist (§12.6) | `bibliotheque/navigation.py` |
| `minutage.json` | tourne-page minuté T5 (§12.7) | `bibliotheque/navigation.py` |
| `gestes_tete.json` | geste de la tête T4 (§12.7) | `bibliotheque/navigation.py` |
| `adresses.json` | politique et normalisation des adresses (§6.6) | `bibliotheque/appairage.py` (aussi appelée par `exploitation/preparer_installation.py`) |
| `appairage.json` | code de la maison et code à distance, lien du QR, ordre des essais, preuve d'identité (§6.6) | `bibliotheque/appairage.py` |
| `api_v1/*.json` | réponses de référence de l'API des tablettes (§6.7) ; voir `api_v1/LISEZMOI.md` | `synchro/tests/test_contrats_api.py` |

Les autres contrats de §15 (synchro, réponses de l'API…) sont ajoutés par les modules qui les
utilisent. `outils/` contient les scripts qui ont produit les fichiers générés :
`outils/contrats_lecteur/` écrit les contrats du lecteur ci-dessus (par exemple
`python outils/contrats_lecteur/ecrire_setlist.py setlist.json` depuis ce dossier) ; après une
modification, relancer le script, puis les tests du serveur.
