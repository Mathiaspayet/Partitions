/*
 * Autres parties et partitions reçues du lecteur web (selecteur.mjs) : adresse du PDF, groupes du
 * menu « Autres parties », changement de partie dans une setlist, éléments « fichier » lisibles.
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { preparerSetlist } from "../../static/lecteur/navigation.mjs";
import * as S from "../../static/lecteur/selecteur.mjs";

const ADRESSES = { fichier: "/fichiers/__SHA__.pdf", fichier_recu: "/fichiers/imports/__UUID__.pdf" };
const IMPORT = "5b0c8f7e-1d2a-4c3b-9e8f-7a6b5c4d3e2f";

describe("sélecteur des autres parties", () => {
  test("adresse du PDF : partie rangée ou partition reçue", () => {
    assert.equal(S.adresseDocument(ADRESSES, "ab12"), "/fichiers/ab12.pdf");
    assert.equal(S.adresseDocument(ADRESSES, `import:${IMPORT}`), `/fichiers/imports/${IMPORT}.pdf`);
    assert.ok(S.estRecue(`import:${IMPORT}`));
    assert.ok(!S.estRecue("ab12"));
    assert.ok(!S.estRecue(null));
  });

  test("groupes : d'abord mes parties, puis les autres, dans l'ordre de la fiche", () => {
    const liste = [
      { uuid: "p1", libelle: "Trompette en Sib 1", correspond: false },
      { uuid: "p2", libelle: "Trompette en Sib 2", correspond: true },
      { uuid: "p3", libelle: "Grille", correspond: true },
      { uuid: "p4", libelle: "Batterie", correspond: false },
    ];
    assert.deepEqual(S.groupesSelecteur(liste, "p2"), [
      {
        titre: "Pour vos pupitres",
        parties: [
          { uuid: "p2", libelle: "Trompette en Sib 2", actuelle: true },
          { uuid: "p3", libelle: "Grille", actuelle: false },
        ],
      },
      {
        titre: "Les autres parties",
        parties: [
          { uuid: "p1", libelle: "Trompette en Sib 1", actuelle: false },
          { uuid: "p4", libelle: "Batterie", actuelle: false },
        ],
      },
    ]);
    // Groupe vide omis ; liste absente : rien à proposer.
    assert.deepEqual(S.groupesSelecteur([{ uuid: "p1", libelle: "A", correspond: false }]), [
      { titre: "Les autres parties", parties: [{ uuid: "p1", libelle: "A", actuelle: false }] },
    ]);
    assert.deepEqual(S.groupesSelecteur(undefined), []);
    assert.ok(S.aDesAutresParties(liste, "p2"));
    assert.ok(!S.aDesAutresParties([{ uuid: "p2" }], "p2"));
    assert.ok(S.aDesAutresParties([{ uuid: "p2" }], null));
  });

  test("choisir une autre partie dans une setlist, sans toucher à la préparation d'origine", () => {
    const preparation = {
      oeuvres: { o1: { titre: "Africa", supprime: false } },
      maPartie: { o1: null },
      parties: {},
      recues: {},
      infos_autres: { p9: { uuid: "p9", libelle: "Grille", nb_pages: 2, disponible: true, ordre_lecture: null } },
    };
    const elements = [{ cle: "e1", type: "oeuvre", oeuvre: "o1" }];
    assert.equal(preparerSetlist(elements, preparation)[0].etat, "sans_partie");
    const nouvelle = S.avecAutrePartie(preparation, "o1", "p9");
    assert.equal(preparation.maPartie.o1, null);
    assert.deepEqual(preparation.parties, {});
    const [m] = preparerSetlist(elements, nouvelle);
    assert.equal(m.etat, "partie");
    assert.equal(m.partie, "p9");
    assert.equal(m.libelle, "Grille");
    assert.deepEqual(m.positions, [0, 1]);
    assert.equal(S.avecAutrePartie(preparation, "o1", "inconnue"), null);
  });

  test("élément « fichier » : lisible si la partition reçue est sur le NAS", () => {
    const elements = [
      { cle: "e1", type: "fichier", import: IMPORT, titre: "Scan du concert" },
      { cle: "e2", type: "fichier", import: "absente", titre: "Ailleurs" },
    ];
    const recues = {
      [IMPORT]: { uuid: `import:${IMPORT}`, libelle: "Partition reçue", nb_pages: 3, disponible: true },
    };
    const morceaux = S.relierRecues(preparerSetlist(elements, { oeuvres: {}, maPartie: {}, parties: {}, recues }), elements, recues);
    assert.equal(morceaux[0].etat, "recue");
    assert.equal(morceaux[0].partie, `import:${IMPORT}`);
    assert.equal(morceaux[0].libelle, "Partition reçue");
    assert.equal(morceaux[0].titre, "Scan du concert");
    assert.deepEqual(morceaux[0].positions, [0, 1, 2]);
    assert.equal(morceaux[1].etat, "recue_absente");
    assert.equal(morceaux[1].partie, null);
  });
});
