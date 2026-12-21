// Lecteur web sur iPad (émulation dans Chromium : écran tactile, taille et agent de Safari d'iPad) :
// zones tactiles, Apple Pencil (Pointer Events « pen » avec pression), paume posée pendant l'écriture.
const { test, expect, devices } = require("@playwright/test");
const { attendreRendu, capture, connecter, donnees, etat, ouvrirPartie, ouvrirSetlist, rendu } = require("./lecteur-outils");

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
