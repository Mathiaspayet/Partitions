// Lecteur web sur iPad (émulation dans Chromium : écran tactile, taille et agent de Safari d'iPad) :
// zones tactiles, Apple Pencil (Pointer Events « pen » avec pression), paume posée pendant l'écriture,
// palette d'annotation en portrait.
const { test, expect, devices } = require("@playwright/test");
const { annotationsServeur, attendreRendu, capture, centreAnnotation, choisirDansMenu, connecter, donnees, etat, ouvrirPartie, ouvrirSetlist, rendu, touche } = require("./lecteur-outils");

const IPAD = devices["iPad Pro 11 landscape"];

test.use({
  viewport: IPAD.viewport,
  userAgent: IPAD.userAgent,
  hasTouch: true,
  isMobile: true,
  deviceScaleFactor: 1, // captures à l'échelle 1 (le vrai iPad est à 2)
});

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.clear());
  await connecter(page);
});

async function taper(page, x, y) {
  const avant = await rendu(page);
  await page.touchscreen.tap(x, y);
  await attendreRendu(page, avant);
  await page.waitForTimeout(260);
}

/** Un trait au stylet : Pointer Events « pen » avec pression, comme l'Apple Pencil dans Safari. */
async function traitStylet(page, points, pression = 0.6) {
  await page.evaluate(
    ([liste, p]) => {
      const scene = document.querySelector("#scene");
      const envoyer = (type, [x, y]) =>
        scene.dispatchEvent(
          new PointerEvent(type, {
            bubbles: true,
            cancelable: true,
            pointerId: 41,
            pointerType: "pen",
            isPrimary: true,
            pressure: type === "pointerup" ? 0 : p,
            clientX: x,
            clientY: y,
            buttons: type === "pointerup" ? 0 : 1,
          }),
        );
      envoyer("pointerdown", liste[0]);
      for (const point of liste.slice(1)) envoyer("pointermove", point);
      envoyer("pointerup", liste[liste.length - 1]);
    },
    [points, pression],
  );
}

/**
 * Une suite de Pointer Events mêlant stylet et doigts : [type, pointerId, "pen" | "touch", [x, y], pression].
 * Comme Safari sur iPad : chaque contact a son pointerId ; la paume est un contact « touch ».
 */
async function pointeurs(page, suite) {
  await page.evaluate((liste) => {
    const scene = document.querySelector("#scene");
    for (const [type, id, genre, [x, y], pression] of liste) {
      scene.dispatchEvent(
        new PointerEvent(type, {
          bubbles: true,
          cancelable: true,
          pointerId: id,
          pointerType: genre,
          isPrimary: genre === "pen" || id === 41,
          pressure: type === "pointerup" ? 0 : pression,
          clientX: x,
          clientY: y,
          buttons: type === "pointerup" ? 0 : 1,
          width: genre === "touch" ? 40 : 1,
          height: genre === "touch" ? 40 : 1,
        }),
      );
    }
  }, suite);
}

/** Un trait de (x0, y) à (x1, y) en n pas, pour le pointeur donné. */
function ligne(id, genre, [x0, x1], y, pression, n = 10) {
  const suite = [["pointerdown", id, genre, [x0, y], pression]];
  for (let i = 1; i <= n; i += 1) suite.push(["pointermove", id, genre, [x0 + ((x1 - x0) * i) / n, y], pression]);
  return suite;
}

