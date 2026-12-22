/*
 * Navigation dans le lecteur (architecture §12.6) : version JavaScript du lecteur web.
 *
 * Traduction fidèle de serveur/bibliotheque/navigation.py (implémentation de référence : ses
 * « regles » font foi). Cas communs : contrats/modes_de_page.json et contrats/setlist.json, rejoués
 * par serveur/lecteur/tests/js/contrats.test.mjs.
 *
 * Vocabulaire :
 * - une position est un index dans l'ordre de lecture ; positions[p] = la page affichée ;
 * - un état : {position, demi, decalage, retour} ; « demi » (demi-page) est vrai quand l'écran montre
 *   le haut de la position suivante au-dessus du bas de la position courante ; « decalage »
 *   (défilement) = pixels défilés depuis le haut de la première position ; « retour » = l'état d'où
 *   l'on a suivi un lien (bouton « ← retour ») ;
 * - un mode : {type: une_page | deux_pages (avance 1 ou 2) | demi_page | defilement} ;
 * - le bord : "fin" quand « suivante » ne peut plus avancer, "debut" quand « précédente » ne peut
 *   plus reculer (en setlist, c'est là qu'on passe au morceau voisin).
 */
import { positions as positionsOrdre } from "./ordre_lecture.mjs";

export const MODES = ["une_page", "deux_pages", "demi_page", "defilement"];
export const PAS_DEFILEMENT = 0.9; // une pression fait défiler de 90 % de la hauteur visible
export const MARGE_BORD_PX = 0.5; // à moins d'un demi-pixel du bout, on est au bout

/** Partie ou mode inutilisable ; « code » : mode_inconnu, partie_vide, defilement_incomplet. */
export class ErreurNavigation extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

// ---------------------------------------------------------------------------------------------
// Contexte d'une partie
// ---------------------------------------------------------------------------------------------

/**
 * Ce que la navigation doit savoir d'une partie : ses positions, le mode, et en défilement
 * {hauteur_ecran, pages: [{hauteur, y0, y1}] indexé par numéro de page}.
 */
export function contextePartie(positions, mode, defilement = null) {
  const leMode = { ...(mode || { type: "une_page" }) };
  if (!MODES.includes(leMode.type)) throw new ErreurNavigation("mode_inconnu", `Mode de page inconnu : ${leMode.type}`);
  if (leMode.type === "deux_pages") leMode.avance = leMode.avance === 2 ? 2 : 1;
  if (!positions || !positions.length) throw new ErreurNavigation("partie_vide", "Une partie a au moins une page.");
  const contexte = { positions: positions.slice(), mode: leMode };
  if (leMode.type === "defilement") {
    if (!defilement || defilement.hauteur_ecran === null || defilement.hauteur_ecran === undefined || !defilement.pages) {
      throw new ErreurNavigation("defilement_incomplet", "Le défilement demande la hauteur de l'écran et celle des pages.");
    }
    const hauteurs = positions.map((page) => Number(defilement.pages[page].hauteur));
    const hauts = [0];
    for (const hauteur of hauteurs.slice(0, -1)) hauts.push(hauts[hauts.length - 1] + hauteur);
    const hauteurEcran = Number(defilement.hauteur_ecran);
    Object.assign(contexte, {
      hauteur_ecran: hauteurEcran,
      pages: defilement.pages,
      hauteurs,
      hauts,
      decalage_max: Math.max(0, hauts[hauts.length - 1] + hauteurs[hauteurs.length - 1] - hauteurEcran),
    });
  }
  return contexte;
}

/** Les pages à lire : l'ordre de lecture, ou toutes les pages dans l'ordre. */
export function positionsDe(nbPages, ordre) {
  return positionsOrdre(ordre, nbPages);
}

function etat(position, demi = false, decalage = null, retour = null) {
  return { position, demi, decalage, retour };
}

function sansRetour(e) {
  return etat(e.position, e.demi, e.decalage, null);
}

