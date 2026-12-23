// Agrandir la partition dans le lecteur web (architecture §8.4) : vrais gestes à deux doigts (événements
// tactiles envoyés par le protocole de Chromium) sur un iPad émulé, puis Ctrl + molette sur ordinateur.
const { test, expect, devices } = require("@playwright/test");
const { annotationsServeur, attendreRendu, boiteAnnotation, capture, choisirDansMenu, connecter, donnees, etat, ouvrirPartie, ouvrirSetlist, pixelsDeCouleur, rendu, touche } = require("./lecteur-outils");

const { viewport, userAgent } = devices["iPad Pro 11"]; // 834 × 1194, tenu droit
const [LARGEUR, HAUTEUR] = [viewport.width, viewport.height];

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.clear());
  await connecter(page);
});

/** Des doigts sur l'écran : poser, glisser et lever, chacun à son tour, comme une main. */
async function main(page) {
  const cdp = await page.context().newCDPSession(page);
  const poses = new Map();
  const envoyer = (type, points = poses) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: Array.from(points, ([id, [x, y]]) => ({ id, x, y, radiusX: 6, radiusY: 6, force: 1 })) });
  return {
    async poser(id, point) {
      poses.set(id, point);
      await envoyer("touchStart");
    },
    /** Fait glisser des doigts ensemble, en n pas : {id: [x, y], …}. */
    async glisser(cibles, n = 8) {
      const departs = new Map(poses);
      for (let i = 1; i <= n; i += 1) {
        for (const [cle, [x, y]] of Object.entries(cibles)) {
          const [x0, y0] = departs.get(Number(cle));
          poses.set(Number(cle), [x0 + ((x - x0) * i) / n, y0 + ((y - y0) * i) / n]);
        }
        await envoyer("touchMove");
        await page.waitForTimeout(12);
      }
    },
    async lever(id) {
      await envoyer("touchEnd", [[id, poses.get(id)]]); // celui-là seulement
      poses.delete(id);
    },
    async pincer([a, b], [c, d]) {
      await this.poser(1, a);
      await page.waitForTimeout(40);
      await this.poser(2, b);
      await this.glisser({ 1: c, 2: d });
      await this.lever(1);
      await this.lever(2);
    },
  };
}

/** Un trait de l'Apple Pencil : posé, glissé puis levé. */
function stylet(page, points) {
  return page.evaluate((places) => {
    const scene = document.querySelector("#scene");
    const envoyer = (type, [clientX, clientY]) =>
      scene.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 41, pointerType: "pen", isPrimary: true, pressure: 0.6, clientX, clientY }));
    envoyer("pointerdown", places[0]);
    for (const place of places) envoyer("pointermove", place);
    envoyer("pointerup", places[places.length - 1]);
  }, points);
}

/** Attend l'image nette (ou la page entière), puis donne le zoom et ce qui est affiché. */
async function vue(page) {
  await page.waitForFunction(() => document.body.dataset.net === "1");
  return page.evaluate(() => {
    const { zoom, affiches, e } = window.lecteurPartitions.etat;
    const { morceau } = affiches[0];
    const details = Array.from(document.querySelectorAll("#nettete canvas"));
    return {
      z: zoom.z,
      x: zoom.x + 0, // « + 0 » : pas de -0
      y: zoom.y + 0,
      gauche: morceau.decoupe[0],
      position: e.position,
      page: [morceau.page_x, morceau.page_y, morceau.page_largeur, morceau.page_hauteur],
      details: details.map((c) => [c.width, c.height]),
      pageWeb: window.visualViewport.scale,
    };
  });
}

/** Le zoom à l'instant même, sans attendre l'image nette (des doigts sont encore posés). */
async function etatZoom(page) {
  await page.evaluate(() => new Promise((resoudre) => requestAnimationFrame(() => requestAnimationFrame(resoudre))));
  return page.evaluate(() => {
    const { zoom, e } = window.lecteurPartitions.etat;
    return { ...zoom, position: e.position };
  });
}

/** Part de gris flous (ni papier ni encre) : dans le détail net, et dans la page entière étirée dessous. */
function flous(page) {
  return page.evaluate(() => {
    const [net] = document.querySelectorAll("#nettete canvas");
    const entiere = document.querySelector(".couche-pages canvas");
    const cadre = net.getBoundingClientRect();
    const dessous = entiere.getBoundingClientRect();
    const mesurer = (source, x, y, k) => {
      const copie = document.createElement("canvas");
      [copie.width, copie.height] = [net.width, net.height];
      const contexte = copie.getContext("2d");
      contexte.fillStyle = "white";
      contexte.fillRect(0, 0, copie.width, copie.height);
      contexte.drawImage(source, x, y, source.width * k, source.height * k);
      const { data } = contexte.getImageData(0, 0, copie.width, copie.height);
      let [gris, noirs] = [0, 0];
      for (let i = 0; i < data.length; i += 4) {
        if (data[i] < 40) noirs += 1;
        else if (data[i] < 215) gris += 1;
      }
      return gris / noirs;
    };
    const densite = net.width / cadre.width;
    return {
      net: mesurer(net, 0, 0, 1),
      etiree: mesurer(entiere, (dessous.x - cadre.x) * densite, (dessous.y - cadre.y) * densite, (dessous.width * densite) / entiere.width),
    };
  });
}

