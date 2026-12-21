/*
 * Géométrie des pages (architecture §5.3 et §5.5) : version JavaScript du lecteur web.
 *
 * Traduction fidèle de serveur/bibliotheque/geometrie.py (l'implémentation de référence) : mêmes
 * fonctions, mêmes noms, mêmes résultats. Les cas de contrats/geometrie_page.json sont rejoués par
 * serveur/lecteur/tests/js/contrats.test.mjs ; si un cas change, on corrige ici ET en Python.
 *
 * Trois repères, tous normalisés de 0 à 1, (0, 0) en haut à gauche, (1, 1) en bas à droite :
 * 1. le repère PDF (points, origine en bas à gauche) ;
 * 2. le repère des annotations (§5.5) : la page telle que la montrent PDFium et pdf.js (CropBox ∩
 *    MediaBox, tournée selon le /Rotate du PDF) ;
 * 3. le repère de lecture (§5.3) : le repère des annotations tourné de la rotation choisie
 *    (Partie.pages[i].rotation), page entière, avant rognage : la page « à l'endroit ».
 * Rotations toujours dans le sens des aiguilles d'une montre, en degrés (0, 90, 180, 270).
 */

export const ROTATIONS = [0, 90, 180, 270];
export const PAGE_ENTIERE = [0, 0, 1, 1];
export const COUPURE_PAR_DEFAUT = 0.5;
export const DISPOSITIONS = ["une_page", "deux_pages", "defilement"];

function estNombre(valeur) {
  return typeof valeur === "number" && Number.isFinite(valeur);
}

// ---------------------------------------------------------------------------------------------
// Repère PDF -> repère des annotations (§5.5)
// ---------------------------------------------------------------------------------------------

/** /Rotate lu dans le PDF -> 0, 90, 180 ou 270 (non multiple de 90 : 0, comme pdf.js). */
export function rotationPdf(valeur) {
  if (valeur === null || valeur === undefined) return 0;
  const entier = Math.trunc(Number(valeur));
  if (entier % 90 !== 0) return 0;
  return ((entier % 360) + 360) % 360;
}

