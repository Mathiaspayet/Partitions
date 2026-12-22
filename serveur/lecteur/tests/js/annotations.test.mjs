/*
 * Annotations dans le lecteur web (annotations.mjs) : toucher (gomme, liens), boîtes à l'écran
 * selon la rotation, simplification et arrondi des traits.
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as annotations from "../../static/lecteur/annotations.mjs";

// Une page A4 (595 × 842 pt) affichée à l'échelle 1 à partir de (100, 50).
const TAILLE = [595, 842];
const MORCEAU = { page_x: 100, page_y: 50, page_largeur: 595, page_hauteur: 842, echelle: 1 };
// La même page tournée de 90° (affichée à l'endroit : 842 de large, 595 de haut).
const MORCEAU_90 = { page_x: 100, page_y: 50, page_largeur: 842, page_hauteur: 595, echelle: 1 };

const trait = { type: "trait", donnees: { points: [[0.1, 0.1, 1], [0.5, 0.1, 1]], epaisseur: 0.003 } };

describe("annotations", () => {
  test("toucher un trait (gomme)", () => {
    // y = 50 + 0,1 × 842 = 134,2 ; x de 159,5 à 397,5.
    assert.ok(annotations.touche(trait, [200, 134], MORCEAU, 0, TAILLE));
    assert.ok(annotations.touche(trait, [200, 142], MORCEAU, 0, TAILLE)); // à 10 px près
    assert.ok(!annotations.touche(trait, [200, 160], MORCEAU, 0, TAILLE));
    assert.ok(!annotations.touche(trait, [450, 134], MORCEAU, 0, TAILLE));
    assert.ok(!annotations.touche({ type: "trait", donnees: { points: [] } }, [0, 0], MORCEAU, 0, TAILLE));
  });

  test("toucher un lien, page tournée", () => {
    const lien = { type: "lien", donnees: { x: 0.8, y: 0.0, largeur: 0.2, hauteur: 0.1 } };
    const boite = annotations.boiteEcran(lien, MORCEAU, 0, TAILLE);
    assert.deepEqual(boite.map((v) => Math.round(v * 10) / 10), [576, 50, 695, 134.2]);
    // À 90° : le haut droit de la page devient le bas droit de l'écran.
    const tournee = annotations.boiteEcran(lien, MORCEAU_90, 90, TAILLE);
    assert.ok(tournee[1] > 50 + 595 * 0.7, JSON.stringify(tournee));
    assert.ok(annotations.touche(lien, [600, 100], MORCEAU, 0, TAILLE));
    assert.ok(!annotations.touche(lien, [300, 400], MORCEAU, 0, TAILLE));
  });

  test("texte et symbole restent droits à l'écran", () => {
    const symbole = { type: "symbole", donnees: { x: 0.5, y: 0.5, taille: 0.04, symbole: "f" } };
    const [x0, y0, x1, y1] = annotations.boiteEcran(symbole, MORCEAU, 0, TAILLE);
    assert.ok(Math.abs(x1 - x0 - 0.04 * 595) < 1e-9);
    assert.ok(Math.abs(y1 - y0 - 0.04 * 595) < 1e-9);
    const texte = { type: "texte", donnees: { x: 0.1, y: 0.2, taille: 0.025, texte: "rit.\npoco" } };
    const boite = annotations.boiteEcran(texte, MORCEAU, 0, TAILLE);
    assert.ok(Math.abs(boite[3] - boite[1] - 2 * 0.025 * 595) < 1e-9);
    const boite90 = annotations.boiteEcran(texte, MORCEAU_90, 90, TAILLE);
    assert.ok(Math.abs(boite90[3] - boite90[1] - (boite[3] - boite[1])) < 1e-9);
  });

  test("simplifier un trait", () => {
    const droit = Array.from({ length: 50 }, (_, i) => [i / 100, 0.3, 1]);
    assert.deepEqual(annotations.simplifier(droit), [droit[0], droit[49]]);
    const coude = [[0, 0, 1], [0.1, 0, 1], [0.2, 0, 1], [0.2, 0.1, 1], [0.2, 0.2, 1]];
    assert.deepEqual(annotations.simplifier(coude), [coude[0], coude[2], coude[4]]);
    // Un changement net de pression est gardé.
    const pression = [[0, 0, 1], [0.1, 0, 0.2], [0.2, 0, 1]];
    assert.equal(annotations.simplifier(pression).length, 3);
    assert.deepEqual(annotations.simplifier([[0, 0, 1]]), [[0, 0, 1]]);
  });

  test("arrondir les points", () => {
    assert.deepEqual(annotations.arrondirPoints([[0.1234567, 0.9876543, 0.66666], [0.5, 0.5]]), [
      [0.12346, 0.98765, 0.667],
      [0.5, 0.5, 1],
    ]);
  });

  test("points invalides ignorés", () => {
    assert.deepEqual(annotations.pointsDe({ points: [[0.1, 0.2], ["x", 1], [NaN, 0], [0.3]] }), [[0.1, 0.2]]);
    assert.deepEqual(annotations.pointsDe(null), []);
  });

  test("police et hauteur de ligne des textes", () => {
    assert.equal(annotations.POLICE_TEXTE, "Partitions Noto Sans");
    assert.ok(Math.abs(annotations.HAUTEUR_LIGNE - 1.362) < 1e-9);
    assert.equal(annotations.OPACITE_SURLIGNEUR, 0.35);
  });
});

// ---------------------------------------------------------------------------------------------
// Couches et atténuation de l'autre compte (§5.5, constat WL-04) : comme Peintre.kt sur la tablette.
// ---------------------------------------------------------------------------------------------

/** Un faux contexte 2D qui note la valeur de globalAlpha à chaque dessin (trait, remplissage, texte). */
function fauxContexte() {
  const pile = [];
  const etat = { globalAlpha: 1 };
  const alphas = [];
  const noter = () => alphas.push(Math.round(etat.globalAlpha * 1e6) / 1e6);
  return {
    alphas,
    get globalAlpha() {
      return etat.globalAlpha;
    },
    set globalAlpha(valeur) {
      etat.globalAlpha = valeur;
    },
    save: () => pile.push({ ...etat }),
    restore: () => Object.assign(etat, pile.pop()),
    beginPath() {},
    moveTo() {},
    lineTo() {},
    arc() {},
    translate() {},
    scale() {},
    setLineDash() {},
    stroke: noter,
    fill: noter,
    fillText: noter,
    fillRect: noter,
    strokeRect: noter,
  };
}

