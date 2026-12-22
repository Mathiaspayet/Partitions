/*
 * L'écran du lecteur web change de taille sans changer de mode (palette d'annotation ouverte ou fermée,
 * iPad tourné) : navigation.redimensionner garde l'endroit lu (WG-01). Propre au lecteur web : ce n'est
 * pas « changer de mode » (contrats/modes_de_page.json), qui, lui, repart en haut de la position.
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as N from "../../static/lecteur/navigation.mjs";

const pages = (hauteur) => ({ 0: { hauteur, y0: 0, y1: 1 }, 1: { hauteur, y0: 0, y1: 1 }, 2: { hauteur, y0: 0, y1: 1 } });
const morceau = (cle, etat = "partie") => ({ cle, etat, titre: cle, libelle: "", numero: 1, total: 2, positions: [0, 1, 2], motif: "" });

function setlist(mode, hauteurEcran = null, hauteurPage = null) {
  return new N.Setlist([morceau("a"), { ...morceau("p", "pause"), positions: null }], mode, hauteurEcran, hauteurPage && { a: pages(hauteurPage) });
}

describe("redimensionner : même mode, autre taille d'écran", () => {
  test("défilement : même hauteur de page (palette) → même décalage", () => {
    const s = setlist({ type: "defilement" }, 800, 1600);
    const e = s.avecElement("a", N.defilerA(s.contextes.get("a"), 2100));
    const apres = s.redimensionner(e, 700, { a: pages(1600) });
    assert.deepEqual([apres.position, apres.decalage], [1, 2100]);
    assert.equal(s.contextes.get("a").hauteur_ecran, 700);
    assert.deepEqual(s.redimensionner(apres, 800, { a: pages(1600) }), e);
  });

  test("défilement : page plus haute (iPad tourné) → même endroit dans la page", () => {
    const s = setlist({ type: "defilement" }, 800, 1600);
    const e = s.avecElement("a", N.defilerA(s.contextes.get("a"), 1600 + 400)); // un quart de la page 2
    const apres = s.redimensionner(e, 600, { a: pages(2400) });
    assert.deepEqual([apres.position, apres.decalage], [1, 2400 + 600]);
  });

  test("défilement : au bout, le décalage reste dans les bornes", () => {
    const s = setlist({ type: "defilement" }, 700, 1600);
    const e = s.avecElement("a", N.defilerA(s.contextes.get("a"), 1e6));
    assert.equal(e.decalage, 4100);
    assert.equal(s.redimensionner(e, 800, { a: pages(1600) }).decalage, 4000);
  });

  test("demi-page : la vue demi-page et le « Retour » restent", () => {
    const s = setlist({ type: "demi_page" });
    const [demi] = s.appliquer(s.ouvrir("a"), { type: "suivante" });
    assert.equal(demi.demi, true);
    assert.deepEqual(s.redimensionner(demi), demi);
    const [saut] = s.appliquer(demi, { type: "lien", depuis: 0, cible_page: 2, cible_y: null });
    const apres = s.redimensionner(saut);
    assert.deepEqual(apres, saut);
    assert.equal(apres.retour.demi, true);
  });

  test("défilement : le « Retour » d'un lien suit aussi la nouvelle taille", () => {
    const s = setlist({ type: "defilement" }, 800, 1600);
    const depart = s.avecElement("a", N.defilerA(s.contextes.get("a"), 800));
    const [saut] = s.appliquer(depart, { type: "lien", depuis: 0, cible_page: 2, cible_y: 0 });
    const apres = s.redimensionner(saut, 800, { a: pages(3200) });
    assert.deepEqual([apres.retour.position, apres.retour.decalage], [0, 1600]);
    const [retour] = s.appliquer(apres, { type: "retour" });
    assert.deepEqual([retour.position, retour.decalage], [0, 1600]);
  });

  test("page plein écran (pause) et setlist vide", () => {
    const s = setlist({ type: "une_page" });
    const pause = s.ouvrir("p");
    assert.deepEqual(s.redimensionner(pause), pause);
    assert.equal(s.redimensionner(null), null);
  });
});
