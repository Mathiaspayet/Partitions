# Jeu d'essai : origine et licences

Ce dossier sert uniquement aux tests de la reconnaissance des partitions (architecture §13). Il
n'entre jamais dans l'image Docker.

## Partitions générées (`pdf/`, `verite/`, `autres/`)

Tout est fabriqué par `generer.py`, avec une graine fixe :

- **Musique** : notes, rythmes, armures et nuances tirés au hasard. Aucune œuvre réelle n'est
  reproduite : les titres (« Marche des Volontaires », « Sambre et Meuse »…) et les noms de
  compositeurs ou d'arrangeurs ne sont que des étiquettes pour tester la lecture des en-têtes.
- **Mise en page** : gravée par LilyPond 2.24 (pages de musique) et dessinée par reportlab (pages de
  garde, listes d'instrumentation, grilles d'accords, paroles).
- **Paroles** : couplets écrits pour l'occasion.
- **Étiquettes d'instruments** : liste écrite à la main dans `generer.py`.
- **Photo HEIC, PDF corrompu, PDF protégé** (`autres/`) : dérivés des partitions ci-dessus.

Ces fichiers sont une production du projet, sous la même licence que le reste du dépôt.

## Polices incorporées dans les PDF

| Police | Origine | Licence |
|---|---|---|
| Emmentaler (signes musicaux, dont le bémol des étiquettes) | fournie avec LilyPond | SIL Open Font License 1.1 (nom réservé « Emmentaler ») |
| C059 (texte gravé par LilyPond) | URW base35, fournie avec Ghostscript | AGPL-3 avec exception pour les polices incorporées dans un document |
| Helvetica, Times (texte de reportlab) | polices standard PDF, **non incorporées** | aucune (le lecteur PDF utilise ses propres polices) |

L'exception de police de l'AGPL d'URW et la clause « documents » de l'OFL permettent de distribuer
des PDF qui incorporent ces polices, sans changer la licence des documents.

## Variantes scannées

`degrader.py` calcule pendant les tests les variantes `scan300` et `scan200_degrade` (inclinaison,
bruit, flou, compression JPEG, bord noir, pages retournées) à partir des PDF ci-dessus. Elles ne sont
pas commitées.

## Vrais jeux de parties (`reels/`, facultatif)

Aucun pour l'instant. Toute partition réelle ajoutée ici doit être du domaine public, avec sa source
(adresse de la page, date de téléchargement) et sa licence notées dans ce fichier.
