/*
 * Page d'une formation et fiche d'un morceau (architecture §8.3), dans un vrai navigateur, comme sur l'appli :
 * une vignette ou une ligne par morceau, parties de la famille en boutons, menu « ⋮ », sélecteur retenu par formation,
 * recherche pendant la frappe, archiver et annuler d'un toucher, ajouter à une setlist,
 * ouvrir une partie puis « Fermer » au même morceau.
 * iPad debout et couché, ordinateur, téléphone ; au clavier ; sans JavaScript.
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
  await page.waitForLoadState(); // formation.mjs est branché : « / » et la frappe l'attendent
}

const morceau = (page, titre) => page.locator("li.morceau", { hasText: titre });
const enListe = async (page) => {
  await page.getByRole("link", { name: "En liste" }).click();
  await expect(page.locator(`${EN_COURS}.en-liste`)).toBeVisible();
};
const autres = (ligne) => ligne.locator(".autres .partie:not(.plus):visible");
const titres = (page, liste) => page.locator(`${liste} > li:visible .titre`).allTextContents();
/** Dans le menu « ⋮ » d'un morceau. */
async function choisir(page, titre, action) {
  await morceau(page, titre).getByRole("button", { name: `Actions : ${titre}` }).click();
  await page.locator("#actions-morceau").getByRole("button", { name: action }).click();
}
const largeurEnTrop = (page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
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
      await expect(rag.locator(".mienne")).toHaveText("Alto 1");
      await expect(autres(rag)).toHaveText(["Alto 2", /^Ténor/]);
      // Assez grands pour le doigt, sur un seul rang, et rien ne dépasse de l'écran.
      const cadres = await rag.locator(".autres .partie:visible, .points").evaluateAll((tous) => tous.map((e) => e.getBoundingClientRect().toJSON()));
      for (const { width, height } of cadres) expect(Math.min(width, height)).toBeGreaterThanOrEqual(43.5);
      expect(cadres[0].top).toBe(cadres[1].top);
      expect(await largeurEnTrop(page)).toBeLessThanOrEqual(0);
      await capture(page, `${ecran}-vignettes`);

      // Archiver : la page ne bouge pas, le morceau passe sous le séparateur.
      const avant = await titres(page, EN_COURS);
      await page.evaluate(() => {
        window.pasRecharge = true;
      });
      await rag.getByRole("button", { name: "Actions : Maple Leaf Rag" }).click();
      const menu = page.locator("#actions-morceau");
      // Ma partie est le bouton plein ; les autres dessous, puis tout le reste.
      await expect(menu.locator(".ouvrir")).toHaveText(/^\s*Alto 1\s*Ouvrir ma partie\s*$/);
      await expect(menu.locator(".parties a")).toHaveText(["Alto 2", /^Ténor/]);
      await expect(menu.getByRole("link", { name: /^Toutes les parties\s*9$/ })).toBeVisible();
      const boutons = await menu.locator("a:visible, button:visible").evaluateAll((tous) => tous.map((e) => e.getBoundingClientRect().toJSON()));
      for (const { width, height } of boutons) expect(Math.min(width, height)).toBeGreaterThanOrEqual(43.5);
      // Sur un téléphone, une feuille en bas de l'écran, avec le haut de la page.
      await expect(menu.locator(".apercu")).toBeVisible({ visible: ecran === "téléphone" });
      await capture(page, `${ecran}-menu`);
      await menu.getByRole("button", { name: /^Archiver/ }).click();
      await expect(menu).toBeHidden();
      await expect(page.locator(".bandeau")).toContainText("« Maple Leaf Rag » est archivé pour vous.");
      await expect(page.locator("#compte-morceaux")).toContainText("1 archivé");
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
      await autres(rag).nth(0).click();
      await page.waitForURL(/\/lecteur\/parties\//);
      await page.waitForFunction(() => Number(document.body.dataset.rendu || 0) > 0);
      const retour = await page.getAttribute("#lien-fermer", "href");
      expect(retour).toMatch(/^\/formations\/[0-9a-f-]{36}\/#morceau-[0-9a-f-]{36}$/);
      // La barre du lecteur se cache toute seule : le clic du lien, sans la chercher à l'écran.
      await page.evaluate(() => document.querySelector("#lien-fermer").click());
      await page.waitForURL((adresse) => adresse.pathname + adresse.hash === retour);
      await expect(morceau(page, "Maple Leaf Rag")).toBeInViewport();
    });

    test("des vignettes d'abord : la page entière à toucher ; la liste à un toucher, et retenue", async ({ page }) => {
      await connecter(page);
      await ouvrirFormation(page);
      await expect(page.locator(`${EN_COURS}.en-vignettes`)).toBeVisible();
      const rag = morceau(page, "Maple Leaf Rag");
      await choisir(page, "Maple Leaf Rag", "Ajouter aux favoris");
      const etoile = rag.getByRole("img", { name: "Favori" });
      await expect(etoile).toBeVisible();
      // Rien sur la page que l'étoile, dans un rond à 5 px de son coin : les autres parties sont dessous, « ⋮ » à droite du titre.
      const [image, rond, barre, titre, points] = await Promise.all(
        [rag.locator(".apercu"), rag.locator(".etoile-page"), rag.locator(".autres"), rag.locator(".titre"), rag.locator(".points .icone")].map((e) => e.boundingBox()),
      );
      expect(image.x + image.width - rond.x - rond.width).toBeCloseTo(5, 0);
      expect(rond.y - image.y).toBeCloseTo(5, 0);
      expect(rond.width).toBeLessThanOrEqual(26);
      expect(barre.y).toBeGreaterThanOrEqual(image.y + image.height - 1);
      expect(titre.y).toBeGreaterThanOrEqual(barre.y + barre.height);
      expect(points.y).toBeGreaterThanOrEqual(barre.y + barre.height);
      expect(points.x).toBeGreaterThanOrEqual(titre.x + titre.width - 1);
      const cible = await rag.locator(".points").boundingBox(); // 44 px au doigt, sans passer sous la barre
      expect(cible.y).toBeGreaterThanOrEqual(barre.y + barre.height - 1);
      expect(Math.min(cible.width, cible.height)).toBeGreaterThanOrEqual(43.5);
      // L'étoile se touche comme le reste de la page : ma partie s'ouvre.
      await page.mouse.click(rond.x + rond.width / 2, rond.y + rond.height / 2);
      await page.waitForURL(/\/lecteur\/parties\//);
      await page.goBack();
      await choisir(page, "Maple Leaf Rag", "Retirer des favoris");
      await expect(etoile).toHaveCount(0);
      // Une seule partie par morceau, ou plusieurs : jamais moins de deux de front, ni rien qui dépasse.
      await ouvrirFormation(page, "Orchestre d'essai");
      const deFront = await page.locator(`${EN_COURS} > li`).evaluateAll((tous) => tous.filter((e) => e.offsetTop === tous[0].offsetTop).length);
      expect(deFront).toBeGreaterThanOrEqual(ecran === "téléphone" ? 2 : 3);
      expect(await largeurEnTrop(page)).toBeLessThanOrEqual(0);
      await capture(page, `${ecran}-longue`);

      await enListe(page);
      expect(new URL(page.url()).search).toBe("");
      expect(await largeurEnTrop(page)).toBeLessThanOrEqual(0);
      await capture(page, `${ecran}-liste-longue`);
      // Une autre formation s'ouvre de la même façon.
      await ouvrirFormation(page);
      await expect(page.locator(`${EN_COURS}.en-liste`)).toBeVisible();
      await expect(autres(rag)).toHaveText(["Alto 2", /^Ténor/]);
      const cadres = await rag.locator(".autres .partie:visible, .points").evaluateAll((tous) => tous.map((e) => e.getBoundingClientRect().toJSON()));
      for (const { width, height } of cadres) expect(Math.min(width, height)).toBeGreaterThanOrEqual(43.5);
      await capture(page, `${ecran}-liste`);
      await page.getByRole("link", { name: "En vignettes" }).click();
      await expect(page.locator(`${EN_COURS}.en-vignettes`)).toBeVisible();
    });
  });
}