describe("couches et atténuation de l'autre compte", () => {
  const moi = "moi";
  const a = (uuid, utilisateur, type) => ({ uuid, utilisateur, type, donnees: {} });

  test("ordre : l'autre compte d'abord, puis les miennes ; les surligneurs dessous dans chaque couche", () => {
    const liste = [
      a("m-trait", moi, "trait"),
      a("a-trait", "autre", "trait"),
      a("m-surl", moi, "surligneur"),
      a("a-texte", "autre", "texte"),
      a("a-surl", "autre", "surligneur"),
      a("m-texte", moi, "texte"),
    ];
    const ordre = annotations.ordreDeDessin(liste, moi, true);
    assert.deepEqual(
      ordre.map((e) => [e.annotation.uuid, e.attenuation]),
      [
        ["a-surl", annotations.ATTENUATION_AUTRE_COMPTE],
        ["a-trait", annotations.ATTENUATION_AUTRE_COMPTE],
        ["a-texte", annotations.ATTENUATION_AUTRE_COMPTE],
        ["m-surl", 1],
        ["m-trait", 1],
        ["m-texte", 1],
      ],
    );
    assert.equal(annotations.ATTENUATION_AUTRE_COMPTE, 0.45);
    // Case « Annotations de l'autre » décochée : les miennes seules ; une Map est acceptée aussi.
    const miennes = annotations.ordreDeDessin(new Map(liste.map((x) => [x.uuid, x])).values(), moi, false);
    assert.deepEqual(miennes.map((e) => e.annotation.uuid), ["m-surl", "m-trait", "m-texte"]);
  });

  test("l'atténuation multiplie l'opacité de chaque type", () => {
    const essais = [
      [{ type: "trait", donnees: { points: [[0.1, 0.1, 1], [0.5, 0.1, 1]], couleur: "#1565C0" } }, 0.45],
      [{ type: "surligneur", donnees: { points: [[0.1, 0.1, 1], [0.5, 0.1, 1]] } }, 0.1575],
      [{ type: "trait", donnees: { points: [[0.1, 0.1, 0.2], [0.3, 0.1, 0.9], [0.5, 0.1, 0.4]] } }, 0.45],
      [{ type: "texte", donnees: { x: 0.1, y: 0.1, texte: "rit." } }, 0.45],
      [{ type: "symbole", donnees: { x: 0.5, y: 0.5, symbole: "f" } }, 0.45],
    ];
    const symboles = () => [{}];
    for (const [annotation, attendu] of essais) {
      const ctx = fauxContexte();
      annotations.dessinerAnnotation(ctx, annotation, MORCEAU, 0, TAILLE, symboles, 0.45);
      assert.ok(ctx.alphas.length > 0, annotation.type);
      for (const alpha of ctx.alphas) assert.equal(alpha, attendu, `${annotation.type} : alpha ${alpha}`);
      // Sans atténuation (mes annotations) : opacité propre.
      const plein = fauxContexte();
      annotations.dessinerAnnotation(plein, annotation, MORCEAU, 0, TAILLE, symboles);
      for (const alpha of plein.alphas) assert.equal(alpha, Math.round((attendu / 0.45) * 1e6) / 1e6, annotation.type);
    }
    // Lien : son cadre et son fond pâlissent aussi.
    const ctx = fauxContexte();
    annotations.dessinerAnnotation(ctx, { type: "lien", donnees: { x: 0.1, y: 0.1, largeur: 0.2, hauteur: 0.1 } }, MORCEAU, 0, TAILLE, null, 0.45);
    assert.ok(ctx.alphas.length >= 2);
    for (const alpha of ctx.alphas) assert.equal(alpha, 0.45);
  });
});
