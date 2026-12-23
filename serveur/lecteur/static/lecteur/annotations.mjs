/*
 * Annotations dans le lecteur web (architecture §5.5) : dessin sur un canevas, toucher (liens,
 * gomme) et simplification des traits. Les tailles suivent contrats/geometrie_page.json (section
 * « tailles ») par les fonctions de geometrie.mjs.
 *
 * « morceau » = un rectangle de l'écran où une page est affichée (geometrie.dessin) : page_x,
 * page_y, page_largeur, page_hauteur (la page entière à l'endroit, en pixels), echelle.
 * « rotation » = la rotation d'affichage de la page (Partie.pages[i].rotation), « taille » = la
 * taille du repère des annotations en points ([largeur, hauteur], donnée par pdf.js).
 *
 * Règles de dessin (§5.5, précisées ici) :
 * - trait et surligneur : chaque point suit la page (rotation comprise) ; largeur = épaisseur ×
 *   (0,5 + 0,5 × pression) × largeur de page ; surligneur à 35 % d'opacité par défaut ;
 * - texte et symbole : seul le point d'ancrage suit la page ; le dessin reste droit à l'écran
 *   (repère de lecture). Texte : (x, y) = coin haut gauche, « taille » = hauteur de ligne (police
 *   Noto Sans : corps = hauteur / 1,362, ligne de base à 1,069 corps sous le haut) ; symbole :
 *   (x, y) = centre, « taille » = hauteur de la boîte 100 × 100 du dessin ;
 * - lien : rectangle (x, y, largeur, hauteur) en fractions de la page, tourné avec elle ;
 * - couches (ordreDeDessin) : l'autre compte d'abord, son opacité multipliée par 0,45, puis les
 *   miennes ; dans chaque couche, les surligneurs sous le reste. Comme CalqueAnnotations.kt et
 *   Peintre.kt sur la tablette (ATTENUATION_AUTRE_COMPTE).
 */
import { largeurTrait, rectangleLien, repereVersEcran, tailleAnnotation } from "./geometrie.mjs";

export const POLICE_TEXTE = "Partitions Noto Sans";
export const ASCENDANTE = 1.069; // métriques de contrats/polices/NotoSans-Regular.ttf (hhea, pour 1 em)
export const HAUTEUR_LIGNE = 1.362; // ascendante + descendante (0,293)
export const OPACITE_SURLIGNEUR = 0.35;
/** Les annotations de l'autre compte sont plus pâles (lecture seule, A3) : même valeur que la tablette. */
export const ATTENUATION_AUTRE_COMPTE = 0.45;

function couleurValide(couleur, defaut = "#000000") {
  return typeof couleur === "string" && /^#[0-9a-fA-F]{6}$/.test(couleur) ? couleur : defaut;
}

function nombre(valeur, defaut) {
  return typeof valeur === "number" && Number.isFinite(valeur) ? valeur : defaut;
}

/** Points [x, y, pression] valides d'un trait. */
export function pointsDe(donnees) {
  const points = Array.isArray(donnees?.points) ? donnees.points : [];
  return points.filter((p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]));
}

const policeTexte = (corps) => `${corps}px "${POLICE_TEXTE}", "Noto Sans", sans-serif`;
let regle = null; // contexte de canevas qui mesure les textes

/** Largeur d'une ligne de texte haute de « hauteur » pixels ; une estimation sans navigateur (tests node). */
export function largeurLigne(ligne, hauteur) {
  if (!globalThis.document) return ligne.length * hauteur * 0.45;
  regle ??= document.createElement("canvas").getContext("2d");
  regle.font = policeTexte(hauteur / HAUTEUR_LIGNE);
  return regle.measureText(ligne).width;
}

