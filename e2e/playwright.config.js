// Tests de bout en bout (Playwright) : un serveur d'essai jetable (serveur_essai.py, port 8623) et
// Chromium, en taille ordinateur et en émulation d'iPad. Lancer : « npx playwright test » dans e2e/
// (variable PYTHON = le Python du serveur, « python » par défaut).
const { defineConfig } = require("@playwright/test");

const PORT = Number(process.env.PARTITIONS_PORT_ESSAI || 8623);
const PYTHON = process.env.PYTHON || "python";
const JOURNAL = Boolean(process.env.CI || process.env.PARTITIONS_E2E_JOURNAL);

module.exports = defineConfig({
  testDir: ".",
  testMatch: /.*\.spec\.js$/,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  // Une seule base pour tous les tests : on les passe l'un après l'autre.
  workers: 1,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: "chromium",
    viewport: { width: 1280, height: 860 },
    deviceScaleFactor: 1,
    locale: "fr-FR",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `"${PYTHON}" serveur_essai.py ${PORT}`,
    cwd: __dirname,
    url: `http://127.0.0.1:${PORT}/comptes/connexion/`,
    reuseExistingServer: !process.env.CI,
    timeout: 240_000,
    // Journal du serveur d'essai : affiché en CI (utile pour comprendre un échec), ou en local avec
    // la variable PARTITIONS_E2E_JOURNAL=1.
    stdout: JOURNAL ? "pipe" : "ignore",
    stderr: JOURNAL ? "pipe" : "ignore",
  },
});
