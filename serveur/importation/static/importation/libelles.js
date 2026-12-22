/*
 * Libellé automatique d'une partie (« Clarinette en Si♭ 1 », « Grille – Sol »), en JavaScript.
 *
 * Même règle que bibliotheque/libelles.py et le module Kotlin « noyau » ; tous passent les cas de
 * contrats/libelles.json (test : importation/tests/test_vues_js.py, avec Node s'il est installé).
 *
 *   PartitionsLibelles.libelleAuto(partie, instrument)
 *     partie : {type, transposition, cle, pupitre, tonalite}
 *     instrument : {nom, transposition_defaut, cle_defaut} ou null
 */
(function (racine) {
  "use strict";

  const NOMS_TRANSPOSITION = {
    ut: "Ut",
    sib: "Si♭",
    mib: "Mi♭",
    fa: "Fa",
    la: "La",
    re: "Ré",
    sol: "Sol",
    reb: "Ré♭",
    lab: "La♭",
    mi: "Mi",
  };

  const NOMS_CLE = {
    sol: "clé de sol",
    fa: "clé de fa",
    ut3: "clé d'ut 3",
    ut4: "clé d'ut 4",
  };

  const NOMS_TYPE = {
    partie: "Partie",
    conducteur: "Conducteur",
    grille: "Grille",
    lead_sheet: "Lead sheet",
    paroles: "Paroles",
    tablature: "Tablature",
    autre: "Autre",
  };

  function libelleAuto(partie, instrument) {
    partie = partie || {};
    const type = partie.type || "partie";
    const transposition = partie.transposition || "";
    const cle = partie.cle || "";
    const pupitre = (partie.pupitre || "").trim();
    const tonalite = (partie.tonalite || "").trim();
    let texte;
    if (type === "partie") {
      if (instrument) {
        const morceaux = [instrument.nom];
        if (transposition && transposition !== "ut" && transposition !== "autre") {
          morceaux.push("en " + (NOMS_TRANSPOSITION[transposition] || transposition));
        }
        if (pupitre) morceaux.push(pupitre);
        if (cle && NOMS_CLE[cle] && cle !== (instrument.cle_defaut || "")) {
          morceaux.push("(" + NOMS_CLE[cle] + ")");
        }
        texte = morceaux.join(" ");
      } else {
        texte = ["Partie", pupitre].join(" ").trim();
      }
    } else {
      texte = NOMS_TYPE[type] || "Partie";
      if (instrument) texte = texte + " " + instrument.nom.toLowerCase();
      if (pupitre) texte = texte + " " + pupitre;
    }
    if (tonalite) texte = texte + " – " + tonalite;
    return texte;
  }

  const module = { libelleAuto: libelleAuto, NOMS_TRANSPOSITION: NOMS_TRANSPOSITION, NOMS_CLE: NOMS_CLE, NOMS_TYPE: NOMS_TYPE };
  // Dans le navigateur : window.PartitionsLibelles ; sous Node (test des contrats) : module.exports.
  if (typeof exports === "object" && typeof exports.nodeType !== "number") {
    Object.assign(exports, module);
  } else {
    racine.PartitionsLibelles = module;
  }
})(typeof self !== "undefined" ? self : this);