// ---------------------------------------------------------------------------------------------
// Défilement
// ---------------------------------------------------------------------------------------------

function positionAuDecalage(contexte, decalage) {
  let position = 0;
  contexte.hauts.forEach((haut, index) => {
    if (haut <= decalage + 1e-9) position = index;
  });
  return position;
}

function decalageVers(contexte, position, y = null) {
  let decalage = contexte.hauts[position];
  if (y !== null && y !== undefined) {
    const page = contexte.pages[contexte.positions[position]];
    const y0 = Number(page.y0);
    const y1 = Number(page.y1);
    if (y1 > y0) decalage += ((Math.min(Math.max(Number(y), y0), y1) - y0) / (y1 - y0)) * contexte.hauteurs[position];
  }
  return Math.min(Math.max(decalage, 0), contexte.decalage_max);
}

function etatDefilement(contexte, decalage, retour = null) {
  return etat(positionAuDecalage(contexte, decalage), false, decalage, retour);
}

/** Défilement libre (doigt, molette) : l'état qui montre ce décalage, ramené dans [0, max]. */
export function defilerA(contexte, decalage) {
  return etatDefilement(contexte, Math.min(Math.max(Number(decalage), 0), contexte.decalage_max));
}

// ---------------------------------------------------------------------------------------------
// Une partie : écran, aller à, début, fin
// ---------------------------------------------------------------------------------------------

/** État qui montre la position (en entier) ; « y » (repère de lecture) ne sert qu'au défilement. */
export function allerA(contexte, position, y = null) {
  const n = contexte.positions.length;
  let p = Math.min(Math.max(Math.trunc(Number(position)), 0), n - 1);
  const mode = contexte.mode;
  if (mode.type === "defilement") return etatDefilement(contexte, decalageVers(contexte, p, y));
  if (mode.type === "deux_pages" && mode.avance === 1 && p === n - 1 && n >= 2) p = n - 2;
  return etat(p);
}

export function etatDebut(contexte) {
  return allerA(contexte, 0);
}

/** Le dernier écran de la partie (celui où « suivante » arrive au bout). */
export function etatFin(contexte) {
  const n = contexte.positions.length;
  const mode = contexte.mode;
  if (mode.type === "defilement") return etatDefilement(contexte, contexte.decalage_max);
  if (mode.type === "deux_pages") return etat(mode.avance === 1 ? Math.max(0, n - 2) : 2 * Math.floor((n - 1) / 2));
  return etat(n - 1);
}

/** Ce qui est affiché : [{position, page, place}] (+ « y » en défilement). */
export function ecran(contexte, e) {
  const positions = contexte.positions;
  const p = e.position;
  const mode = contexte.mode.type;
  if (mode === "deux_pages") {
    const resultat = [{ position: p, page: positions[p], place: "gauche" }];
    if (p + 1 < positions.length) resultat.push({ position: p + 1, page: positions[p + 1], place: "droite" });
    return resultat;
  }
  if (mode === "demi_page" && e.demi) {
    return [
      { position: p + 1, page: positions[p + 1], place: "haut" },
      { position: p, page: positions[p], place: "bas" },
    ];
  }
  if (mode === "defilement") {
    const resultat = [];
    const basEcran = e.decalage + contexte.hauteur_ecran;
    contexte.hauts.forEach((haut, position) => {
      const hauteur = contexte.hauteurs[position];
      if (haut < basEcran && haut + hauteur > e.decalage) {
        resultat.push({ position, page: positions[position], place: "defilement", y: haut - e.decalage });
      }
    });
    return resultat;
  }
  return [{ position: p, page: positions[p], place: "entiere" }];
}

export function auBout(contexte, e) {
  return suivante(contexte, e) === null;
}

export function auDebut(contexte, e) {
  return precedente(contexte, e) === null;
}

