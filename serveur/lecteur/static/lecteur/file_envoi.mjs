/*
 * File d'envoi du lecteur web (architecture §8.4) : chaque modification (annotation, rotation,
 * coupure, position de lecture) est d'abord rangée dans IndexedDB, puis envoyée à
 * POST /lecteur/api/synchro (même corps et même réponse que POST /api/v1/synchro, §6.4).
 *
 * Une modification ne quitte la file qu'après une réponse « applique » ou « conflit » du serveur
 * (ou un refus définitif, montré à la personne). Tant qu'elle n'est pas acquittée, elle reste dans
 * IndexedDB (même après un rechargement de la page) et le bandeau en affiche le nombre.
 *
 * Fonctions pures (testées par node) : nouvelUuid, enregistrementPour, changementAEnvoyer, lots,
 * issue, envoyerLot (avec une file et une requête simulées). Le stockage (classe FileEnvoi) n'est
 * utilisé que dans le navigateur. La même file est vidée par le lecteur (lecteur.mjs) et, depuis
 * les autres pages du site, par envoi_differe.mjs : une modification faite pendant une panne du
 * serveur part dès qu'une page de Partitions est ouverte, même sans rouvrir le lecteur.
 */

export const NOM_BASE = "partitions-lecteur";
export const MAGASIN = "changements";
export const MAX_CHANGEMENTS = 200; // par envoi (§6.4.2)
export const MAX_OCTETS = 900 * 1024; // un peu sous la limite de 1 Mo du serveur

// Session de cette page : « age_ms » n'a de sens que mesuré avec la même horloge (performance.now()).
export const SESSION_PAGE = nouvelUuid();

/**
 * Un uuid version 4. crypto.randomUUID() n'existe que dans un contexte sécurisé (HTTPS) : à la maison,
 * en http://192.168…, on le fabrique avec crypto.getRandomValues(), disponible partout.
 */
export function nouvelUuid(hasard = null) {
  const octets = new Uint8Array(16);
  if (hasard) hasard(octets);
  else globalThis.crypto.getRandomValues(octets);
  octets[6] = (octets[6] & 0x0f) | 0x40;
  octets[8] = (octets[8] & 0x3f) | 0x80;
  const hexa = Array.from(octets, (o) => o.toString(16).padStart(2, "0")).join("");
  return `${hexa.slice(0, 8)}-${hexa.slice(8, 12)}-${hexa.slice(12, 16)}-${hexa.slice(16, 20)}-${hexa.slice(20)}`;
}

let dernierOrdre = 0;

/**
 * L'enregistrement rangé dans IndexedDB pour un changement (§6.4.2, sans « age_ms ») :
 * {id_changement, compte, partie, session, t_perf, ordre, changement}.
 */
export function enregistrementPour(changement, { compte, partie = null, maintenant = Date.now(), tPerf = null, session = SESSION_PAGE }) {
  // Toujours croissant, même pour cent modifications faites d'un geste ou si l'horloge recule : le
  // serveur doit recevoir une annotation avant sa modification.
  dernierOrdre = Math.max(dernierOrdre + 1, maintenant * 1000);
  return {
    id_changement: changement.id_changement,
    compte,
    partie,
    session,
    t_perf: tPerf ?? (globalThis.performance ? performance.now() : null),
    ordre: dernierOrdre,
    changement,
  };
}

/**
 * Le changement tel qu'il part : « age_ms » = temps écoulé depuis la modification, seulement s'il a
 * été mesuré dans cette même page (même horloge monotone, comme BOOT_COUNT sur Android, §6.4.4).
 */
export function changementAEnvoyer(enregistrement, { session = SESSION_PAGE, maintenantPerf = null } = {}) {
  const changement = { ...enregistrement.changement };
  delete changement.age_ms;
  const perf = maintenantPerf ?? (globalThis.performance ? performance.now() : null);
  if (enregistrement.session === session && typeof enregistrement.t_perf === "number" && typeof perf === "number") {
    changement.age_ms = Math.max(0, Math.round(perf - enregistrement.t_perf));
  }
  return changement;
}

function taille(objet) {
  return new TextEncoder().encode(JSON.stringify(objet)).length + 1;
}

/**
 * Découpe des changements en lots d'au plus 200 changements et MAX_OCTETS octets (au moins un par lot).
 * Jamais deux fois le même objet dans un lot : la suite d'un geste (déplacer, effacer ce qu'on vient
 * d'écrire) attend que le serveur ait accepté son début. Sinon, si celui-ci échoue un instant, la suite
 * serait refusée pour de bon ; et si la réponse se perd, le renvoi du début passerait pour un conflit.
 */
