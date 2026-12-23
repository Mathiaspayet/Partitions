/*
 * Agrandissement (zoom.mjs) : bornes du papier, pincement, paliers, et géométrie d'un morceau agrandi
 * (le trait suit le doigt, son épaisseur enregistrée ne change pas, contrats/ intacts).
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as A from "../../static/lecteur/annotations.mjs";
import * as G from "../../static/lecteur/geometrie.mjs";
import * as Z from "../../static/lecteur/zoom.mjs";
import { transformationRendu } from "../../static/lecteur/rendu.mjs";

const ECRAN = [800, 1000];
const PLEIN = [0, 0, 800, 1000]; // la page remplit l'écran
const ETROIT = [100, 0, 700, 1000]; // page moins large que l'écran, centrée
const proche = (a, b, message, tolerance = 1e-6) => assert.ok(Math.abs(a - b) <= tolerance, `${message} : ${a} au lieu de ${b}`);
const zoomProche = (zoom, [z, x, y]) => {
  proche(zoom.z, z, "z");
  proche(zoom.x, x, "x");
  proche(zoom.y, y, "y");
};

/** Un morceau d'écran « une page » (A4), comme geometrie.dessin, avec rotation et rognage. */
function morceau(ecran = ECRAN, reglages = {}) {
  const placements = G.mettreEnPage([{ taille: [595, 842], ...reglages }], ecran);
  return G.dessin([{ position: 0, page: 0, place: "entiere" }], placements, ecran).morceaux[0];
}

describe("bornes : jamais moins que la page entière, jamais hors du papier", () => {
  test("agrandissement ramené entre 1 et 4", () => {
    assert.equal(Z.borner({ z: 0.4, x: 50, y: 50 }, PLEIN, ECRAN).z, 1);
    assert.equal(Z.borner({ z: 9, x: 0, y: 0 }, PLEIN, ECRAN).z, 4);
    zoomProche(Z.borner({ z: 0.4, x: 50, y: 50 }, PLEIN, ECRAN), [1, 0, 0]);
  });

  test("les bords du papier ne rentrent jamais dans l'écran", () => {
    zoomProche(Z.deplacer({ z: 2, x: -100, y: -100 }, 5000, 5000, PLEIN, ECRAN), [2, 0, 0]);
    zoomProche(Z.deplacer({ z: 2, x: -100, y: -100 }, -5000, -5000, PLEIN, ECRAN), [2, -800, -1000]);
    // Page étroite, assez agrandie pour déborder : ses bords, pas ceux de l'écran.
    zoomProche(Z.deplacer({ z: 2, x: 0, y: 0 }, 5000, 0, ETROIT, ECRAN), [2, -200, 0]);
    zoomProche(Z.deplacer({ z: 2, x: 0, y: 0 }, -5000, 0, ETROIT, ECRAN), [2, -600, 0]);
  });

  test("papier plus petit que l'écran : une page centrée le reste, sans saut au début du geste", () => {
    const zoom = Z.agrandirVers(Z.AUCUN, 1.2, [700, 0], ETROIT, ECRAN);
    proche(100 * 1.2 + zoom.x, 800 - (700 * 1.2 + zoom.x), "blancs égaux à gauche et à droite");
    // Une seule page à gauche (deux pages, dernière page seule) : elle ne saute pas au milieu.
    const seule = [20, 0, 380, 600];
    zoomProche(Z.borner(Z.AUCUN, seule, ECRAN), [1, 0, 0]);
    const peu = Z.agrandirVers(Z.AUCUN, 1.01, [200, 300], seule, ECRAN);
    assert.ok(Math.abs(peu.x) < 5 && Math.abs(peu.y) < 5, JSON.stringify(peu));
  });
});

describe("pincer", () => {
  test("le papier entre les doigts reste entre les doigts, et les doigts le déplacent", () => {
    const avant = [[300, 500], [500, 500]];
    const apres = [[250, 420], [650, 420]];
    const zoom = Z.pincer(Z.AUCUN, avant, apres, PLEIN, ECRAN);
    proche(zoom.z, 2, "écart doublé");
    proche(400 * zoom.z + zoom.x, 450, "milieu en x");
    proche(500 * zoom.z + zoom.y, 420, "milieu en y");
    // Depuis une page déjà agrandie, deux doigts qui glissent ensemble la déplacent seulement.
    const glisse = Z.pincer(zoom, avant, [[320, 470], [520, 470]], PLEIN, ECRAN);
    zoomProche(glisse, [2, zoom.x + 20, zoom.y - 30]);
  });

  test("de 1 à 4 fois, quel que soit l'écart des doigts", () => {
    assert.equal(Z.pincer(Z.AUCUN, [[390, 500], [410, 500]], [[0, 500], [800, 500]], PLEIN, ECRAN).z, 4);
    zoomProche(Z.pincer({ z: 2, x: -300, y: -300 }, [[0, 0], [800, 900]], [[390, 500], [410, 500]], PLEIN, ECRAN), [1, 0, 0]);
  });

  test("les doigts levés, moins de 1,05 revient exactement à la page entière", () => {
    zoomProche(Z.terminer({ z: 1.049, x: -20, y: -30 }, PLEIN, ECRAN), [1, 0, 0]);
    proche(Z.terminer({ z: 1.06, x: -20, y: -30 }, PLEIN, ECRAN).z, 1.06, "gardé");
    // En défilement, la colonne (3 écrans de haut) reste où elle est.
    zoomProche(Z.terminer({ z: 1.04, x: -10, y: -1040 }, [0, 0, 800, 3000], ECRAN), [1, 0, -1000]);
  });
});