for (const [largeur, affichage] of [[320, "vignettes"], [360, "vignettes"], [320, "liste"], [360, "liste"]]) {
  test(`petit téléphone (${largeur} px), en ${affichage} : les parties sur un seul rang, le reste derrière « +n »`, async ({ page }) => {
    await page.setViewportSize({ width: largeur, height: 640 });
    await connecter(page);
    await ouvrirFormation(page);
    if (affichage === "liste") await enListe(page);
    await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", "tous")]);
    const rag = morceau(page, "Maple Leaf Rag");
    const total = Number(await rag.getAttribute("data-total"));
    const visibles = await autres(rag).count();
    expect(visibles).toBeGreaterThan(0);
    const plus = rag.locator(".plus:visible");
    await expect(plus).toContainText(`+${total - 1 - visibles}`);
    const cadres = await rag.locator(".autres .partie:visible").evaluateAll((tous) => tous.map((e) => e.getBoundingClientRect().toJSON()));
    expect(new Set(cadres.map(({ top }) => top)).size).toBe(1);
    expect(Math.max(...cadres.map(({ right }) => right))).toBeLessThanOrEqual(largeur);
    expect(await largeurEnTrop(page)).toBeLessThanOrEqual(0);
    await plus.click();
    await expect(page.locator("#actions-morceau .parties a")).toHaveCount(total - 1); // la mienne a son bouton
    await page.keyboard.press("Escape");
    // Sur un écran plus large, il en tient davantage ; sous une vignette, au moins le nom de la première en entier.
    await page.setViewportSize({ width: affichage === "liste" ? 640 : 820, height: 600 });
    if (affichage === "liste") await expect.poll(() => autres(rag).count()).toBeGreaterThan(visibles);
    const nom = autres(rag).first().locator("span");
    await expect.poll(() => nom.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
    await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", "mes")]);
  });
}

test("rechercher : pendant la frappe, « / », « Entrée », le filtre reste après un archivage et au retour", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  const adresse = page.url();
  const champ = page.getByRole("searchbox", { name: /^Chercher dans Big band/ });
  await page.keyboard.press("/");
  await expect(champ).toBeFocused();
  await expect(champ).toHaveValue("");
  await page.keyboard.type("jell");
  expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues", "King Porter Stomp"]); // le second par son compositeur
  await page.keyboard.type("y bl");
  expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);
  await expect(morceau(page, "Jelly Roll Blues").locator(".titre mark")).toHaveText(["Jelly", "Bl"]);
  await expect.poll(() => page.url()).toBe(`${adresse}?q=jelly+bl`); // sans recharger : on la retrouve au retour
  await capture(page, "recherche");

  // Le filtre survit aux réponses du serveur.
  await choisir(page, "Jelly Roll Blues", "Ajouter aux favoris");
  await expect(morceau(page, "Jelly Roll Blues").getByRole("img", { name: "Favori" })).toBeVisible();
  expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);
  await choisir(page, "Jelly Roll Blues", /^Archiver/);
  await expect(page.locator(ARCHIVES)).toBeVisible();
  expect([await titres(page, EN_COURS), await titres(page, ARCHIVES)]).toEqual([[], ["Jelly Roll Blues"]]);
  await choisir(page, "Jelly Roll Blues", /^Remettre en cours/);
  await expect(page.locator("#archives")).toHaveCount(0);
  await choisir(page, "Jelly Roll Blues", "Retirer des favoris");

  // « Entrée » ouvre le premier ; « Précédent » ramène à la liste filtrée.
  await champ.press("Enter");
  await page.waitForURL(/\/lecteur\/parties\//);
  await page.goBack();
  await expect(champ).toHaveValue("jelly bl");
  expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);

  // L'affichage change sans perdre la recherche.
  await enListe(page);
  expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);

  // Rien ici : on peut chercher la même chose dans toute la bibliothèque.
  await champ.fill("été & zorro");
  await expect(page.locator(".aucun-morceau")).toContainText("Aucun morceau « été & zorro » dans Big band du jeudi.");
  await expect(page.locator("#annonce-recherche")).toHaveText("Aucun morceau « été & zorro »");
  await champ.press("Enter"); // rien à ouvrir
  await capture(page, "aucun-resultat");
  await page.getByRole("link", { name: "Chercher dans toute la bibliothèque" }).click();
  await expect(page.locator("main input[name=q]").first()).toHaveValue("été & zorro");
});

