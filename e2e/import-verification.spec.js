// Page de vérification d'un import (architecture §5.2, cahier des charges I8) : une nouvelle version
// d'une partie existante est un choix de la personne, jamais une valeur cachée.
"use strict";

const { test, expect, connecter } = require("./outils");
const DONNEES = require("./import-donnees.json");

function enregistrement(page) {
  return page.waitForRequest((requete) => requete.method() === "POST" && requete.url().endsWith("/enregistrer"));
}

test("« Créer plutôt un nouveau morceau » oublie la partie à remplacer", async ({ page }) => {
  await connecter(page);
  await page.goto(`/import/${DONNEES.import}/`);
  // L'analyse a rattaché l'œuvre connue et proposé de remplacer sa clarinette.
  await expect(page.locator("#remplace-0")).toHaveValue(DONNEES.partie);

  const envoi = enregistrement(page);
  await page.getByRole("button", { name: "Créer plutôt un nouveau morceau" }).click();
  const corps = JSON.parse((await envoi).postData());
  expect(corps.proposition.oeuvres[0].existante).toBeFalsy();
  expect(corps.proposition.segments[0].remplace).toBeNull();
  // L'œuvre proposée est gardée à côté du choix : « vue, et refusée », elle ne sera plus proposée.
  expect(corps.proposition.oeuvres[0].existante_proposee).toBe(DONNEES.oeuvre);
  // Le choix a disparu de la page : il ne part pas non plus au serveur.
  await expect(page.locator("#remplace-0")).toHaveCount(0);

  // En rouvrant la page, c'est toujours une nouvelle œuvre.
  await expect(page.getByText("Enregistré", { exact: false }).first()).toBeVisible();
  await page.reload();
  await expect(page.getByText("Nouveau morceau", { exact: true }).first()).toBeVisible();
  await expect(page.locator("#remplace-0")).toHaveCount(0);
});
