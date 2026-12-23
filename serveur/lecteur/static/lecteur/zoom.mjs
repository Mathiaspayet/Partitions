/*
 * Agrandissement de la partition (architecture §8.4) : fonctions pures, testées par node
 * (tests/js/zoom.test.mjs).
 *
 * Le zoom est une transformation propre à l'écran, appliquée APRÈS la mise en page partagée
 * (geometrie.mjs, contrats/) : un point p de la mise en page est montré en z × p + (x, y). La mise en
 * page n'en sait rien ; page entière (AUCUN), rien ne change, au pixel près.
 *
 * - zoom : {z, x, y} ; z de 1 (page entière) à ZOOM_MAX ;
 * - papier : [x0, y0, x1, y1], le rectangle de tout ce qu'on peut regarder dans la mise en page (la
 *   page, les deux pages, ou toute la colonne en défilement) ;
 * - ecran : [largeur, hauteur] de la scène, en pixels CSS.
 */

export const AUCUN = Object.freeze({ z: 1, x: 0, y: 0 });
export const ZOOM_MAX = 4;
/** En dessous, les doigts levés, on revient exactement à la page entière. */
export const SEUIL_PAGE_ENTIERE = 1.05;
/** Ce que donnent les boutons « moins » et « plus ». */
export const PALIERS = [1, 1.25, 1.5, 2, 2.5, 3, 4];
/** Deux doigts très proches (une paume) : leur écart n'est pas compté sous cette valeur (pixels). */
const ECART_MIN = 40;

export function agrandi(zoom) {
  return zoom.z > 1;
}

function entre(valeur, minimum, maximum) {
  return Math.min(Math.max(valeur, minimum), maximum);
}

/**
 * Place permise sur un axe. Papier plus grand que l'écran : il le couvre toujours (jamais de vide au
 * bord). Papier plus petit : les blancs gardent leurs proportions de la page entière (page centrée :
 * elle le reste ; page en haut : elle y reste), donc rien ne saute au début du pincement.
 */
function bornerAxe(t, z, debut, fin, longueur) {
  const taille = (fin - debut) * z;
  if (taille >= longueur) return entre(t, longueur - fin * z, -debut * z);
  const blancs = debut + (longueur - fin);
  return (blancs > 0 ? ((longueur - taille) * debut) / blancs : 0) - debut * z;
}

/** Le même zoom, ramené entre 1 et ZOOM_MAX et sans sortir du papier. */
export function borner(zoom, papier, ecran) {
  const z = entre(zoom.z, 1, ZOOM_MAX);
  return {
    z,
    x: bornerAxe(zoom.x, z, papier[0], papier[2], ecran[0]),
    y: bornerAxe(zoom.y, z, papier[1], papier[3], ecran[1]),
  };
}

/** Agrandit à z en gardant sous « centre » le point du papier qui y est. */
export function agrandirVers(zoom, z, centre, papier, ecran) {
  const nouveau = entre(z, 1, ZOOM_MAX);
  const rapport = nouveau / zoom.z;
  return borner(
    { z: nouveau, x: centre[0] - (centre[0] - zoom.x) * rapport, y: centre[1] - (centre[1] - zoom.y) * rapport },
    papier,
    ecran,
  );
}

export function deplacer(zoom, dx, dy, papier, ecran) {
  return borner({ z: zoom.z, x: zoom.x + dx, y: zoom.y + dy }, papier, ecran);
}

const milieu = ([a, b]) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
const ecart = ([a, b]) => Math.max(ECART_MIN, Math.hypot(a[0] - b[0], a[1] - b[1]));

/**
 * Pincement : « avant » et « apres » sont les places [[x, y], [x, y]] des deux doigts, « zoom » celui
 * du début du geste. Le papier qui était entre les doigts reste entre les doigts : ils agrandissent en
 * s'écartant et déplacent en glissant.
 */
export function pincer(zoom, avant, apres, papier, ecran) {
  const z = entre((zoom.z * ecart(apres)) / ecart(avant), 1, ZOOM_MAX);
  const [ax, ay] = milieu(avant);
  const [bx, by] = milieu(apres);
  const rapport = z / zoom.z;
  return borner({ z, x: bx - (ax - zoom.x) * rapport, y: by - (ay - zoom.y) * rapport }, papier, ecran);
}