/** Rectangle d'écran [x0, y0, x1, y1] d'une annotation (gomme, liens, sélection). */
export function boiteEcran(annotation, morceau, rotation, taille) {
  const d = annotation.donnees || {};
  const type = annotation.type;
  const versEcran = (u, v) => repereVersEcran([u, v], morceau, rotation);
  let coins;
  if (type === "trait" || type === "surligneur") {
    const points = pointsDe(d);
    if (!points.length) return null;
    coins = points.map((p) => versEcran(p[0], p[1]));
    const marge = largeurTrait(nombre(d.epaisseur, 0.003), 1, taille[0], morceau.echelle) / 2;
    const xs = coins.map((c) => c[0]);
    const ys = coins.map((c) => c[1]);
    return [Math.min(...xs) - marge, Math.min(...ys) - marge, Math.max(...xs) + marge, Math.max(...ys) + marge];
  }
  if (type === "lien") {
    const [x, y, l, h] = rectangleLien(
      { x: nombre(d.x, 0), y: nombre(d.y, 0), largeur: nombre(d.largeur, 0), hauteur: nombre(d.hauteur, 0) },
      [1, 1],
    );
    coins = [versEcran(x, y), versEcran(x + l, y + h)];
  } else if (type === "texte" || type === "symbole") {
    const [ax, ay] = versEcran(nombre(d.x, 0), nombre(d.y, 0));
    const hauteur = tailleAnnotation(nombre(d.taille, 0.025), taille[0], morceau.echelle);
    if (type === "symbole") return [ax - hauteur / 2, ay - hauteur / 2, ax + hauteur / 2, ay + hauteur / 2];
    const lignes = String(d.texte || "").split("\n");
    const largeur = Math.max(...lignes.map((ligne) => largeurLigne(ligne, hauteur)));
    return [ax, ay, ax + largeur, ay + hauteur * lignes.length];
  } else {
    return null;
  }
  return [
    Math.min(coins[0][0], coins[1][0]),
    Math.min(coins[0][1], coins[1][1]),
    Math.max(coins[0][0], coins[1][0]),
    Math.max(coins[0][1], coins[1][1]),
  ];
}

