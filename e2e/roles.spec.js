/*
 * Administrateur et simple utilisateur (architecture §4.7, §8.2), dans un vrai navigateur : l'administrateur
 * crée un compte et choisit ce qu'il voit ; ce compte, sur un iPad, choisit son mot de passe, lit, duplique la
 * setlist d'un autre, crée et supprime sa formation, et ne trouve aucun bouton qui lui serait refusé.
 * Le fichier passe après pages-web.spec.js (ordre alphabétique) : il ajoute un compte à la base commune.
 */
"use strict";

const { test, expect, connecter } = require("./outils");

const IPAD = { viewport: { width: 820, height: 1180 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
const PROVISOIRE = "provisoire-2026-ok";
const DEFINITIF = "un-mot-de-passe-solide-2027";

async function capture(page, nom, options = { fullPage: true }) {
  if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/roles_${nom}.png`, ...options });
}

/** Les rubriques du menu, sans leur pastille « 2 à vérifier » (la page en a deux copies : barre d'ordinateur et menu replié). */
async function navigation(page) {
  return page.$$eval(".navigation", ([menu]) => [...menu.querySelectorAll("a")].map((lien) => lien.textContent.replace(/\d+/g, "").trim()));
}

async function sansDebordement(page) {
  const largeurs = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  expect(largeurs[0], `${page.url()} déborde en largeur`).toBeLessThanOrEqual(largeurs[1]);
}

/** De part et d'autre de chaque seuil de la feuille de style : l'en-tête tient toujours. */
async function toutesLargeurs(page) {
  for (const largeur of [360, 375, 560, 561, 768, 960, 961, 1080, 1081, 1180, 1181, 1260, 1261, 1400, 1600, 1280]) {
    await page.setViewportSize({ width: largeur, height: 860 });
    await sansDebordement(page);
  }
}

/** Le bouton « Mode jeu » ou « Administration » : dans l'en-tête, ou dans le menu sur un téléphone. */
async function changerDeMode(page, nom, libelle) {
  if (nom === "telephone") await page.locator(".menu-mobile > summary").click();
  const bouton = page.getByRole("button", { name: libelle, exact: true });
  await expect(bouton).toHaveCount(1);
  if (nom === "telephone") await capture(page, `menu_${libelle.replace(" ", "_")}_${nom}`, {});
  await bouton.click();
}

async function connecterDominique(page) {
  await page.goto("/comptes/connexion/");
  await page.fill("input[name=username]", "dominique");
  await page.fill("input[name=password]", DEFINITIF);
  await page.click("button[type=submit]");
  await page.waitForURL((adresse) => adresse.pathname === "/");
}

test.describe.serial("administrateur et utilisateur", () => {
  test("l'administrateur ajoute un utilisateur et choisit ses groupes visibles", async ({ page }) => {
    await connecter(page);
    await page.goto("/comptes/");
    const formulaire = page.locator("#ajouter form").last();
    await formulaire.getByLabel("Identifiant").fill("dominique");
    await formulaire.getByLabel("Nom affiché").fill("Dominique");
    await formulaire.getByLabel("Mot de passe provisoire").fill(PROVISOIRE);
    await formulaire.locator("label.case").filter({ hasText: "Harmonie" }).first().click();
    await capture(page, "comptes_ajouter_ordinateur");
    await page.getByRole("button", { name: "Créer le compte" }).click();
    await expect(page.locator(".messages, .message").first()).toContainText("Le compte « dominique » est créé");
    const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Dominique" }) });
    await expect(carte).toContainText("Utilisateur");
    await expect(carte).toContainText("Harmonie");
    await carte.locator("summary").click();
    await capture(page, "comptes_carte_ordinateur");
  });

  test("première connexion sur un iPad : mot de passe, accueil court, rien de réservé", async ({ browser, erreursJavascript }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await page.goto("/comptes/connexion/");
    await page.fill("input[name=username]", "dominique");
    await page.fill("input[name=password]", PROVISOIRE);
    await page.click("button[type=submit]");
    await page.waitForURL(/mot-de-passe/);
    await page.fill("input[name=new_password1]", DEFINITIF);
    await page.fill("input[name=new_password2]", DEFINITIF);
    await page.click("button[type=submit]");
    await page.waitForURL((adresse) => adresse.pathname === "/");
    expect(await navigation(page)).toEqual(["Accueil", "Formations", "Morceaux", "Setlists", "Ajouter", "Mon compte"]);
    await expect(page.locator(".bascule-mode")).toHaveCount(0);
    await toutesLargeurs(page);
    await capture(page, "accueil_utilisateur_ordinateur");
    await page.setViewportSize(IPAD.viewport);
    await capture(page, "accueil_utilisateur_ipad");
    for (const adresse of ["/", "/formations/", "/bibliotheque/", "/setlists/", "/import/", "/mon-compte/", "/corbeille/", "/historique/", "/tablettes/"]) {
      const reponse = await page.goto(adresse);
      expect(reponse.status(), adresse).toBe(200);
      await sansDebordement(page);
      await capture(page, `utilisateur_ipad${adresse.replace(/[^a-z]+/g, "_")}`);
    }
    const refus = await page.goto("/etat/");
    expect(refus.status()).toBe(403);
    await expect(page.locator("main")).toContainText("réservée à l'administrateur");
    await capture(page, "refus_ipad");
    await contexte.close();
    expect(erreursJavascript).toEqual([]);
  });

  test("la setlist d'un autre se lit et se duplique, sans se changer", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await page.goto("/setlists/");
    await page.locator("a.titre").filter({ hasText: "Concert de printemps" }).first().click();
    await expect(page.locator("#elements")).toBeVisible();
    await expect(page.locator(".poignee")).toHaveCount(0);
    await expect(page.locator("main")).toContainText("Cette setlist est celle de Camille");
    await capture(page, "setlist_d_un_autre_ipad");
    const lecteur = page.locator('a[href^="/lecteur/setlists/"]').first();
    await expect(lecteur).toBeVisible();
    await page.getByRole("button", { name: "Dupliquer" }).first().click();
    const dialogue = page.locator("#dialogue-dupliquer");
    await dialogue.locator("input[name=titre]").fill("Concert de Dominique");
    await dialogue.locator("button[type=submit]").click();
    await expect(page.locator("h1")).toContainText("Concert de Dominique");
    await expect(page.locator(".poignee").first()).toBeVisible();
    await capture(page, "setlist_a_lui_ipad");
    await contexte.close();
  });

  test("il crée sa formation et la supprime ; celle d'un autre n'a pas ces boutons", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await page.goto("/formations/");
    await capture(page, "formations_ipad");
    await page.getByRole("button", { name: "Nouvelle formation" }).first().click();
    await page.fill("dialog[open] input[name=nom]", "Trio de Dominique");
    await page.getByRole("button", { name: "Créer la formation" }).click();
    await expect(page.locator("h1")).toContainText("Trio de Dominique");
    const supprimer = page.getByRole("button", { name: /corbeille/i });
    await expect(supprimer).toHaveCount(1);
    await capture(page, "formation_a_lui_ipad");
    await supprimer.click();
    await page.locator("#dialogue-confirmation [data-bouton-oui]").click();
    await expect(page.locator(".messages, .message").first()).toContainText("mise à la corbeille");
    await page.goto("/corbeille/");
    await expect(page.locator("main")).toContainText("Trio de Dominique");
    await capture(page, "corbeille_ipad");

    await page.goto("/formations/");
    await page.locator('main a[href^="/formations/"]').filter({ hasText: "Harmonie" }).first().click();
    await expect(page.getByRole("button", { name: /corbeille|Archiver/i })).toHaveCount(0);
    await expect(page.getByText("Qui voit cette formation ?")).toHaveCount(0);
    await capture(page, "formation_d_un_autre_ipad");
    await contexte.close();
  });

  test("l'administrateur passe en mode jeu et en revient, sur iPad et sur téléphone", async ({ browser }) => {
    for (const [nom, options] of Object.entries({ ipad: IPAD, telephone: { ...IPAD, viewport: { width: 375, height: 812 } }, ordinateur: {} })) {
      const contexte = await browser.newContext(options);
      const page = await contexte.newPage();
      await connecter(page);
      expect(await navigation(page)).toContain("Réglages");
      await capture(page, `administration_${nom}`);
      if (nom === "ordinateur") await toutesLargeurs(page);
      await changerDeMode(page, nom, "Mode jeu");
      await expect.poll(() => navigation(page)).toEqual(["Accueil", "Formations", "Morceaux", "Setlists", "Ajouter", "Mon compte"]);
      await sansDebordement(page);
      if (nom === "ordinateur") await toutesLargeurs(page);
      await capture(page, `mode_jeu_${nom}`);
      await page.goto("/mon-compte/");
      await sansDebordement(page);
      await capture(page, `mon_compte_admin_${nom}`);
      await changerDeMode(page, nom, "Administration");
      await expect.poll(() => navigation(page)).toContain("Réglages");
      await contexte.close();
    }
  });

  test("« Qui voit cette formation ? » : retirer un accès avant un concert demande confirmation", async ({ page }) => {
    await connecter(page);
    await page.goto("/formations/");
    await page.locator('main a[href^="/formations/"]').filter({ hasText: "Harmonie" }).first().click();
    await page.getByRole("link", { name: "Qui voit cette formation ?" }).click();
    const dominique = page.locator("label.case").filter({ hasText: "Dominique" }).locator("input");
    await expect(dominique).toBeChecked();
    await capture(page, "acces_ordinateur");
    await dominique.uncheck();
    await page.getByRole("button", { name: "Enregistrer" }).click();
    await expect(page.locator("main")).toContainText("Dominique");
    await capture(page, "confirmer_ordinateur");
    await page.setViewportSize({ width: 375, height: 812 });
    for (const adresse of ["/comptes/", page.url()]) {
      await page.goto(adresse);
      await sansDebordement(page);
      await capture(page, `telephone${new URL(page.url()).pathname.replace(/[^a-z]+/g, "_")}`);
    }
  });
});