test("au clavier : le menu d'un morceau et celui des formations", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  const points = morceau(page, "Maple Leaf Rag").getByRole("button", { name: "Actions : Maple Leaf Rag" });
  const menu = page.locator("#actions-morceau");
  await points.focus();
  await page.keyboard.press("Space");
  await expect(menu).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("link", { name: "Alto 2" }).or(menu.getByRole("link", { name: /^Ténor/ })).and(page.locator(":focus"))).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(points).toBeFocused();
  await page.keyboard.press("Enter");
  await menu.getByRole("button", { name: "Ajouter aux favoris" }).focus();
  await page.keyboard.press("Enter");
  await expect(morceau(page, "Maple Leaf Rag").getByRole("img", { name: "Favori" })).toBeVisible();
  await expect(points).toBeFocused(); // la liste a été remplacée : on reste au même morceau
  await choisir(page, "Maple Leaf Rag", "Retirer des favoris");
  // Un toucher à côté ferme aussi.
  await points.click();
  await page.mouse.click(5, 400);
  await expect(menu).toBeHidden();

  const formations = page.locator(".choix-formation");
  await formations.locator("summary").focus();
  await page.keyboard.press("Enter");
  await expect(formations.getByRole("link", { name: "Big band du jeudi" })).toHaveAttribute("aria-current", "page");
  await formations.getByRole("link", { name: "Harmonie de démonstration" }).press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Harmonie de démonstration");
  await page.locator(".choix-formation summary").click();
  await page.getByRole("link", { name: "Toutes les formations" }).click();
  await expect(page).toHaveURL(/\/formations\/$/);
});