/** Point de l'écran -> (x, y) de la page vue à l'instant (page d'essai, sans rotation). */
const surLaPage = (v, [x, y]) => [(x - v.page[0]) / v.page[2], (y - v.page[1]) / v.page[3]];

test.describe("iPad", () => {
  test.use({ viewport, userAgent, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });

  test("lecture : pincer agrandit entre les doigts, un doigt déplace, toucher tourne la page", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await capture(page, testInfo, "zoom-page-entiere");
    const entiere = await page.screenshot();
    const depart = await vue(page);
    await expect(page.locator("#pastille-zoom")).toBeHidden();

    const doigts = await main(page);
    const sousLesDoigts = surLaPage(depart, [400, 400]);
    await doigts.pincer([[350, 400], [450, 400]], [[290, 430], [510, 430]]);
    const v = await vue(page);
    await capture(page, testInfo, "zoom-pincee");
    const mesure = await flous(page);
    expect(mesure.net).toBeLessThan(mesure.etiree * 0.7);
    expect(v.z).toBeGreaterThan(1.8);
    expect(v.z).toBeLessThan(2.4);
    expect(v.pageWeb).toBe(1);
    const apres = surLaPage(v, [400, 430]);
    expect(apres[0]).toBeCloseTo(sousLesDoigts[0], 1);
    expect(apres[1]).toBeCloseTo(sousLesDoigts[1], 1);
    // Nette, à la densité de l'écran, et jamais plus grande que lui.
    expect(v.details).toHaveLength(1);
    expect(v.details[0][0]).toBeGreaterThan(LARGEUR * 1.9);
    expect(v.details[0][0]).toBeLessThanOrEqual(LARGEUR * 2);
    expect(v.details[0][1]).toBeLessThanOrEqual(HAUTEUR * 2);
    await expect(page.locator("#pastille-zoom")).toHaveText(`${Math.round(v.z * 100)} % · Page entière`);

    // Un doigt qui glisse déplace la page, sans la tourner ni sortir du papier.
    await doigts.poser(1, [600, 700]);
    await doigts.glisser({ 1: [450, 600] });
    await capture(page, testInfo, "zoom-pendant-le-glisser"); // floue au bord, jamais blanche
    await doigts.lever(1);
    const glissee = await vue(page);
    expect(glissee.position).toBe(0);
    expect(glissee.z).toBe(v.z);
    expect(glissee.y).toBeLessThan(v.y - 80);
    expect(glissee.y).toBeGreaterThan(v.y - 101);
    await doigts.poser(1, [100, 200]);
    await doigts.glisser({ 1: [800, 1100] });
    await doigts.glisser({ 1: [820, 1180] });
    await doigts.lever(1);
    const coin = await vue(page);
    expect(coin.position).toBe(0);
    expect(coin.gauche).toBeCloseTo(0, 3); // le bord du papier est au bord de l'écran, jamais plus loin
    expect(coin.y).toBe(0);

    // Un toucher à droite tourne la page : même agrandissement, même place en largeur, en haut.
    const avant = await rendu(page);
    await page.touchscreen.tap(700, 700);
    await attendreRendu(page, avant);
    let tournee = await vue(page);
    expect(tournee.position).toBe(1);
    expect([tournee.z, tournee.y]).toEqual([v.z, 0]);
    expect(tournee.x).toBeCloseTo(coin.x, 3);
    await page.waitForTimeout(260);
    // La pédale aussi, et en revenant on arrive en haut.
    await page.keyboard.press("End"); // touche sans effet : le zoom ne bouge pas
    await doigts.poser(1, [600, 900]);
    await doigts.glisser({ 1: [600, 300] });
    await doigts.lever(1);
    expect((await vue(page)).y).toBeLessThan(-500);
    await touche(page, "PageUp");
    tournee = await vue(page);
    expect([tournee.position, tournee.z, tournee.y]).toEqual([0, v.z, 0]);

    // La pastille rend la page entière, au pixel près.
    await page.click("#pastille-zoom");
    expect(await vue(page)).toMatchObject({ z: 1, x: 0, y: 0, details: [] });
    await expect(page.locator("#pastille-zoom")).toBeHidden();
    expect((await page.screenshot()).equals(entiere)).toBe(true);
  });

  test("presque page entière : on y revient ; deux doigts seulement posés ne font rien ; jamais moins", async ({ page }) => {
    await ouvrirPartie(page);
    const doigts = await main(page);
    await doigts.pincer([[300, 500], [500, 500]], [[290, 500], [512, 500]]);
    expect(await vue(page)).toMatchObject({ z: 1, x: 0, y: 0, position: 0 });
    await doigts.pincer([[650, 500], [750, 500]], [[650, 500], [750, 500]]); // dans la zone « page suivante »
    expect(await vue(page)).toMatchObject({ z: 1, position: 0 });
    await doigts.pincer([[200, 500], [600, 500]], [[350, 500], [450, 500]]);
    expect(await vue(page)).toMatchObject({ z: 1, x: 0, y: 0, position: 0 });
    expect((await vue(page)).pageWeb).toBe(1);
  });

  /** Attend que tout soit parti au NAS, puis donne les annotations du serveur. */
  async function surLeServeur(page) {
    await page.waitForTimeout(500); // un trait parasite aurait le temps de partir
    await expect.poll(() => page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
    return annotationsServeur(page);
  }

  async function ouvrirPalette(page) {
    await page.touchscreen.tap(LARGEUR / 2, 20);
    const avant = await rendu(page);
    await page.click("#bouton-annoter");
    await attendreRendu(page, avant);
    await expect(page.locator("#case-doigt")).toBeChecked(); // aucun stylet vu : le doigt écrit
  }

  test("annoter au doigt : deux doigts agrandissent sans laisser de trait, un doigt écrit juste dessous", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const deja = (await surLeServeur(page)).length;
    const doigts = await main(page);

    // Pincer, même vite : le premier doigt a déjà glissé quand le second se pose. Les trois événements
    // partent à la suite, et la page, occupée 400 ms, ne les traite qu'après.
    const occupee = page.evaluate(() => {
      const debut = performance.now();
      while (performance.now() - debut < 400);
    });
    await Promise.all([occupee, doigts.poser(1, [350, 420]), doigts.glisser({ 1: [335, 420] }, 1), doigts.poser(2, [450, 420])]);
    await doigts.glisser({ 1: [270, 420], 2: [530, 420] });
    await doigts.lever(2);
    await doigts.glisser({ 1: [300, 500] }); // le doigt qui reste n'écrit pas
    await doigts.poser(2, [500, 500]); // reposé : il agrandit encore
    await doigts.glisser({ 1: [280, 480], 2: [520, 480] });
    await doigts.lever(1);
    await doigts.lever(2);
    // Deux doigts posés puis levés, sans bouger.
    await doigts.pincer([[300, 600], [500, 620]], [[300, 600], [500, 620]]);
    const v = await vue(page);
    expect(v.z).toBeGreaterThan(2);
    expect(await surLeServeur(page)).toHaveLength(deja);

    // Un doigt écrit ; un second qui se pose pendant le trait ne l'arrête pas et ne bouge rien.
    await doigts.poser(1, [200, 640]);
    await doigts.glisser({ 1: [400, 690] }, 12);
    await doigts.poser(2, [700, 300]);
    await doigts.glisser({ 1: [600, 640], 2: [650, 380] }, 12);
    await doigts.lever(1);
    await doigts.lever(2);
    expect(await vue(page)).toMatchObject({ z: v.z, x: v.x, y: v.y });
    await capture(page, testInfo, "zoom-trait-au-doigt");
    const traits = (await surLeServeur(page)).slice(deja);
    expect(traits).toHaveLength(1);
    const { donnees: trait } = traits[0].donnees;
    expect(trait.epaisseur).toBe(0.003); // fraction de la page : ne dépend pas de l'agrandissement
    const [debut, fin] = [trait.points[0], trait.points[trait.points.length - 1]];
    for (const [point, ecran] of [[debut, [200, 640]], [fin, [600, 640]]]) {
      // À un demi-pixel d'écran près, sous le doigt (le décalage de la scène est nul : palette en bas).
      const [x, y] = surLaPage(v, ecran);
      expect(Math.abs(point[0] - x) * v.page[2]).toBeLessThan(0.5);
      expect(Math.abs(point[1] - y) * v.page[3]).toBeLessThan(0.5);
    }

    // Pincer la palette n'agrandit ni la page web, ni la partition.
    const palette = await page.locator("#bouton-terminer").boundingBox();
    const [px, py] = [palette.x + palette.width / 2, palette.y + palette.height / 2];
    await doigts.pincer([[px - 40, py], [px + 40, py]], [[px - 200, py], [px + 200, py]]);
    expect(await vue(page)).toMatchObject({ z: v.z, x: v.x, y: v.y, pageWeb: 1 });
    expect(await surLeServeur(page)).toHaveLength(deja + 1);

    // Le même trait, relu en page entière.
    await page.click("#bouton-terminer");
    await page.click("#pastille-zoom");
    await vue(page);
    await capture(page, testInfo, "zoom-trait-page-entiere");

    // Gomme : pincer par-dessus l'annotation ne l'efface pas ; un toucher dessus, agrandi, oui.
    await ouvrirPalette(page);
    await page.click('[data-outil="gomme"]');
    let boite = await boiteAnnotation(page, traits[0].uuid);
    const milieu = [(boite[0] + boite[2]) / 2, boite[3]]; // le bas du « V » très ouvert : le trait y passe
    await doigts.pincer([milieu, [milieu[0] + 100, milieu[1]]], [[milieu[0] - 40, milieu[1]], [milieu[0] + 160, milieu[1]]]);
    expect(await surLeServeur(page)).toHaveLength(deja + 1);
    const agrandie = await vue(page);
    expect(agrandie.z).toBeGreaterThan(1.5);
    const estLa = async () => (await surLeServeur(page)).some((a) => a.uuid === traits[0].uuid);
    boite = await boiteAnnotation(page, traits[0].uuid);
    await page.touchscreen.tap((boite[0] + boite[2]) / 2, boite[3] + 40); // à côté : il reste
    expect(await estLa()).toBe(true);
    await page.touchscreen.tap((boite[0] + boite[2]) / 2, boite[3] - 4);
    await expect.poll(estLa).toBe(false);
  });

  test("main posée : un doigt immobile n'empêche pas d'écrire et ne laisse pas de point ; un point au doigt reste possible", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const deja = (await surLeServeur(page)).length;
    const doigts = await main(page);
    await doigts.poser(1, [40, 700]); // le pouce qui tient l'iPad
    await page.waitForTimeout(800);
    await doigts.poser(2, [300, 600]);
    await doigts.glisser({ 2: [500, 640] });
    await doigts.lever(2);
    await doigts.lever(1);
    expect(await vue(page)).toMatchObject({ z: 1, position: 0 });
    let nouvelles = (await surLeServeur(page)).slice(deja);
    expect(nouvelles).toHaveLength(1);
    expect(nouvelles[0].donnees.donnees.points.length).toBeGreaterThan(1);
    await page.touchscreen.tap(420, 520); // staccato
    await expect.poll(async () => (await surLeServeur(page)).length).toBe(deja + 2);
    nouvelles = (await surLeServeur(page)).slice(deja);
    expect(nouvelles[1].donnees.donnees.points).toHaveLength(1);

    // Un pouce qui bouge un peu de temps en temps reste une main posée.
    await doigts.poser(1, [40, 700]);
    for (const x of [44, 40, 44, 40]) {
      await page.waitForTimeout(750);
      await doigts.glisser({ 1: [x, 700] }, 1);
    }
    await doigts.lever(1);
    expect(await surLeServeur(page)).toHaveLength(deja + 2);
  });

  test("petit signe tracé lentement au doigt : il se voit pendant le geste, et il est gardé", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const deja = (await surLeServeur(page)).length;
    const doigts = await main(page);
    // Un rond de 9 pixels en plus d'une seconde : le doigt n'est jamais à plus de 10 pixels de son départ.
    await doigts.poser(1, [400, 500]);
    for (let i = 1; i <= 16; i += 1) {
      const angle = (i * Math.PI) / 8;
      await doigts.glisser({ 1: [404.5 - 4.5 * Math.cos(angle), 500 + 4.5 * Math.sin(angle)] }, 1);
      await page.waitForTimeout(60);
    }
    expect(await pixelsDeCouleur(page, "#calque-encre", [198, 40, 40])).toBeGreaterThan(20);
    await doigts.lever(1);
    const nouvelles = (await surLeServeur(page)).slice(deja);
    expect(nouvelles).toHaveLength(1);
    expect(nouvelles[0].donnees.donnees.points.length).toBeGreaterThan(5);
  });

  test("un doigt sur la partition, l'autre sur la palette ou la pastille : ils agrandissent, sans aucun trait", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const deja = (await surLeServeur(page)).length;
    const doigts = await main(page);
    const palette = await page.locator("#palette").boundingBox();
    const surPalette = [420, palette.y + 6];
    const surPage = [500, palette.y - 120];
    for (const [premier, second] of [[surPage, surPalette], [surPalette, surPage]]) {
      const ecarter = ([x, y]) => (y === surPage[1] ? [580, palette.y - 240] : [360, palette.y + 40]);
      await doigts.pincer([premier, second], [ecarter(premier), ecarter(second)]);
      expect((await vue(page)).z).toBeGreaterThan(1.5);
      await page.click("#pastille-zoom");
      expect((await vue(page)).z).toBe(1);
    }
    expect(await etat(page)).toMatchObject({ outil: "stylo" });

    await doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    const agrandie = await vue(page);
    const pastille = await page.locator("#pastille-zoom").boundingBox();
    const dessus = [pastille.x + pastille.width / 2, pastille.y + pastille.height / 2];
    await doigts.pincer([dessus, [dessus[0] - 80, dessus[1] + 200]], [[dessus[0] + 30, dessus[1]], [dessus[0] - 200, dessus[1] + 320]]);
    expect((await vue(page)).z).toBeGreaterThan(agrandie.z * 1.3);
    await capture(page, testInfo, "zoom-pincee-pastille");
    expect(await surLeServeur(page)).toHaveLength(deja);

    // Le pouce qui tient l'iPad, posé depuis longtemps sur la palette, n'empêche pas d'écrire.
    await doigts.poser(1, surPalette);
    await page.waitForTimeout(800);
    const v = await vue(page);
    await doigts.poser(2, [300, 600]);
    await doigts.glisser({ 2: [500, 640] });
    await doigts.lever(2);
    await doigts.lever(1);
    expect(await vue(page)).toMatchObject({ z: v.z, x: v.x, y: v.y });
    expect(await surLeServeur(page)).toHaveLength(deja + 1);
    // Et la palette répond toujours.
    await page.touchscreen.tap(...(await page.locator('[data-outil="surligneur"]').boundingBox().then((b) => [b.x + b.width / 2, b.y + b.height / 2])));
    expect(await etat(page)).toMatchObject({ outil: "surligneur" });
  });

  test("demi-page : pincer avec un doigt sur la ligne de coupure agrandit sans la déplacer ; un doigt seul la déplace", async ({ page }) => {
    await ouvrirPartie(page);
    await choisirDansMenu(page, "#choix-mode", "demi_page");
    await touche(page, "PageDown");
    const coupures = () => page.evaluate(() => JSON.stringify(Array.from(window.lecteurPartitions.etat.parties.values(), ({ pages }) => pages)));
    const avant = await coupures();
    const ligne = await page.locator("#coupure").boundingBox();
    const y = ligne.y + ligne.height / 2;
    const doigts = await main(page);
    await doigts.pincer([[400, y - 150], [400, y]], [[400, y - 250], [400, y + 60]]);
    expect((await vue(page)).z).toBeGreaterThan(1.5);
    expect(await coupures()).toBe(avant);
    await page.click("#pastille-zoom");
    await vue(page);
    expect((await page.locator("#coupure").boundingBox()).y).toBeCloseTo(ligne.y, 0);
    // Le pouce posé depuis longtemps sur la page n'empêche pas de la déplacer.
    await doigts.poser(1, [60, y + 300]);
    await page.waitForTimeout(800);
    await doigts.poser(2, [400, y]);
    await doigts.glisser({ 2: [400, y + 50] });
    await doigts.lever(2);
    await doigts.lever(1);
    expect((await vue(page)).z).toBe(1);
    expect(await coupures()).not.toBe(avant);
    await vue(page);
    await doigts.poser(2, [400, y + 50]); // remise à sa place pour les essais suivants
    await doigts.glisser({ 2: [400, y] });
    await doigts.lever(2);
    await surLeServeur(page);
    await touche(page, "Home");
  });

  test("pédale pendant qu'un doigt déplace la page : la page suivante reste en haut, le morceau suivant en page entière", async ({ page }) => {
    await ouvrirPartie(page);
    const doigts = await main(page);
    const agrandir = () => doigts.pincer([[400, 600], [500, 600]], [[350, 600], [550, 600]]);
    await agrandir();
    const { z } = await vue(page);
    await doigts.poser(1, [450, 1000]);
    await doigts.glisser({ 1: [450, 300] });
    await touche(page, "PageDown");
    await doigts.glisser({ 1: [450, 297] }, 2);
    let v = await etatZoom(page);
    expect(v.position).toBe(1);
    expect(v.y).toBeGreaterThan(-4);
    await doigts.glisser({ 1: [450, 197] }); // le même doigt continue de là
    v = await etatZoom(page);
    expect(v.y).toBeLessThan(-90);
    expect(v.y).toBeGreaterThan(-105);
    await doigts.lever(1);
    expect(await vue(page)).toMatchObject({ z, position: 1 });

    // Pareil pendant un pincement.
    await touche(page, "PageUp");
    await doigts.poser(1, [400, 900]);
    await doigts.poser(2, [500, 900]);
    await doigts.glisser({ 1: [400, 400], 2: [500, 400] });
    await touche(page, "PageDown");
    await doigts.glisser({ 1: [400, 397], 2: [500, 397] }, 2);
    v = await etatZoom(page);
    expect(v.position).toBe(1);
    expect(v.z).toBeCloseTo(z, 1);
    expect(v.y).toBeGreaterThan(-4);
    await doigts.lever(1);
    await doigts.lever(2);

    // Autre morceau : page entière, et le doigt resté posé n'y change rien.
    await ouvrirSetlist(page, donnees.setlist_longue);
    for (const nombre of [1, 2]) {
      await agrandir();
      const { element } = await etat(page);
      await doigts.poser(1, [450, 1000]);
      if (nombre === 2) await doigts.poser(2, [550, 1000]);
      await doigts.glisser(nombre === 1 ? { 1: [450, 800] } : { 1: [450, 800], 2: [580, 800] });
      await touche(page, "n");
      expect((await etat(page)).element).not.toBe(element);
      await doigts.glisser(nombre === 1 ? { 1: [450, 797] } : { 1: [440, 797], 2: [600, 797] }, 2);
      await doigts.glisser(nombre === 1 ? { 1: [350, 700] } : { 1: [350, 700], 2: [700, 700] });
      await doigts.lever(1);
      if (nombre === 2) await doigts.lever(2);
      expect(await vue(page)).toMatchObject({ z: 1, x: 0, y: 0, position: 0 });
    }
  });

  test("palette et texte, page agrandie : ce qu'on regarde garde sa place et sa taille, le texte se pose sous le doigt", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    const doigts = await main(page);
    await doigts.pincer([[350, 600], [450, 600]], [[300, 600], [500, 600]]);
    const avant = await vue(page);
    await ouvrirPalette(page);
    const ouverte = await vue(page);
    expect(ouverte.page[2]).toBeCloseTo(avant.page[2], 1); // même taille à l'écran
    // Le milieu de la scène montre toujours le même endroit de la page.
    const hauteur = await page.evaluate(() => document.querySelector("#scene").clientHeight);
    expect(hauteur).toBeLessThan(HAUTEUR);
    const centre = surLaPage(avant, [LARGEUR / 2, HAUTEUR / 2]);
    const nouveau = surLaPage(ouverte, [LARGEUR / 2, hauteur / 2]);
    expect(nouveau[0]).toBeCloseTo(centre[0], 3);
    expect(nouveau[1]).toBeCloseTo(centre[1], 3);

    await page.click('[data-outil="texte"]');
    const v = await vue(page);
    await page.touchscreen.tap(300, 480);
    await page.locator(".saisie-texte").fill("dolce");
    await capture(page, testInfo, "zoom-texte");
    await page.keyboard.press("Enter");
    const texte = (await surLeServeur(page)).find((a) => a.donnees.type === "texte" && a.donnees.donnees.texte === "dolce");
    const [x, y] = surLaPage(v, [300, 480]);
    expect(texte.donnees.donnees.x).toBeCloseTo(x, 4);
    expect(texte.donnees.donnees.y).toBeCloseTo(y, 4);
    expect(texte.donnees.donnees.taille).toBe(0.025);
    await page.click("#bouton-terminer");
    expect((await vue(page)).z).toBeCloseTo(avant.z, 3); // palette fermée : comme avant

    // iPad tourné : page entière.
    const precedent = await rendu(page);
    await page.setViewportSize({ width: HAUTEUR, height: LARGEUR });
    await attendreRendu(page, precedent);
    expect(await vue(page)).toMatchObject({ z: 1, x: 0, y: 0 });
  });

  test("lien touché dans la page agrandie : on arrive sur l'endroit visé, « Retour » remet ce qu'on lisait", async ({ page }) => {
    await ouvrirPartie(page);
    const doigts = await main(page);
    await doigts.pincer([[600, 1060], [700, 1060]], [[540, 1000], [760, 1000]]);
    const avant = await vue(page);
    const boite = await boiteAnnotation(page, donnees.annotations_autre.lien);
    let precedent = await rendu(page);
    await page.touchscreen.tap((boite[0] + boite[2]) / 2, (boite[1] + boite[3]) / 2);
    await attendreRendu(page, precedent);
    const arrivee = await vue(page);
    const cible = await page.evaluate((uuid) => {
      for (const info of window.lecteurPartitions.etat.parties.values()) if (info.annotations.has(uuid)) return info.annotations.get(uuid).donnees;
      return null;
    }, donnees.annotations_autre.lien);
    expect(arrivee.position).toBe(cible.cible_page);
    expect(arrivee.z).toBe(avant.z);
    const y = arrivee.page[1] + cible.cible_y * arrivee.page[3];
    expect(y).toBeGreaterThan(-1);
    expect(y).toBeLessThan(HAUTEUR);
    precedent = await rendu(page);
    await page.click("#bouton-retour");
    await attendreRendu(page, precedent);
    const retour = await vue(page);
    expect([retour.position, retour.z]).toEqual([avant.position, avant.z]);
    expect(retour.y).toBeCloseTo(avant.y, 3);

    // Da capo, touché au bas de la page 2 : on rejoue depuis la page 1, et la page 2 revient par le haut.
    await touche(page, "PageDown");
    expect(await vue(page)).toMatchObject({ position: 1, y: 0 });
    await doigts.poser(1, [450, 1000]);
    await doigts.glisser({ 1: [450, 300] });
    await doigts.lever(1);
    const bas = await vue(page);
    expect(bas.y).toBeLessThan(-600);
    const suivreDaCapo = async () => {
      precedent = await rendu(page);
      await page.evaluate(() => window.lecteurPartitions.commande({ type: "lien", depuis: 1, cible_page: 0, cible_y: 0 }));
      await attendreRendu(page, precedent);
      expect(await vue(page)).toMatchObject({ position: 0, z: avant.z, y: 0 });
    };
    await suivreDaCapo();
    await touche(page, "PageDown");
    expect(await vue(page)).toMatchObject({ position: 1, z: avant.z, y: 0 });
    // La pédale « précédente », elle, vaut « Retour » : ce qu'on regardait.
    await doigts.poser(1, [450, 1000]);
    await doigts.glisser({ 1: [450, 300] });
    await doigts.lever(1);
    await suivreDaCapo();
    await touche(page, "PageUp");
    const revenue = await vue(page);
    expect(revenue.position).toBe(1);
    expect(revenue.y).toBeCloseTo(bas.y, 3);
  });

  test("défilement agrandi : le doigt passe d'une page à l'autre, une pression avance de ce qu'on voit", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await choisirDansMenu(page, "#choix-mode", "defilement");
    const doigts = await main(page);
    await doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    /** Haut de l'écran, compté dans la colonne des pages (pixels de la page entière). */
    const haut = () =>
      page.evaluate(() => {
        const { e, zoom } = window.lecteurPartitions.etat;
        return e.decalage - zoom.y / zoom.z;
      });
    const { z } = await vue(page);
    expect(z).toBeGreaterThan(1.5);
    let precedent = await haut();
    await touche(page, "PageDown");
    expect(await haut()).toBeCloseTo(precedent + (0.9 * HAUTEUR) / z, 0);
    precedent = await haut();
    for (let i = 0; i < 2; i += 1) {
      await doigts.poser(1, [400, 1100]);
      await doigts.glisser({ 1: [400, 150] });
      await doigts.lever(1);
    }
    await vue(page);
    await capture(page, testInfo, "zoom-defilement");
    // La page suit le doigt, aux 10 pixels près qui font reconnaître un glisser.
    expect(Math.abs((await haut()) - precedent - (2 * 940) / z)).toBeLessThan(1);
    expect((await vue(page)).position).toBeGreaterThan(0);
    // Tout en bas : le bas de la dernière page est au bas de l'écran, ni plus loin ni caché.
    for (let i = 0; i < 9; i += 1) await touche(page, "PageDown");
    const fin = await page.evaluate(() => {
      const { e, zoom, setlist } = window.lecteurPartitions.etat;
      const c = setlist.contextes.get(e.element);
      return (c.hauts[c.hauts.length - 1] + c.hauteurs[c.hauteurs.length - 1] - e.decalage) * zoom.z + zoom.y;
    });
    expect(fin).toBeCloseTo(HAUTEUR, 0);
    expect((await vue(page)).z).toBe(z);
    await touche(page, "Home"); // la position retenue ne décale pas les essais suivants
  });

  test("setlist : la page reste agrandie dans le morceau, entière au morceau suivant et sur une page sans partition", async ({ page }) => {
    await ouvrirSetlist(page);
    const doigts = await main(page);
    await doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    const { z } = await vue(page);
    await touche(page, "PageDown");
    expect(await vue(page)).toMatchObject({ z, position: 1 });
    await touche(page, "n");
    expect((await etat(page)).zoom).toBe("1.00");
    await expect(page.locator("#pastille-zoom")).toBeHidden();
    for (let i = 0; i < 6 && !(await page.locator("#special").isVisible()); i += 1) await touche(page, "n");
    await expect(page.locator("#special")).toBeVisible();
    await doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    expect((await etat(page)).zoom).toBe("1.00");
    await page.touchscreen.tap(LARGEUR / 2, 20);
    await expect(page.locator("#bouton-agrandir")).toBeDisabled();
  });

  test("stylet : il écrit sur la page agrandie, la main posée ne bouge rien, deux doigts zooment encore", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("partitions-lecteur:preferences", JSON.stringify({ stylet_vu: true })));
    await ouvrirPartie(page);
    await page.touchscreen.tap(LARGEUR / 2, 20);
    await page.click("#bouton-annoter");
    await expect(page.locator("#case-doigt")).not.toBeChecked();
    const deja = (await surLeServeur(page)).length;
    const doigts = await main(page);
    await doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    const v = await vue(page);
    expect(v.z).toBeGreaterThan(1.5);
    // La main (deux contacts) se pose juste avant l'Apple Pencil et glisse pendant l'écriture.
    await page.evaluate(() => {
      const scene = document.querySelector("#scene");
      const envoyer = (type, pointerId, pointerType, clientX, clientY) =>
        scene.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId, pointerType, isPrimary: pointerId !== 72, pressure: 0.6, clientX, clientY }));
      envoyer("pointerdown", 71, "touch", 600, 800);
      envoyer("pointerdown", 72, "touch", 660, 840);
      envoyer("pointerdown", 41, "pen", 250, 600);
      for (let i = 1; i <= 10; i += 1) {
        envoyer("pointermove", 41, "pen", 250 + 20 * i, 600 + (i % 2) * 6);
        envoyer("pointermove", 71, "touch", 600 + 6 * i, 800 + 9 * i);
        envoyer("pointermove", 72, "touch", 660 + 9 * i, 840 + 6 * i);
      }
      envoyer("pointerup", 41, "pen", 450, 600);
      envoyer("pointerup", 71, "touch", 660, 890);
      envoyer("pointerup", 72, "touch", 750, 900);
    });
    expect(await vue(page)).toMatchObject({ z: v.z, x: v.x, y: v.y, position: 0 });
    const nouvelles = (await surLeServeur(page)).slice(deja);
    expect(nouvelles).toHaveLength(1);
    const [x, y] = surLaPage(v, [250, 600]);
    expect(nouvelles[0].donnees.donnees.points[0][0]).toBeCloseTo(x, 4);
    expect(nouvelles[0].donnees.donnees.points[0][1]).toBeCloseTo(y, 4);
  });

  test("stylet levé, même après la gomme : les doigts pincent et tournent ; juste après, ils ne font rien", async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("partitions-lecteur:preferences", JSON.stringify({ stylet_vu: true })));
    await ouvrirPartie(page);
    await page.touchscreen.tap(LARGEUR / 2, 20);
    await page.click("#bouton-annoter");
    await page.click('[data-outil="gomme"]');
    const doigts = await main(page);
    const pincer = () => doigts.pincer([[350, 500], [450, 500]], [[300, 500], [500, 500]]);
    await stylet(page, [[300, 800], [310, 800], [320, 800]]); // rien à effacer là
    await page.waitForTimeout(600);
    await pincer();
    expect((await vue(page)).z).toBeGreaterThan(1.5);
    const avant = await rendu(page);
    await page.touchscreen.tap(700, 700);
    await attendreRendu(page, avant);
    expect((await vue(page)).position).toBe(1);
    await page.click("#pastille-zoom");
    await vue(page);

    // Un doigt posé juste avant la fin du délai qui suit le stylet, l'autre juste après : le second ne se
    // croit pas seul (il tournerait la page, ou il écrirait).
    for (const doigt of [false, true]) {
      await page.locator("#case-doigt").setChecked(doigt);
      await page.click('[data-outil="stylo"]');
      const deja = (await surLeServeur(page)).length;
      await stylet(page, [[300, 900], [350, 920], [400, 900]]);
      await page.waitForTimeout(300);
      await doigts.poser(1, [450, 500]);
      await page.waitForTimeout(150);
      await doigts.poser(2, [350, 500]);
      await doigts.glisser({ 1: [550, 500], 2: [250, 500] });
      await doigts.lever(1);
      await doigts.lever(2);
      expect(await vue(page)).toMatchObject({ z: 1, position: 1 });
      expect(await surLeServeur(page)).toHaveLength(deja + 1); // le trait du stylet
      await pincer();
      expect((await vue(page)).z).toBeGreaterThan(1.5);
      await page.click("#pastille-zoom");
      await vue(page);
    }
    await touche(page, "Home");
  });
});