function suivante(contexte, e) {
  const n = contexte.positions.length;
  const p = e.position;
  const mode = contexte.mode;
  if (mode.type === "defilement") {
    if (e.decalage >= contexte.decalage_max - MARGE_BORD_PX) return null;
    return etatDefilement(contexte, Math.min(e.decalage + PAS_DEFILEMENT * contexte.hauteur_ecran, contexte.decalage_max));
  }
  if (mode.type === "deux_pages") return p + 2 <= n - 1 ? etat(p + mode.avance) : null;
  if (mode.type === "demi_page") {
    if (e.demi) return etat(p + 1);
    return p < n - 1 ? etat(p, true) : null;
  }
  return p < n - 1 ? etat(p + 1) : null;
}

function precedente(contexte, e) {
  const p = e.position;
  const mode = contexte.mode;
  if (mode.type === "defilement") {
    if (e.decalage <= MARGE_BORD_PX) return null;
    return etatDefilement(contexte, Math.max(e.decalage - PAS_DEFILEMENT * contexte.hauteur_ecran, 0));
  }
  if (mode.type === "deux_pages") return p > 0 ? etat(Math.max(0, p - mode.avance)) : null;
  if (mode.type === "demi_page") {
    // « Précédente » défait exactement la dernière étape.
    if (e.demi) return etat(p);
    return p > 0 ? etat(p - 1, true) : null;
  }
  return p > 0 ? etat(p - 1) : null;
}

function memePage(contexte, avant, apres) {
  if (contexte.mode.type === "defilement") return avant.position === apres.position;
  return avant.position === apres.position && avant.demi === apres.demi;
}

/**
 * Position visée par un lien posé sur la position « depuis » : la première position après elle dont
 * la page est cible_page, à défaut la première position de cette page ; null si la page n'est pas
 * dans l'ordre de lecture.
 */
export function cibleLien(contexte, depuis, ciblePage) {
  const candidates = [];
  contexte.positions.forEach((page, index) => {
    if (page === ciblePage) candidates.push(index);
  });
  if (!candidates.length) return null;
  const apres = candidates.filter((index) => index > depuis);
  return apres.length ? apres[0] : candidates[0];
}

/**
 * Applique une commande ; renvoie [nouvel état, bord]. Commandes : suivante, precedente, retour,
 * {type: lien, depuis, cible_page, cible_y}, {type: aller_a, position, y facultatif}.
 */
export function appliquer(contexte, e, commande) {
  const nature = commande.type;
  const retour = e.retour ?? null;
  if (nature === "suivante") {
    const s = suivante(contexte, e);
    if (s === null) return [e, "fin"];
    s.retour = memePage(contexte, e, s) ? retour : null;
    return [s, null];
  }
  if (nature === "precedente") {
    if (retour !== null) return [sansRetour(retour), null];
    const p = precedente(contexte, e);
    if (p === null) return [e, "debut"];
    return [p, null];
  }
  if (nature === "retour") return retour !== null ? [sansRetour(retour), null] : [e, null];
  if (nature === "lien") {
    const cible = cibleLien(contexte, commande.depuis, commande.cible_page);
    if (cible === null) return [e, null];
    const nouveau = allerA(contexte, cible, commande.cible_y ?? null);
    nouveau.retour = sansRetour(e);
    return [nouveau, null];
  }
  if (nature === "aller_a") return [allerA(contexte, commande.position, commande.y ?? null), null];
  throw new Error(`Commande inconnue : ${nature}`);
}

/** Nouveau contexte et état quand on change de mode : on garde la position, on perd le retour. */
export function changerMode(contexte, e, mode, defilement = null) {
  const nouveau = contextePartie(contexte.positions, mode, defilement);
  return [nouveau, allerA(nouveau, e.position)];
}

/** Le même endroit d'une page, quand sa hauteur à l'écran a changé (« decalage », en défilement). */
function memeEndroit(ancien, nouveau, e) {
  if (nouveau.mode.type !== "defilement") return etat(e.position, e.demi, null);
  const part = (e.decalage - ancien.hauts[e.position]) / ancien.hauteurs[e.position];
  return defilerA(nouveau, nouveau.hauts[e.position] + part * nouveau.hauteurs[e.position]);
}

