/*
 * Thèmes de lecture (cahier des charges L5, architecture §8.4 et §12.5) : original, sépia, gris
 * clair, anthracite, noir (inversé), contraste élevé.
 *
 * Chaque thème est une matrice de couleurs (comme ColorMatrix sur Android), appliquée aux pixels
 * de la page rendue par pdf.js. Pour tous les thèmes sauf « original » et « contraste », on passe par
 * la luminance L = 0,299 R + 0,587 G + 0,114 B (de 0 à 255) : le blanc du papier devient la couleur
 * « papier » du thème, le noir de l'encre la couleur « encre », et les gris entre les deux
 * (« bichromie »). « Contraste élevé » : seuil global par page t (méthode d'Otsu sur l'histogramme
 * de luminance d'une copie de 256 px de large), puis gain 16 et décalage −16·t, même valeur sur R, V
 * et B : tout ce qui est plus sombre que t devient noir, ce qui dépasse t + 16 devient blanc.
 *
 * Fonctions pures (testées par node : lecteur/tests/js/themes.test.mjs).
 */

export const THEMES = {
  original: { nom: "Original", papier: null, encre: null, inverse: false },
  sepia: { nom: "Sépia", papier: [244, 236, 216], encre: [59, 47, 37], inverse: false },
  gris_clair: { nom: "Gris clair", papier: [218, 218, 218], encre: [20, 20, 20], inverse: false },
  anthracite: { nom: "Anthracite", papier: [43, 45, 48], encre: [226, 226, 226], inverse: true },
  noir: { nom: "Noir", papier: [0, 0, 0], encre: [255, 255, 255], inverse: true },
  contraste: { nom: "Contraste élevé", papier: [255, 255, 255], encre: [0, 0, 0], inverse: false },
};
export const THEME_PAR_DEFAUT = "original";

export const GAIN_CONTRASTE = 16;
export const LARGEUR_ANALYSE = 256;

export function luminance(r, g, b) {
  return 0.299 * r + 0.587 * g + 0.114 * b;
}

/** Couleur CSS du fond autour des pages pour un thème (le « papier »). */
export function couleurFond(theme) {
  const t = THEMES[theme] || THEMES.original;
  const [r, g, b] = t.papier || [255, 255, 255];
  return `rgb(${r}, ${g}, ${b})`;
}

/** Vrai si le thème inverse l'encre (anthracite, noir) : les annotations sont alors inversées aussi. */
export function estInverse(theme) {
  return Boolean((THEMES[theme] || THEMES.original).inverse);
}

/** Histogramme de luminance (256 cases) de pixels RVBA (Uint8ClampedArray ou tableau). */
export function histogramme(pixels) {
  const cases = new Array(256).fill(0);
  for (let i = 0; i < pixels.length; i += 4) {
    cases[Math.min(255, Math.max(0, Math.round(luminance(pixels[i], pixels[i + 1], pixels[i + 2]))))] += 1;
  }
  return cases;
}

/**
 * Seuil d'Otsu : t qui sépare au mieux l'encre (≤ t) du papier (> t), en maximisant la variance
 * entre les deux classes. Page uniforme : 127.
 */
export function seuilOtsu(cases) {
  const total = cases.reduce((somme, n) => somme + n, 0);
  if (!total) return 127;
  let sommeTotale = 0;
  for (let i = 0; i < 256; i += 1) sommeTotale += i * cases[i];
  let poidsFond = 0;
  let sommeFond = 0;
  let meilleur = -1;
  let seuil = 127;
  for (let t = 0; t < 256; t += 1) {
    poidsFond += cases[t];
    if (!poidsFond) continue;
    const poidsAvant = total - poidsFond;
    if (!poidsAvant) break;
    sommeFond += t * cases[t];
    const moyenneFond = sommeFond / poidsFond;
    const moyenneAvant = (sommeTotale - sommeFond) / poidsAvant;
    const variance = poidsFond * poidsAvant * (moyenneFond - moyenneAvant) ** 2;
    if (variance > meilleur) {
      meilleur = variance;
      seuil = t;
    }
  }
  return seuil;
}

/**
 * Matrice 4 × 5 du thème (lignes R, V, B, A ; colonnes R, V, B, A, décalage en 0..255), comme
 * android.graphics.ColorMatrix. « seuil » ne sert qu'au contraste élevé. null pour « original ».
 */
export function matriceTheme(theme, seuil = 127) {
  const t = THEMES[theme];
  if (!t || theme === "original") return null;
  const lignes = [];
  if (theme === "contraste") {
    for (let canal = 0; canal < 3; canal += 1) {
      lignes.push([0.299 * GAIN_CONTRASTE, 0.587 * GAIN_CONTRASTE, 0.114 * GAIN_CONTRASTE, 0, -GAIN_CONTRASTE * seuil]);
    }
  } else {
    for (let canal = 0; canal < 3; canal += 1) {
      const k = (t.papier[canal] - t.encre[canal]) / 255;
      lignes.push([0.299 * k, 0.587 * k, 0.114 * k, 0, t.encre[canal]]);
    }
  }
  lignes.push([0, 0, 0, 1, 0]);
  return lignes;
}

/** Applique une matrice à des pixels RVBA, sur place (les valeurs sont bornées à 0..255). */
export function appliquerMatrice(pixels, matrice) {
  if (!matrice) return pixels;
  const [r, g, b] = matrice;
  for (let i = 0; i < pixels.length; i += 4) {
    const R = pixels[i];
    const G = pixels[i + 1];
    const B = pixels[i + 2];
    pixels[i] = r[0] * R + r[1] * G + r[2] * B + r[4];
    pixels[i + 1] = g[0] * R + g[1] * G + g[2] * B + g[4];
    pixels[i + 2] = b[0] * R + b[1] * G + b[2] * B + b[4];
    if (!(pixels instanceof Uint8ClampedArray)) {
      for (let c = 0; c < 3; c += 1) pixels[i + c] = Math.min(255, Math.max(0, Math.round(pixels[i + c])));
    }
  }
  return pixels;
}
