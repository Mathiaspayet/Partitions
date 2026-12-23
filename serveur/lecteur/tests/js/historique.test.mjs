/*
 * Annuler et rétablir (historique.mjs) : les cas de l'appli (annotations/HistoriqueTest.kt), avec un
 * écrivain qui se conduit comme le serveur : une annotation supprimée ne revient jamais sous son uuid.
 */
import assert from "node:assert/strict";
import { beforeEach, describe, test } from "node:test";

import { Historique } from "../../static/lecteur/historique.mjs";

class Page {
  constructor() {
    this.annotations = new Map();
    this.supprimees = new Set();
    this.numero = 0;
  }

  creer(copie) {
    this.numero += 1;
    const uuid = `a${this.numero}`;
    this.annotations.set(uuid, copie.donnees);
    return uuid;
  }

  supprimer(uuid) {
    if (!this.annotations.delete(uuid)) return;
    this.supprimees.add(uuid);
  }

  remplacer(uuid, donnees) {
    if (this.annotations.has(uuid)) this.annotations.set(uuid, donnees);
  }

  get dessins() {
    return [...this.annotations.values()].map((d) => d.n).sort();
  }
}

const copie = (n) => ({ page: 0, type: "trait", donnees: { n } });

describe("annuler et rétablir", () => {
  let page;
  let h;
  const creer = (n) => {
    const uuid = page.creer(copie(n));
    h.noter([{ sorte: "creation", uuid, copie: copie(n) }]);
    return uuid;
  };
  const effacer = (...uuids) => {
    const action = uuids.map((uuid) => ({ sorte: "suppression", uuid, copie: { ...copie(), donnees: page.annotations.get(uuid) } }));
    for (const uuid of uuids) page.supprimer(uuid);
    h.noter(action);
  };
  const modifier = (uuid, n) => {
    const avant = page.annotations.get(uuid);
    page.remplacer(uuid, { n });
    h.noter([{ sorte: "modification", uuid, avant, apres: { n } }]);
  };

  beforeEach(() => {
    page = new Page();
    h = new Historique();
  });

  test("rien à annuler ni à rétablir au départ", () => {
    assert.equal(h.peutAnnuler, false);
    assert.equal(h.peutRetablir, false);
    assert.equal(h.annuler(page), null);
    assert.equal(h.retablir(page), null);
    h.noter([]);
    assert.equal(h.peutAnnuler, false);
  });

  test("un trait annulé puis rétabli revient sous un nouvel uuid", () => {
    const uuid = creer("un");
    h.annuler(page);
    assert.deepEqual(page.dessins, []);
    assert.equal(h.peutAnnuler, false);
    h.retablir(page);
    assert.deepEqual(page.dessins, ["un"]);
    assert.ok(!page.annotations.has(uuid));
    assert.ok(page.annotations.has(h.courant(uuid)));
    h.annuler(page);
    assert.deepEqual(page.dessins, []);
  });

  test("un coup de gomme sur plusieurs annotations est une seule action", () => {
    const uuids = [creer("un"), creer("deux"), creer("trois")];
    effacer(uuids[0], uuids[2]);
    assert.deepEqual(page.dessins, ["deux"]);
    h.annuler(page);
    assert.deepEqual(page.dessins, ["deux", "trois", "un"]);
    h.retablir(page);
    assert.deepEqual(page.dessins, ["deux"]);
  });

  test("les actions d'avant visent l'annotation recréée", () => {
    const uuid = creer("un");
    modifier(uuid, "deux");
    effacer(uuid);
    h.annuler(page); // la gomme : recréée sous un autre uuid
    assert.deepEqual(page.dessins, ["deux"]);
    h.annuler(page); // la modification, sur la recréée
    assert.deepEqual(page.dessins, ["un"]);
    h.annuler(page); // la création
    assert.deepEqual(page.dessins, []);
    for (let i = 0; i < 3; i += 1) h.retablir(page);
    assert.deepEqual(page.dessins, []);
    assert.equal(h.peutRetablir, false);
    h.annuler(page);
    assert.deepEqual(page.dessins, ["deux"]);
  });

  test("un nouveau geste oublie ce qui pouvait être rétabli", () => {
    creer("un");
    h.annuler(page);
    creer("deux");
    assert.equal(h.peutRetablir, false);
    assert.deepEqual(page.dessins, ["deux"]);
  });

  test("une annotation supprimée ailleurs entre-temps est passée", () => {
    const [a, b] = [creer("un"), creer("deux")];
    modifier(a, "un bis");
    page.supprimer(a); // reçu par la synchronisation
    h.annuler(page);
    assert.deepEqual(page.dessins, ["deux"]);
    h.annuler(page);
    assert.ok(!page.annotations.has(b));
    h.annuler(page);
    assert.deepEqual(page.dessins, []);
  });

  test("cent actions au plus ; vidé pour une autre partie", () => {
    for (let i = 0; i < 130; i += 1) creer(String(i));
    let defaites = 0;
    while (h.annuler(page)) defaites += 1;
    assert.equal(defaites, 100);
    assert.equal(page.annotations.size, 30);
    h.vider();
    assert.equal(h.peutRetablir, false);
  });
});