/** Les annotations de Camille créées pendant `action` (réponses de /lecteur/api/synchro). */
async function annotationsCreees(page, action) {
  const avant = new Set((await annotationsServeur(page)).map((a) => a.uuid));
  await action();
  await expect.poll(() => page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
  await page.waitForTimeout(600); // un éventuel second trait parasite aurait le temps de partir
  await expect.poll(() => page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
  return (await annotationsServeur(page)).filter((a) => !avant.has(a.uuid));
}

/** « Palette en haut » (ou en bas) est dans les options de la palette. */
async function deplacerPalette(page) {
  await page.click("#bouton-options");
  await page.click("#bouton-palette");
  await page.click("#bouton-options");
}

async function ouvrirPalette(page) {
  await page.touchscreen.tap(page.viewportSize().width / 2, 20);
  await page.click("#bouton-annoter");
  await expect(page.locator("#palette")).toBeVisible();
}

test("zones tactiles : à droite la page suivante, à gauche la précédente, en haut le menu", async ({ page }, testInfo) => {
  await ouvrirPartie(page);
  const [largeur, hauteur] = [IPAD.viewport.width, IPAD.viewport.height];
  await capture(page, testInfo, "ipad-partie");
  await taper(page, largeur * 0.8, hauteur / 2);
  expect((await etat(page)).position).toBe("1");
  await taper(page, largeur * 0.1, hauteur / 2);
  expect((await etat(page)).position).toBe("0");
  await page.touchscreen.tap(largeur / 2, 20);
  await expect(page.locator("#barre")).toBeVisible();
  await capture(page, testInfo, "ipad-menu");
});

test("Apple Pencil : le stylet dessine avec sa pression, le doigt continue de tourner les pages", async ({ page }) => {
  await ouvrirPartie(page);
  await page.touchscreen.tap(IPAD.viewport.width / 2, 20);
  await page.click("#bouton-annoter");
  // Tant qu'aucun stylet n'a été vu, le doigt dessine aussi.
  await expect(page.locator("#case-doigt")).toBeChecked();
  const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro"));
  const points = [];
  for (let i = 0; i <= 20; i += 1) points.push([480 + i * 12, 600 + (i % 2) * 8]);
  await traitStylet(page, points, 0.6);
  const corps = await (await reponse).json();
  expect(corps.resultats[0].statut).toBe("applique");
  const objet = corps.resultats[0].objet.donnees;
  expect(objet.type).toBe("trait");
  for (const point of objet.donnees.points) expect(point[2]).toBeCloseTo(0.6, 2);
  // Un stylet a été vu : le doigt ne dessine plus, il tourne les pages (paume posée sans effet).
  await expect(page.locator("#case-doigt")).not.toBeChecked();
  const avant = await rendu(page);
  await page.waitForTimeout(450);
  await page.touchscreen.tap(IPAD.viewport.width * 0.85, IPAD.viewport.height / 2);
  await attendreRendu(page, avant);
  expect((await etat(page)).position).toBe("1");
  expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
});

test("la main posée juste avant le stylet, qui glisse pendant l'écriture, ne tourne pas la page", async ({ page }) => {
  // Un stylet a déjà été vu : le doigt ne dessine pas, il tourne les pages.
  await page.addInitScript(() => localStorage.setItem("partitions-lecteur:preferences", JSON.stringify({ stylet_vu: true })));
  await ouvrirPartie(page);
  await ouvrirPalette(page);
  await expect(page.locator("#case-doigt")).not.toBeChecked();
  const stylet = ligne(41, "pen", [450, 690], 500, 0.6, 20);
  const creees = await annotationsCreees(page, () =>
    pointeurs(page, [
      ["pointerdown", 7, "touch", [950, 650], 0.5], // la main se pose d'abord
      ...stylet.slice(0, 11),
      ["pointermove", 7, "touch", [880, 652], 0.5], // elle glisse pendant l'écriture
      ...stylet.slice(11),
      ["pointermove", 7, "touch", [820, 655], 0.5],
      ["pointerup", 41, "pen", [690, 500], 0],
      ["pointerup", 7, "touch", [820, 655], 0],
    ]),
  );
  expect(creees).toHaveLength(1);
  await page.waitForTimeout(400);
  expect((await etat(page)).position).toBe("0");
});

test("setlist sur iPad, en portrait", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 834, height: 1194 });
  await ouvrirSetlist(page);
  await capture(page, testInfo, "ipad-setlist-portrait");
  await taper(page, 700, 600);
  await taper(page, 700, 600);
  await expect(page.locator("#ensuite")).toBeVisible();
  await capture(page, testInfo, "ipad-setlist-ensuite");
  expect((await etat(page)).element).toBe("e1");
});

