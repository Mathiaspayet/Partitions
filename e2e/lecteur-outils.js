// Outils communs des tests du lecteur web.
const { expect } = require("@playwright/test");
const { randomUUID } = require("node:crypto");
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

/**
 * Une partie rouvre à la position de lecture retenue : un essai précédent qui est resté plus de 4 s sur
 * une autre page (machine chargée) ne doit pas décaler celui-ci. Retour à la première page.
 */
async function premierePage(page) {
  await attendreRendu(page, 0);
  if ((await etat(page)).position !== "0") await touche(page, "Home");
}

async function ouvrirPartie(page, uuid = donnees.partie_essai) {
  await page.goto(`/lecteur/parties/${uuid}/`);
  await premierePage(page);
}

/** Recharge la partie ouverte, puis revient à sa première page. */
async function rechargerPartie(page) {
  await page.reload();
  await premierePage(page);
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

/** Écrit sur le serveur comme un autre appareil de Camille : des changements « annotation » (§6.4.2). */
async function ecrireAilleurs(page, changements) {
  const maintenant = new Date().toISOString();
  const jeton = (await page.context().cookies()).find((c) => c.name === "partitions_csrftoken").value;
  const reponse = await page.request.post("/lecteur/api/synchro", {
    headers: { "X-CSRFToken": jeton },
    data: {
      horloge_envoi: maintenant,
      changements: changements.map((c) => ({ type: "annotation", id_changement: randomUUID(), modifie_le: maintenant, ...c })),
    },
  });
  expect(reponse.status()).toBe(200);
  for (const resultat of (await reponse.json()).resultats) expect(resultat.statut).toBe("applique");
}

/** Efface du serveur les annotations de Camille laissées par un essai ; celles de Sacha restent. */
async function effacerMesAnnotations(page, partie = donnees.partie_essai) {
  const autres = Object.values(donnees.annotations_autre);
  const miennes = (await annotationsServeur(page, partie)).filter((a) => !autres.includes(a.uuid));
  if (miennes.length) await ecrireAilleurs(page, miennes.map(({ uuid, revision }) => ({ uuid, supprime: true, base_revision: revision })));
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

/**
 * Pixels d'une couleur sur un canevas, quelle que soit leur opacité, et l'opacité maximale (0-255)
 * parmi eux : les annotations de l'autre compte sont pâles (× 0,45, §5.5), donc alpha ≈ 115.
 */
async function opaciteDeCouleur(page, selecteur, couleur, tolerance = 40, zone = null) {
  // zone : [x0, y0, x1, y1] à l'écran (pixels CSS), par exemple la boîte d'une annotation ; sinon tout
  // le canevas (d'autres tests du même serveur peuvent avoir ajouté des annotations de mêmes couleurs).
  return page.evaluate(
    ([sel, [r, g, b], tol, z]) => {
      const canevas = document.querySelector(sel);
      const cadre = canevas.getBoundingClientRect();
      const ratio = canevas.width / cadre.width;
      const [x0, y0, x1, y1] = z
        ? [
            Math.max(0, Math.floor((z[0] - cadre.left) * ratio)),
            Math.max(0, Math.floor((z[1] - cadre.top) * ratio)),
            Math.min(canevas.width, Math.ceil((z[2] - cadre.left) * ratio)),
            Math.min(canevas.height, Math.ceil((z[3] - cadre.top) * ratio)),
          ]
        : [0, 0, canevas.width, canevas.height];
      const donnees = canevas.getContext("2d").getImageData(x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0)).data;
      let pixels = 0;
      let alphaMax = 0;
      for (let i = 0; i < donnees.length; i += 4) {
        if (donnees[i + 3] < 24) continue; // bords lissés presque transparents : couleur imprécise
        if (Math.abs(donnees[i] - r) + Math.abs(donnees[i + 1] - g) + Math.abs(donnees[i + 2] - b) >= tol) continue;
        pixels += 1;
        alphaMax = Math.max(alphaMax, donnees[i + 3]);
      }
      return { pixels, alphaMax };
    },
    [selecteur, couleur, tolerance, zone],
  );
}

/** Centre à l'écran d'une annotation affichée (calculé par annotations.mjs dans la page). */
async function centreAnnotation(page, uuid) {
  const boite = await boiteAnnotation(page, uuid);
  return boite && [(boite[0] + boite[2]) / 2, (boite[1] + boite[3]) / 2];
}

/** Boîte à l'écran [x0, y0, x1, y1] d'une annotation affichée (annotations.mjs dans la page). */
async function boiteAnnotation(page, uuid) {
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
      // boiteEcran compte depuis le coin de la scène ; la scène commence sous la palette quand elle
      // est ouverte en haut (K3) : on ajoute son décalage pour avoir des coordonnées de la fenêtre.
      const [x0, y0, x1, y1] = boiteEcran(annotation, morceau, rotation, info.tailles[morceau.page]);
      const scene = document.querySelector("#scene").getBoundingClientRect();
      return [x0 + scene.left, y0 + scene.top, x1 + scene.left, y1 + scene.top];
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

/**
 * Attend la fin de la mise en page (un outil choisi peut changer la hauteur de la palette, donc la place de la
 * partition) et l'image nette ou la page entière, puis donne le zoom et ce qui est affiché.
 */
async function vue(page) {
  await page.evaluate(() => new Promise((suite) => requestAnimationFrame(() => suite())));
  await page.waitForFunction(() => document.body.dataset.net === "1" && document.body.dataset.rendu === String(window.lecteurPartitions.etat.generation));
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

/** Point de l'écran -> (x, y) de la page vue à l'instant (page d'essai, sans rotation). */
const surLaPage = (v, [x, y]) => [(x - v.page[0]) / v.page[2], (y - v.page[1]) / v.page[3]];

module.exports = {
  RACINE,
  annotationsServeur,
  attendreRendu,
  boiteAnnotation,
  capture,
  centreAnnotation,
  choisirDansMenu,
  connecter,
  donnees,
  ecrireAilleurs,
  effacerMesAnnotations,
  etat,
  main,
  ouvrirPartie,
  ouvrirSetlist,
  opaciteDeCouleur,
  pixelsDeCouleur,
  rechargerPartie,
  rendu,
  surLaPage,
  touche,
  vue,
};
