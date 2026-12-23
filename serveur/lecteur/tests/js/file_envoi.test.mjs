/*
 * File d'envoi du lecteur web (file_envoi.mjs) : uuid sans contexte sécurisé, « age_ms » seulement
 * dans la même page, lots d'au plus 200 changements et 900 Kio, sort d'un résultat (§6.4).
 */
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import * as file from "../../static/lecteur/file_envoi.mjs";

const FORME_UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("file d'envoi", () => {
  test("uuid version 4 (crypto.getRandomValues)", () => {
    const vus = new Set();
    for (let i = 0; i < 50; i += 1) {
      const u = file.nouvelUuid();
      assert.match(u, FORME_UUID4);
      vus.add(u);
    }
    assert.equal(vus.size, 50);
    assert.equal(file.nouvelUuid((o) => o.fill(0)), "00000000-0000-4000-8000-000000000000");
    assert.equal(file.nouvelUuid((o) => o.fill(255)), "ffffffff-ffff-4fff-bfff-ffffffffffff");
    assert.match(file.SESSION_PAGE, FORME_UUID4);
  });

  test("l'ordre reste celui des gestes : beaucoup dans la même milliseconde, ou l'horloge qui recule", () => {
    const ordres = Array.from({ length: 2500 }, (_, i) =>
      file.enregistrementPour({ id_changement: `x${i}` }, { compte: "moi", maintenant: 1_900_000_000_000 - (i > 2000 ? 60_000 : 0) }).ordre,
    );
    assert.ok(ordres.every((ordre, i) => i === 0 || ordre > ordres[i - 1]));
  });

  test("enregistrement rangé, dans l'ordre des modifications", () => {
    const changement = { id_changement: "c1", type: "annotation", age_ms: 5 };
    const a = file.enregistrementPour(changement, { compte: "moi", partie: "p", maintenant: 1000, tPerf: 50, session: "s" });
    const b = file.enregistrementPour({ id_changement: "c2" }, { compte: "moi", maintenant: 1000, tPerf: 60, session: "s" });
    assert.equal(a.id_changement, "c1");
    assert.equal(a.compte, "moi");
    assert.equal(a.partie, "p");
    assert.equal(b.partie, null);
    assert.ok(b.ordre > a.ordre);
    assert.equal(a.changement, changement);
  });

  test("age_ms seulement mesuré avec l'horloge de la même page", () => {
    const enr = { session: "s", t_perf: 1000.4, changement: { id_changement: "c", age_ms: 99 } };
    assert.equal(file.changementAEnvoyer(enr, { session: "s", maintenantPerf: 4000 }).age_ms, 3000);
    // Après un rechargement (autre session), l'âge est inconnu : le serveur prend l'heure de réception.
    assert.equal("age_ms" in file.changementAEnvoyer(enr, { session: "autre", maintenantPerf: 4000 }), false);
    // Jamais négatif.
    assert.equal(file.changementAEnvoyer(enr, { session: "s", maintenantPerf: 10 }).age_ms, 0);
    // L'enregistrement n'est pas modifié.
    assert.equal(enr.changement.age_ms, 99);
  });

  test("lots : au plus 200 changements", () => {
    const changements = Array.from({ length: 450 }, (_, i) => changement(i));
    const decoupe = file.lots(changements);
    assert.deepEqual(decoupe.map((l) => l.length), [200, 200, 50]);
    assert.deepEqual(decoupe.flat(), changements);
    assert.deepEqual(file.lots([]), []);
  });

  test("lots : limite en octets, un changement trop gros part seul", () => {
    const gros = { ...changement(2), donnees: "x".repeat(600) };
    const decoupe = file.lots([changement(1), gros, changement(3), changement(4)], 200, 500);
    assert.deepEqual(decoupe.map((l) => l.map((c) => c.id_changement)), [["c1"], ["c2"], ["c3", "c4"]]);
  });

  test("lots : jamais deux fois le même objet, et l'ordre des gestes", () => {
    const suite = [1, 2, 1, 3, 1, 2].map((n, i) => ({ uuid: `u${n}`, id_changement: `c${i}` }));
    const decoupe = file.lots(suite);
    assert.deepEqual(decoupe.map((l) => l.map((c) => c.uuid)), [["u1", "u2"], ["u1", "u3"], ["u1", "u2"]]);
    assert.deepEqual(decoupe.flat(), suite);
    // Toute une page déplacée dix fois pendant une coupure : un envoi par geste, pas un par annotation.
    const deplacements = Array.from({ length: 500 }, (_, i) => ({ uuid: `u${i % 50}`, id_changement: `d${i}` }));
    assert.equal(file.lots(deplacements).length, 10);
  });

  test("sort d'un résultat", () => {
    assert.equal(file.issue({ statut: "applique" }), "acquitte");
    assert.equal(file.issue({ statut: "conflit" }), "acquitte");
    assert.equal(file.issue({ statut: "refuse", erreur: "erreur_serveur" }), "reessayer");
    assert.equal(file.issue({ statut: "refuse", erreur: "proprietaire" }), "refuse");
    assert.equal(file.issue({ statut: "refuse", erreur: "base_revision_future" }), "refuse");
    assert.equal(file.issue(null), "reessayer");
    assert.equal(file.issue({ statut: "?" }), "reessayer");
  });

  test("stockage de repli en mémoire (sans IndexedDB)", async () => {
    const stock = await new file.FileEnvoi().ouvrir();
    assert.ok(stock.memoire);
    const a = file.enregistrementPour({ id_changement: "a" }, { compte: "moi" });
    const b = file.enregistrementPour({ id_changement: "b" }, { compte: "moi" });
    const c = file.enregistrementPour({ id_changement: "c" }, { compte: "autre" });
    for (const e of [c, b, a]) await stock.ajouter(e);
    assert.deepEqual((await stock.lister("moi")).map((e) => e.id_changement), ["a", "b"]);
    await stock.retirer(["a"]);
    assert.deepEqual((await stock.lister("moi")).map((e) => e.id_changement), ["b"]);
    assert.deepEqual((await stock.lister("autre")).map((e) => e.id_changement), ["c"]);
  });
});

