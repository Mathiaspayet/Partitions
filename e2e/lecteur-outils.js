// Outils communs des tests du lecteur web.
const { expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");

const donnees = require("./lecteur-donnees.json");

const RACINE = path.resolve(__dirname, "..");

async function connecter(page, identifiant = donnees.moi) {
  await page.goto("/comptes/connexion/");
  await page.fill('input[name="username"]', identifiant);
  await page.fill('input[name="password"]', donnees.mot_de_passe);
  await Promise.all([page.waitForURL((url) => !url.pathname.startsWith("/comptes/connexion")), page.click('button[type="submit"]')]);
}

const rendu = (page) => page.evaluate(() => Number(document.body.dataset.rendu || 0));

/** Attend la fin d'un affichage (après le n-ième) : pages rendues, plus rien en attente. */
async function attendreRendu(page, apres = 0) {
  await page.waitForFunction(
    (n) => Number(document.body.dataset.rendu || 0) > n && document.querySelector("#attente").hidden,
    apres,
    { timeout: 20_000 },
  );
}

async function ouvrirPartie(page, uuid = donnees.partie_essai) {
  await page.goto(`/lecteur/parties/${uuid}/`);
  await attendreRendu(page, 0);
}

async function ouvrirSetlist(page, uuid = donnees.setlist) {
  await page.goto(`/lecteur/setlists/${uuid}/`);
  await attendreRendu(page, 0);
}

/** Appuie sur une touche et attend le nouvel affichage (au-delà de l'anti-rebond de 250 ms). */
async function touche(page, nom) {
  const avant = await rendu(page);
  await page.keyboard.press(nom);
  await attendreRendu(page, avant);
  await page.waitForTimeout(260);
}

async function etat(page) {
  return page.evaluate(() => ({ ...document.body.dataset }));
}

async function choisirDansMenu(page, selecteur, valeur) {
  const avant = await rendu(page);
  await page.click("#bouton-menu");
  await page.selectOption(selecteur, valeur);
  await page.click("#bouton-fermer-barre");
  await attendreRendu(page, avant);
}

/** Les annotations du serveur pour une partie (API du lecteur, session de la page). */
async function annotationsServeur(page, partie = donnees.partie_essai) {
  const reponse = await page.request.get(`/lecteur/api/annotations?partie=${partie}`);
  expect(reponse.status()).toBe(200);
  return (await reponse.json()).objets;
}

/** Nombre de pixels d'un canevas proches d'une couleur (dans un rectangle facultatif). */
async function pixelsDeCouleur(page, selecteur, couleur, tolerance = 40) {
  return page.evaluate(
    ([sel, [r, g, b], tol]) => {
      const canevas = document.querySelector(sel);
      const donnees = canevas.getContext("2d").getImageData(0, 0, canevas.width, canevas.height).data;
      let n = 0;
      for (let i = 0; i < donnees.length; i += 4) {
        if (donnees[i + 3] > 128 && Math.abs(donnees[i] - r) + Math.abs(donnees[i + 1] - g) + Math.abs(donnees[i + 2] - b) < tol) n += 1;
      }
      return n;
    },
    [selecteur, couleur, tolerance],
  );
}

/** Centre à l'écran d'une annotation affichée (calculé par annotations.mjs dans la page). */
async function centreAnnotation(page, uuid) {
  // Les annotations sont lues après le premier affichage de la page : on attend qu'elles soient là
  // (sans quoi, sur une machine chargée, la page est rendue mais l'annotation pas encore connue).
  await page
    .waitForFunction(
      (identifiant) => window.lecteurPartitions.etat.affiches.some(({ info }) => info.annotationsChargees && info.annotations.has(identifiant)),
      uuid,
      { timeout: 10_000 },
    )
    .catch(() => {});
  return page.evaluate(async (identifiant) => {
    const { boiteEcran } = await import("/static/lecteur/annotations.mjs");
    const { etat } = window.lecteurPartitions;
    for (const { morceau, info } of etat.affiches) {
      const annotation = info.annotations.get(identifiant);
      if (!annotation || annotation.page !== morceau.page) continue;
      const rotation = (info.pages[morceau.page] || {}).rotation || 0;
      const [x0, y0, x1, y1] = boiteEcran(annotation, morceau, rotation, info.tailles[morceau.page]);
      return [(x0 + x1) / 2, (y0 + y1) / 2];
    }
    return null;
  }, uuid);
}

/** Enregistre une capture d'écran dans les résultats du test (et dans CAPTURES_LECTEUR si défini). */
async function capture(page, testInfo, nom) {
  const chemin = testInfo.outputPath(`${nom}.png`);
  await page.screenshot({ path: chemin });
  await testInfo.attach(nom, { path: chemin, contentType: "image/png" });
  if (process.env.CAPTURES_LECTEUR) {
    fs.mkdirSync(process.env.CAPTURES_LECTEUR, { recursive: true });
    fs.copyFileSync(chemin, path.join(process.env.CAPTURES_LECTEUR, `${nom}.png`));
  }
}

module.exports = {
  RACINE,
  annotationsServeur,
  attendreRendu,
  capture,
  centreAnnotation,
  choisirDansMenu,
  connecter,
  donnees,
  etat,
  ouvrirPartie,
  ouvrirSetlist,
  pixelsDeCouleur,
  rendu,
  touche,
};
