// Page de vérification d'un import (architecture §5.2, cahier des charges I8) : une nouvelle version
// d'une partie existante est un choix de la personne, jamais une valeur cachée.
"use strict";

const { test, expect, connecter } = require("./outils");
const DONNEES = require("./import-donnees.json");

function enregistrement(page) {
  return page.waitForRequest((requete) => requete.method() === "POST" && requete.url().endsWith("/enregistrer"));
}

test("au téléphone : ce qui ne sera pas rangé se lit à côté de « Valider »", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await connecter(page);
  await page.goto(`/import/${DONNEES.import}/`);
  await expect(page.getByText("Ses champs vides seront complétés avec ce qui a été lu")).toBeVisible();

  const details = page.locator(".barre-details");
  await expect(details).toHaveText("");
  let envoi = enregistrement(page);
  await page.locator(".case-vignette").last().hover();
  await page.getByRole("button", { name: "Ignorer la page 2" }).click();
  await envoi;
  await expect(details.getByText("1 page ignorée", { exact: true })).toBeInViewport({ ratio: 1 });

  // Remise en place : l'essai suivant part de la proposition entière.
  envoi = enregistrement(page);
  await page.getByRole("button", { name: "Ajouter à la partie précédente" }).click();
  expect(JSON.parse((await envoi).postData()).proposition.segments[0].fin).toBe(1);
  await expect(details.getByText("page ignorée")).toHaveCount(0);
});

test("« Créer plutôt un nouveau morceau » oublie la partie à remplacer", async ({ page }) => {
  await connecter(page);
  await page.goto(`/import/${DONNEES.import}/`);
  // L'analyse a rattaché l'œuvre connue et proposé de remplacer sa clarinette ; les deux dates sont écrites.
  await expect(page.locator("#remplace-0")).toHaveValue(DONNEES.partie);
  await expect(page.locator("#remplace-0-dates")).toHaveText(/^Nouveau : PDF créé le 1 janvier 2000 · Déjà rangé : reçu le \d/);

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