test.describe("ordinateur", () => {
  test("Ctrl + molette, boutons du menu, glisser à la souris", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await page.mouse.move(700, 400);
    await page.keyboard.down("Control");
    for (let i = 0; i < 4; i += 1) await page.mouse.wheel(0, -120);
    await page.keyboard.up("Control");
    await expect.poll(async () => (await etat(page)).zoom).toBe("2.72"); // e^(4 × 0,25)
    const v = await vue(page);
    expect(v.pageWeb).toBe(1);
    expect(await page.evaluate(() => window.devicePixelRatio)).toBe(1);
    await capture(page, testInfo, "zoom-ordinateur");
    const mesure = await flous(page);
    expect(mesure.net).toBeLessThan(mesure.etiree * 0.7);
    // La molette seule descend dans la page, la souris la fait glisser : aucune page tournée.
    await page.mouse.wheel(0, 200);
    await expect.poll(async () => (await vue(page)).y).toBeCloseTo(v.y - 200, 0);
    await page.mouse.down();
    await page.mouse.move(640, 440, { steps: 6 });
    await page.mouse.up();
    expect((await vue(page)).position).toBe(0);
    expect((await vue(page)).y).toBeGreaterThan(v.y - 200);

    // Sans pincement : les boutons du menu.
    await page.click("#bouton-menu");
    for (const attendu of ["250 %", "200 %", "150 %", "125 %", "100 %"]) {
      await page.click("#bouton-reduire");
      await expect(page.locator("#valeur-zoom")).toHaveText(attendu);
    }
    await expect(page.locator("#bouton-reduire")).toBeDisabled();
    await page.click("#bouton-agrandir");
    await page.click("#bouton-agrandir");
    expect(await vue(page)).toMatchObject({ z: 1.5, y: 0 }); // depuis la page entière, on commence en haut
    await capture(page, testInfo, "zoom-menu-ordinateur");
    for (let i = 0; i < 4; i += 1) await page.click("#bouton-agrandir");
    await expect(page.locator("#valeur-zoom")).toHaveText("400 %");
    await expect(page.locator("#bouton-agrandir")).toBeDisabled();
    // Demi-page agrandie : les deux moitiés, puis un autre affichage remet la page entière.
    await page.click("#bouton-fermer-barre");
    await choisirDansMenu(page, "#choix-mode", "demi_page");
    expect((await vue(page)).z).toBe(1);
    await page.click("#bouton-menu");
    await page.click("#bouton-agrandir");
    await page.click("#bouton-fermer-barre");
    await touche(page, "PageDown");
    const demi = await vue(page);
    expect(await etat(page)).toMatchObject({ demi: "1", pages: "1,0" });
    expect([demi.z, demi.details.length]).toEqual([1.25, 2]);
    await capture(page, testInfo, "zoom-demi-page");
    await touche(page, "Home");
  });

  test("écran lent (liseuse) : rien ne bouge pendant le geste, une seule image à la fin, déjà nette", async ({ page }) => {
    await page.addInitScript(() => {
      const vraie = window.matchMedia.bind(window);
      window.matchMedia = (requete) => (requete === "(update: slow)" ? { matches: true } : vraie(requete));
    });
    await ouvrirPartie(page);
    for (const mode of ["une_page", "defilement"]) {
      if (mode === "defilement") await choisirDansMenu(page, "#choix-mode", mode);
      await page.mouse.move(700, 400);
      // Tout ce que l'écran montre, image par image, du début du geste à une seconde après la fin.
      const images = await page.evaluate(async () => {
        const scene = document.querySelector("#scene");
        const vues = [];
        const regarder = () => {
          const { net } = document.body.dataset;
          const vue = [document.querySelector(".couche-pages:last-child").style.transform, document.querySelectorAll("#nettete canvas").length, net].join(" | ");
          if (vues[vues.length - 1] !== vue) vues.push(vue);
        };
        const image = () => new Promise((resoudre) => requestAnimationFrame(() => setTimeout(resoudre))); // après les autres
        for (let i = 0; i < 5; i += 1) {
          scene.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, ctrlKey: true, deltaY: -20, clientX: 700, clientY: 400 }));
          await image();
          regarder();
        }
        vues.push("fin du geste");
        const debut = performance.now();
        while (performance.now() - debut < 1500) {
          await image();
          regarder();
        }
        return vues;
      });
      expect(images).toHaveLength(4);
      expect(images.slice(0, 3)).toEqual([" | 0 | 1", "fin du geste", " | 0 | 1"]);
      expect(images[3]).toMatch(/scale\(2\.71.*\) \| [12] \| 1$/);
      expect((await etat(page)).zoom).toBe("2.72");
      await page.click("#pastille-zoom");
      await expect.poll(async () => (await etat(page)).zoom).toBe("1.00");
    }
  });

  test("écran lent : si l'image nette tarde ou manque, l'image étirée se montre quand même", async ({ page }) => {
    await page.addInitScript(() => {
      const vraie = window.matchMedia.bind(window);
      window.matchMedia = (requete) => (requete === "(update: slow)" ? { matches: true } : vraie(requete));
    });
    await ouvrirPartie(page);
    // Un rendu net qui n'arrive jamais.
    await page.evaluate(async () => {
      const { Rendu } = await import(document.querySelector('script[type="module"]').src.replace("lecteur.mjs", "rendu.mjs"));
      Rendu.prototype.detail = () => ({ canevas: document.createElement("canvas"), pret: new Promise(() => {}), fini: false });
    });
    await page.click("#bouton-menu");
    await page.click("#bouton-agrandir");
    await expect.poll(async () => (await etat(page)).zoom, { timeout: 5000 }).toBe("1.25");
    expect((await etat(page)).net).toBe("0");
  });
});