/** Fin d'un geste : près de 1, la page entière exactement. */
export function terminer(zoom, papier, ecran) {
  return zoom.z < SEUIL_PAGE_ENTIERE ? agrandirVers(zoom, 1, [0, 0], papier, ecran) : borner(zoom, papier, ecran);
}

/** Page tournée : même agrandissement, même place en largeur, haut de la nouvelle page. */
export function enHaut(zoom, papier, ecran) {
  return borner({ z: zoom.z, x: zoom.x, y: -papier[1] * zoom.z }, papier, ecran);
}

/** Palier suivant (sens = 1) ou précédent (sens = -1) des boutons. */
export function palier(z, sens) {
  if (sens > 0) return PALIERS.find((p) => p > z + 0.01) ?? ZOOM_MAX;
  return PALIERS.filter((p) => p < z - 0.01).pop() ?? 1;
}

/** Facteur d'un cran de molette avec Ctrl (ou d'un pincement sur le pavé tactile de l'ordinateur). */
export function facteurMolette(delta) {
  return Math.exp(-entre(delta, -25, 25) * 0.01);
}

/** Transformation CSS qui amène ce qui a été dessiné au zoom « de » à sa place au zoom « vers ». */
export function transformationCss(vers, de = AUCUN) {
  const k = vers.z / de.z;
  const dx = vers.x - de.x * k;
  const dy = vers.y - de.y * k;
  return k === 1 && Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6 ? "" : `translate(${dx}px, ${dy}px) scale(${k})`;
}

// ---------------------------------------------------------------------------------------------
// Morceaux d'écran (geometrie.dessin) agrandis
// ---------------------------------------------------------------------------------------------

function matriceAgrandie([a, b, c, d, e, f], { z, x, y }) {
  return [a * z, b * z, c * z, d * z, e * z + x, f * z + y];
}

/**
 * Un morceau d'écran tel qu'on le voit agrandi. Il garde les mêmes champs, donc toucher, gomme, texte,
 * liens et traits (ecranVersRepere, repereVersEcran, tailles) tombent juste sans rien savoir du zoom.
 */
export function agrandirMorceau(morceau, zoom) {
  const { z, x, y } = zoom;
  const cadre = (p) => ({
    page_x: p.page_x * z + x,
    page_y: p.page_y * z + y,
    page_largeur: p.page_largeur * z,
    page_hauteur: p.page_hauteur * z,
    echelle: p.echelle * z,
    matrice: matriceAgrandie(p.matrice, zoom),
  });
  const { placement, decoupe } = morceau;
  return {
    ...morceau,
    ...cadre(morceau),
    decoupe: [decoupe[0] * z + x, decoupe[1] * z + y, decoupe[2] * z + x, decoupe[3] * z + y],
    placement: {
      ...placement,
      ...cadre(placement),
      x: placement.x * z + x,
      y: placement.y * z + y,
      largeur: placement.largeur * z,
      hauteur: placement.hauteur * z,
    },
  };
}

/**
 * La partie visible d'un morceau agrandi, à redessiner nette : {cadre: [x0, y0, x1, y1], placement} ou
 * null. « placement » (pixels entiers autour du cadre) se donne à Rendu comme celui d'une page : le
 * canevas n'a jamais que la taille de l'écran, quel que soit l'agrandissement.
 */
export function regionVisible(morceau, ecran) {
  const [x0, y0, x1, y1] = morceau.decoupe;
  const cadre = [Math.max(x0, 0), Math.max(y0, 0), Math.min(x1, ecran[0]), Math.min(y1, ecran[1])];
  if (cadre[2] - cadre[0] < 1 || cadre[3] - cadre[1] < 1) return null;
  const x = Math.floor(cadre[0]);
  const y = Math.floor(cadre[1]);
  return {
    cadre,
    placement: { x, y, largeur: Math.ceil(cadre[2]) - x, hauteur: Math.ceil(cadre[3]) - y, matrice: morceau.matrice },
  };
}