test("page tournée : même agrandissement, même place en largeur, en haut", () => {
  zoomProche(Z.enHaut({ z: 2, x: -350, y: -900 }, PLEIN, ECRAN), [2, -350, 0]);
  // La page suivante est plus étroite : on ne sort pas de son papier.
  zoomProche(Z.enHaut({ z: 2, x: 0, y: -900 }, ETROIT, ECRAN), [2, -200, 0]);
});

test("boutons et molette", () => {
  assert.deepEqual([1, 1.25, 1.31, 3, 4].map((z) => Z.palier(z, 1)), [1.25, 1.5, 1.5, 4, 4]);
  assert.deepEqual([4, 1.5, 1.31, 1.25, 1].map((z) => Z.palier(z, -1)), [3, 1.25, 1.25, 1, 1]);
  assert.ok(Z.facteurMolette(-120) > 1.2 && Z.facteurMolette(-120) < 1.4); // un cran de molette
  proche(Z.facteurMolette(-120) * Z.facteurMolette(120), 1, "aller et retour");
});

test("transformation CSS : rien quand rien n'est agrandi", () => {
  assert.equal(Z.transformationCss(Z.AUCUN), "");
  assert.equal(Z.transformationCss({ z: 2, x: -5, y: 3 }, { z: 2, x: -5, y: 3 }), "");
  // Dessiné à 2 (x = -100), vu à 3 (x = -50) : le point d'écran 40 passe à (40 + 100) / 2 × 3 - 50.
  const [, dx, k] = /translate\((.+)px, .+px\) scale\((.+)\)/.exec(Z.transformationCss({ z: 3, x: -50, y: 0 }, { z: 2, x: -100, y: 0 }));
  proche(40 * Number(k) + Number(dx), 160, "place du point");
});

describe("morceau agrandi", () => {
  const zoom = { z: 2.5, x: -430, y: -310 };

  for (const rotation of [0, 90, 180, 270]) {
    test(`le point touché est celui qu'on voit (rotation ${rotation}, page rognée)`, () => {
      const base = morceau(ECRAN, { rotation, rognage_auto: [0.08, 0.05, 0.9, 0.96] });
      const agrandi = Z.agrandirMorceau(base, zoom);
      for (const [u, v] of [[0.2, 0.3], [0.7, 0.55]]) {
        const [x, y] = G.repereVersEcran([u, v], base, rotation);
        const vu = [x * zoom.z + zoom.x, y * zoom.z + zoom.y];
        const [au, av] = G.ecranVersRepere(vu, agrandi, rotation);
        proche(au, u, "u", 1e-9);
        proche(av, v, "v", 1e-9);
        // pdf.js dessine la page avec la même transformation (matrice, repère en points).
        const [a, b, c, d, e, f] = agrandi.matrice;
        proche(a * u * 595 + c * v * 842 + e, vu[0], "matrice x", 1e-6);
        proche(b * u * 595 + d * v * 842 + f, vu[1], "matrice y", 1e-6);
      }
    });
  }

  test("gomme et liens touchent là où l'annotation est vue ; un trait grossit avec la page", () => {
    const base = morceau();
    const agrandi = Z.agrandirMorceau(base, zoom);
    const trait = { type: "trait", donnees: { points: [[0.3, 0.3, 1], [0.6, 0.3, 1]], epaisseur: 0.003 } };
    const [x, y] = G.repereVersEcran([0.45, 0.3], agrandi, 0);
    assert.ok(A.touche(trait, [x, y], agrandi, 0, [595, 842]));
    assert.ok(!A.touche(trait, [x, y + 40], agrandi, 0, [595, 842]));
    proche(G.largeurTrait(0.003, 1, 595, agrandi.echelle), 2.5 * G.largeurTrait(0.003, 1, 595, base.echelle), "largeur dessinée");
  });

  test("le détail net ne dépasse jamais l'écran, et commence sur un pixel entier", () => {
    const agrandi = Z.agrandirMorceau(morceau(), { z: 3.7, x: -431.4, y: -310.6 });
    const { cadre, placement } = Z.regionVisible(agrandi, ECRAN);
    assert.deepEqual(cadre, [0, 0, 800, 1000]);
    assert.deepEqual([placement.x, placement.y, placement.largeur, placement.hauteur], [0, 0, 800, 1000]);
    // Le bas de la page de droite, à moitié hors de l'écran.
    const bord = Z.regionVisible({ ...agrandi, decoupe: [500.5, 900.2, 1700, 4000] }, ECRAN);
    assert.deepEqual([bord.placement.x, bord.placement.y, bord.placement.largeur, bord.placement.hauteur], [500, 900, 300, 100]);
    assert.equal(Z.regionVisible({ ...agrandi, decoupe: [900, 0, 1700, 1000] }, ECRAN), null);
    // Ce que reçoit pdf.js : le coin du détail est l'origine du canevas.
    const [, , , , e, f] = transformationRendu(bord.placement, 2);
    proche(e, 2 * (agrandi.matrice[4] - 500), "e");
    proche(f, 2 * (agrandi.matrice[5] - 900), "f");
  });
});