test.describe("sans JavaScript", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 375, height: 760 } });

  test("lire, chercher, choisir ses instruments et l'affichage, aller à la fiche", async ({ page }) => {
    await connecter(page);
    await ouvrirFormation(page);
    await expect(autres(morceau(page, "Maple Leaf Rag"))).toHaveText(["Alto 2", /^Ténor/]);
    await page.fill("#chercher-morceau", "jelly blues");
    await page.press("#chercher-morceau", "Enter");
    expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);
    await page.selectOption("#choix-instruments", { label: "Trompettes" });
    await page.getByRole("button", { name: "OK" }).click();
    expect(await titres(page, EN_COURS)).toEqual(["Jelly Roll Blues"]);
    await expect(autres(morceau(page, "Jelly Roll Blues"))).toHaveText(["Trompette 1", "Trompette 2"]);
    await enListe(page);
    await morceau(page, "Jelly Roll Blues").getByRole("link", { name: "Actions : Jelly Roll Blues" }).click();
    await expect(page).toHaveURL(/\/oeuvres\//);
    await expect(page.locator(".fil")).toContainText("Big band du jeudi");
    // « Setlist » est une page, qui ramène à la fiche.
    await page.getByRole("link", { name: "Ajouter à une setlist" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ajouter à une setlist");
    if (!(await page.getByLabel("Titre").isVisible())) await page.locator("summary", { hasText: "Nouvelle setlist" }).click();
    await page.getByLabel("Titre").fill("Audition");
    await page.getByRole("button", { name: "Créer et ajouter" }).click();
    await expect(page).toHaveURL(/\/oeuvres\//);
    await expect(page.getByText("Ajouté à « Audition ».")).toBeVisible();
  });
});

test("le sélecteur est retenu pour cette formation, sans toucher aux autres", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", { label: "Trompettes" })]);
  expect(new URL(page.url()).search).toBe(""); // l'adresse reste simple, « Recharger » aussi
  await expect(morceau(page, "Maple Leaf Rag").locator(".mienne")).toHaveText("Saxophone alto 1");
  await expect(autres(morceau(page, "Maple Leaf Rag"))).toHaveText(["Trompette 1", "Trompette 2"]);
  await ouvrirFormation(page, "Harmonie de démonstration");
  await expect(page.locator("#choix-instruments")).toHaveValue("mes");
  await ouvrirFormation(page);
  await expect(page.locator("#choix-instruments")).toHaveValue("Trompettes");
  await Promise.all([page.waitForNavigation(), page.selectOption("#choix-instruments", "mes")]);
  await expect(autres(morceau(page, "Maple Leaf Rag"))).toHaveText(["Alto 2", /^Ténor/]);
});

