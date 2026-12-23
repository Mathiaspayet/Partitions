/*
 * Les outils d'annotation du site et ceux de l'appli (outils.mjs, annotations/Outils.kt et Symboles.kt) :
 * mêmes couleurs, mêmes tailles, mêmes noms, et tous les dessins de contrats/symboles.
 */
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, test } from "node:test";

import * as O from "../../static/lecteur/outils.mjs";
import { DOSSIER_CONTRATS } from "./outils.mjs";

const APPLI = resolve(DOSSIER_CONTRATS, "..", "android", "app", "src", "main");
const KOTLIN = join(APPLI, "kotlin", "fr", "partitions", "lecteur", "annotations");
const sansAppli = !existsSync(KOTLIN) && "les sources de l'appli ne sont pas là";

describe("outils d'annotation", () => {
  test("mêmes couleurs, tailles et choix de départ que l'appli", { skip: sansAppli }, () => {
    const source = readFileSync(join(KOTLIN, "Outils.kt"), "utf-8");
    const constantes = { NOIR: "#000000", GRIS: "#555555" };
    const liste = (nom) => {
      const [, corps] = source.match(new RegExp(`val ${nom} = listOf\\(([\\s\\S]*?)\\n?\\s*\\)\\n`));
      return [...corps.matchAll(/(?:Couleur|Mesure)\(([^,]+), "([^"]+)"/g)].map(([, valeur, libelle]) => [
        constantes[valeur] ?? (valeur.startsWith('"') ? valeur.slice(1, -1) : Number(valeur)),
        libelle,
      ]);
    };
    assert.deepEqual(O.COULEURS, liste("STYLO_CLASSIQUE"));
    assert.deepEqual(O.COULEURS_SURLIGNEUR, liste("SURLIGNEUR_CLASSIQUE"));
    assert.deepEqual(O.EPAISSEURS_STYLO, liste("EPAISSEURS_STYLO"));
    assert.deepEqual(O.EPAISSEURS_SURLIGNEUR, liste("EPAISSEURS_SURLIGNEUR"));
    assert.deepEqual(O.TAILLES_TEXTE, liste("TAILLES_TEXTE"));
    assert.deepEqual(O.TAILLES_SYMBOLE, liste("TAILLES_SYMBOLE"));

    const depart = (nom) => source.match(new RegExp(`val ${nom}: \\w+ = "?([^",\\n]+)"?,`))[1];
    const choix = O.choixOutils(null);
    assert.deepEqual(choix, {
      stylo: { couleur: depart("couleurStylo"), mesure: Number(depart("epaisseurStylo")) },
      surligneur: { couleur: depart("couleurSurligneur"), mesure: Number(depart("epaisseurSurligneur")) },
      texte: { couleur: depart("couleurTexte"), mesure: Number(depart("tailleTexte")) },
      symbole: { couleur: depart("couleurSymbole"), mesure: Number(depart("tailleSymbole")), symbole: depart("symbole") },
    });
  });

  test("mêmes symboles, mêmes noms, et un dessin pour chacun", { skip: sansAppli }, () => {
    const source = readFileSync(join(KOTLIN, "Symboles.kt"), "utf-8");
    assert.deepEqual(O.SYMBOLES, [...source.matchAll(/^ {8}"(\w+)" to "([^"]+)",$/gm)].map(([, nom, libelle]) => [nom, libelle]));
    const dessins = readdirSync(join(DOSSIER_CONTRATS, "symboles")).filter((f) => f.endsWith(".svg"));
    assert.deepEqual(O.SYMBOLES.map(([nom]) => `${nom}.svg`).sort(), dessins.sort());
  });

  test("mêmes phrases d'aide que l'appli", { skip: sansAppli }, () => {
    const dossier = join(APPLI, "res", "values");
    const textes = readdirSync(dossier)
      .map((f) => readFileSync(join(dossier, f), "utf-8"))
      .join("\n")
      .replaceAll("\\'", "'");
    for (const { aide } of Object.values(O.OUTILS)) assert.ok(textes.includes(`>${aide}<`), aide);
    for (const [, nom] of O.ARRIVEES) assert.ok(textes.includes(`>${nom}<`), nom);
  });

  test("les choix retenus sont gardés, les valeurs inconnues reviennent au départ", () => {
    const retenus = { stylo: { couleur: "#2F6B3F", mesure: 0.005 }, texte: { couleur: "#123456", mesure: 12 }, symbole: { symbole: "f" } };
    const choix = O.choixOutils(retenus);
    assert.deepEqual(choix.stylo, { couleur: "#2F6B3F", mesure: 0.005 });
    assert.deepEqual(choix.texte, { couleur: "#000000", mesure: 0.025 });
    assert.deepEqual(choix.symbole, { couleur: "#000000", mesure: 0.04, symbole: "f" });
    for (const illisible of [undefined, "stylo", 3, { stylo: "rouge" }]) assert.deepEqual(O.choixOutils(illisible), O.choixOutils(null));
  });

  test("la couleur choisie dans l'ancienne palette est reprise, au stylo et au texte", () => {
    const choix = O.choixOutils(undefined, "rouge");
    assert.equal(choix.stylo.couleur, "#9B2C2C");
    assert.equal(choix.texte.couleur, "#9B2C2C");
    assert.equal(choix.symbole.couleur, "#000000");
    assert.equal(choix.surligneur.couleur, "#F2C200");
    assert.equal(O.choixOutils({ stylo: { couleur: "#1F4E79", mesure: 0.002 } }, "rouge").stylo.couleur, "#1F4E79");
    assert.equal(O.choixOutils(undefined, "turquoise").stylo.couleur, "#000000");
  });

  test("style enregistré : opacité du surligneur, épaisseur choisie", () => {
    const choix = O.choixOutils({ surligneur: { couleur: "#F49AC1", mesure: 0.03 } });
    assert.deepEqual(O.styleEncre("surligneur", choix), { couleur: "#F49AC1", epaisseur: 0.03, opacite: 0.35 });
    assert.deepEqual(O.styleEncre("stylo", choix), { couleur: "#000000", epaisseur: 0.003, opacite: 1 });
  });
});
