// Les outils d'annotation de l'appli dans le lecteur du site (architecture §8.4) : annuler et rétablir,
// symboles, sélection au lasso, liens de saut, couleurs et tailles. Vrais gestes du doigt (protocole de
// Chromium) sur un iPad émulé, debout, couché, page agrandie et page tournée.
const { test, expect, devices } = require("@playwright/test");
const {
  annotationsServeur,
  attendreRendu,
  boiteAnnotation,
  capture,
  connecter,
  donnees,
  ecrireAilleurs,
  effacerMesAnnotations,
  etat,
  main,
  ouvrirPartie,
  ouvrirSetlist,
  pixelsDeCouleur,
  rechargerPartie,
  rendu,
  surLaPage,
  touche,
  vue,
} = require("./lecteur-outils");

const { userAgent } = devices["iPad Pro 11"];
const DEBOUT = { width: 768, height: 1024 }; // l'iPad classique, le plus étroit
const COUCHE = { width: 1024, height: 768 };
const OUTILS = ["stylo", "surligneur", "gomme", "selection", "texte", "symbole", "lien"];

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("deja")) localStorage.clear(); // une seule fois : le rechargement garde les choix
    sessionStorage.setItem("deja", "1");
  });
  await connecter(page);
  for (const partie of [donnees.partie_essai, donnees.partie_mixte]) await effacerMesAnnotations(page, partie);
});

// Les autres essais lisent les mêmes partitions : elles leur sont rendues comme on les a trouvées.
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.goto("/bibliotheque/");
  for (const partie of [donnees.partie_essai, donnees.partie_mixte]) await effacerMesAnnotations(page, partie);
});

/** Mes annotations sur le serveur, une fois la file d'envoi vide. */
async function miennes(page, partie = donnees.partie_essai) {
  await attendreFile(page, 0);
  const autres = Object.values(donnees.annotations_autre);
  return (await annotationsServeur(page, partie)).filter((a) => !autres.includes(a.uuid)).map((a) => ({ uuid: a.uuid, revision: a.revision, ...a.donnees }));
}

/** Mes annotations telles que la page les montre à l'instant. */
const aLEcran = (page) =>
  page.evaluate(() => {
    const { etat: e, config } = window.lecteurPartitions;
    return e.affiches.flatMap(({ info, morceau }) =>
      Array.from(info.annotations.values())
        .filter((a) => a.page === morceau.page && a.utilisateur === config.moi.uuid)
        .map(({ uuid, type, donnees: d }) => ({ uuid, type, donnees: d })),
    );
  });

const SYNCHRO = "**/lecteur/api/synchro";
/** Le serveur ne répond plus aux envois de cette page (NAS qui redémarre) ; les autres pages, si. */
const couperEnvois = (page) => page.route(SYNCHRO, (route) => route.fulfill({ status: 502, contentType: "text/html", body: "<html>502</html>" }));

/** Ce que la page a en attente d'envoi, en nombre. */
const attendreFile = (page, nombre) => expect.poll(() => page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(nombre);

/** Retour sur l'onglet du lecteur : il relit les annotations de la partie. */
const revenir = (page) => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));

/** L'écran montre exactement mes annotations du serveur ; les renvoie. */
async function memesQueLeServeur(page) {
  const surLeServeur = (await miennes(page)).map(({ uuid, type, donnees: d }) => ({ uuid, type, donnees: d }));
  await expect.poll(() => aLEcran(page)).toEqual(surLeServeur);
  return surLeServeur;
}

async function ouvrirPalette(page, outil = "stylo") {
  await page.click("#bouton-menu");
  await page.click("#bouton-annoter");
  await expect(page.locator("#palette")).toBeVisible();
  if (outil !== "stylo") await page.click(`button[data-outil="${outil}"]`);
  await expect(page.locator(`button[data-outil="${outil}"]`)).toHaveAttribute("aria-pressed", "true");
  return vue(page);
}

/** Le doigt suit ces points d'un seul geste. */
async function tracer(doigts, points, n = 6) {
  await doigts.poser(1, points[0]);
  for (const point of points.slice(1)) await doigts.glisser({ 1: point }, n);
  await doigts.lever(1);
}

/** Un tour de lasso autour du rectangle [x0, y0, x1, y1]. */
const tour = (doigts, [x0, y0, x1, y1]) => tracer(doigts, [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0 + 4, y0 + 8]]);

/** Le rectangle qui entoure ces annotations à l'écran : une palette plus haute (Symboles) resserre la page. */
async function autour(page, uuids, marge = 14) {
  await vue(page);
  const boites = [];
  for (const uuid of uuids) boites.push(await boiteAnnotation(page, uuid));
  const bord = (i, f) => f(...boites.map((b) => b[i]));
  return [bord(0, Math.min) - marge, bord(1, Math.min) - marge, bord(2, Math.max) + marge, bord(3, Math.max) + marge];
}

/** Le rectangle qui contient tous les pixels d'une couleur sur le calque des annotations, en pixels de l'écran. */
const encre = (page, couleur) =>
  page.evaluate(([r, g, b]) => {
    const calque = document.querySelector("#calque-annotations");
    const cadre = calque.getBoundingClientRect();
    const { data } = calque.getContext("2d").getImageData(0, 0, calque.width, calque.height);
    const k = cadre.width / calque.width;
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 200 || Math.abs(data[i] - r) + Math.abs(data[i + 1] - g) + Math.abs(data[i + 2] - b) > 24) continue;
      const [x, y] = [((i / 4) % calque.width) * k, Math.floor(i / 4 / calque.width) * k];
      [x0, y0, x1, y1] = [Math.min(x0, x), Math.min(y0, y), Math.max(x1, x), Math.max(y1, y)];
    }
    return x1 < x0 ? null : [x0 + cadre.left, y0 + cadre.top, x1 + cadre.left, y1 + cadre.top];
  }, couleur);

const milieu = ([x0, y0, x1, y1]) => [(x0 + x1) / 2, (y0 + y1) / 2];
const ROUGE = [0x9b, 0x2c, 0x2c];