test("depuis la fiche : archiver, annuler, revenir à la formation", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page);
  await enListe(page);
  await morceau(page, "The Entertainer").getByRole("link", { name: /^\d+ parties : The Entertainer/ }).click();
  await expect(page.locator(".fil")).toContainText("Big band du jeudi");
  const fiche = page.locator(".jouer");
  await expect(fiche.getByRole("heading", { name: "Saxophones" })).toBeVisible();
  await page.locator("#au-repertoire").getByRole("button", { name: /^Archiver/ }).click();
  await expect(page.locator("#au-repertoire")).toContainText("Archivé pour vous");
  await capture(page, "fiche-archivee");
  await page.locator(".bandeau").getByRole("button", { name: "Annuler" }).click();
  // Un état normal ne se dit pas : la mention disparaît et le bouton redevient « Archiver ».
  await expect(page.locator("#au-repertoire").getByRole("button", { name: /^Archiver/ })).toBeVisible();
  await expect(page.locator("#au-repertoire")).not.toContainText("Archivé pour vous");
  await fiche.locator("summary", { hasText: "Autres instruments" }).click();
  await expect(fiche.getByRole("link", { name: "Batterie" })).toBeVisible();
  await page.locator(".fil").getByRole("link", { name: "Big band du jeudi" }).click();
  await expect(morceau(page, "The Entertainer")).toBeInViewport();
});

test("le bandeau s'efface tout seul, et « Ajouter un pupitre » se trouve même gestion repliée", async ({ page }) => {
  await page.clock.install();
  await connecter(page);
  await ouvrirFormation(page);
  await choisir(page, "Jelly Roll Blues", /^Archiver/);
  await expect(page.locator(".bandeau")).toBeVisible();
  await page.mouse.move(5, 5);
  await page.evaluate(() => document.activeElement.blur());
  await page.clock.fastForward(13_000);
  await expect(page.locator(".bandeau")).toHaveCount(0);
  await choisir(page, "Jelly Roll Blues", /^Remettre en cours/);
  await expect(page.locator("#archives")).toHaveCount(0);
  await page.locator("#gestion").evaluate((bloc) => {
    bloc.open = false;
  });
  await page.locator(".bande-formation").getByRole("link", { name: "Gérer la formation" }).click();
  await expect(page.getByRole("button", { name: "Ajouter un pupitre" })).toBeInViewport();
  // Sur un téléphone, ce lien est dans le menu de la formation, qui se referme.
  await page.setViewportSize({ width: 375, height: 760 });
  await page.evaluate(() => {
    document.querySelector("#gestion").open = false;
    window.scrollTo(0, 0);
  });
  await page.locator(".choix-formation summary").click();
  await page.locator(".choix-formation").getByRole("link", { name: "Gérer la formation" }).click();
  await expect(page.getByRole("button", { name: "Ajouter un pupitre" })).toBeInViewport();
  await expect(page.getByRole("link", { name: "Toutes les formations" })).toBeHidden();
});

/*
 * Une formation de 40 morceaux (formation_donnees.py), rangée à la suite et plus vite que le NAS ne répond.
 */
const defilement = (page) => page.evaluate(() => Math.round(window.scrollY));
const envoi = (page) => page.waitForResponse((reponse) => reponse.request().method() === "POST" && reponse.ok());