test.describe("« Dessiner au doigt » coché", () => {
  test.beforeEach(async ({ page }) => {
    // Après le localStorage.clear() du beforeEach général : la case a été cochée, un stylet a déjà été vu.
    await page.addInitScript(() => localStorage.setItem("partitions-lecteur:preferences", JSON.stringify({ doigt: true, stylet_vu: true })));
  });

  test("la paume posée pendant l'écriture au stylet est ignorée : le trait du stylet est gardé", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    await expect(page.locator("#case-doigt")).toBeChecked();
    const stylet = ligne(41, "pen", [450, 690], 500, 0.6, 20);
    const creees = await annotationsCreees(page, () =>
      pointeurs(page, [
        ...stylet.slice(0, 11),
        ["pointerdown", 7, "touch", [700, 650], 0.5], // la main se pose
        ["pointermove", 7, "touch", [702, 652], 0.5],
        ...stylet.slice(11),
        ["pointerup", 41, "pen", [690, 500], 0],
        ["pointerup", 7, "touch", [702, 652], 0],
      ]),
    );
    expect(creees).toHaveLength(1);
    const points = creees[0].donnees.donnees.points;
    // Le trait entier (450 → 690 px), pas seulement sa première moitié : une ligne droite peut être
    // simplifiée à ses deux bouts, on mesure donc son étendue.
    const xs = points.map((p) => p[0]);
    expect(Math.max(...xs) - Math.min(...xs)).toBeGreaterThan(0.3);
    for (const point of points) expect(point[2]).toBeCloseTo(0.6, 2);
  });

  test("la paume posée juste avant le stylet ne laisse pas de tache", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const creees = await annotationsCreees(page, () =>
      pointeurs(page, [
        ["pointerdown", 7, "touch", [700, 650], 0.5], // la main se pose d'abord
        ["pointermove", 7, "touch", [703, 652], 0.5],
        ...ligne(41, "pen", [450, 690], 520, 0.6, 20),
        ["pointerup", 41, "pen", [690, 520], 0],
        ["pointerup", 7, "touch", [703, 652], 0],
      ]),
    );
    expect(creees).toHaveLength(1);
    for (const point of creees[0].donnees.donnees.points) expect(point[2]).toBeCloseTo(0.6, 2);
  });

  test("au doigt, un second doigt posé pendant le trait ne le remplace pas", async ({ page }) => {
    await ouvrirPartie(page);
    await ouvrirPalette(page);
    const doigt = ligne(41, "touch", [450, 690], 540, 1, 20);
    const creees = await annotationsCreees(page, () =>
      pointeurs(page, [
        ...doigt.slice(0, 11),
        ["pointerdown", 8, "touch", [700, 650], 1],
        ["pointermove", 8, "touch", [702, 652], 1],
        ...doigt.slice(11),
        ["pointerup", 41, "touch", [690, 540], 0],
        ["pointerup", 8, "touch", [702, 652], 0],
      ]),
    );
    expect(creees).toHaveLength(1);
    const points = creees[0].donnees.donnees.points;
    expect(points.length).toBeGreaterThan(1);
    // Le trait va de gauche à droite sur toute sa longueur : ce n'est pas la tache du second doigt.
    expect(points[points.length - 1][0] - points[0][0]).toBeGreaterThan(0.15);
  });
});

test("iPad en portrait : la palette laisse libre le haut de la page, et se déplace", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await ouvrirPartie(page);
  await ouvrirPalette(page);
  await capture(page, testInfo, "ipad-portrait-palette");
  // Le haut de la première portée (y = 150) reçoit le stylet : la palette n'est pas dessus.
  expect(await page.evaluate(() => Boolean(document.elementFromPoint(384, 150).closest("#palette")))).toBe(false);
  let creees = await annotationsCreees(page, () => pointeurs(page, [...ligne(41, "pen", [300, 470], 150, 0.6), ["pointerup", 41, "pen", [470, 150], 0]]));
  expect(creees).toHaveLength(1);
  expect(creees[0].donnees.donnees.points[0][1]).toBeLessThan(0.2);

  // « Palette en haut » : elle passe en haut, le bas de la page devient libre ; l'appareil s'en souvient.
  await deplacerPalette(page);
  await expect(page.locator("#palette")).toHaveAttribute("data-position", "haut");
  const boite = await page.locator("#palette").boundingBox();
  expect(boite.y).toBeLessThan(20);
  // Bas de la page affichée (la partie d'essai est rognée : elle ne descend pas forcément jusqu'en bas).
  const cadre = await page.locator(".cadre-page").first().boundingBox();
  const bas = Math.round(Math.min(1000, cadre.y + cadre.height - 30));
  expect(bas).toBeGreaterThan(boite.y + boite.height + 20);
  expect(await page.evaluate((y) => Boolean(document.elementFromPoint(384, y).closest("#palette")), bas)).toBe(false);
  creees = await annotationsCreees(page, () => pointeurs(page, [...ligne(41, "pen", [300, 470], bas, 0.6), ["pointerup", 41, "pen", [470, bas], 0]]));
  expect(creees).toHaveLength(1);
  await capture(page, testInfo, "ipad-portrait-palette-haut");
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem("partitions-lecteur:preferences")).palette)).toBe("haut");
});

