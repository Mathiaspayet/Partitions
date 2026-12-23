// Deux pages côte à côte sur une feuille A3 : les couper en deux à l'import (page de vérification), puis pour un
// morceau déjà rangé (fiche de l'œuvre), avec le vrai worker (architecture §5.6.8).
"use strict";

const { test, expect, connecter } = require("./outils");
const DONNEES = require("./pages-doubles-donnees.json");

const FICHE = `/oeuvres/${DONNEES.oeuvre}/`;
const carte = (page, titre) => page.locator(".carte-partie", { has: page.getByRole("heading", { name: titre }) });

function enregistrement(page) {
  return page.waitForRequest((requete) => requete.method() === "POST" && requete.url().endsWith("/enregistrer"));
}

test("à l'import, la case est cochée quand l'analyse a vu des pages doubles", async ({ page }, infos) => {
  await connecter(page);
  await page.goto(`/import/${DONNEES.import}/`);
  const couper = page.getByRole("checkbox", { name: /Couper les pages doubles en deux/ });
  await expect(couper).toBeChecked();
  await expect(page.getByText("2 feuilles → 4 pages au plus", { exact: false })).toBeVisible();
  await expect(page.getByText("En 2 pages")).toBeVisible();
  await couper.scrollIntoViewIfNeeded();
  await page.screenshot({ path: infos.outputPath("verification.png") });

  // Décochée : le choix part au serveur, et reste après un rechargement.
  let envoi = enregistrement(page);
  await couper.uncheck();
  expect(JSON.parse((await envoi).postData()).proposition.segments[0].couper).toBe(false);
  await expect(page.getByText("Page double ?")).toBeVisible();
  await expect(page.getByText("Enregistré", { exact: false }).first()).toBeVisible();
  await page.reload();
  await expect(couper).not.toBeChecked();

  // Séparer les deux feuilles puis les réunir garde ce choix.
  envoi = enregistrement(page);
  await page.locator('[data-focus="coupure-1"]').click();
  expect(JSON.parse((await envoi).postData()).proposition.segments.map((segment) => segment.couper)).toEqual([false, false]);
  // La première feuille, dont la moitié gauche est blanche, n'est pas reconnue double : la case est proposée quand même.
  await expect(couper).toHaveCount(2);
  await expect(couper.first()).not.toBeChecked();
  await expect(page.getByText("Aucune page double n'a été reconnue ici.", { exact: false })).toHaveCount(1);
  await couper.first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: infos.outputPath("verification-non-reconnue.png") });

  envoi = enregistrement(page);
  await page.locator('[data-focus="jonction-1"]').click();
  expect(JSON.parse((await envoi).postData()).proposition.segments.map((segment) => segment.couper)).toEqual([false]);
  envoi = enregistrement(page);
  await couper.check();
  expect(JSON.parse((await envoi).postData()).proposition.segments[0].couper).toBe(true);
  await expect(page.getByText("Enregistré", { exact: false }).first()).toBeVisible();

  await page.getByRole("button", { name: /^Valider/ }).first().click();
  await expect(async () => {
    await page.goto(FICHE);
    await expect(carte(page, "Basson")).toContainText("3 pages", { timeout: 500 });
  }).toPass({ timeout: 60_000 });
});

test("sur la fiche, un bouton coupe toutes les parties, et on peut revenir en arrière", async ({ page }, infos) => {
  await connecter(page);
  await page.goto(FICHE);
  await expect(page.getByText("2 parties ont deux pages côte à côte sur chaque feuille.")).toBeVisible();
  await page.screenshot({ path: infos.outputPath("fiche-avant.png"), fullPage: true });
  await page.getByRole("button", { name: "Couper les pages doubles en deux" }).click();
  await expect(page.getByRole("dialog")).toContainText("dans 2 parties ; vos annotations suivent");
  await page.screenshot({ path: infos.outputPath("fiche-confirmation.png") });
  await page.getByRole("button", { name: "Couper en deux", exact: true }).click();

  // L'avancement se met à jour tout seul, puis donne le résultat.
  await expect(page.locator("#pages-doubles")).toContainText("Découpe des pages doubles finie.", { timeout: 60_000 });
  await expect(page.locator("#pages-doubles")).toContainText("2 parties coupées en deux : 3 feuilles, 6 pages. 1 annotation recopiée");
  await page.goto(FICHE);
  await expect(page.getByRole("button", { name: "Couper les pages doubles en deux" })).toHaveCount(0);
  await expect(carte(page, "Flûte")).toContainText("4 pages");
  await expect(carte(page, "Hautbois")).toContainText("2 pages");
  await page.screenshot({ path: infos.outputPath("fiche-apres.png"), fullPage: true });

  // Le lecteur montre quatre pages en hauteur ; l'annotation de la page 4 y est.
  const lire = await carte(page, "Flûte").getByRole("link", { name: "Lire", exact: true }).last().getAttribute("href");
  await page.goto(lire);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: infos.outputPath("lecteur-page-1.png") });
  for (let i = 0; i < 3; i += 1) {
    await page.keyboard.press("ArrowRight");
    await page.waitForTimeout(500);
  }
  await page.screenshot({ path: infos.outputPath("lecteur-page-4.png") });

  // Retour aux feuilles entières du hautbois.
  await page.goto(FICHE);
  await carte(page, "Hautbois").getByText("Versions précédentes").click();
  await carte(page, "Hautbois").getByRole("button", { name: /Revenir aux feuilles entières/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revenir aux feuilles entières" }).click();
  await expect(page.getByText("montre de nouveau ses feuilles entières", { exact: false })).toBeVisible();
  await expect(carte(page, "Hautbois")).toContainText("1 page");
});