for (const [ecran, options] of Object.entries({ "iPad debout": ECRANS["iPad debout"], ordinateur: ECRANS.ordinateur })) {
  test.describe(`longue formation, ${ecran}`, () => {
    test.use(options);

    test("archiver, annuler et le favori ne font pas bouger la page", async ({ page }) => {
      await connecter(page);
      await ouvrirFormation(page, "Orchestre d'essai");
      const ligne = morceau(page, "Étude n° 22");
      const finCachee = () => page.evaluate(() => document.querySelector("#gestion").getBoundingClientRect().top > window.innerHeight);
      await ligne.evaluate((element) => element.scrollIntoView({ block: "center" }));
      const avant = await defilement(page);
      expect(avant).toBeGreaterThan(500);
      const gestes = [
        ["favori", () => choisir(page, "Étude n° 22", "Ajouter aux favoris")],
        ["favori retiré", () => choisir(page, "Étude n° 22", "Retirer des favoris")],
        ["archiver", () => choisir(page, "Étude n° 22", /^Archiver/)],
        ["annuler", () => page.locator(".bandeau").getByRole("button", { name: "Annuler" }).click()],
      ];
      for (const [geste, faire] of gestes) {
        await Promise.all([envoi(page), faire()]);
        if (geste === "archiver") await expect(page.locator(ARCHIVES)).toContainText("Étude n° 22");
        if (geste === "annuler") await expect(page.locator("#archives")).toHaveCount(0);
        await page.waitForTimeout(300);
        // « Archiver » ajoute le titre « Archivés », loin en dessous : rien au-dessus ne doit changer de place.
        expect(await defilement(page), geste).toBe(avant);
        expect(await finCachee(), `${geste} : la fin de la page ne doit pas être à l'écran`).toBe(true);
        if (geste === "archiver") await capture(page, `${ecran}-longue-archive`);
      }
    });
  });
}

for (const ecran of ["téléphone", "ordinateur"]) {
  test.describe(`ajouter à une setlist, ${ecran}`, () => {
    test.use(ECRANS[ecran]);

    test("depuis le menu d'un morceau et depuis sa fiche : une nouvelle, puis la même, annuler", async ({ page }) => {
      const titre = `Répétition générale, ${ecran}`;
      const bandeau = page.locator(".bandeau");
      const fenetre = page.getByRole("dialog", { name: "Ajouter à une setlist" });
      const rangee = fenetre.getByRole("listitem").filter({ hasText: titre });
      await connecter(page);
      await ouvrirFormation(page);
      await page.evaluate(() => {
        window.pasRecharge = true;
      });

      // Une nouvelle setlist, depuis le menu « ⋮ » : la formation d'où l'on vient est déjà choisie.
      await choisir(page, "Maple Leaf Rag", "Ajouter à une setlist");
      await expect(fenetre).toBeVisible();
      await expect(page.locator("#actions-morceau")).toBeHidden();
      expect(await largeurEnTrop(page)).toBeLessThanOrEqual(0);
      await capture(page, `${ecran}-setlists`);
      if (!(await fenetre.getByLabel("Titre").isVisible())) await fenetre.locator("summary", { hasText: "Nouvelle setlist" }).click();
      await expect(fenetre.getByLabel(/^Formation/).locator("option:checked")).toHaveText("Big band du jeudi");
      await fenetre.getByLabel("Titre").fill(titre);
      await fenetre.getByRole("button", { name: "Créer et ajouter" }).click();
      await expect(fenetre).toBeHidden();
      await expect(bandeau).toContainText(`Ajouté à « ${titre} ».`);

      // Un autre morceau dans la même setlist, d'un toucher, puis « Annuler ».
      await choisir(page, "Jelly Roll Blues", "Ajouter à une setlist");
      for (const cadre of await fenetre.locator(".entree").evaluateAll((toutes) => toutes.map((e) => e.getBoundingClientRect().height))) {
        expect(cadre).toBeGreaterThanOrEqual(43.5);
      }
      await rangee.getByRole("button").click();
      await expect(fenetre).toBeHidden();
      await expect(bandeau).toContainText(`Ajouté à « ${titre} ».`);
      await capture(page, `${ecran}-setlist-ajoute`);
      await bandeau.getByRole("button", { name: "Annuler" }).click();
      await expect(bandeau).toContainText(`Retiré de « ${titre} ».`);
      expect(await page.evaluate(() => window.pasRecharge)).toBe(true);

      // Le même geste sur la fiche ; celle qui a déjà le morceau le dit et ne se touche pas.
      await morceau(page, "Maple Leaf Rag").getByRole("button", { name: "Actions : Maple Leaf Rag" }).click();
      await page.locator("#actions-morceau").getByRole("link", { name: /^Toutes les parties/ }).click();
      await page.getByRole("button", { name: "Ajouter à une setlist" }).click();
      await expect(rangee).toContainText("Déjà dans la setlist");
      await expect(rangee.getByRole("button")).toHaveCount(0);
      await page.keyboard.press("Escape");
      await expect(fenetre).toBeHidden();

      // Dans la setlist : le premier morceau seulement.
      await page.goto("/setlists/");
      await page.getByRole("link", { name: titre }).click();
      await expect(page.locator("#elements")).toContainText("Maple Leaf Rag");
      await expect(page.locator("#elements")).not.toContainText("Jelly Roll Blues");
    });
  });
}

