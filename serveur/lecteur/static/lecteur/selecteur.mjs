/*
 * Autres parties d'une œuvre et partitions reçues dans le lecteur web (CDC L10, architecture §8.4).
 *
 * Fonctions pures (sans page ni réseau), testées par node --test (tests/js/selecteur.test.mjs) :
 * - adresseDocument : l'adresse du PDF à lire, celui d'une partie rangée (par son empreinte) ou
 *   celui d'une partition reçue sur une tablette et pas encore rangée (« import:<uuid> ») ;
 * - groupesSelecteur : les choix du menu « Autres parties », d'abord celles qui vont à mes pupitres ;
 * - avecAutrePartie : la préparation de la setlist après le choix d'une autre partie pour une œuvre
 *   (le temps de la page seulement : rien n'est enregistré sur le serveur) ;
 * - relierRecues : rattache chaque élément « fichier » lisible à sa partition reçue.
 */

export const PREFIXE_RECUE = "import:";

/** Adresse du PDF : « fichier » (/fichiers/<sha256>.pdf) ou « fichier_recu » (/fichiers/imports/<uuid>.pdf). */
export function adresseDocument(adresses, cle) {
  const texte = String(cle);
  if (texte.startsWith(PREFIXE_RECUE)) {
    return adresses.fichier_recu.replace("__UUID__", encodeURIComponent(texte.slice(PREFIXE_RECUE.length)));
  }
  return adresses.fichier.replace("__SHA__", encodeURIComponent(texte));
}

/** Vrai pour la clé d'une partition reçue (lecture seule : ni annotation, ni réglage de page). */
export function estRecue(cle) {
  return typeof cle === "string" && cle.startsWith(PREFIXE_RECUE);
}

export const TITRE_MIENNES = "Pour vos pupitres";
export const TITRE_AUTRES = "Les autres parties";

/**
 * liste [{uuid, libelle, correspond}] (ordre de la fiche de l'œuvre) et l'uuid de la partie affichée
 * -> [{titre, parties: [{uuid, libelle, actuelle}]}] : d'abord les parties qui vont à mes pupitres
 * (même instrument, grilles, lead sheets, paroles), puis les autres ; un groupe vide est omis.
 */
export function groupesSelecteur(liste, actuelle = null) {
  const miennes = [];
  const autres = [];
  for (const entree of Array.isArray(liste) ? liste : []) {
    const choix = { uuid: entree.uuid, libelle: entree.libelle, actuelle: entree.uuid === actuelle };
    (entree.correspond ? miennes : autres).push(choix);
  }
  const groupes = [];
  if (miennes.length) groupes.push({ titre: TITRE_MIENNES, parties: miennes });
  if (autres.length) groupes.push({ titre: TITRE_AUTRES, parties: autres });
  return groupes;
}

/** Vrai s'il y a au moins une partie à proposer en plus de celle qui est affichée. */
export function aDesAutresParties(liste, actuelle = null) {
  return (Array.isArray(liste) ? liste : []).some((entree) => entree.uuid !== actuelle);
}

/**
 * La préparation de la setlist (config.preparation) avec, pour l'œuvre « oeuvre », la partie
 * « uuid » à la place de ma partie : nouvel objet, l'ancien n'est pas modifié. null si la partie
 * n'est pas connue (ni dans « parties », ni dans « infos_autres »).
 */
export function avecAutrePartie(preparation, oeuvre, uuid) {
  const partie = (preparation.parties || {})[uuid] || (preparation.infos_autres || {})[uuid];
  if (!partie) return null;
  return {
    ...preparation,
    maPartie: { ...(preparation.maPartie || {}), [oeuvre]: uuid },
    parties: { ...(preparation.parties || {}), [uuid]: partie },
  };
}

/**
 * Rattache chaque morceau « recue » (navigation.preparerSetlist) à sa partition reçue : partie =
 * « import:<uuid> » (la clé du lecteur) et libellé « Partition reçue ». Modifie les morceaux donnés.
 */
export function relierRecues(morceaux, elements, recues) {
  const parCle = new Map((Array.isArray(elements) ? elements : []).map((element) => [element.cle, element]));
  for (const m of morceaux) {
    if (m.etat !== "recue") continue;
    const element = parCle.get(m.cle);
    const recue = element ? (recues || {})[element.import] : null;
    if (!recue) continue;
    m.partie = recue.uuid;
    m.libelle = recue.libelle || "";
  }
  return morceaux;
}