test("à la maison (http) : le menu dit que l'écran peut se mettre en veille, et renvoie à l'aide", async ({ page }) => {
  // http://127.0.0.1 compte comme sécurisé pour Chromium : on simule l'adresse http du NAS.
  await page.addInitScript(() => Object.defineProperty(window, "isSecureContext", { value: false }));
  await ouvrirPartie(page);
  await page.touchscreen.tap(IPAD.viewport.width / 2, 20);
  const conseil = page.locator("#conseil-veille");
  await expect(conseil).toBeVisible();
  await expect(conseil).toContainText("l'écran peut se mettre en veille");
  await expect(conseil.locator("a")).toHaveAttribute("href", "/aide/ipad/");
});

test("en https (contexte sécurisé) : pas de conseil sur la veille dans le menu", async ({ page }) => {
  await ouvrirPartie(page);
  await page.touchscreen.tap(IPAD.viewport.width / 2, 20);
  await expect(page.locator("#barre")).toBeVisible();
  await expect(page.locator("#conseil-veille")).toBeHidden();
});

/** Les rectangles de la palette et des pages affichées se recouvrent-ils ? (pixels CSS) */
async function paletteSurLaMusique(page) {
  return page.evaluate(() => {
    const p = document.querySelector("#palette").getBoundingClientRect();
    return Array.from(document.querySelectorAll(".cadre-page"))
      .map((cadre) => cadre.getBoundingClientRect())
      .filter((c) => c.width > 0 && c.height > 0)
      .some((c) => p.left < c.right && c.left < p.right && p.top < c.bottom && c.top < p.bottom);
  });
}

test("iPad en paysage (1024 × 768) : la palette ne cache jamais la musique, où qu'elle soit (K3)", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await ouvrirPartie(page);
  const avant = await rendu(page);
  await ouvrirPalette(page);
  await attendreRendu(page, avant); // la page se range sous la palette
  await expect(page.locator("#palette")).toHaveAttribute("data-position", "haut");
  await capture(page, testInfo, "ipad-paysage-palette");
  expect(await paletteSurLaMusique(page)).toBe(false);
  // Le haut de la première portée reçoit le stylet (la palette n'est pas dessus).
  const cadre = await page.locator(".cadre-page").first().boundingBox();
  const haut = Math.round(cadre.y + cadre.height * 0.15);
  expect(await page.evaluate((y) => Boolean(document.elementFromPoint(512, y).closest("#palette")), haut)).toBe(false);
  const creees = await annotationsCreees(page, () => pointeurs(page, [...ligne(41, "pen", [420, 600], haut, 0.6), ["pointerup", 41, "pen", [600, haut], 0]]));
  expect(creees).toHaveLength(1);
  expect(creees[0].donnees.donnees.points[0][1]).toBeLessThan(0.2);

  // Déplacée en bas : toujours rien de caché ; le choix est retenu au retour dans le lecteur.
  let precedent = await rendu(page);
  await deplacerPalette(page);
  await attendreRendu(page, precedent);
  await expect(page.locator("#palette")).toHaveAttribute("data-position", "bas");
  expect(await paletteSurLaMusique(page)).toBe(false);
  await capture(page, testInfo, "ipad-paysage-palette-bas");

  // Deux pages côte à côte (toute la largeur) : la palette ne les couvre pas non plus.
  await page.click("#bouton-terminer");
  await choisirDansMenu(page, "#choix-mode", "deux_pages:2");
  precedent = await rendu(page);
  await ouvrirPalette(page);
  await attendreRendu(page, precedent);
  expect(await paletteSurLaMusique(page)).toBe(false);
  await capture(page, testInfo, "ipad-paysage-palette-deux-pages");

  // Palette fermée : la page reprend toute la hauteur.
  precedent = await rendu(page);
  await page.click("#bouton-terminer");
  await attendreRendu(page, precedent);
  const pleine = await page.locator(".cadre-page").first().boundingBox();
  expect(pleine.y + pleine.height).toBeGreaterThan(700);
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem("partitions-lecteur:preferences")).palette)).toBe("bas");
});

