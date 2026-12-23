/*
 * Sélection au lasso, déplacement et rectangle des liens (architecture §8.4) : les règles de l'appli
 * (noyau, annotations/Encre.kt, classe Selection). Tout se calcule en pixels de l'écran, sur la page telle
 * qu'on la voit (« morceau » : agrandie ou non, « rotation » : tournée ou non), puis revient au repère des
 * annotations (§5.5). Fonctions pures, testées par node.
 */
import { boiteEcran, pointsDe } from "./annotations.mjs";
import { ecranVersRepere, repereVersEcran } from "./geometrie.mjs";

const ENCRE = ["trait", "surligneur"];
const borner = (v) => Math.min(1, Math.max(0, v));
/** 5 décimales, comme tout ce qui est enregistré : bien moins d'un pixel. */
export const arrondir = (v) => Math.round(v * 1e5) / 1e5;

/** Un point de l'écran dans le repère de la page, jamais en dehors d'elle. */
export function pointDePage(point, morceau, rotation) {
  return ecranVersRepere(point, morceau, rotation).map((v) => arrondir(borner(v)));
}

/** Le plus grand côté du rectangle qui contient ces points. */
export function etendue(points) {
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  return Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
}

/** Le point est-il dans le polygone ? (règle pair-impair) */
export function dansPolygone([x, y], polygone) {
  let dedans = false;
  for (let i = 0, j = polygone.length - 1; i < polygone.length; j = i, i += 1) {
    const [ax, ay] = polygone[i];
    const [bx, by] = polygone[j];
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) dedans = !dedans;
  }
  return dedans;
}

/**
 * Les annotations entourées par le lasso (points de l'écran) : un trait si la moitié au moins de ses points
 * y est, le reste si le milieu y est.
 */
export function entourees(annotations, lasso, morceau, rotation, taille) {
  if (lasso.length < 3) return [];
  return annotations.filter((annotation) => {
    if (ENCRE.includes(annotation.type)) {
      const points = pointsDe(annotation.donnees);
      const dedans = points.filter((p) => dansPolygone(repereVersEcran(p, morceau, rotation), lasso));
      return points.length > 0 && dedans.length * 2 >= points.length;
    }
    const boite = boiteEcran(annotation, morceau, rotation, taille);
    return Boolean(boite) && dansPolygone([(boite[0] + boite[2]) / 2, (boite[1] + boite[3]) / 2], lasso);
  });
}

/** Le rectangle d'écran [x0, y0, x1, y1] qui contient toutes ces annotations, ou null. */
export function emprise(annotations, morceau, rotation, taille) {
  const boites = annotations.map((a) => boiteEcran(a, morceau, rotation, taille)).filter(Boolean);
  if (!boites.length) return null;
  const bord = (i, choisir) => choisir(...boites.map((b) => b[i]));
  return [bord(0, Math.min), bord(1, Math.min), bord(2, Math.max), bord(3, Math.max)];
}

/** Le cadre de la sélection autour de son emprise, avec une marge et jamais plus petit qu'une cible du doigt. */
export function cadreAutour([x0, y0, x1, y1], marge = 8, cible = 0) {
  const large = Math.max(marge, (cible - (x1 - x0)) / 2);
  const haut = Math.max(marge, (cible - (y1 - y0)) / 2);
  return [x0 - large, y0 - haut, x1 + large, y1 + haut];
}

/**
 * Déplace des annotations de (dx, dy) pixels : Map uuid -> nouveau dessin. Le déplacement est réduit pour
 * que toutes restent dans la page ; pression et champs inconnus (version plus récente, §6.7) sont gardés.
 */
export function deplacer(annotations, dx, dy, morceau, rotation, taille) {
  const boite = emprise(annotations, morceau, rotation, taille);
  if (boite) {
    const { page_x: px, page_y: py, page_largeur: pl, page_hauteur: ph } = morceau;
    dx = Math.min(Math.max(dx, -Math.max(0, boite[0] - px)), Math.max(0, px + pl - boite[2]));
    dy = Math.min(Math.max(dy, -Math.max(0, boite[1] - py)), Math.max(0, py + ph - boite[3]));
  }
  const [u0, v0] = ecranVersRepere([0, 0], morceau, rotation);
  const [u1, v1] = ecranVersRepere([dx, dy], morceau, rotation);
  const [du, dv] = [u1 - u0, v1 - v0];
  const resultat = new Map();
  for (const { uuid, type, donnees } of annotations) {
    if (ENCRE.includes(type)) {
      const points = pointsDe(donnees).map(([x, y, ...reste]) => [arrondir(x + du), arrondir(y + dv), ...reste]);
      resultat.set(uuid, { ...donnees, points });
    } else resultat.set(uuid, { ...donnees, x: arrondir((donnees.x || 0) + du), y: arrondir((donnees.y || 0) + dv) });
  }
  return resultat;
}

/** Le rectangle tracé entre deux points de l'écran, dans le repère de la page (tournée ou non). */
export function rectangleDePage(a, b, morceau, rotation) {
  const [p, q] = [pointDePage(a, morceau, rotation), pointDePage(b, morceau, rotation)];
  const [x, y] = [Math.min(p[0], q[0]), Math.min(p[1], q[1])];
  return { x, y, largeur: arrondir(Math.abs(p[0] - q[0])), hauteur: arrondir(Math.abs(p[1] - q[1])) };
}