/**
 * Lecteur web seulement (hors contrat) : la scène a changé de TAILLE, pas de mode (palette d'annotation
 * ouverte, déplacée ou fermée, fenêtre ou iPad tournés). Contrairement à changerMode, rien ne bouge :
 * on garde la vue demi-page, l'endroit de la page (défilement) et le « Retour » d'un lien (WG-01).
 */
export function redimensionner(contexte, e, defilement = null) {
  const nouveau = contextePartie(contexte.positions, contexte.mode, defilement);
  const resultat = memeEndroit(contexte, nouveau, e);
  resultat.retour = e.retour ? memeEndroit(contexte, nouveau, e.retour) : null;
  return [nouveau, resultat];
}

// ---------------------------------------------------------------------------------------------
// Setlist (§12.6) : préparation des éléments, puis un seul flux de pages
// ---------------------------------------------------------------------------------------------

export const MOTIFS = {
  partie: "",
  recue: "",
  pause: "",
  texte: "",
  tacet: "Tacet",
  sans_partie: "Pas de partie",
  fichier_manquant: "Partition manquante",
  corbeille: "À la corbeille",
  supprimee: "",
  recue_absente: "Partition reçue sur une autre tablette, pas encore rangée",
};
export const JOUABLES = ["partie", "recue"];
export const TITRE_PAUSE = "Pause";
export const TITRE_SUPPRIMEE = "Œuvre supprimée";
const NUMEROTES = ["oeuvre", "fichier"];

function a(objet, cle) {
  return objet && Object.prototype.hasOwnProperty.call(objet, cle) ? objet[cle] : undefined;
}

/**
 * Setlist.elements (§5.4) -> morceaux prêts pour le lecteur.
 * oeuvres {uuid: {titre, supprime}} (absente = purgée) ; maPartie {uuid œuvre: uuid partie |
 * "tacet" | null} ; parties {uuid: {libelle, nb_pages, ordre_lecture, disponible}} ; recues
 * {uuid import: {nb_pages}}. Les éléments de type inconnu sont sautés (§6.7).
 */
export function preparerSetlist(elements, { oeuvres, maPartie, parties, recues }) {
  const connus = elements.filter((element) => ["oeuvre", "fichier", "pause", "texte"].includes(element.type));
  const total = connus.filter((element) => NUMEROTES.includes(element.type)).length;
  const morceaux = [];
  let numero = 0;
  for (const element of connus) {
    const nature = element.type;
    const m = {
      cle: element.cle,
      type: nature,
      etat: null,
      titre: "",
      libelle: "",
      numero: null,
      total,
      note: element.note || "",
      enchainer: Boolean(element.enchainer ?? false),
      partie: null,
      positions: null,
    };
    if (NUMEROTES.includes(nature)) {
      numero += 1;
      m.numero = numero;
    }
    if (nature === "pause") {
      Object.assign(m, { etat: "pause", titre: element.texte || TITRE_PAUSE });
    } else if (nature === "texte") {
      Object.assign(m, { etat: "texte", titre: element.texte || "" });
    } else if (nature === "fichier") {
      m.titre = element.titre || "";
      const recue = a(recues, element.import);
      if (recue) {
        Object.assign(m, { etat: "recue", positions: positionsOrdre(null, Math.trunc(Number(recue.nb_pages))) });
      } else {
        m.etat = "recue_absente";
      }
    } else {
      const oeuvre = a(oeuvres, element.oeuvre);
      if (oeuvre === undefined || oeuvre === null) {
        Object.assign(m, { etat: "supprimee", titre: TITRE_SUPPRIMEE });
      } else {
        m.titre = oeuvre.titre;
        const choix = a(maPartie, element.oeuvre) ?? null;
        if (oeuvre.supprime) m.etat = "corbeille";
        else if (choix === "tacet") m.etat = "tacet";
        else if (choix === null) m.etat = "sans_partie";
        else {
          const partie = a(parties, choix) || {};
          Object.assign(m, { partie: choix, libelle: partie.libelle || "" });
          if (partie.disponible) {
            Object.assign(m, {
              etat: "partie",
              positions: positionsDe(Math.trunc(Number(partie.nb_pages)), partie.ordre_lecture ?? null),
            });
          } else {
            m.etat = "fichier_manquant";
          }
        }
      }
    }
    m.motif = MOTIFS[m.etat];
    morceaux.push(m);
  }
  return morceaux;
}

