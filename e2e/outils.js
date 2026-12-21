// Outils communs aux essais de l'interface : connexion et surveillance des erreurs JavaScript.
"use strict";

const { test: base, expect } = require("@playwright/test");

const MOT_DE_PASSE_DEMO = "partitions-demo"; // celui des comptes de démonstration (donnees_demo)

// Chaque essai échoue si la page a levé une erreur JavaScript. Les 404 de chargement sont tolérés :
// les miniatures /fichiers/… sont servies par le module « lecteur », absent des données d'essai.
const test = base.extend({
  erreursJavascript: [
    async ({ page }, utiliser) => {
      const erreurs = [];
      page.on("pageerror", (erreur) => erreurs.push(String(erreur)));
      page.on("console", (message) => {
        if (message.type() === "error" && !message.text().includes("404")) erreurs.push(message.text());
      });
      await utiliser(erreurs);
      expect(erreurs, "erreurs JavaScript dans la page").toEqual([]);
    },
    { auto: true },
  ],
});

async function connecter(page, identifiant = "camille") {
  await page.goto("/comptes/connexion/");
  await page.fill("input[name=username]", identifiant);
  await page.fill("input[name=password]", MOT_DE_PASSE_DEMO);
  await page.click("button[type=submit]");
  await page.waitForURL((adresse) => !adresse.pathname.startsWith("/comptes/connexion"));
}

module.exports = { test, expect, connecter };
