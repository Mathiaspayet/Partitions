/*
 * Outils communs des tests JavaScript du lecteur (lancés par « node --test », voir
 * lecteur/tests/test_javascript.py) : lecture des contrats et comparaison à la tolérance.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ici = dirname(fileURLToPath(import.meta.url));

/** Dossier contrats/ : variable PARTITIONS_CONTRATS, sinon celui du dépôt (à côté de serveur/). */
export const DOSSIER_CONTRATS = process.env.PARTITIONS_CONTRATS || resolve(ici, "..", "..", "..", "..", "contrats");

export function chargerContrat(nom) {
  return JSON.parse(readFileSync(join(DOSSIER_CONTRATS, nom), "utf-8"));
}

/**
 * Comparaison « à la Python » (bibliotheque/tests/test_geometrie.py, assertProche) : objets avec
 * les mêmes clés, listes de même longueur, booléens, null et textes identiques, nombres à la
 * tolérance près.
 */
export function assertProche(obtenu, attendu, tolerance, chemin = "résultat") {
  if (attendu !== null && typeof attendu === "object" && !Array.isArray(attendu)) {
    assert.ok(obtenu !== null && typeof obtenu === "object" && !Array.isArray(obtenu), `${chemin} : objet attendu`);
    assert.deepEqual(Object.keys(obtenu).sort(), Object.keys(attendu).sort(), `${chemin} : clés différentes`);
    for (const [cle, valeur] of Object.entries(attendu)) assertProche(obtenu[cle], valeur, tolerance, `${chemin}.${cle}`);
  } else if (Array.isArray(attendu)) {
    assert.ok(Array.isArray(obtenu), `${chemin} : liste attendue, obtenu ${JSON.stringify(obtenu)}`);
    assert.equal(obtenu.length, attendu.length, `${chemin} : longueurs différentes`);
    attendu.forEach((valeur, numero) => assertProche(obtenu[numero], valeur, tolerance, `${chemin}[${numero}]`));
  } else if (typeof attendu === "boolean" || attendu === null || typeof attendu === "string") {
    assert.equal(obtenu === undefined ? null : obtenu, attendu, chemin);
  } else {
    assert.equal(typeof obtenu, "number", `${chemin} : nombre attendu, obtenu ${JSON.stringify(obtenu)}`);
    assert.ok(Math.abs(obtenu - attendu) <= tolerance, `${chemin} : ${obtenu} au lieu de ${attendu}`);
  }
}

/** Garde seulement les clés que le contrat connaît (le lecteur ajoute « placement » aux morceaux). */
export function sansExtras(valeur, cles) {
  const resultat = {};
  for (const cle of cles) resultat[cle] = valeur[cle];
  return resultat;
}