/** Les boutons visibles de la palette : au moins 44 px, dans l'écran, jamais les uns sur les autres. */
const verifierPalette = (page) =>
  page.evaluate(() => {
    const palette = document.querySelector("#palette");
    const p = palette.getBoundingClientRect();
    const fautes = [];
    const vus = [];
    const sur = (a, b, marge = 0.5) => a.left < b.right - marge && b.left < a.right - marge && a.top < b.bottom - marge && b.top < a.bottom - marge;
    if (p.left < 0 || p.top < 0 || p.right > innerWidth || p.bottom > innerHeight) fautes.push("palette hors de l'écran");
    for (const bouton of palette.querySelectorAll("button, select, input[type=text], label.case")) {
      const b = bouton.getBoundingClientRect();
      if (!b.width) continue;
      const nom = bouton.title || bouton.textContent.trim() || bouton.id;
      if (b.width < 43.9 || b.height < 43.9) fautes.push(`${nom} : ${b.width} × ${b.height}`);
      if (b.left < p.left || b.right > p.right || b.top < p.top || b.bottom > p.bottom) fautes.push(`${nom} : dépasse`);
      for (const [autre, a] of vus) if (sur(a, b)) fautes.push(`${nom} sur ${autre}`);
      vus.push([nom, b]);
    }
    const menu = document.querySelector("#bouton-menu").getBoundingClientRect();
    if (menu.width && sur(menu, p)) fautes.push("palette sur le bouton du menu");
    for (const cadre of document.querySelectorAll(".cadre-page")) if (sur(cadre.getBoundingClientRect(), p)) fautes.push("palette sur la musique");
    return { fautes, hauteur: p.height, boutons: vus.length };
  });

/** Aucune faute, une fois la partition rangée à côté de la palette (la mise en page suit juste après). */
const paletteSansFaute = (page, { quoi = "palette", garder = () => true } = {}) =>
  expect.poll(async () => (await verifierPalette(page)).fautes.filter(garder), quoi).toEqual([]);

