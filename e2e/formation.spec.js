/*
 * Page d'une formation et fiche d'un morceau (architecture §8.3), dans un vrai navigateur, comme sur l'appli :
 * parties de la famille en boutons, sélecteur retenu par formation, archiver et annuler d'un toucher, ouvrir une
 * partie puis « Fermer » au même morceau. iPad debout et couché, ordinateur, téléphone.
 * E2E_CAPTURES : dossier où ranger les captures.
 */
"use strict";

const { devices } = require("@playwright/test");
const { test, expect, connecter } = require("./outils");

const ipad = (nom) => {
  const { viewport, userAgent } = devices[nom];
  return { viewport, userAgent, hasTouch: true, isMobile: true };
};
const ECRANS = {
  "iPad debout": ipad("iPad (gen 7)"),
  "iPad couché": ipad("iPad (gen 7) landscape"),
  ordinateur: { viewport: { width: 1280, height: 860 } },
  téléphone: { viewport: { width: 375, height: 760 }, hasTouch: true, isMobile: true },
};

async function ouvrirFormation(page, nom = "Big band du jeudi") {
  await page.goto("/formations/");
  await page.locator(".carte-formation", { hasText: nom }).first().click();
  await expect(page.locator("#repertoire")).toBeVisible();
}

const morceau = (page, titre) => page.locator("li.morceau", { hasText: titre });
const boutons = (ligne) => ligne.locator(".boutons-parties .bouton:not(.discret)");
const titres = (page, liste) => page.locator(`${liste} > li .titre`).allTextContents();
const EN_COURS = "#repertoire ul.morceaux:not(.archives)";
const ARCHIVES = "#repertoire ul.archives";