// Ouvrir, déplacer ou fermer la palette change la hauteur de la scène, pas l'endroit que l'on lit (WG-01).
const vue = (page) =>
  page.evaluate(() => {
    const { e } = window.lecteurPartitions.etat;
    return { position: e.position, demi: e.demi, decalage: e.decalage, retour: Boolean(e.retour) };
  });

/** Fait un geste qui change la hauteur de la scène, puis attend le nouvel affichage. */
async function avecNouvelAffichage(page, geste) {
  const avant = await rendu(page);
  await geste();
  await attendreRendu(page, avant);
}

test("défilement : ouvrir, déplacer et fermer la palette garde l'endroit de la page (WG-01)", async ({ page }, testInfo) => {
  await ouvrirPartie(page);
  await choisirDansMenu(page, "#choix-mode", "defilement");
  await page.mouse.move(600, 400);
  await avecNouvelAffichage(page, () => page.mouse.wheel(0, 600));
  const avant = await vue(page);
  expect(avant.decalage).toBeGreaterThan(500);
  await avecNouvelAffichage(page, () => ouvrirPalette(page));
  expect((await vue(page)).decalage).toBeCloseTo(avant.decalage, 0);
  await capture(page, testInfo, "ipad-defilement-palette");
  await avecNouvelAffichage(page, () => deplacerPalette(page));
  expect((await vue(page)).decalage).toBeCloseTo(avant.decalage, 0);
  await avecNouvelAffichage(page, () => page.click("#bouton-terminer"));
  expect((await vue(page)).decalage).toBeCloseTo(avant.decalage, 0);
  // iPad tourné : la page n'a plus la même hauteur, on reste au même endroit de la page.
  const partDeLaPage = () =>
    page.evaluate(() => {
      const { e, setlist } = window.lecteurPartitions.etat;
      const contexte = setlist.contextes.get(e.element);
      return e.position + (e.decalage - contexte.hauts[e.position]) / contexte.hauteurs[e.position];
    });
  const part = await partDeLaPage();
  await avecNouvelAffichage(page, () => page.setViewportSize({ width: 834, height: 1194 }));
  expect(await partDeLaPage()).toBeCloseTo(part, 2);
});

test("demi-page : ouvrir et fermer la palette garde la vue demi-page (WG-01)", async ({ page }) => {
  await ouvrirPartie(page);
  await choisirDansMenu(page, "#choix-mode", "demi_page");
  await touche(page, "ArrowRight");
  expect((await etat(page)).pages).toBe("1,0");
  await avecNouvelAffichage(page, () => ouvrirPalette(page));
  expect(await etat(page)).toMatchObject({ demi: "1", pages: "1,0" });
  await avecNouvelAffichage(page, () => page.click("#bouton-terminer"));
  expect(await etat(page)).toMatchObject({ demi: "1", pages: "1,0" });
});

test("après un lien de saut, ouvrir et fermer la palette garde le bouton « Retour » (WG-01)", async ({ page }) => {
  await ouvrirPartie(page);
  const lien = await centreAnnotation(page, donnees.annotations_autre.lien);
  await avecNouvelAffichage(page, () => page.touchscreen.tap(lien[0], lien[1]));
  expect((await etat(page)).position).toBe("2");
  await expect(page.locator("#bouton-retour")).toBeVisible();
  await avecNouvelAffichage(page, () => ouvrirPalette(page));
  await expect(page.locator("#bouton-retour")).toBeVisible();
  await avecNouvelAffichage(page, () => page.click("#bouton-terminer"));
  await expect(page.locator("#bouton-retour")).toBeVisible();
  await avecNouvelAffichage(page, () => page.click("#bouton-retour"));
  expect((await etat(page)).position).toBe("0");
});

