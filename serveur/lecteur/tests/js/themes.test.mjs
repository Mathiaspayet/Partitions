/*
 * Thèmes de lecture (themes.mjs) : couleurs du papier et de l'encre, seuil d'Otsu du contraste
 * élevé, matrices de couleurs (mêmes valeurs que ColorMatrix côté Android, architecture §12.5).
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as themes from "../../static/lecteur/themes.mjs";

function pixel(theme, r, g, b, seuil = 127) {
  const pixels = new Uint8ClampedArray([r, g, b, 255]);
  themes.appliquerMatrice(pixels, themes.matriceTheme(theme, seuil));
  return Array.from(pixels);
}

describe("thèmes", () => {
  test("les six thèmes du cahier des charges", () => {
    assert.deepEqual(Object.keys(themes.THEMES), ["original", "sepia", "gris_clair", "anthracite", "noir", "contraste"]);
    assert.equal(themes.THEME_PAR_DEFAUT, "original");
    assert.equal(themes.matriceTheme("original"), null);
    assert.equal(themes.matriceTheme("inconnu"), null);
  });

  test("le blanc devient le papier, le noir devient l'encre", () => {
    for (const [nom, theme] of Object.entries(themes.THEMES)) {
      if (nom === "original" || nom === "contraste") continue;
      assert.deepEqual(pixel(nom, 255, 255, 255), [...theme.papier, 255], `${nom} : papier`);
      assert.deepEqual(pixel(nom, 0, 0, 0), [...theme.encre, 255], `${nom} : encre`);
    }
    // Gris moyen : entre les deux (bichromie).
    const [r] = pixel("noir", 128, 128, 128);
    assert.ok(r > 100 && r < 160, String(r));
  });

  test("l'alpha ne change jamais", () => {
    const pixels = new Uint8ClampedArray([10, 20, 30, 77]);
    themes.appliquerMatrice(pixels, themes.matriceTheme("sepia"));
    assert.equal(pixels[3], 77);
  });

  test("contraste élevé : sous le seuil noir, au-dessus de seuil + 16 blanc", () => {
    assert.deepEqual(pixel("contraste", 100, 100, 100, 150), [0, 0, 0, 255]);
    assert.deepEqual(pixel("contraste", 150, 150, 150, 150), [0, 0, 0, 255]);
    assert.deepEqual(pixel("contraste", 166, 166, 166, 150), [255, 255, 255, 255]);
    assert.deepEqual(pixel("contraste", 158, 158, 158, 150), [128, 128, 128, 255]);
    const ligne = themes.matriceTheme("contraste", 150)[0];
    assert.equal(ligne[4], -16 * 150);
    assert.ok(Math.abs(ligne[0] + ligne[1] + ligne[2] - themes.GAIN_CONTRASTE) < 1e-9);
  });

  test("tableaux ordinaires : valeurs arrondies et bornées", () => {
    const pixels = [255, 255, 255, 255, 0, 0, 0, 255];
    themes.appliquerMatrice(pixels, themes.matriceTheme("contraste", 10));
    assert.deepEqual(pixels, [255, 255, 255, 255, 0, 0, 0, 255]);
  });

  test("seuil d'Otsu", () => {
    const cases = new Array(256).fill(0);
    assert.equal(themes.seuilOtsu(cases), 127); // page vide
    cases[30] = 100; // encre
    cases[230] = 900; // papier
    const seuil = themes.seuilOtsu(cases);
    assert.ok(seuil >= 30 && seuil < 230, String(seuil));
    // Page uniforme : pas de séparation possible.
    const uniforme = new Array(256).fill(0);
    uniforme[200] = 50;
    assert.equal(themes.seuilOtsu(uniforme), 127);
  });

  test("histogramme de luminance", () => {
    const cases = themes.histogramme(new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255, 255, 0, 0, 255]));
    assert.equal(cases[255], 1);
    assert.equal(cases[0], 1);
    assert.equal(cases[Math.round(0.299 * 255)], 1);
    assert.equal(cases.reduce((a, b) => a + b, 0), 3);
  });

  test("fond et inversion des annotations", () => {
    assert.equal(themes.couleurFond("original"), "rgb(255, 255, 255)");
    assert.equal(themes.couleurFond("anthracite"), "rgb(43, 45, 48)");
    assert.equal(themes.couleurFond("inconnu"), "rgb(255, 255, 255)");
    assert.deepEqual(
      Object.keys(themes.THEMES).filter(themes.estInverse),
      ["anthracite", "noir"],
    );
  });
});
