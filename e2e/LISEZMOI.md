# Essais de bout en bout (Playwright)

Ces essais ouvrent un vrai navigateur (Chromium) sur un serveur Partitions lancé pour l'occasion,
avec les données de démonstration, dans des dossiers temporaires (jamais `serveur/.local`, jamais un NAS).
La CI les lance à chaque envoi sur GitHub (tâche « Interface web (Playwright) »).

```bash
cd e2e
npm ci                                  # la première fois (installe @playwright/test)
npx playwright install chromium         # la première fois, si Chromium manque
npx playwright test                     # tous les essais
npx playwright test pages-web           # seulement les fichiers dont le nom contient « pages-web »
```

Variables utiles : `E2E_PORT` (8622 par défaut), `E2E_PYTHON` (l'interpréteur Python du projet, par
défaut `python`), `E2E_CAPTURES` et `CAPTURES_LECTEUR` (dossiers où ranger des captures d'écran),
`E2E_GARDER=1` (garder la base et les journaux du serveur d'essai pour comprendre un échec),
`E2E_JOURNAL=1` (afficher le journal du serveur web et du worker, comme en CI).

`playwright.config.js` démarre `serveur_essai.py`, qui : crée les dossiers temporaires, applique les
migrations, crée les données de démonstration (`donnees_demo --forcer`), lance chaque script
`*_donnees.py` de ce dossier (par ordre alphabétique : chaque module y ajoute ses propres données
d'essai, sans toucher au lanceur), puis démarre le serveur web et le worker (qui fabrique les livrets).
À la fin, Playwright l'arrête : il arrête à son tour les deux programmes et efface ses dossiers. Les
essais passent l'un après l'autre (une seule base).

- `pages-web.spec.js` : pages web (recherche, setlists, copie d'une setlist, livret et feuille A4
  fabriqués par le worker, corbeille, petits écrans, ajout d'un téléphone par l'adresse en https). Il utilise
  `test`, `expect` et `connecter` de `outils.js` : un essai échoue aussi si la page lève une erreur
  JavaScript.
- `formation.spec.js` : page d'une formation et haut de la fiche d'un morceau, sur iPad (debout et couché), ordinateur et
  téléphone (vignettes d'abord, puis liste, parties de la famille, menu « ⋮ », recherche pendant la frappe, sélecteur, archiver et
  annuler, lire puis « Fermer » au même morceau), au clavier, sans JavaScript, et sur de petits téléphones. Puis une
  formation de 40 morceaux (`formation_donnees.py`) : la page ne bouge pas quand on archive, et trois morceaux archivés
  coup sur coup, le NAS tardant à répondre, le sont tous, à l'écran comme sur le NAS.
- `import-verification.spec.js` : page de vérification d'un import (une partie à remplacer n'est
  jamais gardée en cachette quand on crée plutôt une nouvelle œuvre), avec les identifiants fixes de
  `import-donnees.json` (données créées par `import_donnees.py`).
- `pages-doubles.spec.js` : feuilles A3 coupées en deux pages, à l'import (case de la page de vérification) et pour un
  morceau déjà rangé (bouton de sa fiche, avancement, annotation transposée dans le lecteur, retour en arrière), avec
  `pages-doubles-donnees.json` et `pages_doubles_donnees.py`.
- `roles.spec.js` : un administrateur (ordinateur, iPad, téléphone) crée un compte, choisit ses groupes visibles, passe en
  mode jeu et retire un accès, puis le rend ; ce compte, sur un iPad, choisit son mot de passe, duplique la setlist d'un
  autre, crée et supprime sa formation, et ne trouve plus trace du groupe retiré. Les captures vont dans le dossier `E2E_CAPTURES`, s'il est donné.
- `lecteur.spec.js`, `lecteur-ipad.spec.js` : lecteur web sur ordinateur et en émulation d'iPad, avec
  les outils de `lecteur-outils.js` et les identifiants fixes de `lecteur-donnees.json` (données créées
  par `lecteur_donnees.py`, dont une grille d'accords pour « Autres parties » et une partition reçue
  pas encore rangée, lue dans une setlist).
- `lecteur-annotations.spec.js` : les outils d'annotation de l'appli dans le lecteur web, au doigt, sur un
  iPad émulé (debout, couché, mini) : annuler, symboles, lasso, liens, couleurs, page agrandie ou tournée,
  palette ; file envoyée par une autre page du site, serveur qui flanche, pédale au milieu d'un geste.
  Il efface ses annotations avant et après chaque essai (`effacerMesAnnotations`).
- `lecteur-zoom.spec.js` : agrandir la partition, avec de vrais gestes à deux doigts (protocole de
  Chromium, `Input.dispatchTouchEvent`) sur un iPad émulé, puis Ctrl + molette sur ordinateur. Safari n'est
  pas essayé ici.