test.describe("iPad", () => {
  test.use({ viewport: DEBOUT, userAgent, hasTouch: true, isMobile: true, deviceScaleFactor: 1 });

  test("annuler et rétablir : trait, coup de gomme ; jamais les annotations de l'autre compte", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const deSacha = JSON.stringify((await annotationsServeur(page)).filter((a) => Object.values(donnees.annotations_autre).includes(a.uuid)));
    const [annuler, retablir] = [page.locator("#bouton-annuler"), page.locator("#bouton-retablir")];
    await expect(annuler).toBeDisabled(); // les annotations de Sacha sont là, mais ce n'est pas un geste d'ici
    await expect(retablir).toBeDisabled();

    const doigts = await main(page);
    await tracer(doigts, [[250, 440], [400, 460]]);
    await tracer(doigts, [[250, 465], [400, 440]]);
    const [un, deux] = await miennes(page);
    expect([un.type, deux.type]).toEqual(["trait", "trait"]);
    await annuler.click();
    expect((await miennes(page)).map((a) => a.uuid)).toEqual([un.uuid]);
    await retablir.click();
    // Rétabli : le même dessin, sous un nouvel uuid (une annotation supprimée le reste sur le serveur).
    const refait = (await miennes(page)).find((a) => a.uuid !== un.uuid);
    expect(refait.uuid).not.toBe(deux.uuid);
    expect(refait.donnees).toEqual(deux.donnees);
    await expect(retablir).toBeDisabled();

    // Un passage de gomme sur les deux : un seul geste, défait d'un seul toucher, même s'il file vite.
    await page.click('button[data-outil="gomme"]');
    await doigts.poser(1, [325, 420]);
    await doigts.glisser({ 1: [325, 490] }, 2);
    await doigts.lever(1);
    expect(await miennes(page)).toEqual([]);
    await annuler.click();
    const revenus = await miennes(page);
    expect(revenus.map((a) => JSON.stringify(a.donnees)).sort()).toEqual([un, deux].map((a) => JSON.stringify(a.donnees)).sort());
    // Encore annuler : le deuxième trait (revenu deux fois sous un autre uuid), puis le premier.
    await annuler.click();
    expect((await miennes(page)).map((a) => a.donnees)).toEqual([un.donnees]);
    await annuler.click();
    expect(await miennes(page)).toEqual([]);
    await expect(annuler).toBeDisabled();
    for (let i = 0; i < 3; i += 1) await retablir.click();
    expect(await miennes(page)).toEqual([]); // tout est refait, la gomme comprise

    // Rien de Sacha n'a bougé ; l'historique ne survit pas à la page.
    const apres = JSON.stringify((await annotationsServeur(page)).filter((a) => Object.values(donnees.annotations_autre).includes(a.uuid)));
    expect(apres).toBe(deSacha);
    await rechargerPartie(page);
    await ouvrirPalette(page);
    await expect(annuler).toBeDisabled();
  });

  test("annuler sur une page que l'on ne voit plus : c'est dit ; au morceau suivant, l'historique repart de zéro", async ({ page }) => {
    await ouvrirSetlist(page);
    await touche(page, "Home");
    await ouvrirPalette(page);
    const doigts = await main(page);
    await tracer(doigts, [[250, 440], [400, 460]]);
    let avant = await rendu(page);
    await page.click("#palette-suivante"); // le doigt écrit : les flèches de la palette tournent les pages
    await attendreRendu(page, avant);
    expect((await etat(page)).position).toBe("1");
    await page.click("#bouton-annuler");
    await expect(page.locator("#annonce")).toHaveText("Annulé sur la page 1.");
    expect(await miennes(page)).toEqual([]);
    await expect(page.locator("#bouton-retablir")).toBeEnabled();
    await tracer(doigts, [[250, 440], [400, 460]]);
    await expect(page.locator("#bouton-annuler")).toBeEnabled();
    // Pédale au milieu d'un lasso, puis avec une sélection : rien ne reste pris sur une page qu'on ne voit plus.
    await page.click('button[data-outil="selection"]');
    await doigts.poser(1, [230, 420]);
    for (const point of [[420, 420], [420, 480], [230, 480]]) await doigts.glisser({ 1: point }, 4);
    await touche(page, "PageUp");
    await doigts.lever(1);
    await expect(page.locator("#reglages")).toContainText("Entourez");
    await touche(page, "PageDown");
    await tour(doigts, [230, 420, 420, 480]);
    await expect(page.locator("#reglages")).toContainText("1 annotation sélectionnée");
    await touche(page, "PageUp");
    await expect(page.locator("#reglages")).toContainText("Entourez");
    await touche(page, "n"); // morceau suivant (la pièce en tacet n'a pas de partition)
    await expect(page.locator("#bouton-annuler")).toBeDisabled();
    await touche(page, "p");
    await expect(page.locator("#bouton-annuler")).toBeDisabled();
    avant = await rendu(page);
    expect(await miennes(page)).toHaveLength(1);
    await touche(page, "Home");
  });

  test("symboles : choisis dans la palette, posés sous le doigt, de la couleur et de la taille choisies", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page, "symbole");
    await expect(page.locator("#symboles button")).toHaveCount(25);
    await page.click('#symboles [title="Crescendo"]');
    await page.click('.couleur[title="Rouge"]');
    await page.click('#reglages [title="Grand"]');
    const v = await vue(page);
    await page.touchscreen.tap(330, 452);
    const [symbole] = await miennes(page);
    const [x, y] = surLaPage(v, [330, 452]);
    expect(symbole).toMatchObject({ page: 0, type: "symbole", donnees: { symbole: "crescendo", taille: 0.06, couleur: "#9B2C2C" } });
    expect(symbole.donnees.x).toBeCloseTo(x, 4);
    expect(symbole.donnees.y).toBeCloseTo(y, 4);
    const dessin = milieu(await encre(page, ROUGE));
    expect(Math.abs(dessin[0] - 330)).toBeLessThan(4);
    expect(Math.abs(dessin[1] - 452)).toBeLessThan(4);
    await capture(page, testInfo, "annot-symboles-debout");

    // Une main posée ne pose rien.
    const doigts = await main(page);
    await doigts.poser(1, [500, 452]);
    await page.waitForTimeout(800);
    await doigts.lever(1);
    expect(await miennes(page)).toHaveLength(1);

    // Les choix sont retenus par l'appareil, outil par outil.
    await rechargerPartie(page);
    await ouvrirPalette(page);
    await expect(page.locator('.couleur[title="Noir"]')).toHaveAttribute("aria-pressed", "true");
    await page.click('button[data-outil="symbole"]');
    await expect(page.locator('#symboles [title="Crescendo"]')).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator('.couleur[title="Rouge"]')).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator('#reglages [title="Grand"]')).toHaveAttribute("aria-pressed", "true");
  });

  test("couleurs et épaisseurs du stylo et du surligneur : celles de l'appli", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigts = await main(page);
    await page.click('.couleur[title="Violet"]');
    await page.click('#reglages [title="Épais"]');
    await tracer(doigts, [[250, 440], [400, 460]]);
    await page.click('button[data-outil="surligneur"]');
    await page.click('.couleur[title="Rose"]');
    await page.click('#reglages [title="Large"]');
    await tracer(doigts, [[250, 470], [400, 470]]);
    const [trait, surligneur] = await miennes(page);
    expect(trait).toMatchObject({ type: "trait", donnees: { couleur: "#7A4FA0", epaisseur: 0.005, opacite: 1 } });
    expect(surligneur).toMatchObject({ type: "surligneur", donnees: { couleur: "#F49AC1", epaisseur: 0.03, opacite: 0.35 } });
  });

  test("sélection au lasso : déplacer et supprimer ses annotations, jamais celles de l'autre", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigts = await main(page);
    await tracer(doigts, [[250, 440], [330, 460]]);
    await page.click('button[data-outil="symbole"]');
    await page.touchscreen.tap(380, 450);
    const avant = await miennes(page);
    expect(avant).toHaveLength(2);

    await page.click('button[data-outil="selection"]');
    const v = await vue(page);
    const lasso = await autour(page, avant.map((a) => a.uuid));
    const prise = [milieu(lasso)[0], lasso[3] - 10]; // dans le cadre, pas forcément sur un trait
    const hauteur = (await page.locator("#palette").boundingBox()).height;
    await tour(doigts, lasso);
    await expect(page.locator("#reglages")).toContainText("2 annotations sélectionnées");
    expect((await page.locator("#palette").boundingBox()).height).toBe(hauteur); // la page ne bouge pas sous le doigt
    await paletteSansFaute(page);
    await capture(page, testInfo, "annot-selection-debout");

    // Glisser le cadre : tout suit le doigt, du même chemin.
    await doigts.poser(1, prise);
    await doigts.glisser({ 1: [prise[0] + 40, prise[1] + 225] });
    await capture(page, testInfo, "annot-deplacement");
    expect(await miennes(page)).toEqual(avant); // rien n'est écrit avant de lever le doigt
    await doigts.lever(1);
    const [dx, dy] = [40 / v.page[2], 225 / v.page[3]];
    const deplacees = await miennes(page);
    expect(deplacees.map((a) => a.uuid).sort()).toEqual(avant.map((a) => a.uuid).sort());
    for (const { uuid, type, donnees: apres } of deplacees) {
      const { donnees: d } = avant.find((a) => a.uuid === uuid);
      const [a, b] = type === "trait" ? [d.points[0], apres.points[0]] : [[d.x, d.y], [apres.x, apres.y]];
      expect(b[0] - a[0]).toBeCloseTo(dx, 3);
      expect(b[1] - a[1]).toBeCloseTo(dy, 3);
    }
    await expect(page.locator("#reglages")).toContainText("2 annotations sélectionnées"); // encore prêtes à bouger

    // Annuler remet les deux d'un coup.
    await page.click("#bouton-annuler");
    const remises = await miennes(page);
    expect(remises.map((a) => a.donnees)).toEqual(remises.map(({ uuid }) => avant.find((a) => a.uuid === uuid).donnees));

    // Supprimer la sélection, puis annuler.
    await tour(doigts, lasso);
    await page.click('#reglages button:text-is("Supprimer")');
    expect(await miennes(page)).toEqual([]);
    await expect(page.locator("#reglages")).toContainText("Entourez"); // la phrase d'aide de l'outil
    await page.click("#bouton-annuler");
    expect(await miennes(page)).toHaveLength(2);

    // Toucher à côté désélectionne ; un cadre qui sort de la page s'arrête à son bord.
    await tour(doigts, lasso);
    await page.touchscreen.tap(600, 700);
    await expect(page.locator("#reglages")).toContainText("Entourez");
    await tour(doigts, lasso);
    await doigts.poser(1, prise);
    await doigts.glisser({ 1: [prise[0], 5] });
    await doigts.lever(1);
    for (const { donnees: d } of await miennes(page)) for (const [, y] of d.points || [[0, d.y]]) expect(y).toBeGreaterThanOrEqual(0);

    // Autour du trait de Sacha seulement : rien n'est pris, et c'est dit.
    const boite = await boiteAnnotation(page, donnees.annotations_autre.trait);
    await tour(doigts, [boite[0] - 12, boite[1] - 12, boite[2] + 12, boite[3] + 12]);
    await expect(page.locator("#annonce")).toHaveText("Cette annotation est celle de Sacha : vous ne pouvez déplacer ou supprimer que les vôtres.");
    await expect(page.locator("#reglages")).toContainText("Entourez");
  });

  test("lien de saut : tracé, réglé dans la palette, suivi, modifié, supprimé", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page, "lien");
    const doigts = await main(page);
    let v = await vue(page);
    // Trop petit pour un doigt : refusé, sans rien ouvrir.
    await tracer(doigts, [[300, 440], [318, 460]]);
    await expect(page.locator("#annonce")).toHaveText("Rectangle trop petit pour être touché au doigt : tracez-le plus grand.");
    await expect(page.locator(".formulaire-lien")).toHaveCount(0);
    await tracer(doigts, [[300, 440], [420, 490]]);
    await expect(page.locator(".formulaire-lien")).toContainText("Lien de saut");
    await expect(page.locator("#lien-page")).toHaveValue("1"); // depuis la première page : la suivante
    await vue(page);
    await paletteSansFaute(page);
    await page.selectOption("#lien-page", "2");
    await page.click('#reglages button:text-is("Au milieu")');
    await page.fill("#lien-libelle", " Coda ");
    await capture(page, testInfo, "annot-lien-debout");
    expect(await miennes(page)).toEqual([]);
    await page.click('#reglages button:text-is("Créer le lien")');
    const [lien] = await miennes(page);
    expect(lien).toMatchObject({ page: 0, type: "lien", donnees: { cible_page: 2, cible_y: 0.35, libelle: "Coda" } });
    const [x, y] = surLaPage(v, [300, 440]);
    expect(lien.donnees.x).toBeCloseTo(x, 4);
    expect(lien.donnees.y).toBeCloseTo(y, 4);
    expect(lien.donnees.largeur).toBeCloseTo(120 / v.page[2], 4);
    expect(lien.donnees.hauteur).toBeCloseTo(50 / v.page[3], 4);

    // Palette fermée, il mène à la page 3 ; « Retour » ramène.
    await page.click("#bouton-terminer");
    await vue(page);
    let boite = await boiteAnnotation(page, lien.uuid);
    let precedent = await rendu(page);
    await page.touchscreen.tap(...milieu(boite));
    await attendreRendu(page, precedent);
    expect((await etat(page)).position).toBe("2");
    precedent = await rendu(page);
    await page.click("#bouton-retour");
    await attendreRendu(page, precedent);

    // Le toucher avec l'outil « Lien » le rouvre : libellé et page changent, le reste non.
    await ouvrirPalette(page, "lien");
    boite = await boiteAnnotation(page, lien.uuid);
    await page.touchscreen.tap(...milieu(boite));
    await expect(page.locator(".formulaire-lien")).toContainText("Modifier le lien");
    await expect(page.locator("#lien-page")).toHaveValue("2");
    await expect(page.locator("#lien-libelle")).toHaveValue("Coda");
    await expect(page.locator('#reglages button:text-is("Au milieu")')).toHaveAttribute("aria-pressed", "true");
    await page.selectOption("#lien-page", "1");
    await page.fill("#lien-libelle", "D.S.");
    await page.click('#reglages button:text-is("Enregistrer")');
    let [modifie] = await miennes(page);
    expect(modifie.uuid).toBe(lien.uuid);
    expect(modifie.donnees).toEqual({ ...lien.donnees, cible_page: 1, libelle: "D.S." });

    // Supprimé depuis le formulaire, puis annulé ; le lien de Sacha ne s'ouvre pas.
    await page.touchscreen.tap(...milieu(await boiteAnnotation(page, lien.uuid)));
    await page.click('#reglages button:text-is("Supprimer le lien")');
    expect(await miennes(page)).toEqual([]);
    await page.click("#bouton-annuler");
    [modifie] = await miennes(page);
    expect(modifie.donnees).toEqual({ ...lien.donnees, cible_page: 1, libelle: "D.S." });
    await page.touchscreen.tap(...milieu(await boiteAnnotation(page, donnees.annotations_autre.lien)));
    await expect(page.locator("#annonce")).toHaveText("Cette annotation est celle de Sacha : vous ne pouvez modifier que les vôtres.");
    await expect(page.locator(".formulaire-lien")).toHaveCount(0);

    // Fermer le formulaire sans rien créer : le rectangle disparaît.
    await tracer(doigts, [[300, 560], [420, 610]]);
    await page.click('#reglages button:text-is("Fermer")');
    await expect(page.locator(".formulaire-lien")).toHaveCount(0);
    expect(await miennes(page)).toHaveLength(1);
  });

  test("texte : couleur et taille choisies, toucher un de ses textes le modifie, le vider le supprime", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page, "texte");
    await page.click('.couleur[title="Rouge"]');
    await page.click('#reglages [title="Grand"]');
    await page.touchscreen.tap(300, 470);
    const zone = page.locator(".saisie-texte");
    await expect(zone).toBeFocused();
    await zone.fill("rall. molto");
    await zone.press("Enter");
    const [texte] = await miennes(page);
    expect(texte).toMatchObject({ type: "texte", donnees: { texte: "rall. molto", taille: 0.035, couleur: "#9B2C2C" } });
    const boite = await boiteAnnotation(page, texte.uuid);
    expect(Math.abs(boite[0] - 300)).toBeLessThan(1);
    expect(Math.abs(milieu(boite)[1] - 470)).toBeLessThan(1); // la ligne est centrée sur le doigt
    expect((await encre(page, ROUGE))[2]).toBeGreaterThan(boite[2] - 6); // la boîte suit la vraie longueur du texte

    // D'autres réglages ne changent pas un texte déjà écrit : on n'en change que les mots.
    await page.click('.couleur[title="Bleu"]');
    await page.touchscreen.tap(boite[2] - 6, milieu(boite)[1]);
    await expect(zone).toHaveValue("rall. molto");
    await capture(page, testInfo, "annot-texte-debout");
    await zone.fill("rall. poco");
    await page.click('button[data-outil="texte"]'); // toucher ailleurs enregistre
    const [modifie] = await miennes(page);
    expect(modifie.uuid).toBe(texte.uuid);
    expect(modifie.donnees).toEqual({ ...texte.donnees, texte: "rall. poco" });
    await page.click("#bouton-annuler");
    expect((await miennes(page))[0].donnees).toEqual(texte.donnees);
    await page.touchscreen.tap(...milieu(boite));
    await zone.fill("");
    await zone.press("Enter");
    expect(await miennes(page)).toEqual([]);

    // Sur un texte de Sacha : on en écrit un nouveau, le sien ne bouge pas et rien ne dit non (comme dans l'appli).
    const deSacha = async () => (await annotationsServeur(page)).find((a) => a.uuid === donnees.annotations_autre.texte);
    const avant = await deSacha();
    await page.touchscreen.tap(...milieu(await boiteAnnotation(page, avant.uuid)));
    await expect(zone).toHaveValue("");
    expect(await page.locator("#annonce").isVisible()).toBe(false);
    await zone.fill("poco");
    await zone.press("Enter");
    expect((await miennes(page)).map((a) => a.donnees.texte)).toEqual(["poco"]);
    expect(await deSacha()).toEqual(avant);
  });

  test("page tournée d'un quart de tour, puis agrandie : tout tombe sous le doigt", async ({ page }, testInfo) => {
    await ouvrirPartie(page, donnees.partie_mixte);
    for (let i = 0; i < 2; i += 1) await touche(page, "PageDown");
    expect((await etat(page)).pages).toBe("2"); // la page enregistrée couchée, affichée tournée de 90°
    await ouvrirPalette(page, "symbole");
    await page.click('#symboles [title="Fortissimo"]');
    await page.click('.couleur[title="Rouge"]');
    const doigts = await main(page);
    for (const agrandie of [false, true]) {
      if (agrandie) {
        await doigts.pincer([[330, 400], [430, 400]], [[280, 400], [480, 400]]);
        expect((await vue(page)).z).toBeGreaterThan(1.5);
      }
      const place = agrandie ? [420, 300] : [300, 330];
      await page.click('button[data-outil="symbole"]');
      const deja = (await miennes(page, donnees.partie_mixte)).length;
      expect(deja).toBe(0);
      await page.touchscreen.tap(...place);
      const [symbole] = await miennes(page, donnees.partie_mixte);
      expect(symbole.page).toBe(2);
      let dessin = await encre(page, ROUGE);
      for (const axe of [0, 1]) expect(Math.abs(milieu(dessin)[axe] - place[axe])).toBeLessThan(agrandie ? 8 : 5);

      // Entouré, puis déplacé : le dessin fait exactement le chemin du doigt.
      await page.click('button[data-outil="selection"]');
      await tour(doigts, [place[0] - 60, place[1] - 60, place[0] + 60, place[1] + 60]);
      await expect(page.locator("#reglages")).toContainText("1 annotation sélectionnée");
      await doigts.poser(1, place);
      await doigts.glisser({ 1: [place[0] + 70, place[1] + 45] });
      await doigts.lever(1);
      const arrive = await encre(page, ROUGE);
      expect(arrive[0] - dessin[0]).toBeCloseTo(70, -0.5);
      expect(arrive[1] - dessin[1]).toBeCloseTo(45, -0.5);

      // Un lien occupe le rectangle tracé.
      await page.click('button[data-outil="lien"]');
      await tracer(doigts, [[place[0] - 40, place[1] + 70], [place[0] + 90, place[1] + 130]]);
      await page.click('#reglages button:text-is("Créer le lien")');
      const lien = (await miennes(page, donnees.partie_mixte)).find((a) => a.type === "lien");
      const boite = await boiteAnnotation(page, lien.uuid);
      [place[0] - 40, place[1] + 70, place[0] + 90, place[1] + 130].forEach((bord, i) => expect(Math.abs(boite[i] - bord)).toBeLessThan(1));
      await capture(page, testInfo, agrandie ? "annot-tournee-agrandie" : "annot-tournee");

      // Un seul passage de gomme emporte les deux.
      await page.click('button[data-outil="gomme"]');
      dessin = milieu(arrive);
      await tracer(doigts, [dessin, [place[0] + 60, place[1] + 100]], 3);
      expect(await miennes(page, donnees.partie_mixte)).toEqual([]);
    }
  });

  test("deux doigts agrandissent avec tous les outils, sans rien écrire ni ouvrir", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigts = await main(page);
    const rien = async (outil) => {
      expect(await aLEcran(page), outil).toEqual([]);
      await expect(page.locator(".saisie-texte, .formulaire-lien"), outil).toHaveCount(0);
      await expect(page.locator("#bouton-annuler"), outil).toBeDisabled();
      expect(await pixelsDeCouleur(page, "#calque-encre", [0, 0, 0], 800), outil).toBe(0);
    };
    for (const outil of OUTILS) {
      await page.click(`button[data-outil="${outil}"]`);
      await doigts.pincer([[350, 500], [450, 500]], [[290, 500], [510, 500]]);
      expect((await vue(page)).z, outil).toBeGreaterThan(1.7);
      await rien(outil);
      // Le premier doigt a déjà bougé quand le second se pose : le geste commencé s'oublie.
      await doigts.poser(1, [350, 450]);
      await doigts.glisser({ 1: [355, 454] }, 2);
      await doigts.poser(2, [520, 600]);
      await doigts.glisser({ 1: [320, 430], 2: [560, 640] });
      await doigts.lever(2);
      await doigts.lever(1);
      await rien(outil);
      await page.click("#pastille-zoom");
      await vue(page);
    }
    // Lasso, rectangle : même commencé pour de bon, il s'oublie quand un second doigt arrive.
    for (const outil of ["selection", "lien"]) {
      await page.click(`button[data-outil="${outil}"]`);
      await doigts.poser(1, [300, 450]);
      await doigts.glisser({ 1: [420, 560] });
      expect(await pixelsDeCouleur(page, "#calque-encre", [31, 58, 95], 60), outil).toBeGreaterThan(20);
      await doigts.poser(2, [560, 640]);
      await doigts.glisser({ 1: [360, 500], 2: [640, 720] });
      await doigts.lever(1);
      await doigts.lever(2);
      expect((await vue(page)).z, outil).toBeGreaterThan(1.2);
      await rien(outil);
      await page.click("#pastille-zoom");
      await vue(page);
    }
    expect(await miennes(page)).toEqual([]);
  });

  test("réseau capricieux : créer, déplacer, annuler s'affichent tout de suite, survivent au rechargement et partent dans l'ordre", async ({ page }) => {
    await couperEnvois(page);
    await ouvrirPartie(page);
    await ouvrirPalette(page, "symbole");
    await page.touchscreen.tap(300, 452);
    await page.touchscreen.tap(450, 452);
    await page.click('button[data-outil="selection"]');
    const doigts = await main(page);
    const [premier, second] = await aLEcran(page);
    const place = await autour(page, [premier.uuid]);
    await tour(doigts, place);
    await doigts.poser(1, milieu(place));
    await doigts.glisser({ 1: [milieu(place)[0], milieu(place)[1] + 110] });
    await doigts.lever(1);
    const voulu = await aLEcran(page);
    expect(voulu.find((a) => a.uuid === premier.uuid).donnees.y).toBeGreaterThan(premier.donnees.y + 0.1);
    await tour(doigts, await autour(page, [second.uuid]));
    await page.click('#reglages button:text-is("Supprimer")');
    const reste = voulu.filter((a) => a.uuid === premier.uuid);
    expect(await aLEcran(page)).toEqual(reste);

    // Rien n'est parti : après rechargement, l'écran montre la même chose, relue de la file.
    await attendreFile(page, 4);
    await rechargerPartie(page);
    await expect.poll(() => aLEcran(page)).toEqual(reste);
    await page.unroute(SYNCHRO);
    const surLeServeur = await miennes(page);
    expect(surLeServeur.map(({ uuid, type, donnees: d }) => ({ uuid, type, donnees: d }))).toEqual(reste);
    await expect.poll(() => aLEcran(page)).toEqual(reste);
    // Personne d'autre n'y a touché : l'historique du site ne parle d'aucun conflit.
    await page.goto("/historique/");
    await expect(page.locator("main")).not.toContainText("Conflit de synchronisation");
  });

  test("envoyée par une autre page du site : le lecteur reste d'accord avec le serveur et n'écrase pas la tablette", async ({ page }) => {
    await couperEnvois(page);
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigts = await main(page);
    for (const y of [440, 520, 600]) await tracer(doigts, [[250, y], [400, y + 20]]);
    await attendreFile(page, 3);
    await revenir(page);
    const autre = await page.context().newPage();
    await autre.goto("/bibliotheque/"); // elle envoie ce qui attend dans la file commune
    await attendreFile(page, 0);
    await expect(page.locator("#etat-envoi")).toBeHidden({ timeout: 3000 }); // dit aussitôt, sans attendre le prochain essai
    await autre.close();
    await page.unroute(SYNCHRO);
    const [un, deux, trois] = await memesQueLeServeur(page);

    // Gommée ici : partie de la version que l'autre page a fait enregistrer, ce n'est pas un conflit.
    await page.click('button[data-outil="gomme"]');
    await tracer(doigts, [[325, 590], [325, 625]]);
    expect(await memesQueLeServeur(page)).toEqual([un, deux]);

    // Déplacée ici : elle reste où on l'a posée, puis gommée, elle ne revient pas.
    await page.click('button[data-outil="selection"]');
    const glisserVers = async (uuid, dy) => {
      const place = await autour(page, [uuid]);
      await tour(doigts, place);
      await doigts.poser(1, milieu(place));
      await doigts.glisser({ 1: [milieu(place)[0], milieu(place)[1] + dy] });
      await doigts.lever(1);
    };
    await glisserVers(deux.uuid, 150);
    const deplacee = (await memesQueLeServeur(page)).find((a) => a.uuid === deux.uuid);
    expect(deplacee.donnees.points[0][1]).toBeGreaterThan(deux.donnees.points[0][1] + 0.1);
    await page.click('button[data-outil="gomme"]');
    await tracer(doigts, [[325, 660], [325, 700]]);
    expect(await memesQueLeServeur(page)).toEqual([un]);
    await revenir(page);
    await page.waitForTimeout(300);
    expect(await memesQueLeServeur(page)).toEqual([un]);

    // La tablette la déplace et la passe en rouge : c'est ce dessin-là que le lecteur montre et déplace.
    const [{ revision }] = await miennes(page);
    const rouge = { ...un.donnees, couleur: "#9B2C2C", points: un.donnees.points.map(([x, y, p]) => [x, y + 0.2, p]) };
    await ecrireAilleurs(page, [{ uuid: un.uuid, base_revision: revision, donnees: { donnees: rouge }, base: { donnees: un.donnees } }]);
    await revenir(page);
    expect(await memesQueLeServeur(page)).toEqual([{ ...un, donnees: rouge }]);
    await page.click('button[data-outil="selection"]');
    await glisserVers(un.uuid, 20);
    const [fin] = await memesQueLeServeur(page);
    expect(fin.donnees.couleur).toBe("#9B2C2C");
    expect(fin.donnees.points[0][1]).toBeGreaterThan(rouge.points[0][1]);
    expect(trois.uuid).not.toBe(un.uuid);
    await page.goto("/historique/");
    await expect(page.locator("main")).not.toContainText("Conflit de synchronisation");
  });

  test("lecture partie avant un geste ou un envoi, arrivée après : rien ne disparaît de l'écran", async ({ page }) => {
    await page.addInitScript(() => delete window.BroadcastChannel); // vieux Safari : les pages du site ne se parlent pas
    await couperEnvois(page);
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigts = await main(page);
    // Le serveur répond à la lecture, mais sa réponse n'arrive que quand l'essai la laisse passer.
    const lectures = [];
    const retenir = async () => {
      await page.route("**/lecteur/api/annotations*", async (route) => lectures.push({ route, response: await route.fetch() }), { times: 1 });
      await revenir(page);
      await expect.poll(() => lectures.length).toBe(1);
      return async () => {
        const { route, response } = lectures.pop();
        await route.fulfill({ response });
        await page.waitForTimeout(400);
      };
    };
    // 1. Un trait dessiné entre-temps, que le navigateur n'a pas encore fini de ranger.
    let lacher = await retenir();
    await page.evaluate(() => {
      const { file } = window.lecteurPartitions;
      const ranger = file.ajouter;
      file.ajouter = async (enregistrement) => {
        await new Promise((suite) => setTimeout(suite, 1500));
        file.ajouter = ranger;
        await file.ajouter(enregistrement);
      };
    });
    await tracer(doigts, [[250, 440], [400, 460]]);
    await lacher();
    expect(await aLEcran(page)).toHaveLength(1);
    await attendreFile(page, 1);
    expect(await aLEcran(page)).toHaveLength(1);
    // 2. Il part par une autre page du site pendant une lecture qui ne le connaît pas.
    lacher = await retenir();
    const autre = await page.context().newPage();
    await autre.goto("/bibliotheque/");
    await attendreFile(page, 0);
    await autre.close();
    await lacher();
    expect(await memesQueLeServeur(page)).toHaveLength(1);
  });

  test("créée puis déplacée avant tout envoi : ni geste perdu, ni faux message, quand le serveur flanche", async ({ page }) => {
    const annonces = [];
    await page.exposeFunction("noterAnnonce", (texte) => annonces.push(texte));
    for (const panne of ["refus passager", "réponse perdue"]) {
      await couperEnvois(page);
      await ouvrirPartie(page);
      await page.evaluate(() => new MutationObserver(() => window.noterAnnonce(document.querySelector("#annonce").textContent)).observe(document.querySelector("#annonce"), { childList: true }));
      await ouvrirPalette(page, "symbole");
      const doigts = await main(page);
      await page.touchscreen.tap(300, 452);
      await page.click('button[data-outil="selection"]');
      const place = await autour(page, [(await aLEcran(page))[0].uuid]);
      await tour(doigts, place);
      await doigts.poser(1, milieu(place));
      await doigts.glisser({ 1: [milieu(place)[0], milieu(place)[1] + 110] });
      await doigts.lever(1);
      const voulu = await aLEcran(page);
      await attendreFile(page, 2);
      await page.unroute(SYNCHRO);
      // Le premier envoi se passe mal, les suivants bien.
      await page.route(SYNCHRO, async (route) => {
        if (panne === "réponse perdue") {
          await route.fetch();
          await route.abort("connectionreset");
          return;
        }
        const { horloge_envoi, changements } = route.request().postDataJSON();
        const [creation, ...suite] = changements;
        const reponse = await route.fetch({ postData: { horloge_envoi, changements: suite } });
        const refus = { uuid: creation.uuid, id_changement: creation.id_changement, statut: "refuse", erreur: "erreur_serveur", message: "" };
        await route.fulfill({ json: { resultats: [refus, ...((await reponse.json()).resultats || [])] } });
      }, { times: 1 });
      await page.evaluate(() => window.lecteurPartitions.envoyer());
      if (panne === "refus passager") await page.evaluate(() => window.lecteurPartitions.envoyer()); // sans attendre 30 s
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      expect(await memesQueLeServeur(page), panne).toEqual(voulu);
      expect(annonces, panne).toEqual([]);
      await effacerMesAnnotations(page);
    }
  });

  test("morceau suivant à la pédale au milieu d'un geste : il se termine sur le sien, sans toucher à l'autre", async ({ page }) => {
    await ouvrirSetlist(page, donnees.setlist_longue);
    await touche(page, "Home");
    const parties = await page.evaluate(() => window.lecteurPartitions.etat.setlist.morceaux.slice(0, 2).map((m) => m.partie));
    try {
      await ouvrirPalette(page);
      const doigts = await main(page);
      const trait = [[250, 440], [400, 460]];
      await touche(page, "n");
      await tracer(doigts, trait);
      await touche(page, "PageUp"); // dernière page du premier morceau
      await tracer(doigts, trait);
      const [premiere, seconde] = [await miennes(page, parties[0]), await miennes(page, parties[1])];
      expect([premiere.length, seconde.length]).toEqual([1, 1]);

      await page.click('button[data-outil="gomme"]');
      await doigts.poser(1, [325, 410]);
      await doigts.glisser({ 1: [325, 480] });
      await touche(page, "PageDown");
      await doigts.glisser({ 1: [325, 410] });
      await doigts.lever(1);
      expect(await miennes(page, parties[0])).toEqual([]);
      expect(await miennes(page, parties[1])).toEqual(seconde);
      await expect(page.locator("#bouton-annuler")).toBeDisabled(); // l'historique est celui du morceau affiché

      // Le stylo : ce qui est écrit avant de tourner reste dans le premier morceau, le reste ne s'y ajoute pas.
      await page.click('button[data-outil="stylo"]');
      await touche(page, "PageUp");
      await doigts.poser(1, [250, 440]);
      await doigts.glisser({ 1: [330, 440] });
      await touche(page, "PageDown");
      await doigts.glisser({ 1: [500, 700] });
      await doigts.lever(1);
      const [ecrit, ...reste] = await miennes(page, parties[0]);
      expect(reste).toEqual([]);
      expect(ecrit.page).toBe(premiere[0].page);
      expect(Math.max(...ecrit.donnees.points.map(([, y]) => y))).toBeLessThan(Math.max(...premiere[0].donnees.points.map(([, y]) => y)));
      expect(await miennes(page, parties[1])).toEqual(seconde);
      await expect(page.locator("#bouton-annuler")).toBeDisabled();
    } finally {
      for (const partie of parties) await effacerMesAnnotations(page, partie);
    }
  });

  const MINI = { width: 744, height: 1133 };
  // « lettres larges » : la police du système change d'un appareil à l'autre, la palette doit garder de la marge.
  for (const [nom, ecran, larges] of [["debout", DEBOUT], ["couche", COUCHE], ["mini", MINI], ["telephone", { width: 390, height: 844 }], ["couche, lettres larges", COUCHE, true], ["mini, lettres larges", MINI, true]]) {
    test(`palette, ${nom} : cibles de 44 px, rien n'est caché, même hauteur d'un outil à l'autre`, async ({ page }, testInfo) => {
      await page.setViewportSize(ecran);
      await ouvrirPartie(page);
      if (larges) await page.addStyleTag({ content: ".palette { letter-spacing: 0.06em; }" });
      await ouvrirPalette(page);
      const hauteurs = {};
      for (const position of ["choisie", "deplacee"]) {
        if (position === "deplacee") {
          await page.click("#bouton-options");
          await vue(page);
          if (nom !== "telephone") await paletteSansFaute(page, { quoi: "options" });
          await capture(page, testInfo, `annot-options-${nom}`);
          await page.click("#bouton-palette");
          await page.click("#bouton-options");
        }
        for (const outil of OUTILS) {
          await page.click(`button[data-outil="${outil}"]`);
          await vue(page);
          // Au téléphone, les rangées glissent de côté : des boutons sont hors de vue, à un glisser.
          await paletteSansFaute(page, { quoi: `${outil}, ${position}`, garder: (f) => nom !== "telephone" || /palette/.test(f) });
          const { hauteur } = await verifierPalette(page);
          (hauteurs[position] ||= {})[outil] = Math.round(hauteur);
          if (position === "choisie") await capture(page, testInfo, `annot-palette-${nom}-${outil}`);
        }
        const { symbole, ...autres } = hauteurs[position];
        expect(new Set(Object.values(autres)).size, JSON.stringify(hauteurs)).toBe(1);
        if (nom === "telephone" && position === "deplacee") continue; // en haut, à côté du bouton du menu : plus étroite
        // La partition garde l'essentiel de l'écran.
        expect(symbole).toBeLessThan(ecran.height * (nom === "telephone" ? 0.32 : 0.25));
        expect(autres.stylo).toBeLessThan(ecran.height * (nom === "telephone" ? 0.24 : 0.16));
      }
    });
  }
});

