# pdf.js (lecteur web)

Copie, sans modification, de la bibliothèque **pdf.js** de Mozilla qui dessine les pages des PDF
dans le lecteur web (architecture §8.4). Licence Apache 2.0 : voir `LICENSE`.

- Version : **6.5.438** (paquet npm `pdfjs-dist`, archive
  `https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-6.5.438.tgz`, empreinte SHA-256
  `7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa`).
- Variante **legacy** (`legacy/build/`) : elle marche aussi sur les iPad un peu anciens (Safari).
- Fichiers repris : `pdf.min.mjs`, `pdf.worker.min.mjs`, et les dossiers `cmaps/`,
  `standard_fonts/`, `iccs/`, `wasm/` (polices et tables nécessaires à certains PDF).

Pour changer de version : télécharger l'archive du registre npm, vérifier son empreinte,
recopier les mêmes fichiers, mettre à jour la version ici et dans l'architecture (§8.4), puis
relancer les tests du lecteur (`python manage.py test lecteur` dans `serveur/`, et
`npx playwright test` dans `e2e/`).