/*
 * envoyerLot : partagé par le lecteur et par les autres pages du site (envoi_differe.mjs). Une
 * modification ne quitte la file que sur une réponse du serveur qui la règle.
 */
function fileSimulee(ids) {
  const reste = new Set(ids);
  return {
    reste,
    async retirer(identifiants) {
      for (const id of identifiants) reste.delete(id);
    },
  };
}

function changement(n) {
  return { type: "annotation", uuid: `u${n}`, id_changement: `c${n}` };
}

describe("envoyerLot", () => {
  test("acquittés et refusés pour de bon quittent la file, erreur_serveur reste", async () => {
    const paquet = [changement(1), changement(2), changement(3), changement(4)];
    const f = fileSimulee(paquet.map((c) => c.id_changement));
    const bilan = await file.envoyerLot(paquet, {
      file: f,
      requete: async () => ({
        statut: 200,
        corps: {
          resultats: [
            { id_changement: "c1", statut: "applique", objet: { uuid: "u1" } },
            { id_changement: "c2", statut: "conflit", objet: { uuid: "u2" } },
            { id_changement: "c3", statut: "refuse", erreur: "parent_efface" },
            { id_changement: "c4", statut: "refuse", erreur: "erreur_serveur" },
          ],
        },
      }),
    });
    assert.deepEqual([...f.reste], ["c4"]);
    assert.equal(bilan.suite, "reessayer");
    assert.equal(bilan.attente, 30000);
    assert.equal(bilan.resultats.length, 4);
  });

  test("annuler ce qu'on vient d'écrire : la suppression part après l'accusé, de la révision reçue", async () => {
    const [creation, suppression] = [
      { uuid: "trait-a-peine-trace", id_changement: "1", supprime: false, base_revision: null },
      { uuid: "trait-a-peine-trace", id_changement: "2", supprime: true, base_revision: null },
    ];
    const autre = { uuid: "autre", id_changement: "3", supprime: true, base_revision: 4 };
    const decoupe = file.lots([creation, suppression, autre]);
    assert.deepEqual(decoupe, [[creation], [suppression, autre]]);
    const envoyes = [];
    for (const paquet of decoupe) {
      await file.envoyerLot(paquet, {
        file: { retirer: async () => {} },
        requete: async ({ changements }) => {
          envoyes.push(...changements);
          const resultats = changements.map(({ uuid, id_changement }) => ({ uuid, id_changement, statut: "applique", objet: { revision: 12 } }));
          return { statut: 200, corps: { resultats } };
        },
      });
    }
    assert.deepEqual(envoyes, [creation, { ...suppression, base_revision: 12 }, autre]);
  });

  /*
   * Un trait tracé, déplacé deux fois puis effacé, avec les règles du serveur (echanges.py) : une modification
   * d'un objet inconnu est refusée pour de bon ; seul le dernier changement reçu est reconnu quand il revient.
   */
  for (const panne of ["erreur_serveur", "réponse perdue"]) {
    test(`plusieurs gestes sur la même annotation, ${panne} au premier envoi : rien de perdu, aucun conflit`, async () => {
      const gestes = [{ cree: true, place: 0 }, { place: 1 }, { place: 2 }, { supprime: true }];
      const attendus = gestes.map((geste, i) => ({ uuid: "tracé-puis-déplacé-" + panne, id_changement: `g${i}`, base_revision: null, ...geste }));
      const enFile = new Map(attendus.map((c) => [c.id_changement, c]));
      const statuts = [];
      let ligne = null;
      let enPanne = true;
      const traiter = (c) => {
        const reponse = (statut, erreur) => ({ uuid: c.uuid, id_changement: c.id_changement, statut, erreur, objet: ligne && { revision: ligne.revision } });
        if (enPanne && panne === "erreur_serveur" && c.cree) return reponse("refuse", "erreur_serveur");
        if (!ligne && !c.cree) return reponse("refuse", "objet_efface");
        if (ligne?.dernier === c.id_changement) return reponse("applique");
        if (ligne && (c.cree || (c.supprime && c.base_revision !== ligne.revision))) return reponse("conflit");
        ligne = { revision: (ligne?.revision ?? 0) + 1, dernier: c.id_changement, place: c.place, supprime: Boolean(c.supprime) };
        return reponse("applique");
      };
      const requete = async ({ changements }) => {
        const resultats = changements.map(traiter);
        const perdue = enPanne && panne === "réponse perdue";
        enPanne = false;
        if (perdue) return { reseau: true };
        statuts.push(...resultats.map((r) => r.erreur || r.statut));
        return { statut: 200, corps: { resultats } };
      };
      const stock = { retirer: async (ids) => ids.forEach((id) => enFile.delete(id)) };
      for (let essai = 0; essai < 3 && enFile.size; essai += 1) {
        for (const paquet of file.lots([...enFile.values()])) if ((await file.envoyerLot(paquet, { requete, file: stock })).suite !== "continuer") break;
      }
      assert.equal(enFile.size, 0);
      assert.deepEqual(statuts.filter((s) => s !== "applique"), panne === "erreur_serveur" ? ["erreur_serveur"] : []);
      assert.deepEqual([ligne.dernier, ligne.supprime], ["g3", true]);
    });
  }

  test("réseau coupé ou 502 du proxy : rien ne quitte la file", async () => {
    for (const reponse of [{ reseau: true }, { statut: 502, corps: null, entetes: new Map() }]) {
      const f = fileSimulee(["c1"]);
      const bilan = await file.envoyerLot([changement(1)], { file: f, requete: async () => reponse });
      assert.equal(bilan.suite, "reessayer");
      assert.equal(bilan.message, null);
      assert.deepEqual([...f.reste], ["c1"]);
    }
  });

  test("Retry-After respecté ; 4xx du lot entier : un message, la file est gardée", async () => {
    const f = fileSimulee(["c1"]);
    const occupe = await file.envoyerLot([changement(1)], {
      file: f,
      requete: async () => ({ statut: 503, corps: null, entetes: new Map([["Retry-After", "12"]]) }),
    });
    assert.equal(occupe.attente, 12000);
    const refuse = await file.envoyerLot([changement(1)], {
      file: f,
      requete: async () => ({ statut: 400, corps: { erreur: "requete_invalide", message: "Corps illisible." }, entetes: new Map() }),
    });
    assert.equal(refuse.message, "Corps illisible.");
    assert.deepEqual([...f.reste], ["c1"]);
  });

  test("session expirée (401, 403) : on s'arrête, rien ne quitte la file", async () => {
    for (const statut of [401, 403]) {
      const f = fileSimulee(["c1"]);
      const bilan = await file.envoyerLot([changement(1)], { file: f, requete: async () => ({ statut, corps: null, entetes: new Map() }) });
      assert.equal(bilan.suite, "session");
      assert.deepEqual([...f.reste], ["c1"]);
    }
  });

  test("413 : le lot est coupé en deux et chaque moitié part", async () => {
    const paquet = [changement(1), changement(2), changement(3)];
    const f = fileSimulee(["c1", "c2", "c3"]);
    const tailles = [];
    const bilan = await file.envoyerLot(paquet, {
      file: f,
      requete: async (corps) => {
        tailles.push(corps.changements.length);
        assert.ok(corps.horloge_envoi);
        if (corps.changements.length > 2) return { statut: 413, corps: null, entetes: new Map() };
        return { statut: 200, corps: { resultats: corps.changements.map((c) => ({ id_changement: c.id_changement, statut: "applique" })) } };
      },
    });
    assert.deepEqual(tailles, [3, 2, 1]);
    assert.equal(bilan.suite, "continuer");
    assert.equal(bilan.resultats.length, 3);
    assert.equal(f.reste.size, 0);
  });
});