test.describe("ordinateur", () => {
  test("clavier : Ctrl+Z, Maj+Ctrl+Z, Suppr et Échap", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page, "symbole");
    await page.mouse.click(560, 520);
    expect(await miennes(page)).toHaveLength(1);
    await page.keyboard.press("Control+z");
    expect(await miennes(page)).toEqual([]);
    await page.keyboard.press("Control+Shift+Z");
    expect(await miennes(page)).toHaveLength(1);
    await page.keyboard.press("Control+z");
    await page.keyboard.press("Control+y");
    expect(await miennes(page)).toHaveLength(1);

    await page.click('button[data-outil="selection"]');
    const entourer = async () => {
      await page.mouse.move(520, 480);
      await page.mouse.down();
      for (const [x, y] of [[600, 480], [600, 560], [520, 560], [522, 484]]) await page.mouse.move(x, y, { steps: 6 });
      await page.mouse.up();
      await expect(page.locator("#reglages")).toContainText("1 annotation sélectionnée");
    };
    await entourer();
    await capture(page, testInfo, "annot-ordinateur");
    await page.keyboard.press("Escape"); // d'abord la sélection…
    await expect(page.locator("#reglages")).not.toContainText("sélectionnée");
    await expect(page.locator("#palette")).toBeVisible();
    await entourer();
    await page.keyboard.press("Delete");
    expect(await miennes(page)).toEqual([]);
    await page.click('button[data-outil="lien"]');
    await page.mouse.move(520, 480);
    await page.mouse.down();
    await page.mouse.move(640, 560, { steps: 6 });
    await page.mouse.up();
    await expect(page.locator(".formulaire-lien")).toBeVisible();
    await page.locator("#lien-libelle").press("Escape"); // … puis le formulaire…
    await expect(page.locator(".formulaire-lien")).toHaveCount(0);
    await page.keyboard.press("Escape"); // … puis la palette.
    await expect(page.locator("#palette")).toBeHidden();
    expect(await miennes(page)).toEqual([]);
  });
});