/** « 3/14 » pour un morceau numéroté ; null pour une pause ou un texte. */
export function repereMorceau(m) {
  return m.numero ? `${m.numero}/${m.total}` : null;
}

/** « Ensuite : 5/14 Africa – Trompette en Sib 2 » (bandeau de fin de morceau). */
export function texteEnsuite(m) {
  const morceaux = ["Ensuite :"];
  const repere = repereMorceau(m);
  if (repere) morceaux.push(repere);
  morceaux.push(m.titre);
  const texte = morceaux.join(" ");
  const complement = m.etat === "partie" ? m.libelle : m.motif;
  return complement ? `${texte} – ${complement}` : texte;
}

/**
 * Flux de pages d'une setlist : les morceaux jouables enchaînés, les autres éléments en pages plein
 * écran passées d'une pression. État : {element, position, demi, decalage, retour} (position null
 * sur une page plein écran).
 */
export class Setlist {
  constructor(morceaux, mode, hauteurEcran = null, pagesDefilement = null) {
    this.initialiser(morceaux, mode, hauteurEcran, pagesDefilement);
  }

  initialiser(morceaux, mode, hauteurEcran = null, pagesDefilement = null) {
    this.morceaux = morceaux.slice();
    this.mode = mode;
    this.hauteurEcran = hauteurEcran;
    this.pagesDefilement = pagesDefilement || {};
    this.index = new Map(this.morceaux.map((m, numero) => [m.cle, numero]));
    this.contextes = new Map();
    for (const m of this.morceaux) {
      if (JOUABLES.includes(m.etat)) {
        let defilement = null;
        if ((mode || {}).type === "defilement") {
          defilement = { hauteur_ecran: hauteurEcran, pages: this.pagesDefilement[m.cle] };
        }
        this.contextes.set(m.cle, contextePartie(m.positions, mode, defilement));
      }
    }
  }

  avecElement(cle, e) {
    return { element: cle, ...e };
  }

  debutElement(numero) {
    const cle = this.morceaux[numero].cle;
    if (this.contextes.has(cle)) return this.avecElement(cle, etatDebut(this.contextes.get(cle)));
    return this.avecElement(cle, etat(null));
  }

  finElement(numero) {
    const cle = this.morceaux[numero].cle;
    if (this.contextes.has(cle)) return this.avecElement(cle, etatFin(this.contextes.get(cle)));
    return this.avecElement(cle, etat(null));
  }

  /** Début de la setlist, ou d'un élément (et d'une position) ; null si la setlist est vide. */
  ouvrir(cle = null, position = null) {
    if (!this.morceaux.length) return null;
    const numero = cle !== null && cle !== undefined ? (this.index.has(cle) ? this.index.get(cle) : 0) : 0;
    let e = this.debutElement(numero);
    if (position !== null && position !== undefined && this.contextes.has(e.element)) {
      e = this.avecElement(e.element, allerA(this.contextes.get(e.element), position));
    }
    return e;
  }

  static partie(e) {
    return { position: e.position, demi: e.demi, decalage: e.decalage, retour: e.retour };
  }

