/*
 * Les modifications d'annotations du lecteur web (architecture §6.4 et §8.4) : leur forme, la même que
 * celle des tablettes, et leur effet sur les annotations affichées (Map uuid -> {uuid, revision,
 * utilisateur, page, type, donnees}). Fonctions pures, testées par node.
 *
 * Une modification est montrée tout de suite, puis rangée dans la file d'envoi. Tant qu'elle y est, une
 * réponse du serveur plus ancienne qu'elle ne la fait jamais disparaître de l'écran : on part de ce que
 * dit le serveur et on rejoue par-dessus ce qui n'est pas encore acquitté.
 */

/** Une nouvelle annotation ; copie = {page, type, donnees}. */
export function changementCreation({ uuid, id_changement, moi, partie, copie, quand }) {
  const { page, type, donnees } = copie;
  return {
    type: "annotation",
    uuid,
    id_changement,
    supprime: false,
    base_revision: null,
    modifie_le: quand,
    donnees: { utilisateur: moi, partie, page, type, donnees, cree_le_client: quand },
  };
}

/**
 * Le nouveau dessin d'une annotation. « base » est celui d'avant : c'est aussi celui du serveur une fois
 * reçues les modifications précédentes de la file, donc il n'y voit un conflit que si un autre appareil a
 * changé cette annotation entre-temps.
 */
export function changementModification({ annotation, id_changement, donnees, quand }) {
  return {
    type: "annotation",
    uuid: annotation.uuid,
    id_changement,
    supprime: false,
    base_revision: annotation.revision || null,
    modifie_le: quand,
    donnees: { donnees },
    base: { donnees: annotation.donnees },
  };
}

export function changementSuppression({ annotation, id_changement, quand }) {
  return {
    type: "annotation",
    uuid: annotation.uuid,
    id_changement,
    supprime: true,
    base_revision: annotation.revision || null,
    modifie_le: quand,
    donnees: {},
  };
}

/** Applique un changement (le mien) aux annotations affichées. */
export function appliquerChangement(annotations, changement, moi) {
  const { uuid, supprime, donnees } = changement;
  const existante = annotations.get(uuid);
  if (supprime) annotations.delete(uuid);
  else if (donnees?.type) {
    annotations.set(uuid, {
      uuid,
      revision: existante?.revision ?? 0,
      utilisateur: moi,
      page: donnees.page,
      type: donnees.type,
      donnees: donnees.donnees,
    });
  } else if (existante && donnees?.donnees) annotations.set(uuid, { ...existante, donnees: donnees.donnees });
}

function annotationDe(objet) {
  const d = objet.donnees || {};
  return { uuid: objet.uuid, revision: objet.revision, utilisateur: d.utilisateur, page: d.page, type: d.type, donnees: d.donnees || {} };
}

/** Un objet de la réponse du serveur (§6.2), puis ce que la file contient encore pour lui. */
export function appliquerObjet(annotations, objet, moi, enAttente = []) {
  if (objet.supprime) annotations.delete(objet.uuid);
  else annotations.set(objet.uuid, annotationDe(objet));
  for (const changement of enAttente) if (changement.uuid === objet.uuid) appliquerChangement(annotations, changement, moi);
}

/**
 * Les annotations d'une partie d'après une lecture du serveur ({revision, objets}). Une lecture partie
 * avant un envoi peut arriver après lui : ce que le serveur a acquitté depuis (révision plus récente que la
 * lecture) est gardé, y compris les suppressions (« effacees » : uuid -> révision).
 */
export function fusionnerLecture(actuelles, { revision, objets }, effacees, moi, enAttente = []) {
  const resultat = new Map();
  for (const objet of objets || []) if (!((effacees.get(objet.uuid) ?? -1) > revision)) resultat.set(objet.uuid, annotationDe(objet));
  for (const annotation of actuelles.values()) if (annotation.revision > revision) resultat.set(annotation.uuid, annotation);
  for (const changement of enAttente) appliquerChangement(resultat, changement, moi);
  return resultat;
}
