/*
 * Le lecteur web passe EXACTEMENT les mêmes cas que le serveur (Python) et le noyau Kotlin :
 * contrats/geometrie_page.json, modes_de_page.json, setlist.json et ordre_lecture.json.
 * Chaque cas est rejoué comme dans bibliotheque/tests/test_geometrie.py et test_navigation.py.
 *
 * Lancement : node --test serveur/lecteur/tests/js/*.test.mjs (fait par lecteur/tests/test_javascript.py).
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as geometrie from "../../static/lecteur/geometrie.mjs";
import * as navigation from "../../static/lecteur/navigation.mjs";
import * as ordreLecture from "../../static/lecteur/ordre_lecture.mjs";
import { assertProche, chargerContrat, sansExtras } from "./outils.mjs";

// -------------------------------------------------------------------------------------------
// geometrie_page.json
// -------------------------------------------------------------------------------------------

describe("contrat geometrie_page.json", () => {
  const contrat = chargerContrat("geometrie_page.json");
  const tol = contrat.tolerance;

  test("le contrat a toutes ses sections", () => {
    for (const section of ["boite_visible", "repere", "lecture", "reglages", "mise_en_page", "dessin", "point_touche", "tailles"]) {
      assert.ok(contrat[section].length >= 5, section);
    }
  });

  test("rotation_pdf", () => {
    for (const cas of contrat.rotation_pdf) assert.equal(geometrie.rotationPdf(cas.entree), cas.attendu, `entrée ${cas.entree}`);
  });

  test("boite_visible", () => {
    for (const cas of contrat.boite_visible) {
      assertProche(geometrie.boiteVisible(cas.entree.mediabox, cas.entree.cropbox), cas.attendu, tol, cas.nom);
    }
  });

  test("repère PDF -> annotations, aller et retour", () => {
    for (const cas of contrat.repere) {
      const { entree, attendu } = cas;
      assertProche(geometrie.tailleRepere(entree.boite, entree.rotate), attendu.taille, tol, `${cas.nom} taille`);
      assertProche(geometrie.pdfVersRepere(entree.point_pdf, entree.boite, entree.rotate), attendu.point, tol, cas.nom);
      assertProche(geometrie.repereVersPdf(attendu.point, entree.boite, entree.rotate), entree.point_pdf, tol, `${cas.nom} retour`);
    }
  });

  test("repère de lecture", () => {
    for (const cas of contrat.lecture) {
      const { entree, attendu } = cas;
      if ("erreur" in attendu) {
        assert.throws(() => geometrie.versLecture(entree.point, entree.rotation), (e) => e.code === attendu.erreur, cas.nom);
      } else if ("point" in attendu) {
        assertProche(geometrie.versLecture(entree.point, entree.rotation), attendu.point, tol, cas.nom);
        assertProche(geometrie.depuisLecture(attendu.point, entree.rotation), entree.point, tol, `${cas.nom} retour`);
      } else {
        assertProche(geometrie.boiteVersLecture(entree.boite, entree.rotation), attendu.boite, tol, cas.nom);
        assertProche(geometrie.boiteDepuisLecture(attendu.boite, entree.rotation), entree.boite, tol, `${cas.nom} retour`);
      }
    }
  });

  test("réglages d'une page", () => {
    for (const cas of contrat.reglages) {
      assertProche(geometrie.boitePage(cas.entree), cas.attendu.boite, tol, `${cas.nom} boîte`);
      assertProche(geometrie.coupurePage(cas.entree), cas.attendu.coupure, tol, `${cas.nom} coupure`);
    }
  });

  test("mise en page", () => {
    for (const cas of contrat.mise_en_page) {
      const e = cas.entree;
      assertProche(geometrie.mettreEnPage(e.pages, e.ecran, e.disposition, e.rognage_independant), cas.attendu, tol, cas.nom);
    }
  });

  test("dessin", () => {
    const cles = ["position", "page", "place", "page_x", "page_y", "page_largeur", "page_hauteur", "echelle", "matrice", "decoupe"];
    for (const cas of contrat.dessin) {
      const e = cas.entree;
      const placements = geometrie.mettreEnPage(e.pages, e.ecran, e.disposition, e.rognage_independant);
      const obtenu = geometrie.dessin(e.ecran_navigation, placements, e.ecran, e.disposition, e.coupures);
      const compare = { separation: obtenu.separation, morceaux: obtenu.morceaux.map((m) => sansExtras(m, cles)) };
      assertProche(compare, cas.attendu, tol, cas.nom);
    }
  });

  test("point touché", () => {
    for (const cas of contrat.point_touche) {
      const { entree, attendu } = cas;
      const { pdf, reglages } = entree;
      const boite = geometrie.boiteVisible(pdf.mediabox, pdf.cropbox);
      const taille = geometrie.tailleRepere(boite, pdf.rotate);
      const [placement] = geometrie.mettreEnPage([{ ...reglages, taille }], entree.ecran);
      const point = geometrie.ecranVersRepere(entree.toucher, placement, reglages.rotation);
      assertProche(point, attendu.repere, tol, cas.nom);
      assert.equal(geometrie.dansBoite(point, placement.boite), attendu.dans_boite, `${cas.nom} dans_boite`);
      assertProche(geometrie.repereVersPdf(point, boite, pdf.rotate), attendu.pdf, tol, `${cas.nom} pdf`);
      assertProche(geometrie.repereVersEcran(attendu.repere, placement, reglages.rotation), entree.toucher, tol, `${cas.nom} retour`);
    }
  });

  test("tailles des annotations", () => {
    for (const cas of contrat.tailles) {
      const e = cas.entree;
      const largeur = e.taille_page[0];
      let obtenu;
      if (e.type === "trait") obtenu = geometrie.largeurTrait(e.epaisseur, e.pression, largeur, e.echelle);
      else if (e.type === "lien") obtenu = geometrie.rectangleLien(e.donnees, e.taille_page, e.echelle);
      else obtenu = geometrie.tailleAnnotation(e.taille, largeur, e.echelle);
      assertProche(obtenu, cas.attendu, tol, cas.nom);
    }
  });

  test("la matrice et la page placée concordent pour toutes les rotations", () => {
    for (const rotation of geometrie.ROTATIONS) {
      const [placement] = geometrie.mettreEnPage([{ taille: [600, 800], rotation, rognage_auto: [0.1, 0.2, 0.7, 0.9] }], [1000, 700]);
      const [a, b, c, d, e, f] = placement.matrice;
      for (const [u, v] of [[0, 0], [1, 0], [0, 1], [1, 1], [0.3, 0.6]]) {
        const x = u * 600;
        const y = v * 800;
        assertProche([a * x + c * y + e, b * x + d * y + f], geometrie.repereVersEcran([u, v], placement, rotation), 1e-9);
      }
    }
  });
});

// -------------------------------------------------------------------------------------------
// ordre_lecture.json
// -------------------------------------------------------------------------------------------

describe("contrat ordre_lecture.json", () => {
  const contrat = chargerContrat("ordre_lecture.json");

  test("lire", () => {
    for (const cas of contrat.lire) assert.deepEqual(ordreLecture.lire(cas.texte, cas.nb_pages), cas.attendu, JSON.stringify(cas.texte));
  });

  test("erreurs", () => {
    for (const cas of contrat.erreurs) {
      assert.throws(
        () => ordreLecture.lire(cas.texte, cas.nb_pages),
        (erreur) => erreur instanceof ordreLecture.ErreurOrdreLecture && erreur.code === cas.code && erreur.message.length > 0,
        cas.texte,
      );
    }
  });

  test("écrire", () => {
    for (const cas of contrat.ecrire) assert.equal(ordreLecture.ecrire(cas.positions), cas.attendu);
  });

  test("aller-retour", () => {
    for (const cas of contrat.ecrire) {
      if (cas.positions && cas.positions.length) {
        assert.deepEqual(ordreLecture.lire(ordreLecture.ecrire(cas.positions), 10), cas.positions);
      }
    }
  });

  test("le maximum du contrat est celui du code", () => {
    assert.equal(ordreLecture.NOMBRE_MAX_POSITIONS, contrat.nombre_max_positions);
  });
});

// -------------------------------------------------------------------------------------------
// modes_de_page.json
// -------------------------------------------------------------------------------------------

function retourCompare(retour) {
  if (retour === null || retour === undefined) return null;
  return { position: retour.position, demi: retour.demi, decalage: retour.decalage };
}

function ecranCompare(entrees) {
  return entrees.map((entree) => {
    const ligne = [entree.position, entree.page, entree.place];
    if (entree.place === "defilement") ligne.push(entree.y);
    return ligne;
  });
}

function etapePartie(contexte, etat, bord) {
  const etape = { position: etat.position, demi: etat.demi };
  if (contexte.mode.type === "defilement") etape.decalage = etat.decalage;
  Object.assign(etape, { retour: retourCompare(etat.retour), bord, ecran: ecranCompare(navigation.ecran(contexte, etat)) });
  return etape;
}

export function jouerPartie(entree) {
  let contexte = navigation.contextePartie(entree.positions, entree.mode, entree.defilement ?? null);
  const depart = entree.depart;
  let etat = navigation.allerA(contexte, depart.position, depart.y ?? null);
  const etapes = [etapePartie(contexte, etat, null)];
  for (const commande of entree.commandes) {
    let bord = null;
    if (commande.type === "changer_mode") {
      [contexte, etat] = navigation.changerMode(contexte, etat, commande.mode, commande.defilement ?? null);
    } else {
      [etat, bord] = navigation.appliquer(contexte, etat, commande);
    }
    etapes.push(etapePartie(contexte, etat, bord));
  }
  return etapes;
}

describe("contrat modes_de_page.json", () => {
  const contrat = chargerContrat("modes_de_page.json");

  test("chaque mode et chaque commande ont leurs cas", () => {
    const types = new Set(contrat.cas.map((cas) => cas.entree.mode.type));
    assert.deepEqual([...types].sort(), [...navigation.MODES].sort());
  });

  for (const cas of contrat.cas) {
    test(cas.nom, () => {
      assertProche(jouerPartie(cas.entree), cas.attendu, contrat.tolerance, cas.nom);
    });
  }

  test("erreurs", () => {
    for (const cas of contrat.erreurs) {
      const e = cas.entree;
      assert.throws(
        () => navigation.contextePartie(e.positions, e.mode, e.defilement ?? null),
        (erreur) => erreur instanceof navigation.ErreurNavigation && erreur.code === cas.attendu.erreur,
        cas.nom,
      );
    }
  });
});

// -------------------------------------------------------------------------------------------
// setlist.json
// -------------------------------------------------------------------------------------------

function preparer(preparation) {
  return navigation.preparerSetlist(preparation.elements, {
    oeuvres: preparation.oeuvres,
    maPartie: preparation.ma_partie,
    parties: preparation.parties,
    recues: preparation.recues,
  });
}

function etapeSetlist(setlist, etat, bord) {
  const affichage = setlist.affichage(etat);
  let etape;
  if (etat === null) {
    etape = { element: null, position: null, demi: false, retour: null };
  } else {
    etape = { element: etat.element, position: etat.position, demi: etat.demi };
    if (setlist.mode.type === "defilement" && etat.position !== null) etape.decalage = etat.decalage;
    etape.retour = retourCompare(etat.retour);
  }
  Object.assign(etape, {
    bord,
    ecran: ecranCompare(affichage.ecran),
    special: affichage.special,
    repere: affichage.repere,
    bandeau: affichage.bandeau,
  });
  return etape;
}

function jouerSetlist(entree) {
  const setlist = new navigation.Setlist(preparer(entree.preparation), entree.mode, entree.hauteur_ecran ?? null, entree.pages_defilement ?? null);
  const depart = entree.depart;
  let etat = setlist.ouvrir(depart.element ?? null, depart.position ?? null);
  const etapes = [etapeSetlist(setlist, etat, null)];
  for (const commande of entree.commandes) {
    let bord;
    [etat, bord] = setlist.appliquer(etat, commande);
    etapes.push(etapeSetlist(setlist, etat, bord));
  }
  return etapes;
}

describe("contrat setlist.json", () => {
  const contrat = chargerContrat("setlist.json");

  test("chaque état d'élément et chaque mode ont leurs cas", () => {
    const etats = new Set(contrat.preparation.flatMap((cas) => cas.attendu.map((m) => m.etat)));
    assert.deepEqual([...etats].sort(), Object.keys(navigation.MOTIFS).sort());
    const modes = new Set(contrat.navigation.map((cas) => cas.entree.mode.type));
    assert.deepEqual([...modes].sort(), [...navigation.MODES].sort());
  });

  for (const cas of contrat.preparation) {
    test(`préparation : ${cas.nom}`, () => {
      assertProche(preparer(cas.entree), cas.attendu, contrat.tolerance, cas.nom);
    });
  }

  for (const cas of contrat.navigation) {
    test(`navigation : ${cas.nom}`, () => {
      assertProche(jouerSetlist(cas.entree), cas.attendu, contrat.tolerance, cas.nom);
    });
  }

  test("changer de mode dans une setlist garde l'élément et la position", () => {
    const morceaux = navigation.preparerSetlist(
      [{ cle: "a", type: "oeuvre", oeuvre: "o" }, { cle: "b", type: "pause" }],
      {
        oeuvres: { o: { titre: "Africa", supprime: false } },
        maPartie: { o: "p" },
        parties: { p: { libelle: "", nb_pages: 4, ordre_lecture: null, disponible: true } },
        recues: {},
      },
    );
    const setlist = new navigation.Setlist(morceaux, { type: "une_page" });
    let etat = setlist.changerMode(setlist.ouvrir("a", 3), { type: "deux_pages", avance: 1 });
    assert.deepEqual([etat.element, etat.position], ["a", 2]);
    etat = setlist.changerMode(setlist.ouvrir("b"), { type: "demi_page" });
    assert.deepEqual([etat.element, etat.position], ["b", null]);
    assert.equal(setlist.changerMode(null, { type: "une_page" }), null);
  });
});
