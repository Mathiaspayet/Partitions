/*
 * Annuler et rétablir (architecture §8.4) : les règles de l'appli (annotations/Historique.kt).
 *
 * - Un geste (un trait, un coup de gomme, le déplacement de plusieurs annotations…) est UNE action,
 *   défaite d'un seul toucher ; on en garde 100.
 * - Seuls les gestes faits ici y entrent : jamais une annotation de l'autre compte, ni ce qui arrive par
 *   la synchronisation. L'historique ne vaut que pour la partie affichée (lecteur.mjs le vide ensuite).
 * - Défaire une suppression recrée l'annotation sous un NOUVEL uuid : sur le serveur, une annotation
 *   supprimée le reste (§6.4.3). La correspondance est gardée pour les actions d'avant.
 * - Une annotation qui n'existe plus (supprimée ailleurs entre-temps) est passée, sans erreur.
 *
 * Une opération : {sorte: "creation" | "suppression", uuid, copie} ou
 * {sorte: "modification", uuid, avant, apres} ; « copie » = {page, type, donnees}.
 * L'écrivain (lecteur.mjs) : creer(copie) → uuid, supprimer(uuid), remplacer(uuid, donnees).
 */

export class Historique {
  constructor(limite = 100) {
    this.limite = limite;
    this.vider();
  }

  vider() {
    this.passe = [];
    this.futur = [];
    this.alias = new Map();
  }

  get peutAnnuler() {
    return this.passe.length > 0;
  }

  get peutRetablir() {
    return this.futur.length > 0;
  }

  /** L'uuid actuel d'une annotation, après d'éventuelles recréations. */
  courant(uuid) {
    let actuel = uuid;
    while (this.alias.has(actuel)) actuel = this.alias.get(actuel);
    return actuel;
  }

  /** Note une action faite (sans opération, rien). Ce qui pouvait être rétabli est oublié. */
  noter(action) {
    if (!action.length) return;
    this.passe.push(action);
    if (this.passe.length > this.limite) this.passe.shift();
    this.futur = [];
  }

  /** Défait la dernière action et la renvoie ; null s'il n'y en a pas. */
  annuler(ecrivain) {
    const action = this.passe.pop();
    if (!action) return null;
    for (const operation of action.slice().reverse()) {
      const { sorte, uuid, copie, avant } = operation;
      if (sorte === "creation") ecrivain.supprimer(this.courant(uuid));
      else if (sorte === "suppression") this.#recreer(uuid, copie, ecrivain);
      else ecrivain.remplacer(this.courant(uuid), avant);
    }
    this.futur.push(action);
    return action;
  }

  /** Refait la dernière action défaite et la renvoie ; null s'il n'y en a pas. */
  retablir(ecrivain) {
    const action = this.futur.pop();
    if (!action) return null;
    for (const { sorte, uuid, copie, apres } of action) {
      if (sorte === "creation") this.#recreer(uuid, copie, ecrivain);
      else if (sorte === "suppression") ecrivain.supprimer(this.courant(uuid));
      else ecrivain.remplacer(this.courant(uuid), apres);
    }
    this.passe.push(action);
    return action;
  }

  #recreer(uuid, copie, ecrivain) {
    this.alias.set(this.courant(uuid), ecrivain.creer(copie));
  }
}
