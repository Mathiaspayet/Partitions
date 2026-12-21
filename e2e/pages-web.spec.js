/*
 * Pages web (architecture §8.1, §8.3) vues dans un vrai navigateur : recherche instantanée,
 * glisser-déposer d'une setlist, livret et feuille A4 fabriqués par le worker, copie d'une setlist,
 * corbeille, petits écrans (375 px).
 */
"use strict";

const fs = require("node:fs");
const { test, expect, connecter } = require("./outils");

async function ouvrirSetlist(page, titre) {
  await page.goto("/setlists/");
  // Titre exact : « Fête de la musique » ne doit pas ouvrir sa copie « Fête de la musique 2027 ».
  await page.locator("a.titre").filter({ hasText: new RegExp(`^\\s*${titre}\\s*$`) }).first().click();
  await expect(page.locator("#elements")).toBeVisible();
}

function titresSetlist(page) {
  return page.$$eval("#elements li[data-uuid] .principal > .titre", (liens) => liens.map((lien) => lien.textContent.trim()));
}

test.describe("pages web", () => {
  test.beforeEach(async ({ page }) => {
    await connecter(page);
  });

  test("la recherche de la bibliothèque filtre sans recharger la page", async ({ page }) => {
    await page.goto("/bibliotheque/");
    const oeuvres = page.locator(".grille-miniatures > li");
    expect(await oeuvres.count()).toBeGreaterThanOrEqual(10);
    await page.evaluate(() => {
      window.pasRecharge = true;
    });
    await page.fill("#recherche-q", "danube");
    await expect(oeuvres).toHaveCount(1);
    expect(await page.evaluate(() => window.pasRecharge), "la page ne doit pas être rechargée").toBe(true);
    await expect(page).toHaveURL(/q=danube/);
    await expect(page.locator(".legende-titre").first()).toContainText("Danube");
    const reponse = page.waitForResponse((r) => r.url().includes("mes_parties=1"));
    await page.check("input[name=mes_parties]");
    await reponse;
  });

  test("glisser-déposer : le nouvel ordre de la setlist est enregistré", async ({ page }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    const avant = await titresSetlist(page);
    expect(avant.length).toBeGreaterThanOrEqual(3);
    const lignes = page.locator("#elements li[data-uuid]");
    const depart = await lignes.nth(0).locator(".poignee").boundingBox();
    const cible = await lignes.nth(2).boundingBox();
    const x = depart.x + depart.width / 2;
    await page.mouse.move(x, depart.y + depart.height / 2);
    await page.mouse.down();
    for (let pas = 1; pas <= 12; pas += 1) {
      await page.mouse.move(x, depart.y + ((cible.y + cible.height * 0.8 - depart.y) * pas) / 12, { steps: 2 });
    }
    const enregistrement = page.waitForResponse((r) => r.request().method() === "POST" && r.status() === 200);
    await page.mouse.up();
    await enregistrement;
    await page.reload();
    await expect(page.locator("#elements")).toBeVisible();
    const apres = await titresSetlist(page);
    expect(apres, "l'ordre doit avoir changé").not.toEqual(avant);
    expect(apres.indexOf(avant[0]), `${avant[0]} doit avoir descendu`).toBeGreaterThan(0);
    expect([...apres].sort(), "aucun élément perdu").toEqual([...avant].sort());
  });

  test("ajouter une pause puis la retirer, sans recharger la page (htmx)", async ({ page }) => {
    await ouvrirSetlist(page, "Fête de la musique");
    const lignes = page.locator("#elements li[data-uuid]");
    const nombre = await lignes.count();
    await page.fill("input[placeholder=Entracte]", "Pause buvette");
    await page.click("button:has-text('Pause')");
    await expect(lignes).toHaveCount(nombre + 1);
    await expect(lignes.last()).toContainText("Pause buvette");
    await lignes.last().locator("button[title='Retirer de la setlist']").click();
    await expect(lignes).toHaveCount(nombre);
  });

  test("livret : le worker fabrique le PDF, qui se télécharge", async ({ page }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    await page.click("a:has-text('Livret de Camille')");
    await page.click("button:has-text('Fabriquer le PDF')");
    const lien = page.locator("#taches-export a.bouton", { hasText: "Télécharger" }).first();
    await expect(lien).toBeVisible({ timeout: 30_000 });
    const [telechargement] = await Promise.all([page.waitForEvent("download"), lien.click()]);
    expect(telechargement.suggestedFilename()).toMatch(/Concert de printemps - Camille\.pdf$/);
    const debut = fs.readFileSync(await telechargement.path()).subarray(0, 5).toString();
    expect(debut).toBe("%PDF-");
  });

  test("dupliquer une setlist, puis ranger sa feuille A4 sur le NAS", async ({ page }) => {
    await ouvrirSetlist(page, "Fête de la musique");
    const avant = await titresSetlist(page);
    await page.click("[data-ouvrir-dialogue=dialogue-dupliquer]");
    await expect(page.locator("#dialogue-dupliquer[open]")).toBeVisible();
    await expect(page.locator("#copie-titre")).toHaveValue("Fête de la musique (copie)");
    await page.fill("#copie-titre", "Fête de la musique 2027");
    await page.click("#dialogue-dupliquer button[type=submit]");
    await expect(page.locator(".messages")).toContainText("créée à partir de « Fête de la musique »");
    await expect(page.locator("h1")).toHaveText("Fête de la musique 2027");
    expect(await titresSetlist(page), "mêmes éléments, dans le même ordre").toEqual(avant);

    // « Feuille A4 » ouvre la feuille dans un nouvel onglet et en fait ranger une copie par le worker.
    const onglet = page.waitForEvent("popup");
    await page.click("button:has-text('Feuille A4')");
    await (await onglet).close();
    const lien = page.locator("a[href*='/exports/']", { hasText: "Exports/Feuilles/" });
    await expect(async () => {
      await page.reload();
      await expect(lien).toBeVisible({ timeout: 1_000 });
    }).toPass({ timeout: 30_000 });
    await expect(lien).toContainText("Fête de la musique 2027.pdf");
    const [telechargement] = await Promise.all([page.waitForEvent("download"), lien.click()]);
    expect(telechargement.suggestedFilename()).toMatch(/Fête de la musique 2027\.pdf$/);
    expect(fs.readFileSync(await telechargement.path()).subarray(0, 5).toString()).toBe("%PDF-");
  });

  test("corbeille : mettre une œuvre à la corbeille (avec confirmation) puis la restaurer", async ({ page }) => {
    await page.goto("/bibliotheque/?q=greensleeves");
    await page.click(".miniature");
    await page.click("button:has-text(\"Mettre l'œuvre à la corbeille\")");
    await expect(page.locator("#dialogue-confirmation[open]")).toBeVisible();
    await page.click("#dialogue-confirmation [data-bouton-oui]");
    await expect(page.locator(".messages")).toContainText("est à la corbeille");
    await page.goto("/corbeille/");
    await expect(page.locator("table.tableau")).toContainText("Greensleeves");
    await page.locator("button", { hasText: "Restaurer" }).first().click();
    await expect(page.locator(".messages")).toContainText("est de retour");
    await page.goto("/bibliotheque/?q=greensleeves");
    await expect(page.locator(".grille-miniatures > li")).toHaveCount(1);
  });
});

test.describe("petits écrans", () => {
  test.use({ viewport: { width: 375, height: 800 } });

  test("à 375 px, aucune page ne déborde en largeur", async ({ page }) => {
    await connecter(page);
    const adresses = ["/", "/bibliotheque/", "/formations/", "/setlists/", "/il-me-manque/", "/reglages/", "/corbeille/", "/historique/", "/aide/", "/aide/setlists/"];
    await page.goto("/bibliotheque/");
    adresses.push(await page.getAttribute(".miniature", "href"));
    await page.goto("/setlists/");
    adresses.push(await page.getAttribute(".liste a.titre", "href"));
    await page.goto("/formations/");
    adresses.push(await page.getAttribute(".carte-formation", "href"));
    for (const adresse of adresses) {
      const reponse = await page.goto(adresse);
      expect(reponse.status(), adresse).toBe(200);
      const largeur = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(largeur, `${adresse} déborde`).toBeLessThanOrEqual(375);
      if (process.env.E2E_CAPTURES) {
        await page.screenshot({ path: `${process.env.E2E_CAPTURES}/375${adresse.replace(/[^a-z0-9]+/gi, "_")}.png`, fullPage: true });
      }
    }
  });
});