/** [x0, y0, x1, y1] écrite dans n'importe quel ordre -> coins bas-gauche et haut-droit. */
export function normaliserBoite(boite) {
  const [x0, y0, x1, y1] = boite.map(Number);
  return [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
}

/** Partie visible d'une page en points PDF : CropBox ∩ MediaBox (sans CropBox ou vide : MediaBox). */
export function boiteVisible(mediabox, cropbox = null) {
  const media = normaliserBoite(mediabox);
  if (cropbox === null || cropbox === undefined) return media;
  const crop = normaliserBoite(cropbox);
  const inter = [
    Math.max(media[0], crop[0]),
    Math.max(media[1], crop[1]),
    Math.min(media[2], crop[2]),
    Math.min(media[3], crop[3]),
  ];
  if (inter[2] <= inter[0] || inter[3] <= inter[1]) return media;
  return inter;
}

/** (largeur, hauteur) en points du repère des annotations : /Rotate 90 ou 270 échange. */
export function tailleRepere(boite, rotate) {
  const [x0, y0, x1, y1] = normaliserBoite(boite);
  const largeur = x1 - x0;
  const hauteur = y1 - y0;
  const r = rotationPdf(rotate);
  return r === 90 || r === 270 ? [hauteur, largeur] : [largeur, hauteur];
}

function tourner(u, v, rotation) {
  if (rotation === 90) return [1 - v, u];
  if (rotation === 180) return [1 - u, 1 - v];
  if (rotation === 270) return [v, 1 - u];
  return [u, v];
}

function detourner(u, v, rotation) {
  return tourner(u, v, (360 - rotation) % 360);
}

/** Point (x, y) en points PDF -> (u, v) dans le repère des annotations. */
export function pdfVersRepere(point, boite, rotate) {
  const [x0, y0, x1, y1] = normaliserBoite(boite);
  const s = (Number(point[0]) - x0) / (x1 - x0);
  const t = (y1 - Number(point[1])) / (y1 - y0);
  return tourner(s, t, rotationPdf(rotate));
}

/** (u, v) du repère des annotations -> (x, y) en points PDF. */
export function repereVersPdf(point, boite, rotate) {
  const [x0, y0, x1, y1] = normaliserBoite(boite);
  const [s, t] = detourner(Number(point[0]), Number(point[1]), rotationPdf(rotate));
  return [x0 + s * (x1 - x0), y1 - t * (y1 - y0)];
}

// ---------------------------------------------------------------------------------------------
// Repère des annotations <-> repère de lecture (rotation d'affichage, §5.3)
// ---------------------------------------------------------------------------------------------

export function verifierRotation(rotation) {
  const valeur = Math.trunc(Number(rotation || 0));
  if (!ROTATIONS.includes(valeur)) {
    const erreur = new Error(`Rotation ${rotation} impossible : 0, 90, 180 ou 270 degrés.`);
    erreur.code = "rotation";
    throw erreur;
  }
  return valeur;
}

export function versLecture(point, rotation) {
  return tourner(Number(point[0]), Number(point[1]), verifierRotation(rotation));
}

export function depuisLecture(point, rotation) {
  return detourner(Number(point[0]), Number(point[1]), verifierRotation(rotation));
}

export function boiteVersLecture(boite, rotation) {
  const a = versLecture([boite[0], boite[1]], rotation);
  const b = versLecture([boite[2], boite[3]], rotation);
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
}

export function boiteDepuisLecture(boite, rotation) {
  const a = depuisLecture([boite[0], boite[1]], rotation);
  const b = depuisLecture([boite[2], boite[3]], rotation);
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
}

export function tailleLecture(taille, rotation) {
  const largeur = Number(taille[0]);
  const hauteur = Number(taille[1]);
  const r = verifierRotation(rotation);
  return r === 90 || r === 270 ? [hauteur, largeur] : [largeur, hauteur];
}

// ---------------------------------------------------------------------------------------------
// Réglages d'une page (Partie.pages, §5.3)
// ---------------------------------------------------------------------------------------------

/** Une boîte de rognage utilisable (coordonnées ramenées dans [0, 1]), ou null. */
export function boiteValide(boite) {
  if (!Array.isArray(boite) || boite.length !== 4) return null;
  const valeurs = [];
  for (const v of boite) {
    if (typeof v === "boolean" || v === null || v === undefined || v === "") return null;
    const nombre = Number(v);
    if (Number.isNaN(nombre)) return null;
    valeurs.push(Math.min(1, Math.max(0, nombre)));
  }
  const [x0, y0, x1, y1] = valeurs;
  if (x1 <= x0 || y1 <= y0) return null;
  return valeurs;
}

/** Règle 1 : « rognage » sinon « rognage_auto » sinon la page entière (repère des annotations). */
export function boitePage(reglages) {
  const r = reglages || {};
  return boiteValide(r.rognage) || boiteValide(r.rognage_auto) || PAGE_ENTIERE.slice();
}

/** Coupure de la demi-page (repère de lecture) : « coupure » sinon « coupure_auto » sinon 0,5. */
export function coupurePage(reglages) {
  const r = reglages || {};
  for (const cle of ["coupure", "coupure_auto"]) {
    const valeur = r[cle];
    if (estNombre(valeur) && valeur >= 0 && valeur <= 1) return valeur;
  }
  return COUPURE_PAR_DEFAUT;
}

// ---------------------------------------------------------------------------------------------
// Mise en page (§5.3, règles 1 à 4)
// ---------------------------------------------------------------------------------------------

function matrice(rotation, taille, echelle, pageX, pageY) {
  const [largeur, hauteur] = taille;
  const s = echelle;
  if (rotation === 90) return [0, s, -s, 0, pageX + s * hauteur, pageY];
  if (rotation === 180) return [-s, 0, 0, -s, pageX + s * largeur, pageY + s * hauteur];
  if (rotation === 270) return [0, -s, s, 0, pageX, pageY + s * largeur];
  return [s, 0, 0, s, pageX, pageY];
}

/**
 * Place chaque page d'une partie dans une zone (l'écran, ou sa moitié en mode deux pages).
 * pages : [{taille: [l, h] (repère des annotations, en points), rotation, rognage, rognage_auto}].
 * Renvoie pour chaque page : boite, boite_lecture, echelle, x, y, largeur, hauteur, page_x,
 * page_y, page_largeur, page_hauteur, matrice (voir geometrie.py).
 */
export function miseEnPage(pages, largeurZone, hauteurZone, { rognageIndependant = false, defilement = false } = {}) {
  const rotations = pages.map((page) => verifierRotation((page || {}).rotation ?? 0));
  const tailles = pages.map((page, i) => tailleLecture(page.taille, rotations[i]));
  const manuelles = pages.map((page) => boiteValide((page || {}).rognage) !== null);
  let boites = pages.map((page, i) => boiteVersLecture(boitePage(page), rotations[i]));

  // Règle 2 : les pages sans rognage manuel prennent la même largeur (bords des portées alignés).
  if (!rognageIndependant) {
    const automatiques = [];
    pages.forEach((page, i) => {
      const auto = boiteValide((page || {}).rognage_auto);
      if (!manuelles[i] && auto) automatiques.push(boiteVersLecture(auto, rotations[i]));
    });
    if (automatiques.length) {
      const gauche = Math.min(...automatiques.map((b) => b[0]));
      const droite = Math.max(...automatiques.map((b) => b[2]));
      boites = boites.map((b, i) => (manuelles[i] ? b : [gauche, b[1], droite, b[3]]));
    }
  }

  // Règle 3 : une échelle commune, calculée sur les dimensions des boîtes en points.
  const dimensions = boites.map((b, i) => [(b[2] - b[0]) * tailles[i][0], (b[3] - b[1]) * tailles[i][1]]);
  const echellePour = (largeur, hauteur) =>
    defilement ? largeurZone / largeur : Math.min(largeurZone / largeur, hauteurZone / hauteur);
  let echelles;
  if (rognageIndependant) {
    echelles = dimensions.map(([l, h]) => echellePour(l, h));
  } else {
    const commune = echellePour(Math.max(...dimensions.map((d) => d[0])), Math.max(...dimensions.map((d) => d[1])));
    echelles = pages.map(() => commune);
  }

  // Règle 4 : chaque page cadrée sur sa boîte, alignée en haut, centrée horizontalement.
  return pages.map((page, i) => {
    const boite = boites[i];
    const taille = tailles[i];
    const echelle = echelles[i];
    const largeurPx = dimensions[i][0] * echelle;
    const hauteurPx = dimensions[i][1] * echelle;
    const x = (largeurZone - largeurPx) / 2;
    const y = 0;
    const pageX = x - boite[0] * taille[0] * echelle;
    const pageY = y - boite[1] * taille[1] * echelle;
    return {
      boite: boiteDepuisLecture(boite, rotations[i]),
      boite_lecture: boite.slice(),
      echelle,
      x,
      y,
      largeur: largeurPx,
      hauteur: hauteurPx,
      page_x: pageX,
      page_y: pageY,
      page_largeur: taille[0] * echelle,
      page_hauteur: taille[1] * echelle,
      matrice: matrice(rotations[i], page.taille.map(Number), echelle, pageX, pageY),
    };
  });
}

/** Taille de la zone d'une page : l'écran, ou sa moitié en mode deux pages. */
export function zoneAffichage(disposition, ecran) {
  const largeur = Number(ecran[0]);
  const hauteur = Number(ecran[1]);
  if (disposition === "deux_pages") return [largeur / 2, hauteur];
  if (!DISPOSITIONS.includes(disposition)) throw new Error(`Disposition inconnue : ${disposition}`);
  return [largeur, hauteur];
}

/** miseEnPage() avec la zone qui correspond à la disposition (demi-page : une_page). */
export function mettreEnPage(pages, ecran, disposition = "une_page", rognageIndependant = false) {
  const [largeur, hauteur] = zoneAffichage(disposition, ecran);
  return miseEnPage(pages, largeur, hauteur, { rognageIndependant, defilement: disposition === "defilement" });
}

/** Ce que la navigation en défilement doit savoir de chaque page (hauteur affichée, bornes). */
export function pagesDefilement(placements) {
  return placements.map((p) => ({ hauteur: p.hauteur, y0: p.boite_lecture[1], y1: p.boite_lecture[3] }));
}

// ---------------------------------------------------------------------------------------------
// Ce qu'on dessine à l'écran (navigation + mise en page)
// ---------------------------------------------------------------------------------------------

export function decaler(placement, dx, dy) {
  const resultat = { ...placement };
  resultat.x = placement.x + dx;
  resultat.page_x = placement.page_x + dx;
  resultat.y = placement.y + dy;
  resultat.page_y = placement.page_y + dy;
  const [a, b, c, d, e, f] = placement.matrice;
  resultat.matrice = [a, b, c, d, e + dx, f + dy];
  return resultat;
}

function morceau(element, placement, decoupe) {
  return {
    position: element.position,
    page: element.page,
    place: element.place,
    page_x: placement.page_x,
    page_y: placement.page_y,
    page_largeur: placement.page_largeur,
    page_hauteur: placement.page_hauteur,
    echelle: placement.echelle,
    matrice: placement.matrice,
    decoupe: decoupe.map(Number),
  };
}

/**
 * Traduit un écran de la navigation en rectangles à dessiner : {morceaux, separation}.
 * coupures : coupure de chaque page (tableau ou objet indexé par numéro de page).
 * Chaque morceau garde aussi « placement » (la boîte affichée, déplacée) pour le lecteur ; le
 * contrat ne compare que les champs de geometrie.py.
 */
export function dessin(ecranNavigation, placements, ecran, disposition = "une_page", coupures = null) {
  const largeurEcran = Number(ecran[0]);
  const hauteurEcran = Number(ecran[1]);
  const morceaux = [];
  const places = {};
  for (const element of ecranNavigation) places[element.place] = element;

  if (places.haut && places.bas) {
    const haut = places.haut;
    const bas = places.bas;
    const pBas = placements[bas.page];
    const pHaut = placements[haut.page];
    const lesCoupures = coupures || {};
    const ligneDe = (placement, page) => {
      const y0 = placement.boite_lecture[1];
      const y1 = placement.boite_lecture[3];
      const brute = lesCoupures[page];
      const coupure = Math.min(Math.max(brute === undefined || brute === null ? COUPURE_PAR_DEFAUT : brute, y0), y1);
      return placement.y + (coupure - y0) * placement.page_hauteur;
    };
    const separation = ligneDe(pBas, bas.page);
    const basHaut = Math.min(ligneDe(pHaut, haut.page), separation);
    const mHaut = morceau(haut, pHaut, [pHaut.x, pHaut.y, pHaut.x + pHaut.largeur, basHaut]);
    mHaut.placement = pHaut;
    const mBas = morceau(bas, pBas, [pBas.x, separation, pBas.x + pBas.largeur, pBas.y + pBas.hauteur]);
    mBas.placement = pBas;
    morceaux.push(mHaut, mBas);
    return { morceaux, separation };
  }

  for (const element of ecranNavigation) {
    let placement = placements[element.page];
    if (element.place === "droite") placement = decaler(placement, largeurEcran / 2, 0);
    else if (element.place === "defilement") placement = decaler(placement, 0, Number(element.y));
    const decoupe = [
      placement.x,
      Math.max(placement.y, 0),
      placement.x + placement.largeur,
      Math.min(placement.y + placement.hauteur, hauteurEcran),
    ];
    const m = morceau(element, placement, decoupe);
    m.placement = placement;
    morceaux.push(m);
  }
  return { morceaux, separation: null };
}

// ---------------------------------------------------------------------------------------------
// Point touché et tailles des annotations (§5.5)
// ---------------------------------------------------------------------------------------------

/** Point de l'écran (pixels) -> (u, v) du repère des annotations (peut sortir de [0, 1]). */
export function ecranVersRepere(point, placement, rotation) {
  const lecture = [
    (Number(point[0]) - placement.page_x) / placement.page_largeur,
    (Number(point[1]) - placement.page_y) / placement.page_hauteur,
  ];
  return depuisLecture(lecture, rotation);
}

/** Le point (u, v) est-il dans la boîte [x0, y0, x1, y1], bords compris ? */
export function dansBoite(point, boite) {
  return boite[0] <= point[0] && point[0] <= boite[2] && boite[1] <= point[1] && point[1] <= boite[3];
}

/** (u, v) du repère des annotations -> point de l'écran (pixels). */
export function repereVersEcran(point, placement, rotation) {
  const [lu, lv] = versLecture(point, rotation);
  return [placement.page_x + lu * placement.page_largeur, placement.page_y + lv * placement.page_hauteur];
}

/** Largeur dessinée d'un trait : épaisseur × (0,5 + 0,5 × pression) × largeur de page × échelle. */
export function largeurTrait(epaisseur, pression, largeurPage, echelle = 1) {
  const p = pression === null || pression === undefined ? 1 : Math.min(1, Math.max(0, Number(pression)));
  return Number(epaisseur) * (0.5 + 0.5 * p) * Number(largeurPage) * Number(echelle);
}

/** Hauteur d'un texte ou d'un symbole : « taille » est une fraction de la largeur de la page. */
export function tailleAnnotation(taille, largeurPage, echelle = 1) {
  return Number(taille) * Number(largeurPage) * Number(echelle);
}

/** Rectangle d'un lien (x, y, largeur, hauteur) en points (ou pixels avec « echelle »). */
export function rectangleLien(donnees, taillePage, echelle = 1) {
  const largeurPage = Number(taillePage[0]);
  const hauteurPage = Number(taillePage[1]);
  return [
    Number(donnees.x) * largeurPage * echelle,
    Number(donnees.y) * hauteurPage * echelle,
    Number(donnees.largeur) * largeurPage * echelle,
    Number(donnees.hauteur) * hauteurPage * echelle,
  ];
}

/** Comparaison de nombres (ou de listes de nombres) à la tolérance des contrats. */
export function egal(a, b, tolerance = 1e-6) {
  if (Array.isArray(a)) {
    return Array.isArray(b) && a.length === b.length && a.every((x, i) => egal(x, b[i], tolerance));
  }
  if (a === null || a === undefined || b === null || b === undefined) return a === b;
  return Math.abs(Number(a) - Number(b)) <= tolerance;
}