export function lots(changements, maxChangements = MAX_CHANGEMENTS, maxOctets = MAX_OCTETS) {
  const resultat = [];
  let courant = [];
  let octets = 0;
  let objets = new Set();
  for (const changement of changements) {
    const t = taille(changement);
    if (courant.length && (courant.length >= maxChangements || octets + t > maxOctets || objets.has(changement.uuid))) {
      resultat.push(courant);
      courant = [];
      octets = 0;
      objets = new Set();
    }
    courant.push(changement);
    objets.add(changement.uuid);
    octets += t;
  }
  if (courant.length) resultat.push(courant);
  return resultat;
}

/**
 * Que faire d'un résultat de l'envoi (§6.4) ?
 * - "acquitte" : « applique » ou « conflit » : le changement quitte la file, l'objet serveur fait foi ;
 * - "reessayer" : refus « erreur_serveur » (passager) : il reste dans la file ;
 * - "refuse" : refus définitif : il quitte la file (gardé dans l'historique du serveur), la personne
 *   est prévenue, et l'objet serveur (s'il existe) remplace la version locale.
 */
export function issue(resultat) {
  if (!resultat || typeof resultat !== "object") return "reessayer";
  if (resultat.statut === "applique" || resultat.statut === "conflit") return "acquitte";
  if (resultat.statut === "refuse" && resultat.erreur === "erreur_serveur") return "reessayer";
  if (resultat.statut === "refuse") return "refuse";
  return "reessayer";
}

/**
 * Bilan des résultats d'un envoi, pour prévenir la personne depuis une page du site
 * (envoi_differe.mjs) : { acquittees, refus: [{nombre, message}] }. Les refus définitifs sont groupés
 * par phrase du serveur ; ceux qu'on réessaiera (erreur_serveur) ne comptent ni d'un côté ni de l'autre.
 * « ignorer » : les id_changement dont on ne parle pas (la position de lecture, enregistrée sans bruit).
 */
export function resumerResultats(resultats, ignorer = new Set()) {
  let acquittees = 0;
  const refus = new Map();
  for (const resultat of resultats || []) {
    if (resultat && ignorer.has(resultat.id_changement)) continue;
    const suite = issue(resultat);
    if (suite === "acquitte") acquittees += 1;
    else if (suite === "refuse") {
      const message = resultat.message || "Le serveur l'a refusée.";
      refus.set(message, (refus.get(message) || 0) + 1);
    }
  }
  return { acquittees, refus: [...refus].map(([message, nombre]) => ({ nombre, message })) };
}

const acquittees = new Map(); // uuid -> révision donnée par le serveur à ma dernière écriture

/**
 * Une suppression faite avant l'accusé de ma propre écriture (annuler un trait à peine tracé) part de la
 * révision que le serveur lui a donnée depuis : sinon il y verrait la modification de quelqu'un d'autre et
 * noterait un conflit dans l'historique.
 */
function aJour(changement) {
  const revision = changement.supprime ? acquittees.get(changement.uuid) : null;
  return revision > (changement.base_revision || 0) ? { ...changement, base_revision: revision } : changement;
}

/**
 * Envoie un lot de changements (POST /lecteur/api/synchro) et range la file selon les résultats :
 * un changement acquitté (« applique », « conflit ») ou refusé pour de bon quitte la file ; les autres
 * y restent, rien n'est perdu.
 *
 * requete(corps) → Promise<{reseau: true} | {statut, corps, entetes}> ; file : {retirer(ids)}.
 * Renvoie un bilan {suite, statut, attente, message, resultats} :
 * - suite "continuer" : lot traité, on peut envoyer le suivant ;
 * - suite "reessayer" : on réessaiera (après « attente » ms si le serveur l'a demandé, sinon au
 *   rythme de l'appelant) ; « message » : phrase à montrer pour un refus 4xx du lot entier ;
 * - suite "session" : 401 ou 403, il faut se reconnecter (ou recharger la page) ;
 * resultats : les résultats du serveur, pour que l'appelant applique les objets et prévienne.
 * Un lot trop gros (413) est coupé en deux.
 */
