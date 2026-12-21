# Symboles des annotations

Un fichier par symbole (architecture §5.5), seule source des dessins pour Kotlin, le lecteur web et
l'export annoté en Python. Le nom du fichier est la valeur de `donnees.symbole`.

## Format (à respecter pour tout nouveau symbole)

- `viewBox="0 0 100 100"`, symbole centré sur (50, 50) : c'est le point `(x, y)` de l'annotation ;
  la hauteur de la boîte (100) vaut `taille × largeur de la page`.
- Uniquement des éléments `<path d="…">` (plus un `<title>` en français) ; commandes absolues
  `M`, `L`, `Q`, `C`, `Z` ; ni transformation, ni trait (`stroke`), ni style, ni texte.
- Remplissage `#000000`, règle `nonzero` ; la couleur de l'annotation remplace le noir au dessin.

## Origine

- Nuances (`pp` … `sfz`), altérations, doigtés, `point_orgue`, `respiration`, `accent` : contours des
  glyphes SMuFL de la police Bravura (Steinberg), sous licence SIL Open Font License 1.1
  (`LICENCE-Bravura-OFL.txt`). Les nuances ont toutes la même échelle (un « p » et un « fff » ont des
  lettres de même taille), de même pour les altérations et pour les doigtés.
- `crescendo`, `decrescendo`, `cercle`, `fleche_haut`, `fleche_bas`, `regard` (lunettes : « regarder
  le chef ») : dessins propres au projet, même licence que le reste du dépôt.