test.describe("« Setlist » sur la fiche, au doigt", () => {
  test.use(ECRANS.téléphone);

  async function ouvrirFiche(page) {
    await connecter(page);
    await ouvrirFormation(page);
    await page.goto(await morceau(page, "Jelly Roll Blues").getByRole("link", { name: "Actions : Jelly Roll Blues" }).or(
      morceau(page, "Jelly Roll Blues").getByRole("button", { name: "Actions : Jelly Roll Blues" })).getAttribute("href"));
  }
  const fenetreDe = (page) => page.getByRole("dialog", { name: "Ajouter à une setlist" });
  const boutonDe = (page) => page.getByRole("button", { name: "Ajouter à une setlist" });
  const rangeeDe = (page) => fenetreDe(page).getByRole("button", { name: /Concert de printemps/ });

  test("un double toucher ne compte qu'une fois : ni en ouvrant la fenêtre, ni en choisissant une setlist", async ({ page }) => {
    const ajouts = [];
    page.on("request", (demande) => demande.method() === "POST" && demande.url().includes("/setlist/") && ajouts.push(demande.postData()));
    await ouvrirFiche(page);
    // L'horloge de la page est arrêtée : le second toucher arrive toujours juste après le premier.
    await page.clock.install();
    await page.reload();
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
    const adresse = page.url();
    const toucher = async (cadre) => {
      await page.touchscreen.tap(cadre.x + cadre.width / 2, cadre.y + cadre.height / 2);
      await page.waitForTimeout(300); // ce qu'il ferait a le temps de partir
    };

    await boutonDe(page).tap();
    await expect(fenetreDe(page)).toBeVisible();
    const cadre = await rangeeDe(page).boundingBox();
    await toucher(cadre);
    await toucher({ x: 0, y: 0, width: 20, height: 20 }); // le voile, au-dessus de la fenêtre
    expect(ajouts).toEqual([]);
    await expect(fenetreDe(page)).toBeVisible();

    await page.clock.runFor(400);
    await toucher(cadre);
    await expect(page.locator(".bandeau")).toContainText("Ajouté à « Concert de printemps ».");
    await expect(fenetreDe(page)).toBeVisible(); // la réponse est là, le doigt peut-être encore aussi
    await toucher(cadre);
    await page.clock.runFor(400);
    await expect(fenetreDe(page)).toBeHidden();
    expect(ajouts).toHaveLength(1);
    expect(page.url()).toBe(adresse);
    await page.locator(".bandeau").getByRole("button", { name: "Annuler" }).tap();
    await expect(page.locator(".bandeau")).toContainText("Retiré de « Concert de printemps ».");
  });

  test("ajout lent : la fenêtre attend la réponse et le montre, même refermée puis rouverte", async ({ page }) => {
    await ouvrirFiche(page);
    let repondre;
    const reponse = new Promise((resoudre) => (repondre = resoudre));
    await page.route("**/setlist/**", async (route) => {
      if (route.request().method() === "POST") await reponse;
      await route.continue();
    });
    await boutonDe(page).tap();
    await rangeeDe(page).tap();
    await expect(rangeeDe(page).locator(".indicateur")).toBeVisible();
    await capture(page, "téléphone-setlist-attente");
    await page.keyboard.press("Escape");
    await expect(fenetreDe(page)).toBeHidden();
    await boutonDe(page).tap();
    await expect(rangeeDe(page).locator(".indicateur")).toBeVisible();
    repondre();
    await expect(fenetreDe(page)).toBeHidden();
    await page.locator(".bandeau").getByRole("button", { name: "Annuler" }).tap();
    await expect(page.locator(".bandeau")).toContainText("Retiré de « Concert de printemps ».");
  });

  test("session terminée : la page de connexion, sans fenêtre vide avant", async ({ page, context, erreursJavascript }) => {
    await ouvrirFiche(page);
    await page.evaluate(() => {
      HTMLDialogElement.prototype.showModal = () => sessionStorage.setItem("fenetre", "ouverte");
    });
    await context.clearCookies();
    await boutonDe(page).tap();
    await page.waitForURL("**/comptes/connexion/**");
    expect(await page.evaluate(() => sessionStorage.getItem("fenetre"))).toBeNull();
    // Les demandes de la page encore ouverte, refusées sans session : le navigateur les note dans la console.
    erreursJavascript.splice(0, Infinity, ...erreursJavascript.filter((texte) => !texte.includes("status of 401")));
  });

  test("ouvert dans un autre onglet : une page, qui ramène à la fiche avec le message", async ({ page }) => {
    await ouvrirFiche(page);
    await page.goto(await boutonDe(page).getAttribute("href"));
    await page.getByRole("button", { name: /Concert de printemps/ }).tap();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Jelly Roll Blues");
    await expect(page.locator(".messages")).toContainText("Ajouté à « Concert de printemps ».");
    await page.goto("/setlists/");
    await page.getByRole("link", { name: /Concert de printemps/ }).first().tap();
    const ligne = page.locator(".liste-setlist > li", { hasText: "Jelly Roll Blues" });
    await ligne.locator(".modifier-element > summary").tap();
    await ligne.getByRole("button", { name: "Retirer de la setlist" }).tap();
    await expect(ligne).toHaveCount(0);
  });
});