export async function envoyerLot(paquet, { requete, file }) {
  const reponse = await requete({ horloge_envoi: new Date().toISOString(), changements: paquet.map(aJour) });
  if (reponse.reseau) return { suite: "reessayer", statut: 0, attente: null, message: null, resultats: [] };
  if (reponse.statut === 413 && paquet.length > 1) {
    const moitie = Math.ceil(paquet.length / 2);
    const premier = await envoyerLot(paquet.slice(0, moitie), { requete, file });
    if (premier.suite !== "continuer") return premier;
    const second = await envoyerLot(paquet.slice(moitie), { requete, file });
    return { ...second, resultats: [...premier.resultats, ...second.resultats] };
  }
  if (reponse.statut === 401 || reponse.statut === 403) {
    return { suite: "session", statut: reponse.statut, attente: null, message: null, resultats: [] };
  }
  if (reponse.statut !== 200 || !reponse.corps || !Array.isArray(reponse.corps.resultats)) {
    const attente = Number(reponse.entetes?.get?.("Retry-After")) * 1000;
    const refusDuLot = reponse.statut >= 400 && reponse.statut < 500;
    return {
      suite: "reessayer",
      statut: reponse.statut,
      attente: Number.isFinite(attente) && attente > 0 ? attente : null,
      message: refusDuLot ? reponse.corps?.message || "Une modification n'a pas pu être envoyée." : null,
      resultats: [],
    };
  }
  const resultats = reponse.corps.resultats;
  const aRetirer = [];
  let reessayer = false;
  for (const resultat of resultats) {
    if (issue(resultat) === "reessayer") reessayer = true;
    else if (resultat.id_changement) aRetirer.push(resultat.id_changement);
    if (issue(resultat) === "acquitte" && resultat.objet) acquittees.set(resultat.uuid, resultat.objet.revision);
  }
  await file.retirer(aRetirer);
  return { suite: reessayer ? "reessayer" : "continuer", statut: 200, attente: reessayer ? 30000 : null, message: null, resultats };
}

/**
 * Canal entre les pages ouvertes du site : leur file est commune, celle qui l'envoie passe aux autres les
 * réponses du serveur. Le lecteur sait ainsi aussitôt ce qui est enregistré, et à quelle révision. null dans
 * un vieux navigateur : le lecteur l'apprend en relisant les annotations.
 */
export function ouvrirCanal() {
  return globalThis.BroadcastChannel ? new BroadcastChannel(NOM_BASE) : null;
}

// ---------------------------------------------------------------------------------------------
// Stockage (IndexedDB, avec un repli en mémoire si IndexedDB est refusé)
// ---------------------------------------------------------------------------------------------

function promesse(requete) {
  return new Promise((resoudre, rejeter) => {
    requete.onsuccess = () => resoudre(requete.result);
    requete.onerror = () => rejeter(requete.error);
  });
}

export class FileEnvoi {
  constructor() {
    this.base = null;
    this.memoire = null; // repli : Map id -> enregistrement (perdu au rechargement)
  }

  /**
   * La base existe-t-elle déjà dans ce navigateur ? (Les pages du site ne la créent pas : seul le
   * lecteur y range des modifications.) Sans indexedDB.databases() (vieux navigateurs) : peut-être.
   */
  static async existe() {
    if (!globalThis.indexedDB) return false;
    if (typeof indexedDB.databases !== "function") return true;
    try {
      return (await indexedDB.databases()).some((base) => base.name === NOM_BASE);
    } catch (_erreur) {
      return true;
    }
  }

  async ouvrir() {
    if (this.base || this.memoire) return this;
    try {
      if (!globalThis.indexedDB) throw new Error("IndexedDB absent");
      const requete = indexedDB.open(NOM_BASE, 1);
      requete.onupgradeneeded = () => {
        const base = requete.result;
        if (!base.objectStoreNames.contains(MAGASIN)) {
          const magasin = base.createObjectStore(MAGASIN, { keyPath: "id_changement" });
          magasin.createIndex("compte", "compte");
        }
      };
      this.base = await promesse(requete);
    } catch (erreur) {
      console.warn("IndexedDB indisponible : la file d'envoi reste en mémoire.", erreur);
      this.memoire = new Map();
    }
    return this;
  }

  async ajouter(enregistrement) {
    await this.ouvrir();
    if (this.memoire) {
      this.memoire.set(enregistrement.id_changement, enregistrement);
      return;
    }
    const transaction = this.base.transaction(MAGASIN, "readwrite");
    transaction.objectStore(MAGASIN).put(enregistrement);
    await new Promise((resoudre, rejeter) => {
      transaction.oncomplete = resoudre;
      transaction.onerror = () => rejeter(transaction.error);
      transaction.onabort = () => rejeter(transaction.error);
    });
  }

  /** Les enregistrements d'un compte, dans l'ordre où ils ont été faits. */
  async lister(compte) {
    await this.ouvrir();
    let tous;
    if (this.memoire) tous = Array.from(this.memoire.values()).filter((e) => e.compte === compte);
    else {
      const transaction = this.base.transaction(MAGASIN, "readonly");
      tous = await promesse(transaction.objectStore(MAGASIN).index("compte").getAll(compte));
    }
    return tous.sort((a, b) => a.ordre - b.ordre);
  }

  async retirer(identifiants) {
    await this.ouvrir();
    if (!identifiants.length) return;
    if (this.memoire) {
      for (const id of identifiants) this.memoire.delete(id);
      return;
    }
    const transaction = this.base.transaction(MAGASIN, "readwrite");
    const magasin = transaction.objectStore(MAGASIN);
    for (const id of identifiants) magasin.delete(id);
    await new Promise((resoudre, rejeter) => {
      transaction.oncomplete = resoudre;
      transaction.onerror = () => rejeter(transaction.error);
    });
  }
}