function distanceSegment(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const longueur = dx * dx + dy * dy;
  let t = longueur ? ((px - ax) * dx + (py - ay) * dy) / longueur : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Le point d'écran touche-t-il l'annotation (à « rayon » pixels près) ? */
export function touche(annotation, point, morceau, rotation, taille, rayon = 10) {
  const d = annotation.donnees || {};
  if (annotation.type === "trait" || annotation.type === "surligneur") {
    const points = pointsDe(d).map((p) => repereVersEcran([p[0], p[1]], morceau, rotation));
    if (!points.length) return false;
    const demiLargeur = largeurTrait(nombre(d.epaisseur, 0.003), 1, taille[0], morceau.echelle) / 2;
    if (points.length === 1) return Math.hypot(point[0] - points[0][0], point[1] - points[0][1]) <= rayon + demiLargeur;
    for (let i = 1; i < points.length; i += 1) {
      const [ax, ay] = points[i - 1];
      const [bx, by] = points[i];
      if (distanceSegment(point[0], point[1], ax, ay, bx, by) <= rayon + demiLargeur) return true;
    }
    return false;
  }
  const boite = boiteEcran(annotation, morceau, rotation, taille);
  if (!boite) return false;
  return point[0] >= boite[0] - rayon && point[0] <= boite[2] + rayon && point[1] >= boite[1] - rayon && point[1] <= boite[3] + rayon;
}

/**
 * Simplifie un trait (Ramer-Douglas-Peucker sur x et y, tolérance en fraction de la page) :
 * moins de points à envoyer, même dessin. Le premier et le dernier point restent.
 */
export function simplifier(points, tolerance = 0.0004) {
  if (points.length <= 2) return points.slice();
  const garder = new Array(points.length).fill(false);
  garder[0] = true;
  garder[points.length - 1] = true;
  const pile = [[0, points.length - 1]];
  while (pile.length) {
    const [debut, fin] = pile.pop();
    let pire = -1;
    let indice = -1;
    for (let i = debut + 1; i < fin; i += 1) {
      const distance = distanceSegment(points[i][0], points[i][1], points[debut][0], points[debut][1], points[fin][0], points[fin][1]);
      // La pression compte aussi : un point où elle change nettement est gardé.
      const ecartPression = Math.abs((points[i][2] ?? 1) - ((points[debut][2] ?? 1) + (points[fin][2] ?? 1)) / 2);
      const score = Math.max(distance, ecartPression > 0.15 ? tolerance * 2 : 0);
      if (score > pire) {
        pire = score;
        indice = i;
      }
    }
    if (pire > tolerance && indice > 0) {
      garder[indice] = true;
      pile.push([debut, indice], [indice, fin]);
    }
  }
  return points.filter((_, i) => garder[i]);
}

/** Arrondit les coordonnées d'un trait (5 décimales : moins d'un centième de point sur une page A4). */
export function arrondirPoints(points) {
  const r = (v, n) => Math.round(v * 10 ** n) / 10 ** n;
  return points.map((p) => [r(p[0], 5), r(p[1], 5), r(p[2] ?? 1, 3)]);
}

// ---------------------------------------------------------------------------------------------
// Dessin
// ---------------------------------------------------------------------------------------------

/**
 * L'ordre de dessin d'une page (§5.5) : [{annotation, attenuation}], l'autre compte d'abord
 * (attenuation 0,45, seulement si autresVisibles), puis les miennes (1) ; dans chaque couche, les
 * surligneurs d'abord. Tri stable : à égalité, l'ordre reçu est gardé.
 */
export function ordreDeDessin(annotations, moi, autresVisibles) {
  const liste = [];
  for (const annotation of annotations) {
    const mienne = annotation.utilisateur === moi;
    if (!mienne && !autresVisibles) continue;
    liste.push({ annotation, attenuation: mienne ? 1 : ATTENUATION_AUTRE_COMPTE, rang: liste.length });
  }
  const couche = (e) => (e.attenuation === 1 ? 2 : 0) + (e.annotation.type === "surligneur" ? 0 : 1);
  liste.sort((a, b) => couche(a) - couche(b) || a.rang - b.rang);
  return liste.map(({ annotation, attenuation }) => ({ annotation, attenuation }));
}

function dessinerTrait(ctx, d, morceau, rotation, taille, surligneur) {
  const points = pointsDe(d);
  if (!points.length) return;
  const ecran = points.map((p) => repereVersEcran([p[0], p[1]], morceau, rotation));
  const epaisseur = nombre(d.epaisseur, surligneur ? 0.015 : 0.003);
  const opacite = Math.min(1, Math.max(0, nombre(d.opacite, surligneur ? OPACITE_SURLIGNEUR : 1)));
  ctx.save();
  ctx.strokeStyle = couleurValide(d.couleur);
  ctx.fillStyle = couleurValide(d.couleur);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.globalAlpha *= opacite; // l'atténuation de l'autre compte est déjà dans globalAlpha
  const pressions = points.map((p) => (p.length > 2 && Number.isFinite(p[2]) ? p[2] : 1));
  const constante = pressions.every((p) => Math.abs(p - pressions[0]) < 1e-3);
  if (ecran.length === 1) {
    const rayon = largeurTrait(epaisseur, pressions[0], taille[0], morceau.echelle) / 2;
    ctx.beginPath();
    ctx.arc(ecran[0][0], ecran[0][1], rayon, 0, Math.PI * 2);
    ctx.fill();
  } else if (constante || ctx.globalAlpha < 1) {
    // Une seule ligne (aucun recouvrement qui foncerait un surligneur aux jointures).
    const moyenne = pressions.reduce((s, p) => s + p, 0) / pressions.length;
    ctx.lineWidth = largeurTrait(epaisseur, moyenne, taille[0], morceau.echelle);
    ctx.beginPath();
    ctx.moveTo(ecran[0][0], ecran[0][1]);
    for (const [x, y] of ecran.slice(1)) ctx.lineTo(x, y);
    ctx.stroke();
  } else {
    // Largeur variable : un segment à la fois, à la pression moyenne de ses deux bouts.
    for (let i = 1; i < ecran.length; i += 1) {
      ctx.lineWidth = largeurTrait(epaisseur, (pressions[i - 1] + pressions[i]) / 2, taille[0], morceau.echelle);
      ctx.beginPath();
      ctx.moveTo(ecran[i - 1][0], ecran[i - 1][1]);
      ctx.lineTo(ecran[i][0], ecran[i][1]);
      ctx.stroke();
    }
  }
  ctx.restore();
}

function dessinerTexte(ctx, d, morceau, rotation, taille) {
  const texte = String(d.texte || "");
  if (!texte) return;
  const [ax, ay] = repereVersEcran([nombre(d.x, 0), nombre(d.y, 0)], morceau, rotation);
  const hauteur = tailleAnnotation(nombre(d.taille, 0.025), taille[0], morceau.echelle);
  const corps = hauteur / HAUTEUR_LIGNE;
  ctx.save();
  ctx.fillStyle = couleurValide(d.couleur);
  ctx.font = policeTexte(corps);
  ctx.textBaseline = "alphabetic";
  texte.split("\n").forEach((ligne, numero) => ctx.fillText(ligne, ax, ay + numero * hauteur + ASCENDANTE * corps));
  ctx.restore();
}

function dessinerSymbole(ctx, d, morceau, rotation, taille, symboles) {
  const chemins = symboles?.(d.symbole);
  if (!chemins) return;
  const [cx, cy] = repereVersEcran([nombre(d.x, 0), nombre(d.y, 0)], morceau, rotation);
  const hauteur = tailleAnnotation(nombre(d.taille, 0.04), taille[0], morceau.echelle);
  const echelle = hauteur / 100;
  ctx.save();
  ctx.translate(cx - 50 * echelle, cy - 50 * echelle);
  ctx.scale(echelle, echelle);
  ctx.fillStyle = couleurValide(d.couleur);
  for (const chemin of chemins) ctx.fill(chemin, "nonzero");
  ctx.restore();
}

function dessinerLien(ctx, annotation, morceau, rotation, taille) {
  const boite = boiteEcran(annotation, morceau, rotation, taille);
  if (!boite) return;
  const [x0, y0, x1, y1] = boite;
  ctx.save();
  ctx.fillStyle = "rgba(31, 58, 95, 0.10)";
  ctx.strokeStyle = "rgba(31, 58, 95, 0.75)";
  ctx.lineWidth = 1.5;
  ctx.setLineDash([5, 3]);
  ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
  const libelle = String(annotation.donnees?.libelle || "");
  if (libelle) {
    const corps = Math.max(11, Math.min(18, (y1 - y0) * 0.5));
    ctx.setLineDash([]);
    ctx.fillStyle = "rgba(31, 58, 95, 0.95)";
    ctx.font = `600 ${corps}px system-ui, sans-serif`;
    ctx.textBaseline = "top";
    ctx.fillText(libelle, x0 + 4, y0 + 3, Math.max(10, x1 - x0 - 8));
  }
  ctx.restore();
}

/**
 * Dessine une annotation ({type, donnees}) sur le canevas, dans le morceau d'écran de sa page.
 * symboles : fonction nom -> liste de Path2D (ou null si inconnu).
 * attenuation : multiplie toutes les opacités (ATTENUATION_AUTRE_COMPTE pour l'autre compte).
 */
export function dessinerAnnotation(ctx, annotation, morceau, rotation, taille, symboles = null, attenuation = 1) {
  const d = annotation.donnees || {};
  ctx.save();
  ctx.globalAlpha = attenuation;
  try {
    dessinerSelonType(ctx, annotation, d, morceau, rotation, taille, symboles);
  } finally {
    ctx.restore();
  }
}

function dessinerSelonType(ctx, annotation, d, morceau, rotation, taille, symboles) {
  switch (annotation.type) {
    case "trait":
      dessinerTrait(ctx, d, morceau, rotation, taille, false);
      break;
    case "surligneur":
      dessinerTrait(ctx, d, morceau, rotation, taille, true);
      break;
    case "texte":
      dessinerTexte(ctx, d, morceau, rotation, taille);
      break;
    case "symbole":
      dessinerSymbole(ctx, d, morceau, rotation, taille, symboles);
      break;
    case "lien":
      dessinerLien(ctx, annotation, morceau, rotation, taille);
      break;
    default:
      break; // type inconnu (version plus récente) : ignoré (§6.7)
  }
}