test("le canal passe les réponses du serveur aux autres pages ouvertes, pas à celle qui les a reçues", async () => {
  const [lecteur, autrePage] = [file.ouvrirCanal(), file.ouvrirCanal()];
  const recus = new Promise((resoudre) => lecteur.addEventListener("message", ({ data }) => resoudre(data)));
  autrePage.addEventListener("message", () => assert.fail("à elle-même"));
  autrePage.postMessage([{ uuid: "u1", statut: "applique" }]);
  assert.deepEqual(await recus, [{ uuid: "u1", statut: "applique" }]);
  lecteur.close();
  autrePage.close();
});

describe("resumerResultats (envoi depuis une page du site)", () => {
  test("acquittées, refus groupés par phrase, erreur_serveur ni l'un ni l'autre", () => {
    const efface = "L'élément auquel cette modification se rattache a été mis à la corbeille.";
    const bilan = file.resumerResultats([
      { statut: "applique" },
      { statut: "conflit", message: "Les deux versions sont gardées." },
      { statut: "refuse", erreur: "parent_efface", message: efface },
      { statut: "refuse", erreur: "parent_efface", message: efface },
      { statut: "refuse", erreur: "proprietaire" },
      { statut: "refuse", erreur: "erreur_serveur", message: "Le serveur n'a pas pu enregistrer cette modification." },
    ]);
    assert.equal(bilan.acquittees, 2);
    assert.deepEqual(bilan.refus, [
      { nombre: 2, message: efface },
      { nombre: 1, message: "Le serveur l'a refusée." },
    ]);
  });

  test("rien reçu : rien à dire", () => {
    assert.deepEqual(file.resumerResultats([]), { acquittees: 0, refus: [] });
    assert.deepEqual(file.resumerResultats(undefined), { acquittees: 0, refus: [] });
  });
});

test("resumerResultats : la position de lecture (ignorée) ne fait pas dire « enregistrée »", () => {
  const bilan = file.resumerResultats(
    [
      { id_changement: "lecture-1", statut: "applique" },
      { id_changement: "trait-1", statut: "refuse", erreur: "objet_efface", message: "Mis à la corbeille." },
    ],
    new Set(["lecture-1"]),
  );
  assert.deepEqual(bilan, { acquittees: 0, refus: [{ nombre: 1, message: "Mis à la corbeille." }] });
});
