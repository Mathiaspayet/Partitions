/**
 * Envoi différé des modifications du lecteur web, depuis n'importe quelle page du site (§8.4).
 *
 * Le lecteur range chaque modification (annotation, réglage de page, position de lecture) dans une
 * file IndexedDB avant de l'envoyer. Si le serveur ne répondait pas quand on a fermé le lecteur, ces
 * modifications attendent dans le navigateur : ce module, chargé par toutes les pages du site pour
 * une personne connectée, les envoie dès qu'une page s'ouvre, puis réessaie de plus en plus
 * espacé tant que la page reste ouverte. Rien n'est jamais retiré de la file sans réponse du
 * serveur (file_envoi.envoyerLot).
 *
 * Le module ne crée jamais la base : sans modification en attente, il ne fait rien (ni requête, ni
 * message). Il ne tourne pas dans le lecteur lui-même, qui vide la file à sa façon.
 */
import { changementAEnvoyer, envoyerLot, FileEnvoi, lots, ouvrirCanal, resumerResultats } from "./file_envoi.mjs";

// Les modules n'ont pas de document.currentScript : la balise est retrouvée par son attribut.
const script = document.querySelector("script[data-envoi-differe]");
const compte = script?.dataset.compte; // uuid du profil, comme config.moi.uuid dans le lecteur
const adresse = script?.dataset.adresse;

let delai = 5000;
let minuterie = null;
let enCours = false;
let annonce = null;

function jetonCsrf() {
  if (window.Partitions && window.Partitions.jetonCsrf) return window.Partitions.jetonCsrf();
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.content : "";
}

async function requete(corps) {
  let reponse;
  try {
    reponse = await fetch(adresse, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRFToken": jetonCsrf() },
      body: JSON.stringify(corps),
    });
  } catch (_erreur) {
    return { reseau: true };
  }
  let reponseJson = null;
  try {
    reponseJson = await reponse.json();
  } catch (_erreur) {
    reponseJson = null;
  }
  return { statut: reponse.status, corps: reponseJson, entetes: reponse.headers };
}

function prevenir(texte, genre) {
  if (annonce && annonce.isConnected) annonce.remove();
  annonce = null;
  if (!texte || !window.Partitions || !window.Partitions.message) return;
  window.Partitions.message(texte, genre);
  const blocs = document.querySelectorAll("#messages .message");
  annonce = blocs[blocs.length - 1] || null;
}

function texteEnAttente(n) {
  return n === 1
    ? "1 modification faite dans le lecteur attend encore d'être enregistrée sur le serveur : elle partira dès qu'il répondra. Gardez cette page ouverte un instant."
    : `${n} modifications faites dans le lecteur attendent encore d'être enregistrées sur le serveur : elles partiront dès qu'il répondra. Gardez cette page ouverte un instant.`;
}

function reessayer(attente = null) {
  clearTimeout(minuterie);
  minuterie = setTimeout(vider, attente ?? delai);
  delai = Math.min(delai * 2, 60000);
}

/** Un lecteur ouvert dans un autre onglet remet son écran à jour. */
function direAuLecteur(resultats) {
  const canal = ouvrirCanal();
  canal?.postMessage(resultats);
  canal?.close();
}

const estDiscret = (enregistrement) => enregistrement.changement.type === "lecture";

/** Un refus définitif (élément mis à la corbeille entre-temps…) : la personne le sait, avec la phrase du serveur. */
function signalerRefus(refus) {
  if (!window.Partitions || !window.Partitions.message) return;
  for (const { nombre, message } of refus) {
    const debut =
      nombre === 1
        ? "Une modification faite dans le lecteur n'a pas pu être enregistrée"
        : `${nombre} modifications faites dans le lecteur n'ont pas pu être enregistrées`;
    window.Partitions.message(`${debut} : ${message}`, "error");
  }
}

async function vider(file) {
  if (enCours) return;
  enCours = true;
  file = file || vider.file;
  let envoyees = 0;
  try {
    const enregistrements = await file.lister(compte);
    if (!enregistrements.length) return;
    // La position de lecture part aussi, mais sans message (comme dans le lecteur, elle ne compte pas
    // parmi les modifications « en attente » dont on prévient la personne).
    const discrets = new Set(enregistrements.filter(estDiscret).map((e) => e.changement.id_changement));
    for (const paquet of lots(enregistrements.map((e) => changementAEnvoyer(e)))) {
      const bilan = await envoyerLot(paquet, { requete, file });
      direAuLecteur(bilan.resultats);
      const { acquittees, refus } = resumerResultats(bilan.resultats, discrets);
      envoyees += acquittees;
      signalerRefus(refus);
      if (bilan.suite === "session") return; // la page elle-même renvoie vers la connexion
      if (bilan.suite === "reessayer") {
        const restants = (await file.lister(compte)).filter((e) => !estDiscret(e)).length;
        if (restants) prevenir(texteEnAttente(restants), "warning");
        reessayer(bilan.attente);
        return;
      }
    }
    const restants = (await file.lister(compte)).length;
    if (restants) {
      reessayer();
    } else if (envoyees) {
      delai = 5000;
      prevenir(
        envoyees === 1
          ? "La modification faite dans le lecteur est maintenant enregistrée sur le serveur."
          : "Les modifications faites dans le lecteur sont maintenant enregistrées sur le serveur.",
        "success",
      );
    }
  } catch (erreur) {
    console.warn("Envoi des modifications du lecteur impossible pour l'instant", erreur);
    reessayer();
  } finally {
    enCours = false;
  }
}

async function demarrer() {
  if (!compte || !adresse || !(await FileEnvoi.existe())) return;
  const file = await new FileEnvoi().ouvrir();
  if (file.memoire) return;
  vider.file = file;
  window.addEventListener("online", () => vider());
  await vider(file);
}

demarrer();
