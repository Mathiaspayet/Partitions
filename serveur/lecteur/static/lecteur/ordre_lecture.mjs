/*
 * Ordre de lecture d'une partie (architecture §5.3) : version JavaScript du lecteur web.
 *
 * Traduction de serveur/bibliotheque/ordre_lecture.py : « 1-3, 1-2, 4 » (numéros de pages à partir
 * de 1) <-> [0, 1, 2, 0, 1, 3] (index à partir de 0). Cas communs : contrats/ordre_lecture.json.
 */

export const NOMBRE_MAX_POSITIONS = 1000;

const ELEMENT = /^(\d+)(?:\s*[-–—]\s*(\d+))?$/;

/** Erreur de saisie ; « code » : syntaxe, page_hors_limites, plage_inversee, trop_long. */
export class ErreurOrdreLecture extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

function elements(texte) {
  // Les espaces autour d'un tiret font partie de la plage : « 1 - 3 » = « 1-3 ».
  const compact = texte.trim().replace(/\s*([-–—])\s*/g, "$1");
  return compact.split(/[\s,;]+/).filter((element) => element);
}

/** « 1-3, 1-2, 4 » -> [0, 1, 2, 0, 1, 3] ; texte vide ou null -> null. Lève ErreurOrdreLecture. */
export function lire(texte, nbPages) {
  if (texte === null || texte === undefined || !String(texte).trim()) return null;
  const positions = [];
  for (const element of elements(String(texte))) {
    const correspondance = ELEMENT.exec(element);
    if (!correspondance) {
      throw new ErreurOrdreLecture(
        "syntaxe",
        `« ${element} » n'est pas compris. Écrivez des numéros de pages et des plages, par exemple « 1-3, 1-2, 4 ».`,
      );
    }
    const debut = parseInt(correspondance[1], 10);
    const fin = correspondance[2] !== undefined ? parseInt(correspondance[2], 10) : debut;
    if (fin < debut) {
      throw new ErreurOrdreLecture("plage_inversee", `La plage « ${element} » va à l'envers : écrivez « ${fin}-${debut} ».`);
    }
    for (const numero of [debut, fin]) {
      if (numero < 1 || numero > nbPages) {
        throw new ErreurOrdreLecture(
          "page_hors_limites",
          `La page ${numero} n'existe pas : cette partie a ${nbPages} page${nbPages > 1 ? "s" : ""}.`,
        );
      }
    }
    if (positions.length + (fin - debut + 1) > NOMBRE_MAX_POSITIONS) {
      throw new ErreurOrdreLecture("trop_long", `L'ordre de lecture dépasse ${NOMBRE_MAX_POSITIONS} pages : raccourcissez-le.`);
    }
    for (let index = debut - 1; index < fin; index += 1) positions.push(index);
  }
  return positions;
}

/** [0, 1, 2, 0, 1, 3] -> « 1-3, 1-2, 4 » ; null ou [] -> « ». */
export function ecrire(positions) {
  if (!positions || !positions.length) return "";
  const morceaux = [];
  let debut = positions[0];
  let precedent = positions[0];
  for (const index of [...positions.slice(1), null]) {
    if (index !== null && index === precedent + 1) {
      precedent = index;
      continue;
    }
    morceaux.push(precedent !== debut ? `${debut + 1}-${precedent + 1}` : `${debut + 1}`);
    if (index !== null) {
      debut = index;
      precedent = index;
    }
  }
  return morceaux.join(", ");
}

/** Les pages à lire : l'ordre de lecture (liste non vide), ou toutes les pages dans l'ordre. */
export function positions(ordreLecture, nbPages) {
  if (Array.isArray(ordreLecture) && ordreLecture.length) return ordreLecture.slice();
  return Array.from({ length: nbPages }, (_, index) => index);
}
