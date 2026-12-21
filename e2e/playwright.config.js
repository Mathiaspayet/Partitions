// Réglages des essais de l'interface web (lancés par « npx playwright test », voir LISEZMOI.md).
"use strict";

const { defineConfig } = require("@playwright/test");

const PORT = Number(process.env.E2E_PORT || 8622);

module.exports = defineConfig({
  testDir: __dirname,
  testMatch: "**/*.spec.js",
  // Un seul serveur et une seule base pour tous les essais : ils passent l'un après l'autre.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: "chromium",
    viewport: { width: 1280, height: 900 },
    locale: "fr-FR",
    acceptDownloads: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "node serveur-essai.js",
    cwd: __dirname,
    url: `http://127.0.0.1:${PORT}/sante/`,
    timeout: 180_000,
    reuseExistingServer: false,
    // SIGTERM laisse le serveur d'essai arrêter le worker et effacer ses dossiers temporaires.
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
  },
});
