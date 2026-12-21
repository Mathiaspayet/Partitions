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
 * issue. Le stockage (classe FileEnvoi) n'est utilisé que dans le navigateur.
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

let compteurOrdre = 0;

/**
 * L'enregistrement rangé dans IndexedDB pour un changement (§6.4.2, sans « age_ms ») :
 * {id_changement, compte, partie, session, t_perf, ordre, changement}.
 */
export function enregistrementPour(changement, { compte, partie = null, maintenant = Date.now(), tPerf = null, session = SESSION_PAGE }) {
  compteurOrdre += 1;
  return {
    id_changement: changement.id_changement,
    compte,
    partie,
    session,
    t_perf: tPerf ?? (globalThis.performance ? performance.now() : null),
    ordre: maintenant * 1000 + (compteurOrdre % 1000),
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

/** Découpe des changements en lots d'au plus 200 changements et MAX_OCTETS octets (au moins un par lot). */
export function lots(changements, maxChangements = MAX_CHANGEMENTS, maxOctets = MAX_OCTETS) {
  const resultat = [];
  let courant = [];
  let octets = 0;
  for (const changement of changements) {
    const t = taille(changement);
    if (courant.length && (courant.length >= maxChangements || octets + t > maxOctets)) {
      resultat.push(courant);
      courant = [];
      octets = 0;
    }
    courant.push(changement);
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