  /** Renvoie [nouvel état, bord] ; commandes d'une partie, plus morceau_suivant, morceau_precedent, aller_a {element}. */
  appliquer(e, commande) {
    if (e === null || e === undefined) {
      if (["suivante", "morceau_suivant"].includes(commande.type)) return [null, "fin"];
      return [null, ["precedente", "morceau_precedent"].includes(commande.type) ? "debut" : null];
    }
    const nature = commande.type;
    const numero = this.index.get(e.element);
    const contexte = this.contextes.get(e.element);
    const dernier = this.morceaux.length - 1;

    if (["suivante", "precedente", "retour", "lien"].includes(nature) && contexte !== undefined) {
      const [nouveau, bord] = appliquer(contexte, Setlist.partie(e), commande);
      if (bord === "fin" && numero < dernier) return [this.debutElement(numero + 1), null];
      if (bord === "debut" && numero > 0) return [this.finElement(numero - 1), null];
      return [this.avecElement(e.element, nouveau), bord];
    }
    if (nature === "suivante") return numero < dernier ? [this.debutElement(numero + 1), null] : [e, "fin"];
    if (nature === "precedente") return numero > 0 ? [this.finElement(numero - 1), null] : [e, "debut"];
    if (nature === "retour" || nature === "lien") return [e, null];
    if (nature === "morceau_suivant") return numero < dernier ? [this.debutElement(numero + 1), null] : [e, "fin"];
    if (nature === "morceau_precedent") return numero > 0 ? [this.debutElement(numero - 1), null] : [e, "debut"];
    if (nature === "aller_a") {
      if (!this.index.has(commande.element)) return [e, null];
      return [this.ouvrir(commande.element, commande.position ?? null), null];
    }
    throw new Error(`Commande inconnue : ${nature}`);
  }

  /** Même élément et même position dans le nouveau mode (le retour de lien est perdu). */
  changerMode(e, mode, hauteurEcran = null, pagesDefilement = null) {
    const position = e ? e.position : null;
    this.initialiser(this.morceaux, mode, hauteurEcran, pagesDefilement);
    if (e === null || e === undefined) return null;
    if (this.contextes.has(e.element)) return this.avecElement(e.element, allerA(this.contextes.get(e.element), position));
    return this.avecElement(e.element, etat(null));
  }

  /** Même mode, autre taille d'écran (voir redimensionner, ci-dessus) : la vue ne bouge pas. */
  redimensionner(e, hauteurEcran = null, pagesDefilement = null) {
    const ancien = e ? this.contextes.get(e.element) : undefined;
    this.initialiser(this.morceaux, this.mode, hauteurEcran, pagesDefilement);
    if (e === null || e === undefined) return null;
    if (ancien === undefined) return e; // page plein écran : rien à replacer
    const defilement = this.mode.type === "defilement" ? { hauteur_ecran: hauteurEcran, pages: this.pagesDefilement[e.element] } : null;
    return this.avecElement(e.element, redimensionner(ancien, Setlist.partie(e), defilement)[1]);
  }

  /** {ecran, special, repere, bandeau} pour l'état. */
  affichage(e) {
    if (e === null || e === undefined) return { ecran: [], special: null, repere: null, bandeau: null };
    const numero = this.index.get(e.element);
    const m = this.morceaux[numero];
    const contexte = this.contextes.get(e.element);
    let contenu;
    let special;
    let fin;
    if (contexte === undefined) {
      contenu = [];
      special = { titre: m.titre, motif: m.motif };
      fin = true;
    } else {
      contenu = ecran(contexte, Setlist.partie(e));
      special = null;
      fin = auBout(contexte, Setlist.partie(e));
    }
    let bandeau = null;
    if (fin && numero < this.morceaux.length - 1) {
      const suivant = this.morceaux[numero + 1];
      bandeau = { texte: texteEnsuite(suivant), note: suivant.note || null, enchainer: m.enchainer };
    }
    return { ecran: contenu, special, repere: repereMorceau(m), bandeau };
  }
}
