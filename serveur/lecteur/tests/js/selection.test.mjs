/*
 * Lasso, cadre, déplacement et rectangle des liens (selection.mjs), page droite, tournée et agrandie :
 * les règles du noyau de l'appli (Encre.kt, SelectionTest).
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { repereVersEcran } from "../../static/lecteur/geometrie.mjs";
import * as S from "../../static/lecteur/selection.mjs";
import { assertProche } from "./outils.mjs";

const TAILLE = [600, 800];
const DROITE = { page_x: 100, page_y: 50, page_largeur: 600, page_hauteur: 800, echelle: 1 };
const TOURNEE = { page_x: 100, page_y: 50, page_largeur: 800, page_hauteur: 600, echelle: 1 };
const AGRANDIE = { page_x: -50, page_y: -275, page_largeur: 1500, page_hauteur: 2000, echelle: 2.5 };
const VUES = [
  ["page droite", DROITE, 0],
  ["page tournée", TOURNEE, 90],
  ["page à l'envers", DROITE, 180],
  ["page tournée de trois quarts", TOURNEE, 270],
  ["page agrandie", AGRANDIE, 0],
];

const trait = (uuid, ...points) => ({ uuid, type: "trait", donnees: { points: points.map((p) => [...p, 0.7]), epaisseur: 0.003, couleur: "#000000", opacite: 1 } });
const symbole = (uuid, x, y) => ({ uuid, type: "symbole", donnees: { x, y, symbole: "f", taille: 0.04, couleur: "#000000" } });
const lien = (uuid, x, y) => ({ uuid, type: "lien", donnees: { x, y, largeur: 0.1, hauteur: 0.05, cible_page: 2, cible_y: 0, libelle: "D.S." } });

/** Un rectangle de la page, tracé au doigt sur l'écran. */
const autour = ([x0, y0, x1, y1], morceau, rotation) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map((p) => repereVersEcran(p, morceau, rotation));

describe("sélection", () => {
  test("polygone : dedans, dehors, forme en creux", () => {
    const creux = [[0, 0], [10, 0], [10, 10], [5, 4], [0, 10]];
    assert.ok(S.dansPolygone([2, 2], creux));
    assert.ok(!S.dansPolygone([5, 8], creux));
    assert.ok(!S.dansPolygone([12, 5], creux));
  });

  for (const [nom, morceau, rotation] of VUES) {
    test(`lasso, ${nom} : la moitié d'un trait, le milieu du reste`, () => {
      const annotations = [
        trait("moitie", [0.2, 0.2], [0.29, 0.2], [0.6, 0.2], [0.7, 0.2]),
        trait("tiers", [0.25, 0.25], [0.6, 0.25], [0.7, 0.25]),
        symbole("dedans", 0.25, 0.28),
        symbole("dehors", 0.8, 0.8),
        lien("lien", 0.15, 0.2),
      ];
      const lasso = autour([0.1, 0.1, 0.3, 0.3], morceau, rotation);
      assert.deepEqual(S.entourees(annotations, lasso, morceau, rotation, TAILLE).map((a) => a.uuid), ["moitie", "dedans", "lien"]);
      assert.deepEqual(S.entourees(annotations, lasso.slice(0, 2), morceau, rotation, TAILLE), []);
    });

    test(`déplacer, ${nom} : du même chemin que le doigt, à l'écran`, () => {
      const annotations = [trait("t", [0.4, 0.4], [0.5, 0.45]), symbole("s", 0.45, 0.5), lien("l", 0.4, 0.5)];
      const nouvelles = S.deplacer(annotations, 30, -20, morceau, rotation, TAILLE);
      const ou = ([x, y]) => repereVersEcran([x, y], morceau, rotation);
      const decale = ([x, y]) => [x + 30, y - 20];
      const avant = annotations[0].donnees.points[1];
      assertProche(ou(nouvelles.get("t").points[1]), decale(ou(avant)), 0.05);
      assertProche(ou([nouvelles.get("s").x, nouvelles.get("s").y]), decale(ou([0.45, 0.5])), 0.05);
      assert.equal(nouvelles.get("t").points[1][2], 0.7); // la pression
      assert.equal(nouvelles.get("l").libelle, "D.S.");
      assert.equal(nouvelles.get("l").cible_page, 2);
      assert.deepEqual(avant, [0.5, 0.45, 0.7]); // l'original n'est pas touché
    });

    test(`déplacer, ${nom} : rien ne sort de la page, et le groupe garde sa forme`, () => {
      const annotations = [symbole("a", 0.3, 0.3), symbole("b", 0.6, 0.5)];
      for (const [dx, dy] of [[5000, 5000], [-5000, -5000]]) {
        const nouvelles = S.deplacer(annotations, dx, dy, morceau, rotation, TAILLE);
        const deplacees = annotations.map((a) => ({ ...a, donnees: nouvelles.get(a.uuid) }));
        const [x0, y0, x1, y1] = S.emprise(deplacees, morceau, rotation, TAILLE);
        const { page_x: px, page_y: py, page_largeur: pl, page_hauteur: ph } = morceau;
        assertProche(dx > 0 ? [x1, y1] : [x0, y0], dx > 0 ? [px + pl, py + ph] : [px, py], 0.1);
        assertProche(nouvelles.get("b").x - nouvelles.get("a").x, 0.3, 2e-5);
        assertProche(nouvelles.get("b").y - nouvelles.get("a").y, 0.2, 2e-5);
      }
    });

    test(`rectangle d'un lien, ${nom} : le même dans les quatre sens`, () => {
      const [a, , c] = autour([0.2, 0.3, 0.5, 0.4], morceau, rotation);
      const attendu = { x: 0.2, y: 0.3, largeur: 0.3, hauteur: 0.1 };
      for (const [p, q] of [[a, c], [c, a], [[a[0], c[1]], [c[0], a[1]]]]) assertProche(S.rectangleDePage(p, q, morceau, rotation), attendu, 2e-5);
    });
  }

  test("un rectangle tracé hors de la page s'arrête à son bord", () => {
    assertProche(S.rectangleDePage([0, 0], [400, 450], DROITE, 0), { x: 0, y: 0, largeur: 0.5, hauteur: 0.5 }, 1e-5);
  });

  test("le cadre d'un petit symbole s'attrape au doigt", () => {
    assert.deepEqual(S.cadreAutour([100, 100, 110, 300], 8, 44), [83, 92, 127, 308]);
    assert.deepEqual(S.cadreAutour([0, 0, 200, 100]), [-8, -8, 208, 108]);
  });

  test("champs inconnus d'une version plus récente gardés", () => {
    const annotation = { ...symbole("a", 0.5, 0.5) };
    annotation.donnees = { ...annotation.donnees, angle: 12 };
    assert.equal(S.deplacer([annotation], 10, 10, DROITE, 0, TAILLE).get("a").angle, 12);
  });
});