test("trois morceaux archivés coup sur coup : chacun l'est, et l'écran dit la même chose que le NAS", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page, "Orchestre d'essai");
  // Un seul menu pour toute la page, et des réponses qui tardent : il se rouvre sur un autre morceau avant la première.
  await page.route("**/formations/*/", async (route) => {
    if (route.request().method() === "POST") await new Promise((suite) => setTimeout(suite, 900));
    return route.continue();
  });
  const rafale = ["Étude n° 02", "Étude n° 03", "Étude n° 04"];
  for (const titre of rafale) await choisir(page, titre, /^Archiver/);
  await morceau(page, "Étude n° 05").getByRole("button", { name: "Actions : Étude n° 05" }).click();
  await expect(page.locator("#compte-morceaux")).toContainText("3 archivés");
  await page.keyboard.press("Escape");
  await page.unroute("**/formations/*/");
  expect(await titres(page, ARCHIVES)).toEqual(rafale);
  await expect(page.locator(".bandeau")).toContainText(`« ${rafale.at(-1)} » est archivé pour vous.`);
  // « Archivés » compte ce que la recherche en montre.
  await page.fill("#chercher-morceau", "03");
  await expect(page.locator("#archives")).toHaveText(/^Archivés 1/);
  await page.fill("#chercher-morceau", "");
  await expect(page.locator("#archives")).toHaveText(/^Archivés 3/);
  const affiches = await titres(page, ARCHIVES);
  await page.reload();
  expect(await titres(page, ARCHIVES)).toEqual(affiches);
  for (const titre of affiches) {
    await Promise.all([envoi(page), choisir(page, titre, /^Remettre en cours/)]);
    await expect(page.locator(ARCHIVES).getByText(titre)).toHaveCount(0);
  }
});

test("depuis la fiche, archiver tout de suite dans les deux formations", async ({ page }) => {
  await connecter(page);
  await ouvrirFormation(page, "Orchestre d'essai");
  await morceau(page, "Étude n° 01").getByRole("button", { name: "Actions : Étude n° 01" }).click();
  await page.locator("#actions-morceau").getByRole("link", { name: /^Toutes les parties/ }).click();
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
