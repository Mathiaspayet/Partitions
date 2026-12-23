/*
 * Modifications d'annotations (modifications.mjs) : la forme envoyée (§6.4.2) et ce qui reste à l'écran
 * quand une réponse du serveur, plus ancienne, arrive entre deux gestes.
 */
import assert from "node:assert/strict";
import { beforeEach, describe, test } from "node:test";

import * as M from "../../static/lecteur/modifications.mjs";

const MOI = "moi";
const QUAND = "2026-01-02T03:04:05.000Z";
const copie = (n) => ({ page: 1, type: "texte", donnees: { x: 0.1, y: 0.2, texte: String(n), taille: 0.025, couleur: "#000000" } });
const objet = (uuid, revision, n, supprime = false) => ({
  type: "annotation",
  uuid,
  revision,
  supprime,
  donnees: { utilisateur: MOI, partie: "p", ...copie(n) },
});

describe("modifications d'annotations", () => {
  let annotations;
  let numero;
  const textes = () => [...annotations.values()].map((a) => a.donnees.texte);
  const id = () => `c${(numero += 1)}`;
  const creer = (uuid, n) => M.changementCreation({ uuid, id_changement: id(), moi: MOI, partie: "p", copie: copie(n), quand: QUAND });
  const modifier = (uuid, n) =>
    M.changementModification({ annotation: annotations.get(uuid), id_changement: id(), donnees: copie(n).donnees, quand: QUAND });
  const supprimer = (uuid) => M.changementSuppression({ annotation: annotations.get(uuid), id_changement: id(), quand: QUAND });
  const faire = (changement) => {
    M.appliquerChangement(annotations, changement, MOI);
    return changement;
  };

  beforeEach(() => {
    annotations = new Map();
    numero = 0;
  });

  test("créer, modifier, supprimer : la forme de §6.4.2", () => {
    const creation = faire(creer("a", 1));
    assert.deepEqual(creation, {
      type: "annotation",
      uuid: "a",
      id_changement: "c1",
      supprime: false,
      base_revision: null,
      modifie_le: QUAND,
      donnees: { utilisateur: MOI, partie: "p", page: 1, type: "texte", donnees: copie(1).donnees, cree_le_client: QUAND },
    });
    // Rien que le dessin : la page, la partie et le compte ne changent jamais.
    const modification = faire(modifier("a", 2));
    assert.deepEqual(modification.donnees, { donnees: copie(2).donnees });
    assert.deepEqual(modification.base, { donnees: copie(1).donnees });
    assert.equal(modification.supprime, false);
    assert.deepEqual(textes(), ["2"]);
    assert.equal(annotations.get("a").page, 1);
    const suppression = faire(supprimer("a"));
    assert.deepEqual(suppression.donnees, {});
    assert.equal(suppression.supprime, true);
    assert.equal(annotations.size, 0);
  });

  test("modifier une annotation du serveur part de sa révision", () => {
    M.appliquerObjet(annotations, objet("a", 41, 1), MOI);
    assert.equal(modifier("a", 2).base_revision, 41);
    faire(modifier("a", 2));
    assert.equal(annotations.get("a").revision, 41);
  });

  test("modifier une annotation effacée ailleurs ne la recrée pas", () => {
    M.appliquerObjet(annotations, objet("a", 41, 1), MOI);
    const modification = modifier("a", 2);
    M.appliquerObjet(annotations, objet("a", 42, 1, true), MOI);
    faire(modification);
    assert.equal(annotations.size, 0);
  });

  test("la réponse à un envoi ne fait pas revenir en arrière ce qui attend encore", () => {
    faire(creer("a", 1));
    const enAttente = [faire(modifier("a", 2)), faire(modifier("a", 3))];
    M.appliquerObjet(annotations, objet("a", 50, 1), MOI, enAttente);
    assert.deepEqual(textes(), ["3"]);
    assert.equal(annotations.get("a").revision, 50); // la prochaine modification partira de là
    M.appliquerObjet(annotations, objet("a", 51, 2), MOI, [enAttente[1]]);
    assert.deepEqual(textes(), ["3"]);
    const effacer = faire(supprimer("a"));
    M.appliquerObjet(annotations, objet("a", 52, 3), MOI, [effacer]);
    assert.equal(annotations.size, 0);
  });

  test("relire les annotations : celles du serveur, puis ce qui attend", () => {
    M.appliquerObjet(annotations, objet("ancienne", 3, "ancienne"), MOI);
    const enAttente = [creer("b", 2)];
    const lues = M.fusionnerLecture(annotations, { revision: 60, objets: [objet("a", 10, 1)] }, new Map(), MOI, enAttente);
    assert.deepEqual([...lues.keys()], ["a", "b"]);
  });

  test("une lecture partie avant un envoi et arrivée après n'en efface rien", () => {
    M.appliquerObjet(annotations, objet("creee", 61, "créée"), MOI);
    M.appliquerObjet(annotations, objet("deplacee", 62, "après"), MOI);
    const effacees = new Map([["effacee", 63]]);
    const objets = [objet("deplacee", 20, "avant"), objet("effacee", 21, "effacée"), objet("autre", 22, "autre")];
    const lues = M.fusionnerLecture(annotations, { revision: 60, objets }, effacees, MOI);
    assert.deepEqual(new Set([...lues.values()].map((a) => a.donnees.texte)), new Set(["créée", "après", "autre"]));
  });
});
