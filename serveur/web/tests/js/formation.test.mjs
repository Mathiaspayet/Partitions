// Recherche de la page d'une formation (web/static/web/formation.mjs) : mêmes règles que web/repertoire.py.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { normaliser, passages, trouver } from "../../static/web/formation.mjs";

const contrat = JSON.parse(readFileSync(join(process.env.PARTITIONS_CONTRATS ?? "../contrats", "normalisation.json"), "utf8"));

test("normaliser : les cas partagés avec le serveur et l'appli", () => {
  assert.ok(contrat.normaliser.length > 5);
  for (const [texte, attendu] of contrat.normaliser) assert.equal(normaliser(texte), attendu, texte);
  for (const [lettre, attendu] of Object.entries(contrat.remplacements)) assert.equal(normaliser(lettre), normaliser(attendu));
  assert.equal(normaliser(null), "");
});

test("trouver : au début d'un mot, sinon à l'intérieur", () => {
  const textes = ["l homme a la valise jeanne leroux lhomme a la valise", "the last countdown", "down by the riverside"];
  const rangs = (demande) => trouver(textes, demande).flatMap((trouve, rang) => (trouve ? [rang] : []));
  assert.deepEqual(rangs("L’HOM"), [0]);
  assert.deepEqual(rangs("lhomme valise"), [0]);
  assert.deepEqual(rangs("down"), [2]);
  assert.deepEqual(rangs("ountdown"), [1]);
  assert.deepEqual(rangs("  "), [0, 1, 2]);
  assert.deepEqual(rangs("zorro"), []);
  assert.deepEqual(trouver([], "a"), []);
});

test("passages : ce qui est surligné, accents et ligatures compris", () => {
  const surligne = (texte, demande) => passages(texte, demande).map(([debut, fin]) => texte.slice(debut, fin));
  assert.deepEqual(surligne("Boléro", "bole"), ["Bolé"]);
  assert.deepEqual(surligne("Cœur de loup", "coeu lo"), ["Cœu", "lo"]);
  assert.deepEqual(surligne("Cœur", "co"), ["Cœ"]);
  assert.deepEqual(surligne("Bole\u0301ro", "bolé"), ["Bole\u0301"]);
  assert.deepEqual(surligne("L'Homme à la valise", "l'ho"), ["L", "Ho", "l"]);
  assert.deepEqual(surligne("The Last Countdown", "down"), []);
  assert.deepEqual(surligne("Marche", ""), []);
});