test("changer d'affichage dans le menu garde la règle commune : haut de la position, sans demi-page (§12.6)", async ({ page }) => {
  await ouvrirPartie(page);
  await choisirDansMenu(page, "#choix-mode", "demi_page");
  await touche(page, "ArrowRight");
  await choisirDansMenu(page, "#choix-mode", "defilement");
  expect(await vue(page)).toMatchObject({ position: 0, demi: false, decalage: 0 });
});

// Bandeau « Hors ligne » (WG-02) : il reste toute la soirée quand le NAS s'éteint à 20 h.
const LARGEUR_MAX_HORS_LIGNE = 140;

/** Rectangles de #etat-envoi et de « Ensuite » ; « coupe » : ils se recouvrent. */
async function bandeaux(page) {
  return page.evaluate(() => {
    const boite = (id) => {
      const element = document.querySelector(id);
      if (element.hidden) return null;
      const b = element.getBoundingClientRect();
      return { gauche: b.left, droite: b.right, haut: b.top, bas: b.bottom, largeur: b.width, hauteur: b.height };
    };
    const envoi = boite("#etat-envoi");
    const ensuite = boite("#ensuite");
    const coupe = Boolean(
      envoi && ensuite && envoi.gauche < ensuite.droite && ensuite.gauche < envoi.droite && envoi.haut < ensuite.bas && ensuite.haut < envoi.bas,
    );
    return { envoi, ensuite, coupe };
  });
}

test("hors ligne toute la soirée : le bandeau devient court, l'explication reste dans le menu (WG-02)", async ({ page, context }, testInfo) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 834, height: 1194 });
  await ouvrirSetlist(page, donnees.setlist_longue);
  await context.setOffline(true);
  const bandeau = page.locator("#etat-envoi");
  // À la coupure, la phrase entière quelques secondes ; ensuite, « Hors ligne » seulement.
  await expect(bandeau).toContainText("Hors ligne : les pages déjà affichées restent lisibles");
  expect((await bandeaux(page)).coupe).toBe(false);
  await expect(page.locator("#etat-envoi-texte")).toHaveText("Hors ligne", { timeout: 12_000 });
  let etatBandeaux = await bandeaux(page);
  expect(etatBandeaux.envoi.largeur).toBeLessThan(LARGEUR_MAX_HORS_LIGNE);
  expect(etatBandeaux.envoi.hauteur).toBeLessThan(45);
  await capture(page, testInfo, "ipad-hors-ligne-portrait");
  // Dans le menu : l'explication complète.
  await page.touchscreen.tap(400, 20);
  await expect(page.locator("#conseil-hors-ligne")).toContainText("les autres reviendront avec le réseau");
  await capture(page, testInfo, "ipad-hors-ligne-menu");
  await page.click("#bouton-fermer-barre");

  // En deux pages, au dernier écran d'un morceau : « Ensuite : … » se lit en entier.
  await page.setViewportSize({ width: 1194, height: 834 });
  await choisirDansMenu(page, "#choix-mode", "deux_pages:2");
  for (let essai = 0; essai < 6 && !(await page.locator("#ensuite").isVisible()); essai += 1) await touche(page, "PageDown");
  await expect(page.locator("#ensuite")).toBeVisible();
  etatBandeaux = await bandeaux(page);
  expect(etatBandeaux.envoi.largeur).toBeLessThan(LARGEUR_MAX_HORS_LIGNE);
  expect(etatBandeaux.coupe).toBe(false);
  await capture(page, testInfo, "ipad-hors-ligne-deux-pages");
  // Un très long titre à suivre : le bandeau se range au-dessus, il ne coupe pas le nom du morceau.
  await page.evaluate(() => {
    document.querySelector("#ensuite-texte").textContent = `Ensuite : 2/7 ${"Grande marche ".repeat(12)}`;
    window.lecteurPartitions.placerBandeauEtat();
  });
  expect((await bandeaux(page)).coupe).toBe(false);

  await context.setOffline(false);
  await expect(bandeau).toBeHidden();
  await expect(page.locator("#conseil-hors-ligne")).toBeHidden();
});