async function capture(page, nom) {
  if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/formation-${nom.replaceAll(" ", "-")}.png` });
}

for (const [ecran, options] of Object.entries(ECRANS)) {
  test.describe(ecran, () => {
    test.use(options);

    test("tous les saxophones, archiver, annuler, lire puis revenir au même morceau", async ({ page }) => {
      await connecter(page);
      await ouvrirFormation(page);
      const rag = morceau(page, "Maple Leaf Rag");
      await expect(boutons(rag)).toHaveText([/^Alto 1/, "Alto 2", /^Ténor/]);
      await expect(rag.locator(".mienne")).toHaveText(/^Alto 1/);
      // Boutons assez grands pour le doigt, et rien ne dépasse de l'écran.
      for (const bouton of await rag.locator(".bouton").all()) expect((await bouton.boundingBox()).height).toBeGreaterThanOrEqual(43.5);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
      await capture(page, `${ecran}-liste`);

      // Archiver : la page ne bouge pas, le morceau passe sous le séparateur.
      const avant = await titres(page, EN_COURS);
      await page.evaluate(() => {
        window.pasRecharge = true;
      });
      await rag.getByRole("button", { name: /^Archiver/ }).click();
      await expect(page.locator(".bandeau")).toContainText("« Maple Leaf Rag » est archivé pour vous.");
      expect(await titres(page, ARCHIVES)).toEqual(["Maple Leaf Rag"]);
      expect(await titres(page, EN_COURS)).toEqual(avant.filter((titre) => titre !== "Maple Leaf Rag"));
      const separateur = await page.locator("#archives").boundingBox();
      expect(separateur.y).toBeGreaterThan((await page.locator(EN_COURS).boundingBox()).y);
      expect(separateur.y).toBeLessThan((await page.locator(ARCHIVES).boundingBox()).y);
      await capture(page, `${ecran}-archive`);

      // Annuler, d'un toucher.
      await page.locator(".bandeau").getByRole("button", { name: "Annuler" }).click();
      await expect(page.locator(".bandeau")).toContainText("de nouveau en cours");
      expect(await titres(page, EN_COURS)).toEqual(avant);
      await expect(page.locator("#archives")).toHaveCount(0);
      expect(await page.evaluate(() => window.pasRecharge), "la page ne doit pas être rechargée").toBe(true);

      // Lire une partie, puis « Fermer » : la même formation, au même morceau.
      await boutons(rag).nth(1).click();
      await page.waitForURL(/\/lecteur\/parties\//);
      await page.waitForFunction(() => Number(document.body.dataset.rendu || 0) > 0);
      const retour = await page.getAttribute("#lien-fermer", "href");
      expect(retour).toMatch(/^\/formations\/[0-9a-f-]{36}\/#morceau-[0-9a-f-]{36}$/);
      // La barre du lecteur se cache toute seule : le clic du lien, sans la chercher à l'écran.
      await page.evaluate(() => document.querySelector("#lien-fermer").click());
      await page.waitForURL((adresse) => adresse.pathname + adresse.hash === retour);
      await expect(morceau(page, "Maple Leaf Rag")).toBeInViewport();
    });
  });
}

test("le sélecteur est retenu pour cette formation, sans toucher aux autres", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", { label: "Trompettes" })]);
  expect(new URL(page.url()).search).toBe(""); // l'adresse reste simple, « Recharger » aussi
  await expect(boutons(morceau(page, "Maple Leaf Rag"))).toHaveText([/^Saxophone alto 1/, "Trompette 1", "Trompette 2"]);
  await ouvrirFormation(page, "Harmonie de démonstration");
  await expect(page.locator("#choix-instruments")).toHaveValue("mes");
  await ouvrirFormation(page);
  await expect(page.locator("#choix-instruments")).toHaveValue("Trompettes");
  await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", "mes")]);
  await expect(boutons(morceau(page, "Maple Leaf Rag"))).toHaveCount(3);
});

test("depuis la fiche : archiver, annuler, revenir à la formation", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  await morceau(page, "The Entertainer").getByRole("link", { name: /^Toutes/ }).click();
  await expect(page.locator(".fil")).toContainText("Big band du jeudi");
  const fiche = page.locator(".jouer");
  await expect(fiche.getByRole("heading", { name: "Saxophones" })).toBeVisible();
  await page.locator("#au-repertoire").getByRole("button", { name: /^Archiver/ }).click();
  await expect(page.locator("#au-repertoire")).toContainText("Archivé pour vous");
  await capture(page, "fiche-archivee");
  await page.locator(".bandeau").getByRole("button", { name: "Annuler" }).click();
  await expect(page.locator("#au-repertoire")).toContainText("En cours");
  await fiche.locator("summary", { hasText: "Autres instruments" }).click();
  await expect(fiche.getByRole("link", { name: "Batterie" })).toBeVisible();
  await page.locator(".fil").getByRole("link", { name: "Big band du jeudi" }).click();
  await expect(morceau(page, "The Entertainer")).toBeInViewport();
});

test("le bandeau s'efface tout seul, et « Ajouter un pupitre » se trouve même gestion repliée", async ({ page }) => {
  await page.clock.install();
  await connecter(page);
  await ouvrirFormation(page);
  await morceau(page, "Jelly Roll Blues").getByRole("button", { name: /^Archiver/ }).click();
  await expect(page.locator(".bandeau")).toBeVisible();
  await page.mouse.move(5, 5);
  await page.evaluate(() => document.activeElement.blur());
  await page.clock.fastForward(13_000);
  await expect(page.locator(".bandeau")).toHaveCount(0);
  await morceau(page, "Jelly Roll Blues").getByRole("button", { name: /^Remettre en cours/ }).click();
  await expect(page.locator("#archives")).toHaveCount(0);
  await page.locator("#gestion").evaluate((bloc) => {
    bloc.open = false;
  });
  await page.locator(".entete-formation").getByRole("link", { name: "Gérer la formation" }).click();
  await expect(page.getByRole("button", { name: "Ajouter un pupitre" })).toBeInViewport();
});

/*
 * Une formation de 40 morceaux (formation_donnees.py), rangée à la suite et plus vite que le NAS ne répond.
 */
const defilement = (page) => page.evaluate(() => Math.round(window.scrollY));
const envoi = (page) => page.waitForResponse((reponse) => reponse.request().method() === "POST" && reponse.ok());

for (const [ecran, options] of Object.entries({ "iPad debout": ECRANS["iPad debout"], ordinateur: ECRANS.ordinateur })) {
  test.describe(`longue formation, ${ecran}`, () => {
    test.use(options);

    test("archiver, annuler et l'étoile ne font pas bouger la page", async ({ page }) => {
      await connecter(page);
      await ouvrirFormation(page, "Orchestre d'essai");
      const ligne = morceau(page, "Étude n° 12");
      const place = () => page.evaluate(() => document.querySelector("#gestion").getBoundingClientRect().top > window.innerHeight);
      await ligne.evaluate((element) => element.scrollIntoView({ block: "center" }));
      const avant = await defilement(page);
      expect(avant).toBeGreaterThan(500);
      const gestes = [
        ["étoile", ligne.locator(".favori")],
        ["étoile enlevée", ligne.locator(".favori")],
        ["archiver", ligne.getByRole("button", { name: /^Archiver/ })],
        ["annuler", page.locator(".bandeau").getByRole("button", { name: "Annuler" })],
      ];
      for (const [geste, bouton] of gestes) {
        await Promise.all([envoi(page), bouton.click()]);
        if (geste === "archiver") await expect(page.locator(ARCHIVES)).toContainText("Étude n° 12");
        if (geste === "annuler") await expect(page.locator("#archives")).toHaveCount(0);
        await page.waitForTimeout(300);
        // « Archiver » ajoute le titre « Archivés », loin en dessous : rien au-dessus ne doit changer de place.
        expect(await defilement(page), geste).toBe(avant);
        expect(await place(), `${geste} : la fin de la page ne doit pas être à l'écran`).toBe(true);
        if (geste === "archiver") await capture(page, `${ecran}-longue-archive`);
      }
    });
  });
}

