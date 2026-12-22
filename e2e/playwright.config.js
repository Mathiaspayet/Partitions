// Réglages des essais de bout en bout (lancés par « npx playwright test », voir LISEZMOI.md).
// Un seul serveur d'essai jetable (serveur_essai.py : serveur web et worker) pour tous les fichiers
// *.spec.js, et Chromium en taille ordinateur, en petit écran et en émulation d'iPad.
"use strict";

const { defineConfig } = require("@playwright/test");

const PORT = Number(process.env.E2E_PORT || 8622);
// Le Python du serveur (celui où Django est installé) : variable E2E_PYTHON, « python » par défaut.
const PYTHON = process.env.E2E_PYTHON || process.env.PYTHON || "python";
const JOURNAL = Boolean(process.env.CI || process.env.E2E_JOURNAL);

module.exports = defineConfig({
  testDir: __dirname,
  testMatch: "**/*.spec.js",
  // Une seule base pour tous les essais : ils passent l'un après l'autre.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: "chromium",
    viewport: { width: 1280, height: 860 },
    deviceScaleFactor: 1,
    locale: "fr-FR",
    acceptDownloads: true,
    // Chromium sous Linux refuse un nom de fichier accentué (« Fête… .pdf » devient « download »)
    // quand la langue du système n'est pas en UTF-8, ce qui arrive sur un poste ou un conteneur nu.
    launchOptions: { env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `"${PYTHON}" serveur_essai.py ${PORT}`,
    cwd: __dirname,
    url: `http://127.0.0.1:${PORT}/sante/`,
    timeout: 240_000,
    reuseExistingServer: false,
    // SIGTERM laisse le serveur d'essai arrêter le worker et effacer ses dossiers temporaires.
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
    stdout: JOURNAL ? "pipe" : "ignore",
    stderr: "pipe",
  },
});
