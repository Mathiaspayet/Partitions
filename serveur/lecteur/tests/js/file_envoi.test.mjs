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
    const changements = Array.from({ length: 450 }, (_, i) => ({ id_changement: String(i) }));
    const decoupe = file.lots(changements);
    assert.deepEqual(decoupe.map((l) => l.length), [200, 200, 50]);
    assert.deepEqual(decoupe.flat(), changements);
    assert.deepEqual(file.lots([]), []);
  });

  test("lots : limite en octets, un changement trop gros part seul", () => {
    const gros = { id_changement: "g", donnees: "x".repeat(600) };
    const petit = { id_changement: "p" };
    const decoupe = file.lots([petit, gros, petit, petit], 200, 500);
    assert.deepEqual(decoupe.map((l) => l.map((c) => c.id_changement)), [["p"], ["g"], ["p", "p"]]);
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
    const a = file.enregistrementPour({ id_changement: "a" }, { compte: "moi", maintenant: 2 });
    const b = file.enregistrementPour({ id_changement: "b" }, { compte: "moi", maintenant: 1 });
    const c = file.enregistrementPour({ id_changement: "c" }, { compte: "autre", maintenant: 1 });
    for (const e of [a, b, c]) await stock.ajouter(e);
    assert.deepEqual((await stock.lister("moi")).map((e) => e.id_changement), ["b", "a"]);
    await stock.retirer(["b"]);
    assert.deepEqual((await stock.lister("moi")).map((e) => e.id_changement), ["a"]);
    assert.deepEqual((await stock.lister("autre")).map((e) => e.id_changement), ["c"]);
  });
});