test("deux morceaux archivés coup sur coup : l'écran dit la même chose que le NAS", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page, "Orchestre d'essai");
  const archiver = (titre) => morceau(page, titre).getByRole("button", { name: /^Archiver/ });
  // Chaque réponse tarde ; la première arrive avant l'autre, puis (deux morceaux suivants) après elle.
  for (const [titres_, attentes] of [[["Étude n° 02", "Étude n° 03"], [600, 1200]], [["Étude n° 04", "Étude n° 05"], [1500, 100]]]) {
    let rang = 0;
    await page.route("**/formations/*/", async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      const attente = attentes[rang++];
      const reponse = await route.fetch();
      await new Promise((suite) => setTimeout(suite, attente));
      return route.fulfill({ response: reponse });
    });
    await archiver(titres_[0]).click();
    await page.waitForTimeout(150);
    await archiver(titres_[1]).click();
    await page.waitForTimeout(3000); // les deux réponses sont arrivées
    await page.unroute("**/formations/*/");
    for (const titre of titres_) await expect(page.locator(ARCHIVES)).toContainText(titre);
    await expect(page.locator(".bandeau")).toContainText(`« ${titres_[1]} » est archivé pour vous.`);
  }
  const affiches = await titres(page, ARCHIVES);
  await page.reload();
  expect(await titres(page, ARCHIVES)).toEqual(affiches);
  for (const titre of affiches) {
    await Promise.all([envoi(page), morceau(page, titre).getByRole("button", { name: /^Remettre en cours/ }).click()]);
    await expect(page.locator(ARCHIVES).getByText(titre)).toHaveCount(0);
  }
});

test("depuis la fiche, archiver tout de suite dans les deux formations", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page, "Orchestre d'essai");
  await morceau(page, "Étude n° 01").getByRole("link", { name: /^(Toutes|Fiche)/ }).click();
  const zone = page.locator("#au-repertoire");
  await expect(zone.getByRole("button")).toHaveText([/^Archiver/, /^Archiver/]);
  await zone.evaluate((element) => element.querySelectorAll("form").forEach((formulaire) => formulaire.requestSubmit()));
  await expect(zone.getByRole("button")).toHaveText([/^Remettre en cours/, /^Remettre en cours/]);
  await page.reload();
  await expect(zone.getByRole("button")).toHaveText([/^Remettre en cours/, /^Remettre en cours/]);
  for (const nom of ["Orchestre d'essai", "Quintette d'essai"]) {
    await zone.getByRole("button", { name: new RegExp(`Remettre en cours.*${nom}`) }).click();
    await expect(zone.getByRole("button", { name: new RegExp(`Archiver.*${nom}`) })).toBeVisible();
  }
});
