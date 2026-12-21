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
défaut `python3`), `E2E_CAPTURES` (dossier où ranger des captures d'écran), `E2E_GARDER=1` (garder la
base et les journaux du serveur d'essai pour comprendre un échec).

`playwright.config.js` démarre `serveur-essai.js`, qui : crée les dossiers temporaires, applique les
migrations, crée les données de démonstration (`donnees_demo --forcer`), démarre le serveur web et le
worker ; à la fin, Playwright l'arrête, et il arrête à son tour les deux programmes et efface ses
dossiers. Les essais passent l'un après l'autre (une seule base). Chaque fichier `*.spec.js` utilise
`test`, `expect` et `connecter` de `outils.js` : un essai échoue aussi si la page lève une erreur
JavaScript.