test("hors ligne, tourner les pages n'annonce pas de « modification » : la position de lecture ne compte pas (WG-02)", async ({ page, context }) => {
  await ouvrirPartie(page);
  await context.setOffline(true);
  await expect(page.locator("#etat-envoi")).toBeVisible();
  await touche(page, "PageDown");
  // La position est mémorisée 4 s après la page tournée ; elle attend le réseau, sans bandeau.
  await expect.poll(() => page.evaluate(() => window.lecteurPartitions.enAttente()), { timeout: 10_000 }).toBe(1);
  await expect(page.locator("#etat-envoi")).not.toContainText("modification");
  // Retour en haut avant de rendre le réseau : la position retenue ne décale pas les essais suivants.
  await touche(page, "Home");
  await context.setOffline(false);
  const positionRetenue = () =>
    page.evaluate(async () => {
      const html = await (await fetch(location.pathname)).text();
      const donneesPage = new DOMParser().parseFromString(html, "text/html").querySelector("#config-lecteur").textContent;
      return JSON.parse(donneesPage).lecture.derniere_position;
    });
  await expect.poll(positionRetenue, { timeout: 30_000 }).toBe(0);
});

// Setlist et réseau (constat WL-01). Le lecteur web ne garde en mémoire que les 4 derniers PDF ; sans
// réseau, une page qui n'y est plus ne peut pas venir : elle le dit, et revient seule avec le réseau.
const MESSAGE_PAGE = "Cette page n'a pas pu être chargée : le NAS ne répond pas.";

async function versMorceau(page, cle) {
  for (let essai = 0; essai < 8 && (await etat(page)).element !== cle; essai += 1) await touche(page, "n");
  expect((await etat(page)).element).toBe(cle);
}

async function pageRendueVisible(page) {
  return page.evaluate(() =>
    Array.from(document.querySelectorAll(".couche-pages:last-child .page-rendue")).some((c) => c.style.visibility === "visible" && c.width > 0),
  );
}

test("setlist, réseau coupé en route : la page absente le dit, puis revient seule avec le réseau", async ({ page, context }, testInfo) => {
  await ouvrirSetlist(page, donnees.setlist_longue);
  await versMorceau(page, "l2");
  await context.setOffline(true);
  await versMorceau(page, "l5");
  const message = page.locator(".page-echec");
  await expect(message).toBeVisible();
  await expect(message).toContainText(MESSAGE_PAGE);
  await expect(message).toContainText("livret");
  await expect(page.locator("#attente")).toBeHidden();
  await expect(page.locator("#etat-envoi")).toContainText("Hors ligne : les pages déjà affichées restent lisibles");
  await capture(page, testInfo, "ipad-setlist-hors-ligne");
  // Le réseau revient : la page s'affiche sans toucher l'écran.
  await context.setOffline(false);
  await expect.poll(() => pageRendueVisible(page), { timeout: 15_000 }).toBe(true);
  await expect(message).toHaveCount(0);
  await expect(page.locator("#etat-envoi")).toBeHidden();
  expect((await etat(page)).element).toBe("l5");
});

test("setlist, NAS muet alors que le Wi-Fi est là : bandeau, message, puis la sonde réaffiche la page", async ({ page }) => {
  test.setTimeout(120_000);
  await ouvrirSetlist(page, donnees.setlist_longue);
  await versMorceau(page, "l2");
  await page.route("**/fichiers/*.pdf", (route) => route.abort("connectionrefused"));
  await versMorceau(page, "l5");
  expect(await page.evaluate(() => navigator.onLine)).toBe(true);
  await expect(page.locator(".page-echec")).toContainText(MESSAGE_PAGE);
  await expect(page.locator("#etat-envoi")).toContainText("Hors ligne");
  // Le NAS répond de nouveau : la sonde (toutes les 15 s) le voit et la page revient.
  await page.unroute("**/fichiers/*.pdf");
  await expect.poll(() => pageRendueVisible(page), { timeout: 40_000 }).toBe(true);
  await expect(page.locator(".page-echec")).toHaveCount(0);
});
