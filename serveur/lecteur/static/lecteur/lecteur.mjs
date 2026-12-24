/*
 * Lecteur web (cahier des charges W5, architecture §8.4) : lecture en ligne sur iPad ou ordinateur.
 *
 * Ce fichier assemble les modules :
 * - geometrie.mjs, navigation.mjs, ordre_lecture.mjs : les règles d'affichage et de navigation,
 *   traduites de bibliotheque/*.py et vérifiées par les mêmes cas que Python et Kotlin (contrats/) ;
 * - rendu.mjs : pdf.js et les thèmes ; annotations.mjs : dessin et toucher des annotations ;
 * - outils.mjs, palette.mjs, selection.mjs, historique.mjs, modifications.mjs : les outils d'annotation de
 *   l'appli (choix, palette, lasso, annuler et rétablir, écriture) ;
 * - zoom.mjs : l'agrandissement, appliqué à l'écran après la mise en page ;
 * - file_envoi.mjs : la file IndexedDB des modifications pas encore acquittées par le serveur ;
 * - selecteur.mjs : le menu « Autres parties » et les partitions reçues (lecture seule).
 *
 * Une partie s'affiche comme une setlist d'un seul morceau : un seul chemin pour les deux pages.
 * Commandes : clavier et pédale (flèches, Page précédente/suivante, espace), zones tactiles
 * (tiers gauche : page précédente ; reste : page suivante ; bande du haut : menu), glissements,
 * molette, liens de saut et « ← retour » ; pincement et Ctrl + molette pour agrandir.
 */
import * as G from "./geometrie.mjs";
import * as N from "./navigation.mjs";
import { THEMES, couleurFond, estInverse } from "./themes.mjs";
import { arrondirPoints, dessinerAnnotation, HAUTEUR_LIGNE, largeurLigne, ordreDeDessin, POLICE_TEXTE, simplifier, touche } from "./annotations.mjs";
import { changementAEnvoyer, enregistrementPour, envoyerLot as envoyerLotPartage, FileEnvoi, issue, lots, nouvelUuid, ouvrirCanal } from "./file_envoi.mjs";
import { Historique } from "./historique.mjs";
import * as M from "./modifications.mjs";
import { choixOutils, OUTILS, styleEncre } from "./outils.mjs";
import { formulaireLien, panneauOutil, panneauSelection, panneauSymboles } from "./palette.mjs";
import { ErreurFichier, Rendu } from "./rendu.mjs";
import * as S from "./selecteur.mjs";
import * as L from "./selection.mjs";
import * as Z from "./zoom.mjs";

const config = JSON.parse(document.getElementById("config-lecteur").textContent);
const moi = config.moi.uuid;
const jetonCsrf = document.querySelector('meta[name="csrf-token"]').content;

// ---------------------------------------------------------------------------------------------
// Préférences de cet appareil (localStorage)
// ---------------------------------------------------------------------------------------------

const CLE_PREFS = "partitions-lecteur:preferences";
const TOLERANCE_TRAIT = 0.0004; // simplification d'un trait, en fraction de la page entière
const DELAI_LECTURE_MS = 4000;
const ANTI_REBOND_MS = 250;
/** Un doigt n'écrit (ou ne glisse) qu'après ce chemin ; avant, un second doigt en fait un pincement. */
const GLISSE_PX = 10;
/** Un lasso, un déplacement ou un rectangle plus petit n'est qu'un toucher (comme dans l'appli). */
const PAS_GESTE_PX = 8;
/** Un lien se touche au doigt : son rectangle a au moins cette taille à l'écran (comme dans l'appli). */
const LIEN_MIN_PX = [24, 16];
/** Rayon de la gomme, et marge pour toucher un texte ou un lien à modifier. */
const RAYON_GOMME_PX = 12;
const RAYON_TOUCHER_PX = 6;
/** Le cadre d'une sélection : un peu plus grand qu'elle, et assez pour le doigt. */
const MARGE_CADRE_PX = 8;
const CIBLE_PX = 44;
/** Le chemin d'un doigt se compte par pas de cette taille : un doigt posé tremble toujours un peu. */
const TREMBLE_PX = 3;
/** Deux doigts ne se posent jamais ensemble : un trait plus récent et plus court que cela n'en est pas un. */
const DEUX_DOIGTS_MS = 150;
const DEUX_DOIGTS_PX = 40;
/** Un doigt qui écrit, immobile plus longtemps, est une main posée (comme dans l'appli, §12.8). */
const DOIGT_POSE_MS = 700;
/** Le stylet levé, les doigts sont encore ignorés un instant : la main se relève. */
const APRES_STYLET_MS = 400;
/** Deux doigts posés n'agrandissent qu'après ce mouvement. */
const PINCE_PX = 8;
/** La molette n'a pas de fin de geste : on redessine net après ce silence. */
const FIN_MOLETTE_MS = 180;
/** Liseuse (« update: slow ») : pas d'image à chaque mouvement, une seule quand les doigts se lèvent. */
const ECRAN_LENT = Boolean(window.matchMedia && window.matchMedia("(update: slow)").matches);
/** Elle attend l'image nette ; après ce délai, l'image étirée se montre quand même. */
const ATTENTE_NETTE_MS = 1000;

function lirePreferences() {
  // palette : null = selon l'orientation (en bas en portrait, en haut en paysage), ou "haut" / "bas".
  const defaut = { mode: "une_page", avance: 1, theme: "original", autres: true, doigt: null, stylet_vu: false, palette: null };
  try {
    return { ...defaut, ...(JSON.parse(localStorage.getItem(CLE_PREFS)) || {}) };
  } catch (_erreur) {
    return defaut;
  }
}

const prefs = lirePreferences();
if (!N.MODES.includes(prefs.mode)) prefs.mode = "une_page";
if (!THEMES[prefs.theme]) prefs.theme = "original";
prefs.outils = choixOutils(prefs.outils, prefs.couleur); // couleur, taille et symbole de chaque outil
delete prefs.couleur;

function enregistrerPreferences() {
  try {
    localStorage.setItem(CLE_PREFS, JSON.stringify(prefs));
  } catch (_erreur) {
    /* navigation privée : tant pis */
  }
}

// ---------------------------------------------------------------------------------------------
// État
// ---------------------------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);
const scene = $("scene");
const calqueAnnotations = $("calque-annotations");
const calqueEncre = $("calque-encre");
const rendu = new Rendu(config);
const file = new FileEnvoi();

const etat = {
  parties: new Map(), // uuid -> info (voir nouvelleInfo)
  morceaux: [],
  setlist: null,
  e: null,
  ecran: [1, 1],
  bases: [], // [{morceau, info}] de l'écran actuel, page entière (mise en page partagée)
  affiches: [], // les mêmes tels qu'on les voit, agrandis ou non (toucher, gomme, liens, dessin)
  zoom: Z.AUCUN, // agrandissement (zoom.mjs), jamais enregistré
  zoomDe: null, // le morceau et la partie agrandis : en changer remet la page entière
  separation: null,
  outil: null,
  horsLigne: !navigator.onLine,
  session: "ok", // ok | expiree | csrf
  enAttente: 0, // toutes les modifications de la file
  aDire: 0, // sans la position de lecture, que le bandeau ne compte pas
  phraseHorsLigne: false, // la phrase entière, quelques secondes après la coupure
  generation: 0,
  pageEchouee: false, // une page de l'écran n'a pas pu être rendue (réaffichée au retour du réseau)
  lecture: config.lecture ? { ...config.lecture, serveur: config.lecture.derniere_position, envoyee: config.lecture.derniere_position } : null,
  symboles: new Map(), // nom -> dessin (Path2D) sur la page
  dernierePression: { cle: null, quand: 0 },
};

function nouvelleInfo(partie) {
  return {
    ...partie,
    serveur: { revision: partie.revision, pages: clonerPages(partie.pages) },
    pages: clonerPages(partie.pages),
    version: 0,
    tailles: null,
    erreur: null,
    annotations: new Map(), // uuid -> {uuid, revision, utilisateur, page, type, donnees}
    effacees: new Map(), // uuid -> révision de ma suppression, acquittée par le serveur
    annotationsChargees: false,
    mises: new Map(),
  };
}

function clonerPages(pages) {
  return Array.isArray(pages) ? pages.map((p) => ({ ...(p || {}) })) : [];
}

function reglagesPage(info, page) {
  return info.pages[page] || {};
}

function morceauCourant() {
  if (!etat.setlist || !etat.e) return null;
  return etat.setlist.morceaux[etat.setlist.index.get(etat.e.element)];
}

function infoDe(morceau) {
  return morceau && morceau.partie ? etat.parties.get(morceau.partie) || null : null;
}

function modeNavigation() {
  return prefs.mode === "deux_pages" ? { type: "deux_pages", avance: prefs.avance === 2 ? 2 : 1 } : { type: prefs.mode };
}

function disposition() {
  if (prefs.mode === "deux_pages") return "deux_pages";
  if (prefs.mode === "defilement") return "defilement";
  return "une_page";
}

/** Placements (geometrie.mettreEnPage) d'une partie pour l'écran et la disposition actuels. */
function placementsDe(info) {
  const cle = `${info.version}|${disposition()}|${etat.ecran[0]}x${etat.ecran[1]}`;
  if (!info.mises.has(cle)) {
    const pages = info.tailles.map((taille, page) => {
      const r = reglagesPage(info, page);
      return { taille, rotation: r.rotation ?? 0, rognage: r.rognage ?? null, rognage_auto: r.rognage_auto ?? null };
    });
    info.mises.clear();
    info.mises.set(cle, G.mettreEnPage(pages, etat.ecran, disposition(), Boolean(info.rognage_independant)));
  }
  return info.mises.get(cle);
}

function coupuresDe(info) {
  return info.tailles.map((_t, page) => G.coupurePage(reglagesPage(info, page)));
}

// ---------------------------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------------------------

let minuterieAnnonce = null;
let morceauAnnonce = null; // annonce « du morceau » : l'élément de setlist dont elle parle, sinon null

/**
 * Message bref, sans fenêtre. duMorceau : il parle du morceau affiché (« Grille : affichée pour ce
 * morceau. ») et s'efface dès qu'on passe à un autre ; les autres (envoi, réseau) restent leur durée.
 */
function annoncer(texte, duree = 3500, { duMorceau = false } = {}) {
  const zone = $("annonce");
  zone.textContent = texte;
  zone.hidden = false;
  morceauAnnonce = duMorceau && etat.e ? etat.e.element : null;
  clearTimeout(minuterieAnnonce);
  minuterieAnnonce = setTimeout(effacerAnnonce, duree);
}

function effacerAnnonce() {
  clearTimeout(minuterieAnnonce);
  minuterieAnnonce = null;
  $("annonce").hidden = true;
}

/**
 * Une annonce parle du morceau affiché (« Grille : affichée pour ce morceau. ») : au morceau suivant,
 * elle s'efface tout de suite au lieu de rester ses 3,5 s sur le nouveau (K4).
 */
function effacerAnnonceDUnAutreMorceau() {
  if (morceauAnnonce !== null && !$("annonce").hidden && etat.e && etat.e.element !== morceauAnnonce) effacerAnnonce();
}

const MESSAGE_CORBEILLE =
  "Cette partie a été mise à la corbeille : vos réglages sont gardés avec elle et reviendront si on la restaure.";

function texteErreur(code, repli = "") {
  const erreur = config.erreurs[code];
  if (!erreur) return repli || "Une erreur s'est produite.";
  return erreur.action ? `${erreur.message} ${erreur.action}` : erreur.message;
}

const PHRASE_HORS_LIGNE = "Hors ligne : les pages déjà affichées restent lisibles, les autres reviendront avec le réseau.";
const DUREE_PHRASE_HORS_LIGNE_MS = 6000;

/**
 * Bandeau d'état, en bas à droite. Il peut rester affiché toute une soirée (NAS éteint à 20 h) : il est
 * alors réduit à « Hors ligne » (WG-02), la phrase entière étant donnée à la coupure, puis dans le menu
 * et l'infobulle. La position de lecture en attente ne compte pas (comme pour « Fermer »).
 */
function majBandeauEtat() {
  const bandeau = $("etat-envoi");
  const texte = $("etat-envoi-texte");
  const lien = $("etat-envoi-lien");
  lien.hidden = true;
  let message = "";
  let niveau = "info";
  const attente = etat.aDire;
  const pluriel = attente > 1 ? "s" : "";
  // Sans IndexedDB (navigation privée…), la file n'est qu'en mémoire : fermer la page la perdrait.
  const conseil = file.memoire ? " : gardez cette page ouverte jusqu'à leur envoi" : "";
  const enAttente = attente ? `${attente} modification${pluriel} pas encore enregistrée${pluriel}${conseil}` : "";
  if (etat.session === "expiree") {
    message = texteErreur("session_expiree");
    niveau = "erreur";
    lien.hidden = false;
    lien.href = `${config.adresses.connexion}?next=${encodeURIComponent(location.pathname)}`;
  } else if (etat.session === "csrf") {
    message = texteErreur("csrf_invalide");
    niveau = "erreur";
  } else if (etat.horsLigne) {
    message = etat.phraseHorsLigne ? PHRASE_HORS_LIGNE : "Hors ligne";
    niveau = "attention";
  }
  if (enAttente) message = message ? `${message} · ${enAttente}` : enAttente;
  bandeau.hidden = !message;
  bandeau.dataset.niveau = niveau;
  bandeau.title = etat.horsLigne ? PHRASE_HORS_LIGNE : "";
  if (texte.textContent !== message) texte.textContent = message; // inchangé : rien à relire à voix haute
  $("conseil-hors-ligne").textContent = PHRASE_HORS_LIGNE;
  $("conseil-hors-ligne").hidden = !etat.horsLigne;
  document.body.dataset.horsLigne = etat.horsLigne ? "1" : "0";
  document.body.dataset.enAttente = String(etat.enAttente);
  placerBandeauEtat();
  majOutils();
}

/** Le bandeau d'état se range au-dessus de « Ensuite : … » s'il devait en couper le texte. */
function placerBandeauEtat() {
  const bandeau = $("etat-envoi");
  bandeau.style.removeProperty("--au-dessus-d-ensuite");
  if (bandeau.hidden || $("ensuite").hidden) return;
  const a = bandeau.getBoundingClientRect();
  const b = $("ensuite").getBoundingClientRect();
  if (a.left < b.right && b.left < a.right) bandeau.style.setProperty("--au-dessus-d-ensuite", `${Math.ceil(b.height) + 6}px`);
}

// ---------------------------------------------------------------------------------------------
// Réseau : session, CSRF, hors ligne
// ---------------------------------------------------------------------------------------------

let minuterieSonde = null;
let minuteriePhrase = null;

function passerHorsLigne(vrai) {
  if (etat.horsLigne === vrai) return;
  etat.horsLigne = vrai;
  clearTimeout(minuteriePhrase);
  etat.phraseHorsLigne = vrai;
  if (vrai) {
    minuteriePhrase = setTimeout(() => {
      etat.phraseHorsLigne = false;
      majBandeauEtat();
    }, DUREE_PHRASE_HORS_LIGNE_MS);
    if (etat.outil) choisirOutil(null);
    clearInterval(minuterieSonde);
    minuterieSonde = setInterval(sonder, 15000);
  } else {
    clearInterval(minuterieSonde);
    if (etat.pageEchouee) afficher(); // la page restée sans PDF revient avec le réseau (WL-01)
    if (!etat.symboles.size) chargerRessources();
  }
  majBandeauEtat();
}

async function requeteJson(url, options = {}) {
  let reponse;
  try {
    reponse = await fetch(url, {
      credentials: "same-origin",
      ...options,
      headers: { Accept: "application/json", ...(options.headers || {}) },
    });
  } catch (_erreur) {
    passerHorsLigne(true);
    return { reseau: true };
  }
  // Une réponse partie avant la coupure peut arriver juste après l'événement « offline » : on ne
  // repasse « en ligne » que si le navigateur se dit lui aussi en ligne (sinon l'événement « online »
  // ou la sonde le feront).
  if (navigator.onLine !== false) passerHorsLigne(false);
  let corps = null;
  try {
    corps = await reponse.json();
  } catch (_erreur) {
    corps = null;
  }
  if (reponse.status === 401) {
    etat.session = "expiree";
    majBandeauEtat();
  } else if (reponse.status === 403 && corps && corps.erreur === "csrf_invalide") {
    etat.session = "csrf";
    majBandeauEtat();
  } else if (reponse.ok && etat.session !== "ok") {
    etat.session = "ok";
    majBandeauEtat();
  }
  return { statut: reponse.status, corps, entetes: reponse.headers };
}

/** Hors ligne : on réessaie de temps en temps (en relisant les annotations de la partie affichée). */
async function sonder() {
  const info = infoDe(morceauCourant()) || etat.parties.values().next().value;
  if (info) await chargerAnnotations(info, true);
  if (!etat.horsLigne) envoyer();
}

// ---------------------------------------------------------------------------------------------
// Annotations : lecture et application des objets serveur
// ---------------------------------------------------------------------------------------------

/** Lit les annotations d'une partie (une seule lecture à la fois par partie). */
function chargerAnnotations(info, force = false) {
  if (info.recue) info.annotationsChargees = true; // partition reçue : jamais d'annotation
  if (info.annotationsChargees && !force) return Promise.resolve();
  if (!info.lectureAnnotations) {
    info.lectureAnnotations = lireAnnotations(info).finally(() => {
      info.lectureAnnotations = null;
    });
  }
  return info.lectureAnnotations;
}

async function lireAnnotations(info) {
  const url = `${config.adresses.annotations}?partie=${encodeURIComponent(info.uuid)}`;
  const lireAttente = async () => (await changementsEnAttente()).filter((e) => e.partie === info.uuid).map((e) => e.changement);
  let enAttente = await lireAttente();
  let reponse;
  let avant;
  do {
    avant = enAttente;
    reponse = await requeteJson(url);
    if (reponse.reseau || reponse.statut !== 200 || !reponse.corps) return;
    enAttente = await lireAttente();
    // Un changement parti pendant la lecture : cette réponse l'ignore peut-être, on relit.
  } while (avant.some((c) => !enAttente.some((e) => e.id_changement === c.id_changement)));
  // Les modifications pas encore acquittées s'affichent comme si elles l'étaient.
  const annotations = enAttente.filter((c) => c.type === "annotation");
  info.annotations = M.fusionnerLecture(info.annotations, reponse.corps, info.effacees, moi, annotations);
  for (const c of enAttente) if (c.type === "partie" && c.uuid === info.uuid && c.donnees?.pages) appliquerPagesLocales(info, c.donnees.pages);
  info.annotationsChargees = true;
  annotationsRecues();
}

function appliquerPagesLocales(info, pages) {
  for (const [cle, valeurs] of Object.entries(pages)) {
    const page = Number(cle);
    while (info.pages.length <= page) info.pages.push({});
    info.pages[page] = { ...info.pages[page], ...valeurs };
  }
  info.version += 1;
}

/** Un objet de la réponse du serveur (§6.2) remplace la version locale. */
function appliquerObjet(objet, enregistrementsRestants) {
  if (!objet || !objet.donnees) return;
  if (objet.type === "annotation") {
    const info = etat.parties.get(objet.donnees.partie);
    if (!info) return;
    // Réponse relayée par une autre page, dépassée par une plus récente.
    if (Math.max(info.annotations.get(objet.uuid)?.revision ?? 0, info.effacees.get(objet.uuid) ?? 0) > objet.revision) return;
    if (objet.supprime) info.effacees.set(objet.uuid, objet.revision);
    M.appliquerObjet(info.annotations, objet, moi, enregistrementsRestants.map((e) => e.changement));
    annotationsRecues();
  } else if (objet.type === "partie") {
    const info = etat.parties.get(objet.uuid);
    if (!info) return;
    if (objet.supprime) {
      // Mise à la corbeille ailleurs pendant la lecture : le serveur a gardé la modification avec elle
      // (§6.4.3) et ne la ressortira qu'à sa restauration. Sa révision n'est pas reprise (elle ne
      // servira de base à rien) et les réglages affichés restent ceux de cette page.
      if (!info.corbeille) annoncer(MESSAGE_CORBEILLE, 8000);
      info.corbeille = true;
      return;
    }
    info.serveur = { revision: objet.revision, pages: clonerPages(objet.donnees.pages) };
    info.revision = objet.revision;
    const autres = enregistrementsRestants.filter((e) => e.changement.type === "partie" && e.changement.uuid === info.uuid);
    if (!autres.length) {
      const avant = JSON.stringify(info.pages);
      info.pages = clonerPages(objet.donnees.pages);
      info.ordre_lecture = objet.donnees.ordre_lecture;
      if (JSON.stringify(info.pages) !== avant) {
        info.version += 1;
        reconstruire();
      }
    }
  } else if (objet.type === "lecture" && etat.lecture && objet.uuid === etat.lecture.uuid) {
    etat.lecture.existe = true;
    etat.lecture.supprime = objet.supprime;
    etat.lecture.revision = objet.revision;
    etat.lecture.serveur = objet.donnees.derniere_position;
  }
}

// ---------------------------------------------------------------------------------------------
// File d'envoi (§8.4) : IndexedDB, puis POST /lecteur/api/synchro
// ---------------------------------------------------------------------------------------------

let envoiEnCours = null;
let envoiDemande = false;
let minuterieEnvoi = null;
let delaiReessai = 5000;

/**
 * Les modifications que le navigateur est en train de ranger, dès le geste : id_changement -> enregistrement.
 * Une fois rangées, seule la file dit ce qui attend : une autre page du site peut les envoyer (envoi_differe.mjs).
 */
const aRanger = new Map();

/** Toute la file, dans l'ordre des gestes : ce qui est rangé dans le navigateur et ce qui est en train de l'être. */
async function changementsEnAttente() {
  if (!moi) return [];
  const tous = new Map((await file.lister(moi)).map((e) => [e.id_changement, e]));
  for (const [id, enregistrement] of aRanger) tous.set(id, enregistrement);
  return Array.from(tous.values()).sort((a, b) => a.ordre - b.ordre);
}

/** Compte la file ; la position de lecture part aussi, mais elle ne se dit pas. */
function noterEnAttente(enregistrements) {
  etat.enAttente = enregistrements.length;
  etat.aDire = enregistrements.filter((e) => e.changement.type !== "lecture").length;
  majBandeauEtat();
}

async function compterEnAttente() {
  if (moi) noterEnAttente(await file.lister(moi));
}

async function ajouterChangement(changement, partie = null) {
  const enregistrement = enregistrementPour(changement, { compte: moi, partie });
  aRanger.set(changement.id_changement, enregistrement);
  await file.ajouter(enregistrement);
  aRanger.delete(changement.id_changement);
  await compterEnAttente();
  envoyer();
}

function planifierReessai(delai = null) {
  clearTimeout(minuterieEnvoi);
  const attente = delai ?? delaiReessai;
  delaiReessai = Math.min(delaiReessai * 2, 60000);
  minuterieEnvoi = setTimeout(envoyer, attente);
}

function envoyer() {
  if (!moi) return Promise.resolve();
  if (envoiEnCours) {
    envoiDemande = true;
    return envoiEnCours;
  }
  envoiEnCours = (async () => {
    try {
      do {
        envoiDemande = false;
        const enregistrements = await file.lister(moi);
        noterEnAttente(enregistrements);
        if (!enregistrements.length) break;
        let continuer = true;
        for (const paquet of lots(enregistrements.map((e) => changementAEnvoyer(e)))) {
          continuer = await envoyerLot(paquet);
          if (!continuer) break;
        }
        if (!continuer) break;
      } while (envoiDemande);
    } catch (erreur) {
      console.error("Envoi des modifications impossible", erreur);
      planifierReessai();
    } finally {
      envoiEnCours = null;
      await compterEnAttente();
    }
  })();
  return envoiEnCours;
}

/** Envoie un lot (file_envoi.envoyerLot) ; renvoie vrai si l'on peut continuer avec le suivant. */
async function envoyerLot(paquet) {
  const bilan = await envoyerLotPartage(paquet, {
    file,
    requete: (corps) =>
      requeteJson(config.adresses.synchro, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": jetonCsrf },
        body: JSON.stringify(corps),
      }),
  });
  if (bilan.suite === "session") return false; // bandeau affiché ; rien n'est perdu
  if (bilan.message) annoncer(bilan.message);
  if (bilan.statut === 200) delaiReessai = 5000;
  canal?.postMessage(bilan.resultats);
  for (const resultat of bilan.resultats) {
    if (issue(resultat) === "refuse") annoncer(texteErreur(resultat.erreur, resultat.message), 6000);
    else if (resultat.statut === "conflit" && resultat.message) annoncer(resultat.message, 5000);
  }
  await recevoirResultats(bilan.resultats);
  if (bilan.suite === "reessayer") {
    planifierReessai(bilan.attente);
    return false;
  }
  return true;
}

/** Les réponses du serveur, à cette page ou à une autre du site : l'écran suit. */
async function recevoirResultats(resultats) {
  if (!resultats.length) return;
  for (const resultat of resultats) if (issue(resultat) === "refuse" && !resultat.objet) retirerAnnotationLocale(resultat.uuid);
  const restants = await changementsEnAttente();
  for (const resultat of resultats) if (resultat.objet) appliquerObjet(resultat.objet, restants);
}

const canal = ouvrirCanal();
canal?.addEventListener("message", async ({ data }) => {
  await recevoirResultats(data);
  await compterEnAttente();
});

/** Modification refusée pour de bon : l'écran revient à ce que dit le serveur. */
function retirerAnnotationLocale(uuid) {
  for (const info of etat.parties.values()) {
    if (!info.annotations.delete(uuid)) continue;
    annotationsRecues();
    chargerAnnotations(info, true);
  }
}

/** Des annotations sont arrivées ou parties sans geste ici : l'écran et la sélection suivent. */
function annotationsRecues() {
  if (selection) {
    const reste = selectionnees().map((a) => a.uuid);
    if (!reste.length) effacerSelection();
    else if (reste.length !== selection.uuids.length) {
      selection.uuids = reste;
      majReglages();
    }
  }
  dessinerAnnotations();
}

// ---------------------------------------------------------------------------------------------
// Construction de la setlist (une partie = un seul morceau)
// ---------------------------------------------------------------------------------------------

function morceauxPartie(info) {
  return [
    {
      cle: "partie",
      type: "oeuvre",
      etat: info.erreur ? "fichier_manquant" : "partie",
      titre: info.titre,
      libelle: info.libelle,
      numero: null,
      total: 1,
      note: "",
      enchainer: false,
      partie: info.uuid,
      positions: N.positionsDe(info.nb_pages, info.ordre_lecture ?? null),
      motif: info.erreur ? texteErreur(info.erreur.code, info.erreur.message) : "",
    },
  ];
}

/**
 * (Re)construit la navigation pour le mode et l'écran actuels. Mode changé dans le menu : on garde la
 * position (règle commune, changerMode). Même mode, mais la scène ou les pages ont changé de taille
 * (palette ouverte ou fermée, iPad tourné, page tournée) : on garde aussi l'endroit de la page, la vue
 * demi-page et le « Retour » (WG-01).
 */
function reconstruire() {
  const mode = modeNavigation();
  let hauteur = null;
  let pagesDef = null;
  if (mode.type === "defilement") {
    hauteur = etat.ecran[1];
    pagesDef = {};
    for (const m of etat.morceaux) {
      const info = infoDe(m);
      if (N.JOUABLES.includes(m.etat) && info && info.tailles) pagesDef[m.cle] = G.pagesDefilement(placementsDe(info));
    }
  }
  if (!etat.setlist || !etat.e) {
    // Rien d'ouvert encore (ou setlist vide) : aucune position à garder.
    etat.setlist = new N.Setlist(etat.morceaux, mode, hauteur, pagesDef);
    return;
  }
  const actuel = etat.setlist.mode;
  if (actuel.type === mode.type && actuel.avance === mode.avance) etat.e = etat.setlist.redimensionner(etat.e, hauteur, pagesDef);
  else etat.e = etat.setlist.changerMode(etat.e, mode, hauteur, pagesDef);
  afficher();
}

async function preparerPartie() {
  const info = nouvelleInfo(config.partie);
  etat.parties.set(info.uuid, info);
  try {
    info.tailles = await rendu.tailles(info.sha256);
  } catch (erreur) {
    info.erreur = erreurDe(erreur);
  }
  etat.morceaux = morceauxPartie(info);
  if (info.tailles && info.tailles.length !== info.nb_pages) {
    // Le PDF fait foi pour le nombre de pages (positions hors du PDF ignorées).
    etat.morceaux[0].positions = etat.morceaux[0].positions.filter((page) => page < info.tailles.length);
    if (!etat.morceaux[0].positions.length) etat.morceaux[0].positions = [0];
  }
  reconstruire();
  const position = etat.lecture ? etat.lecture.derniere_position : null;
  etat.e = etat.setlist.ouvrir("partie", info.erreur ? null : position);
  $("chargement").hidden = true;
  chargerAnnotations(info);
}

/**
 * Lit la taille des pages du PDF d'une partie (ou d'une partition reçue) ; en cas d'échec, l'erreur
 * est gardée dans info.erreur et la partie devient indisponible dans « preparation ».
 */
async function lireTailles(info, preparation) {
  try {
    info.tailles = await rendu.tailles(info.sha256);
    if (info.tailles.length !== info.nb_pages) info.nb_pages = info.tailles.length;
  } catch (erreur) {
    info.erreur = erreurDe(erreur);
    if (info.recue) {
      // Partition reçue illisible : l'élément devient « pas encore rangée » (rien à montrer).
      delete preparation.recues[info.uuid.slice(S.PREFIXE_RECUE.length)];
    } else {
      preparation.parties[info.uuid] = { ...preparation.parties[info.uuid], disponible: false };
    }
  }
}

async function preparerSetlist() {
  const preparation = config.preparation;
  const recues = Object.values(preparation.recues || {});
  const aCharger = Object.values(preparation.parties).filter((p) => p.disponible).concat(recues);
  let fait = 0;
  for (const partie of Object.values(preparation.parties).concat(recues)) etat.parties.set(partie.uuid, nouvelleInfo(partie));
  majChargement(fait, aCharger.length);
  for (const partie of aCharger) {
    const info = etat.parties.get(partie.uuid);
    await lireTailles(info, preparation);
    if (info.erreur && info.erreur.code === "session_expiree") break;
    fait += 1;
    majChargement(fait, aCharger.length);
  }
  etat.morceaux = morceauxSetlist(preparation);
  reconstruire();
  etat.e = etat.setlist.ouvrir();
  $("chargement").hidden = true;
  if (!etat.e) {
    montrerAvis(
      "Cette setlist est vide",
      config.setlist.peut_modifier
        ? "Fermez, puis ajoutez-y des morceaux, des pauses ou des textes."
        : "Rien n'y est encore prévu. Demandez à la personne qui la prépare.",
    );
  }
}

/** Titre d'un élément qui n'en a pas (un texte vidé sur une autre machine) : l'écran ne reste jamais blanc. */
const TITRES_VIDES = { pause: "Pause", texte: "Texte vide" };

/** Les morceaux de la setlist (navigation.preparerSetlist), rattachés aux PDF déjà mesurés. */
function morceauxSetlist(preparation) {
  const morceaux = S.relierRecues(N.preparerSetlist(config.setlist.elements, preparation), config.setlist.elements, preparation.recues);
  for (const m of morceaux) {
    if (!m.titre.trim()) m.titre = TITRES_VIDES[m.etat] || "Sans titre";
    const info = infoDe(m);
    if (m.etat === "fichier_manquant" && info && info.erreur) m.motif = texteErreur(info.erreur.code, info.erreur.message);
    if (N.JOUABLES.includes(m.etat) && info && info.tailles) {
      // Le PDF fait foi pour le nombre de pages (positions hors du PDF ignorées).
      m.positions = m.positions.filter((page) => page < info.tailles.length);
      if (!m.positions.length) m.positions = [0];
    }
  }
  return morceaux;
}

function erreurDe(erreur) {
  if (erreur instanceof ErreurFichier) {
    if (erreur.code === "session_expiree") {
      etat.session = "expiree";
      majBandeauEtat();
    } else if (erreur.code === "reseau") {
      passerHorsLigne(true);
    }
    return { code: erreur.code, message: erreur.message };
  }
  console.error(erreur);
  return { code: "illisible", message: "Ce PDF ne peut pas être affiché." };
}

function majChargement(fait, total) {
  const zone = $("chargement");
  if (!total) {
    zone.hidden = true;
    return;
  }
  zone.hidden = fait >= total;
  $("chargement-texte").textContent = `Préparation des partitions : ${fait} sur ${total}`;
}

// ---------------------------------------------------------------------------------------------
// Affichage
// ---------------------------------------------------------------------------------------------

function mesurerEcran() {
  const largeur = Math.max(1, Math.round(scene.clientWidth));
  const hauteur = Math.max(1, Math.round(scene.clientHeight));
  const change = largeur !== etat.ecran[0] || hauteur !== etat.ecran[1];
  etat.ecran = [largeur, hauteur];
  const densite = window.devicePixelRatio || 1;
  for (const calque of [calqueAnnotations, calqueEncre]) {
    calque.width = Math.round(largeur * densite);
    calque.height = Math.round(hauteur * densite);
    calque.style.width = `${largeur}px`;
    calque.style.height = `${hauteur}px`;
  }
  return change;
}

function appliquerTheme() {
  document.body.dataset.theme = prefs.theme;
  document.body.style.setProperty("--fond-lecture", couleurFond(prefs.theme)); // tout ce qui est sur la page (lecteur.css)
  calqueAnnotations.classList.toggle("inverse", estInverse(prefs.theme));
  calqueEncre.classList.toggle("inverse", estInverse(prefs.theme));
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = couleurFond(prefs.theme);
}

/** Les morceaux d'écran (geometrie.dessin) d'un état, avec la partie : {morceaux, separation, info}. */
function dessinDe(e) {
  if (!etat.setlist || !e) return null;
  const aff = etat.setlist.affichage(e);
  const m = etat.setlist.morceaux[etat.setlist.index.get(e.element)];
  const info = infoDe(m);
  if (!aff.ecran.length || !info || !info.tailles) return { aff, morceaux: [], separation: null, info: null };
  const placements = placementsDe(info);
  const { morceaux, separation } = G.dessin(aff.ecran, placements, etat.ecran, disposition(), coupuresDe(info));
  return { aff, morceaux, separation, info };
}

/** Le titre d'une page plein écran ; le nombre de lettres de son mot le plus long en règle la taille (lecteur.css). */
function ecrireTitreSpecial(titre) {
  $("special-titre").textContent = titre;
  $("special-titre").style.setProperty("--mot", Math.max(1, ...titre.split(/[\s-]+/).map((mot) => mot.length)));
}

/** Rien à lire (setlist vide, lecteur qui n'a pas démarré) : on le dit en grand, avec « Fermer », au lieu d'une page blanche. */
function montrerAvis(titre, suite) {
  $("chargement").hidden = true;
  $("attente").hidden = true;
  ecrireTitreSpecial(titre);
  $("special-motif").textContent = suite;
  $("special-fermer").hidden = false;
  $("special").hidden = false;
  document.body.dataset.avis = "1";
}

let afficherDemande = false;

function afficher() {
  if (afficherDemande) return;
  afficherDemande = true;
  requestAnimationFrame(() => {
    afficherDemande = false;
    afficherMaintenant();
  });
}

function afficherMaintenant() {
  effacerAnnonceDUnAutreMorceau();
  recalerZoom();
  const resultat = dessinDe(etat.e);
  if (!resultat) return;
  const { aff, morceaux, separation, info } = resultat;
  etat.generation += 1;
  const generation = etat.generation;
  etat.pageEchouee = false;
  const densite = window.devicePixelRatio || 1;

  // Page plein écran d'une setlist (pause, texte, tacet, partie manquante…).
  const special = $("special");
  if (aff.special) {
    $("special-repere").textContent = aff.repere || "";
    ecrireTitreSpecial(aff.special.titre || "");
    $("special-motif").textContent = aff.special.motif || "";
    const m = morceauCourant();
    $("special-note").textContent = m && m.note ? m.note : "";
    const s = selecteurCourant();
    $("special-parties").hidden = !s || !S.aDesAutresParties(s.liste, s.actuelle);
    special.hidden = false;
  } else {
    special.hidden = true;
  }

  // Nouvelle couche de pages, posée au-dessus de l'ancienne : l'ancienne reste visible là où une
  // page n'est pas encore rendue, puis disparaît.
  const couche = document.createElement("div");
  couche.className = "couche-pages";
  const attentes = [];
  const utilises = new Set();
  etat.bases = [];
  for (const m of morceaux) {
    const [x0, y0, x1, y1] = m.decoupe;
    if (x1 - x0 < 0.5 || y1 - y0 < 0.5) continue;
    const cadre = document.createElement("div");
    cadre.className = "cadre-page";
    Object.assign(cadre.style, { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` });
    const entree = rendu.canevasPage(info.sha256, m.page, m.placement, prefs.theme, densite);
    const canevas = canevasUnique(entree, utilises);
    Object.assign(canevas.style, {
      left: `${m.placement.x - x0}px`,
      top: `${m.placement.y - y0}px`,
      width: `${m.placement.largeur}px`,
      height: `${m.placement.hauteur}px`,
      visibility: entree.fini ? "visible" : "hidden",
    });
    if (!entree.fini) {
      const visible = canevas;
      const cadreDeLaPage = cadre;
      attentes.push(
        entree.pret.then(
          () => {
            visible.style.visibility = "visible";
          },
          (erreur) => pageEchouee(cadreDeLaPage, erreur, generation),
        ),
      );
    }
    cadre.appendChild(canevas);
    couche.appendChild(cadre);
    etat.bases.push({ morceau: m, info });
  }
  const pages = $("pages");
  pages.appendChild(couche);
  placerSelonZoom();
  const anciennes = Array.from(pages.children).filter((enfant) => enfant !== couche);
  const nettoyer = () => {
    if (generation !== etat.generation) return;
    for (const ancienne of anciennes) ancienne.remove();
    if (nettete.cle !== cleVue()) viderNettete(); // le détail net de la page d'avant
    document.body.dataset.rendu = String(generation);
    document.body.dataset.pret = "1";
  };
  if (attentes.length) {
    $("attente").hidden = false;
    Promise.all(attentes).then(() => {
      if (generation === etat.generation) $("attente").hidden = true;
      nettoyer();
      prerendre();
    });
  } else {
    $("attente").hidden = true;
    nettoyer();
    prerendre();
  }

  etat.separation = separation;
  if (!gesteDeZoom()) rendreNet();
  majCoupure();
  majBandeaux(aff);
  oublierAilleurs();
  dessinerAnnotations();
  if (info && !info.annotationsChargees) chargerAnnotations(info);
  const dataset = document.body.dataset;
  dataset.element = etat.e.element;
  dataset.position = etat.e.position === null ? "" : String(etat.e.position);
  dataset.demi = etat.e.demi ? "1" : "0";
  dataset.mode = prefs.mode;
  dataset.pages = morceaux.map((m) => m.page).join(",");
}

/** Le canevas d'une entrée de Rendu, ou une copie s'il est déjà à l'écran (ordre de lecture qui répète la page). */
function canevasUnique(entree, utilises) {
  const { canevas } = entree;
  if (!utilises.has(canevas)) {
    utilises.add(canevas);
    return canevas;
  }
  const copie = document.createElement("canvas");
  copie.width = canevas.width;
  copie.height = canevas.height;
  copie.className = "page-rendue";
  entree.pret.then(() => copie.getContext("2d").drawImage(canevas, 0, 0)).catch(() => {});
  return copie;
}

/**
 * Une page n'a pas pu être rendue (PDF plus en mémoire et NAS injoignable, le plus souvent) : au lieu
 * d'une page blanche, un message dans son cadre, sans fenêtre (WL-01). Une erreur de réseau fait
 * passer hors ligne, ce qui lance la sonde (toutes les 15 s, même si le Wi-Fi est là) ; au retour,
 * passerHorsLigne(false) réaffiche la page : le cache a oublié l'échec, le PDF est redemandé.
 */
function pageEchouee(cadre, erreur, generation) {
  if (generation !== etat.generation) return;
  if (Z.agrandi(etat.zoom)) pageEntiere(); // le message se lit en entier
  etat.pageEchouee = true;
  const reseau = !(erreur instanceof ErreurFichier) || erreur.code === "reseau";
  if (erreur instanceof ErreurFichier && erreur.code === "reseau") passerHorsLigne(true);
  else if (!(erreur instanceof ErreurFichier)) console.error("Rendu impossible", erreur);
  if (cadre.querySelector(".page-echec")) return;
  const zone = document.createElement("div");
  zone.className = "page-echec";
  zone.setAttribute("role", "status");
  const titre = document.createElement("p");
  titre.className = "page-echec-titre";
  const conseil = document.createElement("p");
  if (reseau) {
    titre.textContent = "Cette page n'a pas pu être chargée : le NAS ne répond pas.";
    conseil.textContent =
      "Elle reviendra dès que le réseau sera rétabli. Sans réseau, utilisez le livret de la setlist (PDF à télécharger depuis la page de la setlist).";
  } else {
    titre.textContent = `Cette page n'a pas pu être chargée : ${texteErreur(erreur.code, erreur.message)}`;
    conseil.textContent = "Réessayez en tournant la page ; sans réseau, utilisez le livret de la setlist.";
  }
  zone.append(titre, conseil);
  cadre.appendChild(zone);
}

/** Rend d'avance les pages des écrans voisins : la page suivante s'affiche sans attendre. */
function prerendre() {
  if (!etat.setlist || !etat.e) return;
  const densite = window.devicePixelRatio || 1;
  const voisins = [];
  for (const commande of ["suivante", "precedente"]) {
    try {
      const [voisin] = etat.setlist.appliquer(etat.e, { type: commande });
      if (voisin) voisins.push(voisin);
    } catch (_erreur) {
      /* rien */
    }
  }
  for (const voisin of voisins) {
    const resultat = dessinDe(voisin);
    if (!resultat || !resultat.info) continue;
    for (const m of resultat.morceaux) rendu.canevasPage(resultat.info.sha256, m.page, m.placement, prefs.theme, densite);
    if (!resultat.info.annotationsChargees) chargerAnnotations(resultat.info);
  }
  // Page agrandie : la suivante arrive nette elle aussi (même agrandissement, en haut), une fois que
  // celle-ci l'est.
  const [suivant] = voisins;
  if (!Z.agrandi(etat.zoom) || document.body.dataset.net !== "1" || contexteDefilement()) return;
  if (!suivant || suivant.element !== etat.e.element || (suivant.position === etat.e.position && suivant.demi === etat.e.demi)) return;
  const resultat = dessinDe(suivant);
  const papier = papierDe(suivant);
  if (resultat && papier) demanderDetails(basesDe(resultat), Z.enHaut(etat.zoom, papier, etat.ecran));
}

// ---------------------------------------------------------------------------------------------
// Agrandissement (zoom.mjs) : transformation de l'écran, après la mise en page
// ---------------------------------------------------------------------------------------------
//
// La couche des pages (canevas de la page entière) est étirée par CSS : elle suit les doigts, un peu
// floue. Le geste fini, la partie visible est redessinée nette (« détail »), posée par-dessus. Les
// annotations, elles, sont redessinées à chaque image. etat.zoom est compté dans la mise en page de
// l'écran ; une « vue » est le même zoom compté dans la colonne entière en défilement (ailleurs, c'est
// la même chose), où monter et descendre passe donc d'une page à l'autre.

const nettete = { vue: Z.AUCUN, cle: null }; // le détail net affiché : sa vue, et l'écran qu'il montre
let demandeNet = 0;
let minuterieMolette = null;

function contexteDefilement() {
  const contexte = etat.setlist && etat.e ? etat.setlist.contextes.get(etat.e.element) : null;
  return contexte && contexte.mode.type === "defilement" ? contexte : null;
}

function basesDe({ morceaux, info }) {
  return morceaux.map((morceau) => ({ morceau, info }));
}

/** Le papier (zoom.mjs) de l'état « e », ou null s'il n'y a pas de page à agrandir. */
function papierDe(e) {
  const resultat = dessinDe(e);
  if (!resultat || !resultat.morceaux.length) return null;
  const contexte = contexteDefilement();
  if (contexte) {
    const placements = placementsDe(resultat.info);
    const pages = contexte.positions.map((page) => placements[page]);
    const dernier = contexte.hauts.length - 1;
    const bas = contexte.hauts[dernier] + contexte.hauteurs[dernier];
    return [Math.min(...pages.map((p) => p.x)), 0, Math.max(...pages.map((p) => p.x + p.largeur)), bas];
  }
  const decoupes = resultat.morceaux.map((m) => m.decoupe);
  const bord = (i, choisir) => choisir(...decoupes.map((d) => d[i]));
  return [bord(0, Math.min), bord(1, Math.min), bord(2, Math.max), bord(3, Math.max)];
}

function vueActuelle() {
  const { z, x, y } = etat.zoom;
  return { z, x, y: contexteDefilement() ? y - z * etat.e.decalage : y };
}

/** Prend une vue (déjà bornée au papier) : en défilement, sa hauteur devient le décalage de la colonne. */
function poserVue(vue) {
  const contexte = contexteDefilement();
  let { y } = vue;
  if (contexte) {
    const nouveau = N.defilerA(contexte, -vue.y / vue.z);
    if (Math.abs(nouveau.decalage - etat.e.decalage) > 1e-6) {
      if (nouveau.position === etat.e.position) nouveau.retour = etat.e.retour;
      etat.e = etat.setlist.avecElement(etat.e.element, nouveau);
    }
    y += vue.z * etat.e.decalage;
  }
  etat.zoom = Z.agrandi(vue) ? { z: vue.z, x: vue.x, y } : Z.AUCUN;
}

/** Le morceau et la partie affichés. */
function cleMorceau() {
  const info = infoDe(morceauCourant());
  return etat.e ? `${etat.e.element}|${info ? info.uuid : ""}` : null;
}

/** Avant d'afficher : un autre morceau s'ouvre en page entière ; sinon le zoom reste sur le papier. */
function recalerZoom() {
  const de = cleMorceau();
  if (etat.zoomDe !== de) etat.zoom = Z.AUCUN;
  etat.zoomDe = de;
  if (!Z.agrandi(etat.zoom)) return;
  const papier = papierDe(etat.e);
  if (papier) poserVue(Z.borner(vueActuelle(), papier, etat.ecran));
  else etat.zoom = Z.AUCUN;
}

/** Ce que montre l'écran, zoom à part : un détail net ne vaut que pour lui. */
function cleVue() {
  const info = infoDe(morceauCourant());
  if (!info) return null;
  const { element, position, demi } = etat.e;
  return [element, info.uuid, info.version, prefs.theme, prefs.mode, etat.ecran, contexteDefilement() ? "" : [position, demi]].join("|");
}

/** Met à leur place, au zoom actuel, ce qui est déjà dessiné, et ce qui sert au toucher. */
function placerSelonZoom() {
  const { zoom } = etat;
  const agrandi = Z.agrandi(zoom);
  etat.affiches = agrandi ? etat.bases.map(({ morceau, info }) => ({ morceau: Z.agrandirMorceau(morceau, zoom), info })) : etat.bases;
  const couche = $("pages").lastElementChild;
  if (couche) couche.style.transform = Z.transformationCss(zoom);
  const nette = nettete.cle !== null && nettete.cle === cleVue();
  const ecart = Z.transformationCss(vueActuelle(), nettete.vue); // du détail dessiné à la vue de l'instant
  if (nette) $("nettete").style.transform = ecart;
  document.body.dataset.net = !agrandi || (nette && !ecart) ? "1" : "0";
  document.body.classList.toggle("agrandie", agrandi);
  const pourcentage = `${Math.round(zoom.z * 100)} %`;
  document.body.dataset.zoom = zoom.z.toFixed(2);
  $("pastille-zoom").hidden = !agrandi;
  $("pastille-zoom-valeur").textContent = pourcentage;
  if ($("valeur-zoom").textContent !== pourcentage) $("valeur-zoom").textContent = pourcentage;
  $("bouton-reduire").disabled = !agrandi;
  $("bouton-agrandir").disabled = !etat.bases.length || zoom.z >= Z.ZOOM_MAX;
}

let imageDemandee = false;

/** Pendant un geste : la vue change tout de suite, l'écran à la prochaine image. */
function viser(vue) {
  poserVue(vue);
  if (ECRAN_LENT) return;
  if (contexteDefilement()) {
    afficher();
    return;
  }
  if (imageDemandee) return;
  imageDemandee = true;
  requestAnimationFrame(() => {
    imageDemandee = false;
    placerSelonZoom();
    dessinerAnnotations();
    majCoupure();
  });
}

function gesteDeZoom() {
  return pince !== null || geste.vue !== null || minuterieMolette !== null;
}

/** Fin d'un geste (ou bouton) : près de 100 %, la page entière ; puis l'image nette. */
function finirZoom(vue = vueActuelle()) {
  const papier = papierDe(etat.e);
  if (!papier) return;
  poserVue(Z.terminer(vue, papier, etat.ecran));
  if (ECRAN_LENT) montrerZoomNet();
  else montrerZoom();
}

function montrerZoom() {
  if (contexteDefilement()) {
    afficher(); // redessine aussi le détail
    memoriserLecture();
    return;
  }
  placerSelonZoom();
  dessinerAnnotations();
  majCoupure();
  rendreNet();
}

/**
 * Écran lent : il ne change qu'une fois, quand l'image nette est prête. D'ici là on voit, et on touche,
 * la page d'avant. Si elle tarde ou manque, l'image étirée se montre d'abord, comme ailleurs.
 */
function montrerZoomNet() {
  const resultat = Z.agrandi(etat.zoom) ? dessinDe(etat.e) : null;
  const entrees = resultat ? demanderDetails(basesDe(resultat), etat.zoom).map(({ entree }) => entree) : [];
  if (entrees.every((entree) => entree.fini)) {
    montrerZoom();
    return;
  }
  demandeNet += 1;
  const demande = demandeNet;
  const { generation } = etat;
  rendu.annulerDetails(entrees);
  const delai = new Promise((resoudre) => setTimeout(resoudre, ATTENTE_NETTE_MS));
  Promise.race([Promise.allSettled(entrees.map((entree) => entree.pret)), delai]).then(() => {
    // Une autre page est déjà là, ou un autre geste commence : c'est lui qui montrera la suite.
    if (demande === demandeNet && generation === etat.generation && !gesteDeZoom()) montrerZoom();
  });
}

function pageEntiere() {
  const vue = vueActuelle();
  finirZoom({ z: 1, x: 0, y: vue.y / vue.z });
}

/** Boutons « moins » et « plus » : on garde le milieu de l'écran, ou le haut si on y est. */
function zoomerParPalier(sens) {
  const papier = papierDe(etat.e);
  if (!papier) return;
  fermerSaisieTexte();
  const vue = vueActuelle();
  const [largeur, hauteur] = etat.ecran;
  const enHaut = Boolean(contexteDefilement()) || vue.y >= -0.5;
  finirZoom(Z.agrandirVers(vue, Z.palier(vue.z, sens), [largeur / 2, enHaut ? 0 : hauteur / 2], papier, etat.ecran));
}

function viderNettete() {
  const zone = $("nettete");
  const canevas = Array.from(zone.querySelectorAll("canvas"));
  zone.replaceChildren();
  zone.style.transform = "";
  nettete.cle = null;
  for (const c of canevas) rendu.rendreMemoire(c);
}

/** Demande le détail net de chaque morceau visible au zoom donné : [{entree, cadre, placement}]. */
function demanderDetails(bases, zoom) {
  const densite = window.devicePixelRatio || 1;
  const details = [];
  for (const { morceau, info } of bases) {
    const region = Z.regionVisible(Z.agrandirMorceau(morceau, zoom), etat.ecran);
    if (!region) continue;
    const entree = rendu.detail(info.sha256, morceau.page, morceau.placement, region.placement, prefs.theme, densite);
    entree.pret.catch(() => {});
    details.push({ entree, ...region });
  }
  return details;
}

/** Redessine la partie visible à la bonne résolution ; l'image étirée reste dessous jusque-là. */
function rendreNet() {
  demandeNet += 1;
  const demande = demandeNet;
  if (!Z.agrandi(etat.zoom)) {
    rendu.annulerDetails();
    viderNettete();
    return;
  }
  const vue = vueActuelle();
  const cle = cleVue();
  const details = demanderDetails(etat.bases, etat.zoom);
  const entrees = details.map(({ entree }) => entree);
  rendu.annulerDetails(entrees);
  const montrer = () => {
    if (demande !== demandeNet || cle !== cleVue()) return;
    const anciens = Array.from($("nettete").querySelectorAll("canvas"));
    const utilises = new Set();
    const cadres = details.map(({ entree, cadre: [x0, y0, x1, y1], placement }) => {
      const cadre = document.createElement("div");
      cadre.className = "cadre-page";
      Object.assign(cadre.style, { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` });
      const canevas = canevasUnique(entree, utilises);
      Object.assign(canevas.style, {
        left: `${placement.x - x0}px`,
        top: `${placement.y - y0}px`,
        width: `${placement.largeur}px`,
        height: `${placement.hauteur}px`,
      });
      cadre.appendChild(canevas);
      return cadre;
    });
    $("nettete").replaceChildren(...cadres);
    Object.assign(nettete, { vue, cle });
    placerSelonZoom(); // les doigts ont pu bouger pendant le rendu
    for (const canevas of anciens) if (!canevas.isConnected) rendu.rendreMemoire(canevas);
  };
  if (entrees.every((entree) => entree.fini)) {
    montrer();
    prerendre();
    return;
  }
  Promise.all(entrees.map((entree) => entree.pret)).then(
    () => {
      montrer();
      if (demande === demandeNet) prerendre();
    },
    (erreur) => {
      if (demande !== demandeNet) return; // abandonné : un autre détail est demandé
      // L'image étirée reste lisible ; la nette revient avec le réseau, comme une page (WL-01).
      etat.pageEchouee = true;
      if (erreur instanceof ErreurFichier && erreur.code === "reseau") passerHorsLigne(true);
      else console.error("Rendu agrandi impossible", erreur);
    },
  );
}

/**
 * La scène change de taille (palette ouverte, fermée ou déplacée) : ce qu'on regardait, agrandi, garde
 * sa taille et sa place. Renvoie de quoi le retrouver après la nouvelle mise en page.
 */
function reperer() {
  if (!Z.agrandi(etat.zoom)) return null;
  if (contexteDefilement()) return { vue: vueActuelle() }; // même largeur, donc mêmes pages
  const centre = [etat.ecran[0] / 2, etat.ecran[1] / 2];
  const { morceau } = affichePour(centre) || etat.affiches[0];
  return {
    position: morceau.position,
    echelle: morceau.echelle,
    u: (centre[0] - morceau.page_x) / morceau.page_largeur,
    v: (centre[1] - morceau.page_y) / morceau.page_hauteur,
  };
}

function retrouver(repere) {
  if (!repere) return;
  const papier = papierDe(etat.e);
  if (!papier) return;
  let { vue } = repere;
  if (!vue) {
    const m = dessinDe(etat.e).morceaux.find((morceau) => morceau.position === repere.position);
    if (!m) return;
    const z = Math.min(repere.echelle / m.echelle, Z.ZOOM_MAX);
    const [largeur, hauteur] = etat.ecran;
    vue = {
      z,
      x: largeur / 2 - z * (m.page_x + repere.u * m.page_largeur),
      y: hauteur / 2 - z * (m.page_y + repere.v * m.page_hauteur),
    };
  }
  poserVue(Z.terminer(vue, papier, etat.ecran));
}

let minuterieRepere = null;
const DUREE_REPERE_MS = 4000;

function majBandeaux(aff) {
  const repere = $("repere");
  const m = morceauCourant();
  // Repère discret, toujours affiché (§12.6) : « n°/total » en setlist et « p. 2/3 ». Le titre du
  // morceau s'y ajoute quelques secondes à chaque changement de morceau ou de page, puis s'efface :
  // seul le repère court reste sur la musique.
  const court = [];
  if (aff.repere) court.push(aff.repere);
  const contexte = etat.setlist.contextes.get(etat.e.element);
  if (contexte && etat.e.position !== null) court.push(`p. ${etat.e.position + 1}/${contexte.positions.length}`);
  const complet = court.slice();
  if (config.mode === "setlist" && m && N.JOUABLES.includes(m.etat)) {
    complet.splice(aff.repere ? 1 : 0, 0, m.libelle ? `${m.titre} – ${m.libelle}` : m.titre);
  }
  const texteComplet = complet.join(" · ");
  if (texteComplet !== repere.dataset.complet) {
    repere.dataset.complet = texteComplet;
    repere.textContent = texteComplet;
    repere.classList.add("visible");
    clearTimeout(minuterieRepere);
    const texteCourt = court.join(" · ");
    minuterieRepere = setTimeout(() => {
      repere.textContent = texteCourt;
      repere.classList.remove("visible");
    }, DUREE_REPERE_MS);
  }

  const ensuite = $("ensuite");
  if (aff.bandeau) {
    $("ensuite-texte").textContent = aff.bandeau.texte;
    $("ensuite-note").textContent = aff.bandeau.note || "";
    $("ensuite-enchainer").hidden = !aff.bandeau.enchainer;
    ensuite.hidden = false;
  } else {
    ensuite.hidden = true;
  }
  placerBandeauEtat();
  $("bouton-retour").hidden = !(etat.e && etat.e.retour);
  majSelecteur();
}

/** Un calque effacé, prêt à dessiner en pixels CSS. */
function calqueVide(calque) {
  const contexte = calque.getContext("2d");
  const densite = window.devicePixelRatio || 1;
  contexte.setTransform(1, 0, 0, 1, 0, 0);
  contexte.clearRect(0, 0, calque.width, calque.height);
  contexte.setTransform(densite, 0, 0, densite, 0, 0);
  return contexte;
}

/** Ce qu'il faut pour passer de la page à l'écran : [morceau, rotation, taille de la page]. */
function reperesDe({ morceau, info }) {
  return [morceau, reglagesPage(info, morceau.page).rotation ?? 0, info.tailles[morceau.page]];
}

function dessinerAnnotations() {
  const contexte = calqueVide(calqueAnnotations);
  const deplacees = trait && trait.sorte === "deplacement" ? selectionDeplacee() : null;
  for (const affiche of etat.affiches) {
    const { morceau, info } = affiche;
    const reperes = reperesDe(affiche);
    const [x0, y0, x1, y1] = morceau.decoupe;
    contexte.save();
    contexte.beginPath();
    contexte.rect(x0, y0, x1 - x0, y1 - y0);
    contexte.clip();
    const dePage = Array.from(info.annotations.values()).filter((annotation) => annotation.page === morceau.page && annotation.uuid !== texteOuvert);
    // L'autre compte dessous et pâle, puis les miennes ; surligneurs sous le reste (§5.5, WL-04).
    for (const { annotation, attenuation } of ordreDeDessin(dePage, moi, prefs.autres)) {
      const donnees = deplacees?.get(annotation.uuid) ?? annotation.donnees;
      dessinerAnnotation(contexte, { type: annotation.type, donnees }, ...reperes, symbole, attenuation);
    }
    const cadre = cadreSelection(affiche, deplacees);
    if (cadre) dessinerPointilles(contexte, coinsDe(cadre));
    if (formulaire && formulaire.info === info && formulaire.page === morceau.page) {
      dessinerAnnotation(contexte, { type: "lien", donnees: formulaire.rectangle }, ...reperes);
    }
    contexte.restore();
  }
}

let dessinDemande = false;

/** Pendant un déplacement : un dessin par image, pas un par mouvement du doigt. */
function dessinerBientot() {
  if (dessinDemande) return;
  dessinDemande = true;
  requestAnimationFrame(() => {
    dessinDemande = false;
    dessinerAnnotations();
  });
}

const coinsDe = ([x0, y0, x1, y1]) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];

/** Une forme fermée en pointillés : lasso, cadre de la sélection, rectangle d'un lien. */
function dessinerPointilles(contexte, points) {
  contexte.save();
  contexte.strokeStyle = "rgb(31, 58, 95)";
  contexte.lineWidth = 1.5;
  contexte.setLineDash([6, 4.5]);
  contexte.beginPath();
  points.forEach(([x, y]) => contexte.lineTo(x, y));
  contexte.closePath();
  contexte.stroke();
  contexte.restore();
}

function symbole(nom) {
  return etat.symboles.get(nom) || null;
}

let dessinsSymboles = {}; // nom -> chemins SVG, pour les boutons de la palette

async function chargerRessources() {
  try {
    const reponse = await fetch(config.adresses.symboles, { credentials: "same-origin" });
    const { symboles = {} } = await reponse.json();
    for (const [nom, chemins] of Object.entries(symboles)) etat.symboles.set(nom, chemins.map((d) => new Path2D(d)));
    dessinsSymboles = symboles;
    majOutils();
  } catch (erreur) {
    console.warn("Symboles indisponibles", erreur);
  }
  try {
    await document.fonts.load(`16px "${POLICE_TEXTE}"`);
  } catch (_erreur) {
    /* police de repli */
  }
  dessinerAnnotations();
}

// ---------------------------------------------------------------------------------------------
// Commandes de navigation
// ---------------------------------------------------------------------------------------------

function commande(c) {
  if (!etat.setlist || !etat.e) return;
  if (defilerAgrandi(c)) return;
  const avant = etat.e;
  const zoomAvant = etat.zoom;
  const [nouveau, bord] = etat.setlist.appliquer(etat.e, c);
  etat.e = nouveau;
  const bouge = ["element", "position", "demi", "decalage", "retour"].some((cle) => nouveau[cle] !== avant[cle]);
  if (bouge && Z.agrandi(zoomAvant)) arriverAgrandi(c, avant, zoomAvant);
  if (bord === "fin") annoncer(config.mode === "setlist" ? "Fin de la setlist" : "Dernière page", 1500);
  else if (bord === "debut") annoncer(config.mode === "setlist" ? "Début de la setlist" : "Première page", 1500);
  afficher();
  memoriserLecture();
}

/** Haut de l'écran laissé au-dessus de l'endroit visé par un lien (part de la hauteur). */
const MARGE_LIEN = 0.1;
let zoomDuRetour = null; // d'où l'on a suivi un lien, agrandi : {e, zoom}

/**
 * Page tournée avec la page agrandie : même agrandissement, même place en largeur, haut de la page
 * (en reculant aussi). Un lien montre l'endroit visé, qui serait sinon hors de l'écran ; « Retour » (ou
 * « précédente », qui le vaut après un lien) remet ce qu'on regardait. « Suivante », non : après une
 * reprise, on rejoue la page du lien depuis le haut.
 */
function arriverAgrandi(c, avant, zoomAvant) {
  if (etat.e.element !== avant.element) return; // autre morceau : page entière (recalerZoom)
  etat.zoom = { ...zoomAvant, y: 0 };
  if (c.type === "lien") {
    zoomDuRetour = { e: avant, zoom: zoomAvant };
    const cible = dessinDe(etat.e).morceaux.find((m) => m.page === c.cible_page);
    if (!cible) return;
    const marge = contexteDefilement() ? 0 : MARGE_LIEN * etat.ecran[1];
    if (c.cible_y === null) etat.zoom.y = -zoomAvant.z * cible.placement.y;
    else etat.zoom.y = marge - zoomAvant.z * (cible.page_y + c.cible_y * cible.page_hauteur);
  } else if (c.type !== "suivante" && avant.retour && zoomDuRetour && zoomDuRetour.zoom.z === zoomAvant.z && etat.e.position === zoomDuRetour.e.position) {
    etat.zoom = zoomDuRetour.zoom;
  }
}

/** En défilement agrandi, une pression avance de ce qu'on voit (moins 10 %), pas d'un écran de page entière. */
function defilerAgrandi(c) {
  if (!contexteDefilement() || !Z.agrandi(etat.zoom)) return false;
  if (c.type !== "suivante" && (c.type !== "precedente" || etat.e.retour)) return false;
  const papier = papierDe(etat.e);
  if (!papier) return false;
  const vue = vueActuelle();
  const pas = N.PAS_DEFILEMENT * etat.ecran[1] * (c.type === "suivante" ? -1 : 1);
  const nouvelle = Z.deplacer(vue, 0, pas, papier, etat.ecran);
  if (Math.abs(nouvelle.y - vue.y) <= N.MARGE_BORD_PX) return false; // au bout : règle commune (morceau voisin, annonce)
  poserVue(nouvelle);
  afficher();
  memoriserLecture();
  return true;
}

function suivante() {
  commande({ type: "suivante" });
}

function precedente() {
  commande({ type: "precedente" });
}

/** Défilement libre (doigt, molette) dans le morceau affiché. */
function defilerDe(delta) {
  const contexte = etat.setlist && etat.e ? etat.setlist.contextes.get(etat.e.element) : null;
  if (!contexte || contexte.mode.type !== "defilement") return;
  const nouveau = N.defilerA(contexte, etat.e.decalage + delta);
  etat.e = etat.setlist.avecElement(etat.e.element, nouveau);
  afficher();
  memoriserLecture();
}

function antiRebond(cle) {
  const maintenant = performance.now();
  const meme = etat.dernierePression.cle === cle && maintenant - etat.dernierePression.quand < ANTI_REBOND_MS;
  etat.dernierePression = { cle, quand: maintenant };
  return meme;
}

/** Touches d'une pédale (ou d'un clavier qui joue le rôle de pédale) : inutiles à une liste fermée. */
const TOUCHES_PEDALE = ["PageDown", "PageUp", " "];
/** Autre réglage courant des pédales ; au clavier, ce sont aussi les touches d'une liste. */
const FLECHES = ["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"];

/** Les choix de la liste sont-ils déroulés ? (navigateur sans « :open » : on suppose que non) */
function listeDeroulee(liste) {
  try {
    return liste.matches(":open");
  } catch (_erreur) {
    return false;
  }
}

/**
 * La touche tourne-t-elle la page alors qu'une liste a le focus ? Oui pour les touches de pédale. Oui
 * aussi pour les flèches si la liste a été ouverte à la souris ou au doigt puis refermée : même choix
 * repris, donc pas d'événement « change » pour rendre le focus (WG-03). Non si l'on est arrivé sur la
 * liste au clavier (Tab), ou si ses choix sont encore déroulés : les flèches les parcourent.
 */
function pourLaPedale(liste, touche) {
  if (TOUCHES_PEDALE.includes(touche)) return true;
  return FLECHES.includes(touche) && Boolean(liste.dataset.pointeur) && !listeDeroulee(liste);
}

document.addEventListener("keydown", (evenement) => {
  const cible = evenement.target;
  if (cible && cible.tagName === "SELECT") {
    // Le focus est resté sur « Affichage » ou « Thème » (constat WL-05) : Échap ferme le menu, et la
    // pédale tourne la page au lieu de changer la liste. Au clavier (Tab), les flèches gardent leur
    // rôle dans la liste ; après un choix à la souris ou au doigt, la liste rend le focus.
    if (evenement.key === "Escape") {
      evenement.preventDefault();
      cible.blur();
      if (formulaire) fermerFormulaire();
      else basculerBarre(false);
      return;
    }
    if (!pourLaPedale(cible, evenement.key)) return;
    cible.blur();
  } else if (cible && (["INPUT", "TEXTAREA"].includes(cible.tagName) || cible.isContentEditable)) {
    if (formulaire && evenement.key === "Escape") fermerFormulaire();
    return;
  }
  if (cible && cible.closest && cible.closest("dialog[open]")) return; // sommaire ou autres parties ouverts
  const touche = evenement.key;
  if (etat.outil && (evenement.ctrlKey || evenement.metaKey) && !evenement.altKey && ["z", "y"].includes(touche.toLowerCase())) {
    evenement.preventDefault();
    defaire(touche.toLowerCase() === "z" && !evenement.shiftKey ? "annuler" : "retablir");
    return;
  }
  if (evenement.altKey || evenement.ctrlKey || evenement.metaKey) return;
  if (selection && (touche === "Delete" || touche === "Backspace")) {
    evenement.preventDefault();
    supprimerSelection();
    return;
  }
  let action = null;
  if (["ArrowRight", "ArrowDown", "PageDown"].includes(touche) || (touche === " " && !evenement.shiftKey)) action = "suivante";
  else if (["ArrowLeft", "ArrowUp", "PageUp"].includes(touche) || (touche === " " && evenement.shiftKey)) action = "precedente";
  else if (touche === "Backspace" || touche === "r" || touche === "R") action = "retour";
  else if (touche === "n" || touche === "N") action = "morceau_suivant";
  else if (touche === "p" || touche === "P") action = "morceau_precedent";
  else if (touche === "Home") action = "debut";
  else if (touche === "f" || touche === "F") action = "plein_ecran";
  else if (touche === "Escape") action = "echap";
  if (!action) return;
  evenement.preventDefault();
  if (evenement.repeat || antiRebond(touche)) return; // pédale qui rebondit, touche maintenue
  if (action === "plein_ecran") basculerPleinEcran();
  else if (action === "echap") {
    if (formulaire) fermerFormulaire();
    else if (selection) effacerSelection();
    else if (etat.outil) choisirOutil(null);
    else basculerBarre(false);
  } else if (action === "debut") commande({ type: "aller_a", element: etat.e?.element, position: 0 });
  else commande({ type: action });
});

// ---------------------------------------------------------------------------------------------
// Toucher : zones, glissements, liens, défilement, dessin
// ---------------------------------------------------------------------------------------------

const geste = { pointeur: null, x: 0, y: 0, t: 0, decalage: 0, glisse: false, autres: 0, vue: null, vu: null };
const doigts = new Map(); // doigts posés à l'écran : pointerId -> {point, t, dehors, ecarte, stylet, pince}
let attente = null; // doigt qui va peut-être écrire : {pointeur, affiche, points: [[x, y]], t, jalon, chemin}
let pince = null; // deux doigts : {pointeurs: [a, b], depart: [[x, y], [x, y]], vue, papier, engagee, vu}
let trait = null; // geste en cours d'un outil qui trace (voir commencerTrait)
let gommeActive = null; // {pointeur, genre, info, dernier: [x, y], operations} (voir commencerGomme)
let toucherDemande = null; // stylet ou souris, outil qui touche (texte, symbole) : {pointeur, affiche, point}
let styletActif = false; // posé, ou levé depuis moins de APRES_STYLET_MS
let minuterieStylet = null;

/** Garde le pointeur sur l'élément pendant le geste (refusé pour un pointeur déjà relâché : sans gravité). */
function capturer(element, pointeur) {
  try {
    element.setPointerCapture(pointeur);
  } catch (_erreur) {
    /* pointeur inconnu */
  }
}

function pointDe(evenement) {
  const boite = scene.getBoundingClientRect();
  return [evenement.clientX - boite.left, evenement.clientY - boite.top];
}

function affichePour(point) {
  for (let i = etat.affiches.length - 1; i >= 0; i -= 1) {
    const a = etat.affiches[i];
    const [x0, y0, x1, y1] = a.morceau.decoupe;
    if (point[0] >= x0 && point[0] <= x1 && point[1] >= y0 && point[1] <= y1) return a;
  }
  return null;
}

function doigtDessine() {
  if (prefs.doigt !== null) return Boolean(prefs.doigt);
  return !prefs.stylet_vu; // tant qu'aucun stylet n'a été vu, le doigt dessine
}

function pointeurDessine(evenement) {
  if (!etat.outil || etat.horsLigne) return false;
  if (evenement.pointerType === "pen" || evenement.pointerType === "mouse") return true;
  return doigtDessine();
}

/** Sur la partition, et pas sur la palette, la pastille, un bouton ou un texte en cours de saisie. */
function surLaPartition(evenement) {
  return scene.contains(evenement.target) && !evenement.target.closest(".saisie-texte, .special button, .special a");
}

/**
 * Un doigt se pose, sur la partition ou à côté (« dehors » : palette, pastille, bouton…). Renvoie vrai si
 * c'est réglé : il est ignoré, ou il forme un pincement avec celui qui était déjà là. Sinon, sur la
 * partition, il commence un geste, ou il attend pour écrire (« attente »).
 *
 * Les durées se comptent à l'heure des doigts (timeStamp), pas à celle du traitement : pendant que
 * l'appareil dessine une page, deux doigts posés ensemble peuvent n'être traités que bien après.
 */
function poserDoigt(evenement, point, dehors = false) {
  const id = evenement.pointerId;
  const t = evenement.timeStamp;
  const dessine = !dehors && pointeurDessine(evenement);
  if (evenement.isPrimary && doigts.size) oublierDoigts(); // seul à l'écran : les autres se sont levés sans le dire
  // Rien n'est enregistré : un trait qui vient de naître, ou un lasso, un déplacement, un rectangle, s'oublie.
  if (trait && trait.genre === "touch" && (trait.sorte !== "encre" || naissant(t - trait.t, trait.ecran))) {
    const premier = doigts.get(trait.pointeur);
    if (premier) premier.t = t; // il bougeait encore : à deux, ils agrandissent
    abandonnerTrait();
  }
  for (const [cle, pose] of doigts) {
    // Immobile depuis un moment : la main ou le pouce qui tient l'appareil. Le nouveau doigt écrit, ou sert
    // au bouton qu'il touche. En lecture, sur la partition, deux doigts agrandissent même si l'un attendait.
    if (pose.pince || (trait && trait.pointeur === cle) || t - pose.t <= DOIGT_POSE_MS) continue;
    if (!dessine && !dehors && !pose.dehors) continue;
    pose.ecarte = true;
    if (attente && attente.pointeur === cle) attente = null;
  }
  // Juste après le stylet, un doigt est ignoré (la main se relève) ; celui qui le suit de près aussi : il
  // ne doit pas se croire seul.
  const stylet = styletActif || Array.from(doigts.values()).some((pose) => pose.stylet && t - pose.t <= DOIGT_POSE_MS);
  // Un doigt posé pendant que le stylet écrit (la paume), pendant un trait ou un gommage déjà en cours
  // (second doigt) ou pendant un pincement (troisième doigt) : ignoré jusqu'à ce qu'il se lève, même avec
  // « Dessiner au doigt » (§8.4). Le trait en cours continue.
  const occupe = Boolean(stylet || trait || gommeActive || pince);
  const autre = Array.from(doigts.keys()).find((cle) => !doigts.get(cle).ecarte && !(dehors && doigts.get(cle).dehors));
  doigts.set(id, { point, t, dehors, ecarte: occupe, stylet, pince: false });
  if (!occupe && autre === undefined) return false;
  if (dessine) evenement.preventDefault();
  if (!occupe) commencerPince(autre, id);
  return true;
}

/** Un doigt posé depuis « duree » ms et passé par ces points commence-t-il peut-être un pincement ? */
function naissant(duree, points) {
  const [x, y] = points[0];
  const [u, v] = points[points.length - 1];
  return duree < DEUX_DOIGTS_MS && Math.hypot(u - x, v - y) < DEUX_DOIGTS_PX;
}

function oublierDoigts() {
  doigts.clear();
  attente = null;
  if (trait && trait.genre === "touch") cloreTrait();
  if (gommeActive && gommeActive.genre === "touch") finirGomme();
  if (pince || geste.vue) finirPince();
  geste.pointeur = null;
}

/** Deux doigts : ni trait, ni page tournée ; ils agrandissent et déplacent la page, outil ou pas. */
function commencerPince(a, b) {
  attente = null; // rien n'était encore écrit
  if (geste.pointeur !== null) geste.autres += 1;
  const papier = papierDe(etat.e);
  if (!papier) return; // page plein écran d'une setlist : rien à agrandir
  if (!doigts.get(b).dehors) capturer(scene, b);
  fermerSaisieTexte();
  lacherCoupure();
  for (const cle of [a, b]) doigts.get(cle).pince = true;
  pince = { pointeurs: [a, b], depart: [doigts.get(a).point, doigts.get(b).point], vue: vueActuelle(), papier, engagee: false, vu: vueVue() };
}

/** Ce que montre l'écran après un mouvement des doigts, pour savoir s'il change sans eux. */
function vueVue() {
  return { morceau: cleMorceau(), cle: cleVue(), vue: vueActuelle() };
}

function changeeSansLesDoigts({ cle, vue }) {
  const { z, x, y } = vueActuelle();
  return cle !== cleVue() || Math.abs(z - vue.z) > 1e-6 || Math.abs(x - vue.x) > 0.01 || Math.abs(y - vue.y) > 0.01;
}

/** Un geste reconnu après « pas » pixels part de là, sans rien sauter ni rien perdre : de « a » vers « b ». */
function vers(a, b, pas) {
  const part = Math.min(1, pas / Math.max(1e-6, Math.hypot(b[0] - a[0], b[1] - a[1])));
  return [a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part];
}

/**
 * Deux doigts bougent. La page a pu tourner sous eux (pédale, bouton) : le geste repart alors de ce qu'on
 * voit. Un autre morceau s'ouvre en page entière : ils n'y font plus rien avant de se lever.
 */
function suivrePince() {
  const places = pince.pointeurs.map((cle) => doigts.get(cle).point);
  if (changeeSansLesDoigts(pince.vu)) {
    const papier = papierDe(etat.e);
    if (!papier || pince.vu.morceau !== cleMorceau()) {
      for (const cle of pince.pointeurs) Object.assign(doigts.get(cle), { pince: false, ecarte: true });
      pince = null;
      Object.assign(geste, { pointeur: null, vue: null });
      afficher();
      return;
    }
    Object.assign(pince, { depart: places, vue: vueActuelle(), papier });
  }
  if (!pince.engagee) {
    // Deux doigts seulement posés ne bougent rien.
    if (!places.some((p, i) => Math.hypot(p[0] - pince.depart[i][0], p[1] - pince.depart[i][1]) > PINCE_PX)) return;
    Object.assign(pince, { engagee: true, depart: pince.depart.map((p, i) => vers(p, places[i], PINCE_PX)) });
  }
  viser(Z.pincer(pince.vue, pince.depart, places, pince.papier, etat.ecran));
  pince.vu = vueVue();
}

/** Un doigt déplace la page agrandie (mêmes règles si la page tourne sous lui). */
function deplacerPage([x, y]) {
  const papier = papierDe(etat.e);
  if (changeeSansLesDoigts(geste.vu)) {
    if (!papier || geste.vu.morceau !== cleMorceau()) {
      geste.vue = null;
      geste.autres += 1; // plus un geste : il ne tournera pas la page non plus
      afficher();
      return;
    }
    Object.assign(geste, { x, y, vue: vueActuelle() });
  }
  if (!papier) return;
  viser(Z.deplacer(geste.vue, x - geste.x, y - geste.y, papier, etat.ecran));
  geste.vu = vueVue();
}

/**
 * Un des deux doigts se lève (« reste » : l'autre), ou le stylet arrive. En lecture, le doigt qui reste
 * continue de déplacer la page ; s'il peut écrire, il ne fait rien avant de se lever : jamais de trait.
 */
function finirPince(reste = null) {
  pince = null;
  Object.assign(geste, { pointeur: null, vue: null });
  finirZoom();
  if (reste !== null && Z.agrandi(etat.zoom) && !(etat.outil && doigtDessine())) {
    const [x, y] = doigts.get(reste).point;
    Object.assign(geste, { pointeur: reste, x, y, glisse: true, autres: 0, vue: vueActuelle(), vu: vueVue() });
  }
}

/** Le doigt qui attendait écrit : son trait commence où il s'est posé, pas où il a été reconnu. */
function commencerEcriture() {
  const { pointeur, affiche, points, t } = attente;
  attente = null;
  if (!modifiable(affiche.info)) return;
  if (etat.outil === "gomme") {
    commencerGomme(pointeur, "touch", affiche.info);
    points.forEach(gommer);
    return;
  }
  commencerTrait(pointeur, "touch", affiche, points[0], t);
  for (const point of points) ajouterPoint(point, 1.0);
  dessinerEncre();
}

/**
 * Il écrit après GLISSE_PX de chemin, même s'il tourne sur place (petit rond, page agrandie). Le compte
 * repart de zéro après une pause de DOIGT_POSE_MS : une main posée qui bouge un peu n'écrit pas.
 */
function suivreAttente(evenement) {
  for (const e of evenementsFusionnes(evenement)) {
    const point = pointDe(e);
    attente.points.push(point);
    const { jalon } = attente;
    const pas = Math.hypot(point[0] - jalon.point[0], point[1] - jalon.point[1]);
    if (pas < TREMBLE_PX) continue;
    attente.chemin = pas + (e.timeStamp - jalon.t > DOIGT_POSE_MS ? 0 : attente.chemin);
    attente.jalon = { point, t: e.timeStamp };
  }
  if (!OUTILS[etat.outil].geste) return;
  const [x, y] = attente.points[0];
  const [u, v] = pointDe(evenement);
  if (Math.hypot(u - x, v - y) <= GLISSE_PX && attente.chemin <= GLISSE_PX) return;
  // Un trait qui devient un pincement s'oublie ; un coup de gomme, non : il attend d'en être un.
  if (etat.outil !== "gomme" || !naissant(evenement.timeStamp - attente.t, attente.points)) commencerEcriture();
}

/** Toucher bref d'un doigt qui écrit : un point, un coup de gomme, ou ce que fait l'outil là où il touche. */
function finirAttente(evenement) {
  const { affiche, points, t } = attente;
  const longue = evenement.timeStamp - t > DOIGT_POSE_MS; // main posée : pas de tache
  if (["encre", "gomme"].includes(OUTILS[etat.outil].geste)) {
    if (longue && etat.outil !== "gomme") {
      attente = null;
      return;
    }
    commencerEcriture();
    terminerTrait();
    abandonnerTrait();
    finirGomme();
    return;
  }
  attente = null;
  if (L.etendue([points[0], pointDe(evenement)]) > GLISSE_PX || (longue && etat.outil === "symbole")) return;
  toucherAvecOutil(affiche, points[0]);
}

// Les doigts se comptent sur tout l'écran : si l'un des deux touche la palette ou la pastille, l'autre n'est
// pas seul pour autant, et il n'écrit pas.
document.addEventListener(
  "pointerdown",
  (evenement) => {
    if (evenement.pointerType === "touch" && !surLaPartition(evenement)) poserDoigt(evenement, pointDe(evenement), true);
  },
  true,
);

scene.addEventListener("pointerdown", (evenement) => {
  if (evenement.pointerType === "pen" && !prefs.stylet_vu) {
    prefs.stylet_vu = true;
    enregistrerPreferences();
    majOutils();
  }
  if (!surLaPartition(evenement)) return;
  const point = pointDe(evenement);
  const doigt = evenement.pointerType === "touch";
  if (doigt && poserDoigt(evenement, point)) return;
  if (pointeurDessine(evenement)) {
    evenement.preventDefault();
    if (doigt) {
      capturer(scene, evenement.pointerId);
      const affiche = affichePour(point);
      const t = evenement.timeStamp;
      if (affiche) attente = { pointeur: evenement.pointerId, affiche, points: [point], t, jalon: { point, t }, chemin: 0 };
      return;
    }
    if (evenement.pointerType === "pen") {
      styletActif = true;
      clearTimeout(minuterieStylet);
      // Les doigts déjà posés sont la main qui tient le stylet : ils ne comptent plus.
      attente = null;
      for (const pose of doigts.values()) pose.ecarte = true;
      if (pince) finirPince();
      // La main s'est posée juste avant le stylet (« Dessiner au doigt ») : sa tache est abandonnée.
      if (trait && trait.genre === "touch") abandonnerTrait();
      // Le doigt ne dessine pas : la main posée juste avant le stylet avait commencé un geste, annulé
      // (en glissant pendant l'écriture puis en se relevant, elle tournerait la page).
      if (geste.pointeur !== null) {
        geste.autres += 1;
        if (geste.vue) {
          geste.vue = null;
          finirZoom();
        }
      }
      if (gommeActive && gommeActive.genre === "touch") finirGomme();
      toucherDemande = null;
    }
    // Jamais deux traits à la fois : un trait resté ouvert (relâcher perdu) est terminé d'abord.
    if (trait && trait.pointeur !== evenement.pointerId) cloreTrait();
    const affiche = affichePour(point);
    if (!affiche) return;
    if (!OUTILS[etat.outil].geste) {
      toucherDemande = { pointeur: evenement.pointerId, affiche, point }; // au relâcher
      return;
    }
    if (!modifiable(affiche.info)) return;
    capturer(scene, evenement.pointerId);
    if (etat.outil === "gomme") {
      commencerGomme(evenement.pointerId, evenement.pointerType, affiche.info);
      gommer(point);
    } else {
      commencerTrait(evenement.pointerId, evenement.pointerType, affiche, point);
      ajouterPointTrait(evenement);
    }
    return;
  }
  if (geste.pointeur !== null) {
    geste.autres += 1; // deuxième doigt : pas de geste
    return;
  }
  geste.pointeur = evenement.pointerId;
  geste.x = point[0];
  geste.y = point[1];
  geste.t = performance.now();
  geste.decalage = etat.e ? etat.e.decalage : 0;
  geste.glisse = false;
  geste.autres = 0;
  geste.vue = null;
  capturer(scene, evenement.pointerId);
});

function evenementsFusionnes(evenement) {
  const evenements = evenement.getCoalescedEvents ? evenement.getCoalescedEvents() : [];
  return evenements.length ? evenements : [evenement];
}

// Sur tout le document : l'un des doigts d'un pincement peut s'être posé sur la palette.
document.addEventListener("pointermove", (evenement) => {
  const pose = doigts.get(evenement.pointerId);
  if (pose) pose.point = pointDe(evenement);
  if (pince && pince.pointeurs.includes(evenement.pointerId)) {
    suivrePince();
    return;
  }
  if (attente && evenement.pointerId === attente.pointeur) {
    suivreAttente(evenement);
    return;
  }
  if (trait && evenement.pointerId === trait.pointeur) {
    for (const e of evenementsFusionnes(evenement)) ajouterPointTrait(e);
    return;
  }
  if (gommeActive && evenement.pointerId === gommeActive.pointeur) {
    for (const e of evenementsFusionnes(evenement)) gommer(pointDe(e));
    return;
  }
  if (evenement.pointerId !== geste.pointeur || geste.autres) return;
  const [x, y] = pointDe(evenement);
  const dx = x - geste.x;
  const dy = y - geste.y;
  if (!geste.glisse && Math.hypot(dx, dy) > GLISSE_PX) {
    geste.glisse = true;
    if (Z.agrandi(etat.zoom)) {
      [geste.x, geste.y] = vers([geste.x, geste.y], [x, y], GLISSE_PX);
      Object.assign(geste, { vue: vueActuelle(), vu: vueVue() });
    }
  }
  if (geste.vue) {
    deplacerPage([x, y]);
    return;
  }
  if (geste.glisse && prefs.mode === "defilement" && Math.abs(dy) >= Math.abs(dx)) {
    const contexte = etat.setlist?.contextes.get(etat.e?.element);
    if (contexte) {
      const nouveau = N.defilerA(contexte, geste.decalage - dy);
      etat.e = etat.setlist.avecElement(etat.e.element, nouveau);
      afficher();
    }
  }
});

function finGeste(evenement, annule = false) {
  doigts.delete(evenement.pointerId);
  if (evenement.pointerType === "pen") {
    clearTimeout(minuterieStylet);
    minuterieStylet = setTimeout(() => (styletActif = false), APRES_STYLET_MS);
  }
  if (pince && pince.pointeurs.includes(evenement.pointerId)) {
    finirPince(pince.pointeurs.find((cle) => cle !== evenement.pointerId));
    return;
  }
  if (attente && evenement.pointerId === attente.pointeur) {
    if (annule) attente = null;
    else finirAttente(evenement);
    return;
  }
  if (trait && evenement.pointerId === trait.pointeur) {
    if (!annule) terminerTrait();
    abandonnerTrait();
    return;
  }
  if (gommeActive && evenement.pointerId === gommeActive.pointeur) {
    finirGomme();
    return;
  }
  if (toucherDemande && evenement.pointerId === toucherDemande.pointeur) {
    const { affiche, point } = toucherDemande;
    toucherDemande = null;
    if (!annule && pointeurDessine(evenement) && L.etendue([point, pointDe(evenement)]) <= PAS_GESTE_PX) toucherAvecOutil(affiche, point);
    return;
  }
  if (evenement.pointerId !== geste.pointeur) return;
  geste.pointeur = null;
  if (geste.vue) {
    geste.vue = null;
    finirZoom();
    return;
  }
  if (annule || geste.autres) return;
  const [x, y] = pointDe(evenement);
  const dx = x - geste.x;
  const dy = y - geste.y;
  const duree = performance.now() - geste.t;
  if (!geste.glisse && duree < 600) {
    toucher([x, y]);
    return;
  }
  if (prefs.mode === "defilement" && Math.abs(dy) >= Math.abs(dx)) {
    memoriserLecture();
    return;
  }
  if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
    if (dx < 0) suivante();
    else precedente();
  }
}

document.addEventListener("pointerup", (evenement) => finGeste(evenement));
document.addEventListener("pointercancel", (evenement) => finGeste(evenement, true));
// Safari : jamais de zoom de la page web (menu, palette…), ni de loupe ; c'est la partition qui s'agrandit.
for (const nom of ["gesturestart", "gesturechange"]) document.addEventListener(nom, (evenement) => evenement.preventDefault(), { passive: false });
// Ordinateur : pareil pour Ctrl + molette (et le pincement du pavé tactile, qui arrive sous cette forme).
document.addEventListener("wheel", (evenement) => evenement.ctrlKey && evenement.preventDefault(), { passive: false });

/** Un toucher bref : menu (bande du haut), lien de saut, puis zones « précédente » et « suivante ». */
function toucher(point) {
  const [x, y] = point;
  const [largeur, hauteur] = etat.ecran;
  if (y < Math.min(70, hauteur * 0.1)) {
    basculerBarre();
    return;
  }
  if (!$("barre").hidden) {
    basculerBarre(false);
    return;
  }
  const affiche = affichePour(point);
  if (affiche) {
    for (const annotation of affiche.info.annotations.values()) {
      if (annotation.type !== "lien" || annotation.page !== affiche.morceau.page) continue;
      if (!prefs.autres && annotation.utilisateur !== moi) continue;
      if (touche(annotation, point, ...reperesDe(affiche), 4)) {
        const d = annotation.donnees;
        commande({ type: "lien", depuis: affiche.morceau.position, cible_page: Number(d.cible_page), cible_y: d.cible_y ?? null });
        return;
      }
    }
  }
  if (x < largeur * 0.33) precedente();
  else suivante();
}

scene.addEventListener(
  "wheel",
  (evenement) => {
    evenement.preventDefault();
    if (evenement.ctrlKey || Z.agrandi(etat.zoom)) {
      molette(evenement);
      return;
    }
    if (prefs.mode === "defilement") {
      defilerDe(evenement.deltaMode === 1 ? evenement.deltaY * 30 : evenement.deltaY);
      return;
    }
    if (Math.abs(evenement.deltaY) < 30 || antiRebond("molette")) return;
    if (evenement.deltaY > 0) suivante();
    else precedente();
  },
  { passive: false },
);

/** Ctrl + molette agrandit autour de la souris ; page agrandie, la molette seule la déplace. */
function molette(evenement) {
  const papier = papierDe(etat.e);
  if (!papier || trait || gommeActive || pince || geste.vue) return;
  fermerSaisieTexte();
  const pixels = evenement.deltaMode === 1 ? 30 : 1;
  const vue = vueActuelle();
  clearTimeout(minuterieMolette);
  minuterieMolette = setTimeout(() => {
    minuterieMolette = null;
    finirZoom();
  }, FIN_MOLETTE_MS);
  if (evenement.ctrlKey) viser(Z.agrandirVers(vue, vue.z * Z.facteurMolette(evenement.deltaY * pixels), pointDe(evenement), papier, etat.ecran));
  else viser(Z.deplacer(vue, -evenement.deltaX * pixels, -evenement.deltaY * pixels, papier, etat.ecran));
}

// --- Outils qui tracent ----------------------------------------------------------------------

/**
 * Un outil commence à glisser sur une page. « sorte » : « encre » (stylo, surligneur), « lasso »,
 * « deplacement » (parti du cadre de la sélection) ou « rectangle » (lien). points : [[u, v, pression]] dans
 * la page, ecran : [[x, y]]. Le style est pris au départ : changer d'outil n'y change plus rien.
 */
function commencerTrait(pointeur, genre, affiche, point, t = 0) {
  const { geste: forme, type } = OUTILS[etat.outil];
  const sorte = forme === "lasso" && dansLeCadre(affiche, point) ? "deplacement" : forme;
  const style = sorte === "encre" ? styleEncre(etat.outil, prefs.outils) : null;
  trait = { pointeur, genre, t, sorte, type, style, ...affiche, points: [], ecran: [] };
}

function ajouterPointTrait(evenement) {
  ajouterPoint(pointDe(evenement), evenement.pointerType === "pen" && evenement.pressure > 0 ? evenement.pressure : 1.0);
  dessinerEncre();
}

function ajouterPoint(point, pression) {
  const [morceau, rotation] = reperesDe(trait);
  const [u, v] = G.ecranVersRepere(point, morceau, rotation);
  // Un surligneur a la même largeur partout, quelle que soit la pression (comme dans l'appli).
  trait.points.push([Math.min(1, Math.max(0, u)), Math.min(1, Math.max(0, v)), trait.type === "surligneur" ? 1.0 : pression]);
  trait.ecran.push(point);
}

function dessinerEncre() {
  const contexte = calqueVide(calqueEncre);
  if (!trait || !trait.points.length) return;
  const { sorte, type, style, points, ecran } = trait;
  if (sorte === "encre") dessinerAnnotation(contexte, { type, donnees: { points, ...style } }, ...reperesDe(trait));
  else if (sorte === "lasso") dessinerPointilles(contexte, ecran);
  else if (sorte === "rectangle") dessinerPointilles(contexte, coinsDe([...ecran[0], ...ecran[ecran.length - 1]]));
  else dessinerBientot();
}

/** Oublie le trait en cours sans l'enregistrer (tache de la paume posée avant le stylet, pincement). */
function abandonnerTrait() {
  const deplacement = trait && trait.sorte === "deplacement";
  trait = null;
  calqueVide(calqueEncre);
  if (deplacement) dessinerAnnotations();
}

/** Un trait resté ouvert (relâcher perdu, outil refermé) : l'encre est gardée, le reste s'oublie. */
function cloreTrait() {
  if (trait && trait.sorte === "encre") terminerTrait();
  abandonnerTrait();
}

function terminerTrait() {
  if (!trait || !trait.points.length) return;
  const { sorte, type, style, points, ecran, morceau, info } = trait;
  if (sorte === "encre") {
    // Page agrandie, le trait est simplifié d'autant moins : il reste sous le doigt.
    creerAnnotation(info, morceau.page, type, { points: arrondirPoints(simplifier(points, TOLERANCE_TRAIT / etat.zoom.z)), ...style });
  } else if (L.etendue(ecran) <= PAS_GESTE_PX) toucherAvecOutil(trait, ecran[0]);
  else if (sorte === "lasso") finirLasso();
  else if (sorte === "rectangle") finirRectangle();
  else if (selection) modifier(info, selectionDeplacee());
}

/** Un toucher bref avec un outil qui n'écrit pas en glissant. */
function toucherAvecOutil(affiche, point) {
  if (!modifiable(affiche.info)) return;
  if (etat.outil === "texte") ouvrirSaisieTexte(affiche, point);
  else if (etat.outil === "symbole") poserSymbole(affiche, point);
  else if (etat.outil === "lien") toucherLien(affiche, point);
  else if (etat.outil === "selection" && !dansLeCadre(affiche, point)) effacerSelection();
}

// --- Écrire les annotations : les miennes seulement, et chaque geste se défait ----------------

const historique = new Historique();
let partieHistorique = null; // la partie (info) dont l'historique garde les gestes

function maintenantIso() {
  return new Date().toISOString();
}

/** Faux (avec un message) pour une partition reçue : on la lit, sans rien y écrire. */
function modifiable(info) {
  if (!info || !info.recue) return true;
  annoncer("Partition reçue, pas encore rangée : lecture seule. Rangez-la depuis la page Import pour l'annoter.", 6000, { duMorceau: true });
  return false;
}

/**
 * Toutes les écritures d'annotations passent ici : montrées tout de suite, puis rangées dans la file
 * d'envoi. Une annotation d'un autre compte n'est jamais touchée, ni une annotation qui n'existe plus (faux).
 */
function ecrivain(info) {
  const ecrire = (changement) => {
    M.appliquerChangement(info.annotations, changement, moi);
    ajouterChangement(changement, info.uuid);
  };
  const commun = () => ({ id_changement: nouvelUuid(), quand: maintenantIso() });
  const siMienne = (uuid, action) => {
    const annotation = info.annotations.get(uuid);
    if (!annotation || annotation.utilisateur !== moi) return false;
    action(annotation);
    return true;
  };
  return {
    creer(copie) {
      const uuid = nouvelUuid();
      ecrire(M.changementCreation({ uuid, moi, partie: info.uuid, copie, ...commun() }));
      return uuid;
    },
    supprimer: (uuid) => siMienne(uuid, (annotation) => ecrire(M.changementSuppression({ annotation, ...commun() }))),
    remplacer: (uuid, donnees) => siMienne(uuid, (annotation) => ecrire(M.changementModification({ annotation, donnees, ...commun() }))),
  };
}

/** Fin d'un geste : il se voit, et il pourra être annulé. */
function noter(info, operations) {
  dessinerAnnotations();
  if (!operations.length) return;
  if (partieHistorique !== info) historique.vider();
  partieHistorique = info;
  historique.noter(operations);
  majOutils();
}

function creerAnnotation(info, page, type, donnees) {
  if (!modifiable(info)) return;
  const copie = { page, type, donnees };
  noter(info, [{ sorte: "creation", uuid: ecrivain(info).creer(copie), copie }]);
}

/** Supprime ces annotations et renvoie de quoi le défaire (une gomme en rassemble plusieurs). */
function supprimer(info, annotations) {
  const plume = ecrivain(info);
  return annotations
    .filter(({ uuid }) => plume.supprimer(uuid))
    .map(({ uuid, page, type, donnees }) => ({ sorte: "suppression", uuid, copie: { page, type, donnees } }));
}

/** nouvelles : Map uuid -> nouveau dessin ; en un seul geste. */
function modifier(info, nouvelles) {
  const plume = ecrivain(info);
  const operations = [];
  for (const [uuid, apres] of nouvelles) {
    const avant = info.annotations.get(uuid)?.donnees;
    if (JSON.stringify(avant) !== JSON.stringify(apres) && plume.remplacer(uuid, apres)) operations.push({ sorte: "modification", uuid, avant, apres });
  }
  noter(info, operations);
}

/** Annuler ou rétablir le dernier geste fait ici, sur la partie affichée. */
function defaire(sens) {
  if (etat.horsLigne || trait || gommeActive) return;
  fermerSaisieTexte(); // son texte devient le dernier geste
  fermerFormulaire();
  effacerSelection();
  if (!partieHistorique) return;
  const info = partieHistorique;
  const action = sens === "annuler" ? historique.annuler(ecrivain(info)) : historique.retablir(ecrivain(info));
  dessinerAnnotations();
  majOutils();
  if (!action) return;
  // Le geste défait est sur une autre page : rien ne bouge à l'écran, on dit où.
  const page = action[0].copie?.page ?? info.annotations.get(historique.courant(action[0].uuid))?.page;
  if (page === undefined || etat.affiches.some((a) => a.info === info && a.morceau.page === page)) return;
  annoncer(`${sens === "annuler" ? "Annulé" : "Rétabli"} sur la page ${page + 1}.`, 3500, { duMorceau: true });
}

/**
 * Page ou partie quittée : ce qu'on y faisait (sélection, lien) s'oublie ; autre partie : l'historique aussi.
 * La page peut tourner sous le doigt ou le stylet (pédale) : un trait se termine sur la sienne ; un passage
 * de gomme continue sur les pages de la même partie, jamais dans une autre.
 */
function oublierAilleurs() {
  const visible = ({ info, page }) => etat.affiches.some((a) => a.info === info && a.morceau.page === page);
  if (trait && !visible({ info: trait.info, page: trait.morceau.page })) cloreTrait(); // encre gardée, lasso ou rectangle oublié
  if (gommeActive && gommeActive.info !== infoDe(morceauCourant())) finirGomme();
  if (partieHistorique && partieHistorique !== infoDe(morceauCourant())) {
    partieHistorique = null;
    historique.vider();
    majOutils();
  }
  if (selection && !visible(selection)) effacerSelection();
  if (formulaire && !visible(formulaire)) fermerFormulaire();
}

/** Mes annotations et celles de l'autre compte sur une page, dans l'ordre où elles sont dessinées. */
function annotationsDePage(info, page) {
  const dePage = Array.from(info.annotations.values()).filter((annotation) => annotation.page === page);
  return ordreDeDessin(dePage, moi, prefs.autres).map(({ annotation }) => annotation);
}

/** Seules les miennes se modifient (§8.4) : on le dit, sans fenêtre (WL-04). */
function direAutreCompte(annotation, action) {
  const nom = config.comptes[annotation.utilisateur]?.nom || "l'autre compte";
  annoncer(`Cette annotation est celle de ${nom} : vous ne pouvez ${action} que les vôtres.`, 3500, { duMorceau: true });
}

/** L'annotation de ce type sous le doigt, ou undefined : la dernière dessinée, donc une des miennes s'il y en a. */
function annotationTouchee(affiche, point, type) {
  return annotationsDePage(affiche.info, affiche.morceau.page)
    .filter((annotation) => annotation.type === type && touche(annotation, point, ...reperesDe(affiche), RAYON_TOUCHER_PX))
    .pop();
}

// --- Gomme -----------------------------------------------------------------------------------

/** Tout ce qu'un même passage efface se défait d'un coup. */
function commencerGomme(pointeur, genre, info) {
  gommeActive = { pointeur, genre, info, dernier: null, operations: [], annonce: false };
}

/** La gomme efface aussi entre deux mouvements du doigt : un geste rapide ne saute rien. */
function gommer(point) {
  const depart = gommeActive.dernier || point;
  gommeActive.dernier = point;
  const pas = Math.ceil(Math.hypot(point[0] - depart[0], point[1] - depart[1]) / RAYON_GOMME_PX) || 1;
  for (let i = 1; i <= pas; i += 1) gommerSous([0, 1].map((axe) => depart[axe] + ((point[axe] - depart[axe]) * i) / pas));
  const contexte = calqueVide(calqueEncre);
  contexte.strokeStyle = "rgb(31, 58, 95)";
  contexte.lineWidth = 1.5;
  contexte.beginPath();
  contexte.arc(...point, RAYON_GOMME_PX, 0, Math.PI * 2);
  contexte.stroke();
}

function gommerSous(point) {
  const affiche = affichePour(point);
  if (!affiche) return;
  const { morceau, info } = affiche;
  const touchees = annotationsDePage(info, morceau.page).filter((a) => touche(a, point, ...reperesDe(affiche), RAYON_GOMME_PX));
  const autre = touchees.find((a) => a.utilisateur !== moi);
  if (autre && !gommeActive.annonce) {
    gommeActive.annonce = true; // une fois par passage
    direAutreCompte(autre, "gommer");
  }
  const effacees = supprimer(info, touchees);
  if (!effacees.length) return;
  gommeActive.operations.push(...effacees);
  dessinerAnnotations();
}

function finirGomme() {
  if (!gommeActive) return;
  const { info, operations } = gommeActive;
  gommeActive = null;
  calqueVide(calqueEncre);
  noter(info, operations);
}

// --- Sélection -------------------------------------------------------------------------------

let selection = null; // {info, page, uuids} : mes annotations entourées, sur une page

function selectionnees() {
  return selection ? selection.uuids.map((uuid) => selection.info.annotations.get(uuid)).filter(Boolean) : [];
}

/** Le cadre de la sélection dans ce morceau d'écran ; deplacees : Map uuid -> dessin pendant un déplacement. */
function cadreSelection(affiche, deplacees = null) {
  if (!selection || selection.info !== affiche.info || selection.page !== affiche.morceau.page) return null;
  const annotations = selectionnees().map((a) => ({ ...a, donnees: deplacees?.get(a.uuid) ?? a.donnees }));
  const boite = L.emprise(annotations, ...reperesDe(affiche));
  return boite && L.cadreAutour(boite, MARGE_CADRE_PX, CIBLE_PX);
}

function dansLeCadre(affiche, point) {
  const cadre = cadreSelection(affiche);
  return Boolean(cadre) && G.dansBoite(point, cadre);
}

/** Les nouveaux dessins de la sélection, déplacée du chemin fait par le doigt. */
function selectionDeplacee() {
  const { ecran } = trait;
  const [[x, y], [u, v]] = [ecran[0], ecran[ecran.length - 1]];
  return L.deplacer(selectionnees(), u - x, v - y, ...reperesDe(trait));
}

function finirLasso() {
  const { info, morceau, ecran } = trait;
  const entourees = L.entourees(annotationsDePage(info, morceau.page), ecran, ...reperesDe(trait));
  const uuids = entourees.filter((a) => a.utilisateur === moi).map((a) => a.uuid);
  selection = uuids.length ? { info, page: morceau.page, uuids } : null;
  if (!uuids.length && entourees.length) direAutreCompte(entourees[0], "déplacer ou supprimer");
  dessinerAnnotations();
  majReglages();
}

function effacerSelection() {
  if (!selection) return;
  selection = null;
  dessinerAnnotations();
  majReglages();
}

function supprimerSelection() {
  if (!selection || trait) return;
  const { info } = selection;
  noter(info, supprimer(info, selectionnees()));
  effacerSelection();
}

// --- Symboles et liens de saut ----------------------------------------------------------------

function poserSymbole({ info, morceau }, point) {
  const [, rotation] = reperesDe({ info, morceau });
  const [x, y] = L.pointDePage(point, morceau, rotation);
  const { symbole: nom, mesure, couleur } = prefs.outils.symbole;
  creerAnnotation(info, morceau.page, "symbole", { x, y, symbole: nom, taille: mesure, couleur });
}

let formulaire = null; // lien ouvert dans la palette : {info, page, uuid (null : nouveau), rectangle, lien}

function finirRectangle() {
  const { info, morceau, ecran } = trait;
  const [a, b] = [ecran[0], ecran[ecran.length - 1]];
  if (Math.abs(b[0] - a[0]) <= LIEN_MIN_PX[0] || Math.abs(b[1] - a[1]) <= LIEN_MIN_PX[1]) {
    annoncer("Rectangle trop petit pour être touché au doigt : tracez-le plus grand.");
    return;
  }
  const [, rotation] = reperesDe(trait);
  const rectangle = L.rectangleDePage(a, b, morceau, rotation);
  if (!rectangle.largeur || !rectangle.hauteur) return;
  // Par défaut : retour au début (D.S., reprise) ; depuis la première page, la suivante (comme dans l'appli).
  const cible = morceau.page > 0 ? 0 : Math.min(1, info.tailles.length - 1);
  ouvrirFormulaire({ info, page: morceau.page, uuid: null, rectangle, lien: { cible_page: cible, cible_y: 0, libelle: "" } });
}

/** Un toucher sur un de mes liens : le modifier ou le supprimer. */
function toucherLien(affiche, point) {
  const lien = annotationTouchee(affiche, point, "lien");
  if (!lien) return;
  if (lien.utilisateur !== moi) {
    direAutreCompte(lien, "modifier");
    return;
  }
  const { x, y, largeur, hauteur, cible_page, cible_y = null, libelle = "" } = lien.donnees;
  const rectangle = { x, y, largeur, hauteur };
  ouvrirFormulaire({ info: affiche.info, page: lien.page, uuid: lien.uuid, rectangle, lien: { cible_page: Number(cible_page) || 0, cible_y, libelle } });
}

function ouvrirFormulaire(ouvert) {
  effacerAnnonce(); // « Rectangle trop petit… » : celui-ci va bien
  formulaire = ouvert;
  majReglages();
  dessinerAnnotations();
}

function fermerFormulaire() {
  if (!formulaire) return;
  formulaire = null;
  majReglages();
  dessinerAnnotations();
}

function validerLien(valeurs) {
  const { info, page, uuid, rectangle } = formulaire;
  fermerFormulaire();
  if (uuid === null) creerAnnotation(info, page, "lien", { ...rectangle, ...valeurs });
  else modifier(info, new Map([[uuid, { ...info.annotations.get(uuid)?.donnees, ...valeurs }]]));
}

function supprimerLien() {
  const { info, uuid } = formulaire;
  fermerFormulaire();
  const lien = info.annotations.get(uuid);
  if (lien) noter(info, supprimer(info, [lien]));
}

// --- Texte -----------------------------------------------------------------------------------

let texteOuvert = null; // uuid du texte en cours de modification : la saisie prend sa place

/** Un de mes textes à modifier ; ailleurs, même sur celui de l'autre compte, un nouveau, sa première ligne centrée sur le toucher. */
function ouvrirSaisieTexte(affiche, point) {
  fermerSaisieTexte();
  const { info, morceau } = affiche;
  const [, rotation, taille] = reperesDe(affiche);
  const vise = annotationTouchee(affiche, point, "texte");
  const existant = vise?.utilisateur === moi ? vise : null;
  const { mesure, couleur } = prefs.outils.texte;
  let depart = existant?.donnees;
  if (!depart) {
    const demiLigne = G.tailleAnnotation(mesure, taille[0], morceau.echelle) / 2;
    const [x, y] = L.pointDePage([point[0], point[1] - demiLigne], morceau, rotation);
    depart = { x, y, texte: "", taille: mesure, couleur };
  }
  const hauteur = G.tailleAnnotation(depart.taille, taille[0], morceau.echelle);
  const [gauche, haut] = G.repereVersEcran([depart.x, depart.y], morceau, rotation);
  const zone = document.createElement("textarea");
  zone.className = "saisie-texte";
  zone.setAttribute("aria-label", "Texte de l'annotation");
  zone.placeholder = "Texte…";
  zone.value = depart.texte;
  Object.assign(zone.style, {
    left: `${gauche}px`,
    top: `${haut}px`,
    fontSize: `${hauteur / HAUTEUR_LIGNE}px`,
    lineHeight: `${hauteur}px`,
    color: depart.couleur,
  });
  const ajuster = () => {
    const lignes = zone.value.split("\n");
    zone.rows = lignes.length;
    zone.style.width = `${Math.max(...lignes.map((ligne) => largeurLigne(ligne, hauteur))) + 2 * hauteur}px`;
  };
  ajuster();
  zone.addEventListener("input", ajuster);
  // Un seul point de sortie, qui ne sert qu'une fois : retirer la zone qui a le focus déclenche
  // « blur » pendant le remove() (Chromium, WebKit), qui ne doit ni enregistrer ni la retirer à nouveau.
  let finie = false;
  const terminer = (garder) => {
    if (finie) return;
    finie = true;
    texteOuvert = null;
    const texte = garder ? zone.value.replace(/\s+$/u, "") : depart.texte;
    if (zone.isConnected) zone.remove();
    if (!existant) {
      if (texte.trim()) creerAnnotation(info, morceau.page, "texte", { ...depart, texte });
    } else if (texte.trim()) modifier(info, new Map([[existant.uuid, { ...info.annotations.get(existant.uuid)?.donnees, texte }]]));
    else noter(info, supprimer(info, [existant])); // un texte vidé est supprimé
  };
  zone.terminer = terminer;
  zone.addEventListener("keydown", (evenement) => {
    evenement.stopPropagation();
    if (evenement.key === "Enter" && !evenement.shiftKey) {
      evenement.preventDefault();
      terminer(true); // Entrée : enregistrer
    } else if (evenement.key === "Escape") {
      evenement.preventDefault();
      terminer(false); // Échap : abandonner la saisie
    }
  });
  zone.addEventListener("blur", () => terminer(true)); // toucher ailleurs : enregistrer
  scene.appendChild(zone);
  texteOuvert = existant ? existant.uuid : null;
  if (existant) dessinerAnnotations();
  setTimeout(() => zone.focus(), 0);
}

/** Ferme la saisie ouverte en gardant son texte (toucher ailleurs, autre outil, « Terminer »). */
function fermerSaisieTexte() {
  for (const zone of scene.querySelectorAll(".saisie-texte")) {
    if (zone.terminer) zone.terminer(true);
    else zone.remove();
  }
}

// ---------------------------------------------------------------------------------------------
// Réglages de la partie : rotation et coupure de la demi-page (enregistrés sur le serveur, §5.3)
// ---------------------------------------------------------------------------------------------

function modifierPage(info, page, valeurs) {
  if (!modifiable(info)) {
    reconstruire(); // la coupure déplacée revient à sa place
    return;
  }
  if (info.corbeille) {
    annoncer("Cette partie a été mise à la corbeille : restaurez-la depuis la corbeille du site pour changer ses réglages.", 6000, { duMorceau: true });
    majCoupure();
    return;
  }
  const base = {};
  const serveurPage = info.serveur.pages[page] || {};
  for (const cle of Object.keys(valeurs)) base[cle] = serveurPage[cle] ?? (cle === "rotation" ? 0 : null);
  appliquerPagesLocales(info, { [page]: valeurs });
  ajouterChangement(
    {
      type: "partie",
      uuid: info.uuid,
      id_changement: nouvelUuid(),
      supprime: false,
      base_revision: info.serveur.revision,
      modifie_le: maintenantIso(),
      donnees: { pages: { [String(page)]: valeurs } },
      base: { pages: { [String(page)]: base } },
    },
    info.uuid,
  );
  reconstruire();
}

function tournerPage() {
  if (etat.horsLigne) {
    annoncer("Hors ligne : lecture seule");
    return;
  }
  const actuel = etat.affiches.find((a) => a.morceau.position === etat.e.position) || etat.affiches[0];
  if (!actuel) return;
  const { info, morceau } = actuel;
  etat.zoom = Z.AUCUN;
  const rotation = ((reglagesPage(info, morceau.page).rotation ?? 0) + 90) % 360;
  modifierPage(info, morceau.page, { rotation });
}

function majCoupure() {
  const poignee = $("coupure");
  // Agrandie, la ligne reste à sa place dans la page ; elle ne se déplace qu'en page entière (lecteur.css).
  const y = etat.separation === null ? null : etat.zoom.z * etat.separation + etat.zoom.y;
  if (y === null || etat.outil || y < 0 || y > etat.ecran[1]) {
    poignee.hidden = true;
    return;
  }
  poignee.hidden = false;
  poignee.style.top = `${y}px`;
}

let coupureGlissee = null;

$("coupure").addEventListener("pointerdown", (evenement) => {
  evenement.stopPropagation();
  evenement.preventDefault();
  if (pince) return; // un autre doigt vient de se poser sur la page : à deux, ils l'agrandissent
  if (etat.horsLigne) {
    annoncer("Hors ligne : lecture seule");
    return;
  }
  coupureGlissee = { pointeur: evenement.pointerId, y: etat.separation };
  capturer($("coupure"), evenement.pointerId);
  $("coupure").classList.add("active");
});

$("coupure").addEventListener("pointermove", (evenement) => {
  if (!coupureGlissee || evenement.pointerId !== coupureGlissee.pointeur) return;
  const [, y] = pointDe(evenement);
  coupureGlissee.y = y;
  $("coupure").style.top = `${y}px`;
});

/** Le doigt posé sur la ligne agrandit la page avec un autre : elle revient à sa place. */
function lacherCoupure() {
  if (!coupureGlissee) return;
  coupureGlissee = null;
  $("coupure").classList.remove("active");
  majCoupure();
}

function finCoupure(evenement) {
  if (!coupureGlissee || evenement.pointerId !== coupureGlissee.pointeur) return;
  const y = coupureGlissee.y;
  coupureGlissee = null;
  $("coupure").classList.remove("active");
  const bas = etat.affiches.find((a) => a.morceau.place === "bas");
  if (!bas) return;
  const placement = bas.morceau.placement;
  const [, y0, , y1] = placement.boite_lecture;
  const coupure = Math.min(Math.max(y0 + (y - placement.y) / placement.page_hauteur, y0), y1);
  modifierPage(bas.info, bas.morceau.page, { coupure: Math.round(coupure * 1e4) / 1e4 });
}

$("coupure").addEventListener("pointerup", finCoupure);
$("coupure").addEventListener("pointercancel", finCoupure);

// ---------------------------------------------------------------------------------------------
// Position de lecture (L11) : mémorisée sur le serveur, seulement en lecture d'une partie
// ---------------------------------------------------------------------------------------------

let minuterieLecture = null;

function memoriserLecture() {
  if (config.mode !== "partie" || !etat.lecture || !moi) return;
  clearTimeout(minuterieLecture);
  minuterieLecture = setTimeout(enregistrerLecture, DELAI_LECTURE_MS);
}

function enregistrerLecture() {
  clearTimeout(minuterieLecture);
  if (config.mode !== "partie" || !etat.lecture || !etat.e || etat.e.position === null || !moi) return;
  const lecture = etat.lecture;
  const position = etat.e.position;
  if (position === lecture.envoyee) return;
  lecture.envoyee = position;
  const changement = {
    type: "lecture",
    uuid: lecture.uuid,
    id_changement: nouvelUuid(),
    supprime: false,
    modifie_le: maintenantIso(),
  };
  if (!lecture.existe) {
    changement.base_revision = null;
    changement.donnees = { utilisateur: moi, partie: config.partie.uuid, derniere_position: position, minutage: lecture.minutage ?? null };
    lecture.existe = true;
  } else {
    changement.base_revision = lecture.revision;
    changement.donnees = { derniere_position: position };
    changement.base = { derniere_position: lecture.serveur };
  }
  return ajouterChangement(changement, config.partie.uuid);
}

// ---------------------------------------------------------------------------------------------
// Fermer : rien ne doit rester en attente sans que la personne le sache (§8.4)
// ---------------------------------------------------------------------------------------------

/** Les modifications en attente qui comptent pour la personne (la position de lecture ne compte pas). */
async function modificationsEnAttente() {
  if (!moi) return 0;
  return (await file.lister(moi)).filter((e) => e.changement.type !== "lecture").length;
}

function texteFermeture(n) {
  const un = n === 1;
  const debut = un
    ? "1 modification n'est pas encore enregistrée sur le serveur"
    : `${n} modifications ne sont pas encore enregistrées sur le serveur`;
  if (file.memoire) {
    return `${debut}. Ce navigateur ne peut pas ${un ? "la" : "les"} garder (navigation privée) : ${
      un ? "elle sera perdue" : "elles seront perdues"
    } si vous fermez le lecteur maintenant.`;
  }
  const raison = etat.session === "ok" ? ", qui ne répond pas pour l'instant" : " : votre session a expiré";
  const suite = etat.session === "ok" ? "dès qu'il répondra" : "dès que vous vous serez reconnecté";
  return `${debut}${raison}. ${un ? "Elle reste gardée" : "Elles restent gardées"} dans ce navigateur et ${
    un ? "partira" : "partiront"
  } ${suite}, depuis n'importe quelle page de Partitions.`;
}

let fermetureConfirmee = false;

async function fermerLecteur(evenement) {
  evenement.preventDefault();
  const adresse = evenement.currentTarget.href;
  annoncer("Enregistrement des modifications…", 10000);
  try {
    await enregistrerLecture();
    // Un dernier envoi (au plus 8 s : un serveur qui ne répond pas ne bloque pas la fermeture).
    await Promise.race([envoyer(), new Promise((resoudre) => setTimeout(resoudre, 8000))]);
  } catch (erreur) {
    console.error("Envoi avant la fermeture impossible", erreur);
  }
  $("annonce").hidden = true;
  const restantes = await modificationsEnAttente();
  if (!restantes) {
    fermetureConfirmee = true;
    location.href = adresse;
    return;
  }
  const dialogue = $("confirmation-fermer");
  $("confirmation-fermer-texte").textContent = texteFermeture(restantes);
  dialogue.returnValue = "";
  dialogue.addEventListener(
    "close",
    () => {
      if (dialogue.returnValue !== "fermer") return;
      fermetureConfirmee = true;
      location.href = adresse;
    },
    { once: true },
  );
  dialogue.showModal();
}

// ---------------------------------------------------------------------------------------------
// Barre de menu, outils, plein écran, écran allumé
// ---------------------------------------------------------------------------------------------

function basculerBarre(ouvrir = null) {
  const barre = $("barre");
  const visible = ouvrir === null ? barre.hidden : ouvrir;
  barre.hidden = !visible;
  document.body.classList.toggle("menu-ouvert", visible);
  $("bouton-menu").setAttribute("aria-expanded", visible ? "true" : "false");
}

/** Position de la palette : choisie par la personne, sinon en bas en portrait (le haut de la page reste libre). */
function positionPalette() {
  if (prefs.palette === "haut" || prefs.palette === "bas") return prefs.palette;
  return window.matchMedia && window.matchMedia("(orientation: portrait)").matches ? "bas" : "haut";
}

/**
 * Place la palette (haut ou bas) et lui réserve sa bande d'écran : tant qu'elle est ouverte, la scène
 * s'arrête à son bord et les pages se rangent dans le reste. La palette ne cache donc jamais la
 * musique, en portrait comme en paysage, quel que soit le mode (K3). Renvoie vrai si la place des
 * pages a changé (à redessiner).
 */
function majPalette() {
  const palette = $("palette");
  const position = positionPalette();
  palette.dataset.position = position;
  $("bouton-palette-texte").textContent = position === "haut" ? "Palette en bas" : "Palette en haut";
  let [reserveHaut, reserveBas] = [0, 0];
  if (!palette.hidden) {
    const boite = palette.getBoundingClientRect();
    if (position === "haut") reserveHaut = Math.ceil(boite.bottom) + 6;
    else reserveBas = Math.ceil(window.innerHeight - boite.top) + 6;
  }
  const corps = document.body.style;
  const avant = `${corps.getPropertyValue("--reserve-palette-haut")}/${corps.getPropertyValue("--reserve-palette-bas")}`;
  corps.setProperty("--reserve-palette-haut", `${reserveHaut}px`);
  corps.setProperty("--reserve-palette-bas", `${reserveBas}px`);
  // En bas, la palette remonte le bandeau d'état, « Ensuite » et « Retour » au-dessus d'elle.
  corps.setProperty("--hauteur-palette-bas", `${!palette.hidden && position === "bas" ? palette.offsetHeight + 8 : 0}px`);
  return avant !== `${reserveHaut}px/${reserveBas}px`;
}

/** La taille de la scène a changé (fenêtre tournée, palette ouverte ou déplacée) : on refait la mise en page. */
function adapterALaScene() {
  const repere = reperer();
  const largeur = etat.ecran[0];
  if (mesurerEcran()) {
    if (etat.ecran[0] !== largeur) etat.zoom = Z.AUCUN; // appareil tourné : page entière
    reconstruire();
    if (Z.agrandi(etat.zoom)) retrouver(repere);
  }
  afficher();
}

function deplacerPalette() {
  prefs.palette = positionPalette() === "haut" ? "bas" : "haut";
  enregistrerPreferences();
  if (majPalette()) adapterALaScene();
}

function choisirOutil(outil) {
  if (outil && etat.horsLigne) {
    annoncer("Hors ligne : lecture seule");
    return;
  }
  attente = null;
  cloreTrait();
  finirGomme();
  fermerSaisieTexte();
  etat.outil = outil;
  selection = null;
  formulaire = null;
  document.body.dataset.outil = outil || "";
  $("palette").hidden = !outil;
  if (!outil) montrerOptions(false);
  if (outil) basculerBarre(false);
  majOutils();
  majReglages();
  majCoupure();
  dessinerAnnotations();
}

/** Les réglages rares de la palette (doigt, autre compte, place) : à un toucher, pas toujours à l'écran. */
function montrerOptions(visibles) {
  $("options").hidden = !visibles;
  $("bouton-options").setAttribute("aria-expanded", visibles ? "true" : "false");
  if (majPalette()) adapterALaScene();
}

/** Couleur, taille ou symbole choisi pour l'outil en cours : retenu par cet appareil, outil par outil. */
function changerChoix(choix) {
  Object.assign(prefs.outils[etat.outil], choix);
  enregistrerPreferences();
  majReglages();
}

/**
 * Ce que la palette propose maintenant : les couleurs et tailles de l'outil, la sélection, ou le lien en
 * cours. Sa hauteur peut changer : la partition se range dans le reste, jamais dessous.
 */
function majReglages() {
  const zone = $("reglages");
  const symboles = $("symboles");
  const { outil } = etat;
  const actif = [zone, symboles].some((z) => z.contains(document.activeElement)) ? document.activeElement.title : "";
  const choisi = prefs.outils[outil];
  let contenu = [];
  if (formulaire) {
    const { info, uuid, lien } = formulaire;
    const actions = { valider: validerLien, supprimer: supprimerLien, fermer: fermerFormulaire };
    contenu = formulaireLien({ existe: uuid !== null, lien, nbPages: info.tailles.length, ...actions });
  } else if (selection) {
    contenu = panneauSelection({ nombre: selection.uuids.length, supprimer: supprimerSelection, deselectionner: effacerSelection });
  } else if (outil) {
    contenu = panneauOutil({ outil, choisi, dessins: dessinsSymboles, changer: changerChoix });
  }
  zone.replaceChildren(...contenu);
  symboles.hidden = outil !== "symbole";
  symboles.replaceChildren(
    ...(symboles.hidden ? [] : panneauSymboles({ choisi: choisi.symbole, dessins: dessinsSymboles, choisir: (symbole) => changerChoix({ symbole }) })),
  );
  // Le bouton touché vient d'être refait : au clavier, il garde le focus.
  if (actif) Array.from($("palette").querySelectorAll("button")).find((b) => b.title === actif)?.focus();
  if (majPalette()) adapterALaScene();
}

function majOutils() {
  for (const bouton of document.querySelectorAll("button[data-outil]")) {
    bouton.setAttribute("aria-pressed", bouton.dataset.outil === etat.outil ? "true" : "false");
    bouton.disabled = etat.horsLigne || (bouton.dataset.outil === "symbole" && !etat.symboles.size);
  }
  $("bouton-annuler").disabled = etat.horsLigne || !historique.peutAnnuler;
  $("bouton-retablir").disabled = etat.horsLigne || !historique.peutRetablir;
  // Quand le doigt écrit, il ne tourne plus les pages : ces boutons le font, outils ouverts.
  $("palette-pages").hidden = !doigtDessine();
  const annoter = $("bouton-annoter");
  annoter.disabled = etat.horsLigne || !moi;
  annoter.title = etat.horsLigne ? "Hors ligne : lecture seule" : "Annoter";
  $("case-doigt").checked = doigtDessine();
  $("case-autres").checked = Boolean(prefs.autres);
  $("bouton-rotation").disabled = etat.horsLigne;
}

function basculerPleinEcran() {
  const racine = document.documentElement;
  const actif = document.fullscreenElement || document.webkitFullscreenElement;
  try {
    if (actif) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else (racine.requestFullscreen || racine.webkitRequestFullscreen).call(racine);
  } catch (erreur) {
    console.warn("Plein écran refusé", erreur);
  }
}

let verrouEcran = null;

/** Wake Lock possible ? Seulement en HTTPS (contexte sécurisé) : à la maison (http), non. */
function ecranGardable() {
  return window.isSecureContext !== false && "wakeLock" in navigator;
}

async function garderEcranAllume() {
  // Sans Wake Lock, le menu le dit (« conseil-veille ») et renvoie à l'aide iPad : régler le
  // verrouillage automatique de l'appareil (constat WL-07). Jamais de fenêtre surgissante.
  if (!ecranGardable() || document.visibilityState !== "visible") return;
  try {
    verrouEcran = await navigator.wakeLock.request("screen");
  } catch (_erreur) {
    verrouEcran = null;
  }
}

function initialiserInterface() {
  const choixMode = $("choix-mode");
  const choixTheme = $("choix-theme");
  for (const liste of [choixMode, choixTheme]) {
    // Choix fait à la souris ou au doigt : la liste rend le focus au document, sinon la pédale (ou
    // une flèche) changerait encore la liste au lieu de tourner la page (WL-05). Au clavier (Tab),
    // le focus reste : les flèches parcourent la liste.
    liste.addEventListener("pointerdown", () => (liste.dataset.pointeur = "1"));
    liste.addEventListener("blur", () => delete liste.dataset.pointeur);
    liste.addEventListener("change", () => {
      if (liste.dataset.pointeur) liste.blur();
    });
  }
  choixMode.value = prefs.mode === "deux_pages" ? `deux_pages:${prefs.avance === 2 ? 2 : 1}` : prefs.mode;
  choixMode.addEventListener("change", () => {
    const [mode, avance] = choixMode.value.split(":");
    prefs.mode = mode;
    if (avance) prefs.avance = Number(avance);
    enregistrerPreferences();
    etat.zoom = Z.AUCUN; // autre mise en page : page entière
    reconstruire();
  });
  choixTheme.value = prefs.theme;
  choixTheme.addEventListener("change", () => {
    prefs.theme = choixTheme.value;
    enregistrerPreferences();
    appliquerTheme();
    afficher();
  });
  $("conseil-veille").hidden = ecranGardable();
  $("bouton-menu").addEventListener("click", () => basculerBarre());
  $("bouton-fermer-barre").addEventListener("click", () => basculerBarre(false));
  $("bouton-rotation").addEventListener("click", tournerPage);
  $("bouton-reduire").addEventListener("click", () => zoomerParPalier(-1));
  $("bouton-agrandir").addEventListener("click", () => zoomerParPalier(1));
  $("pastille-zoom").addEventListener("click", pageEntiere);
  const pleinEcran = $("bouton-plein-ecran");
  if (!(document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen)) pleinEcran.hidden = true;
  pleinEcran.addEventListener("click", basculerPleinEcran);
  $("bouton-retour").addEventListener("click", () => commande({ type: "retour" }));
  $("bouton-annoter").addEventListener("click", () => choisirOutil("stylo"));
  $("bouton-terminer").addEventListener("click", () => choisirOutil(null));
  $("bouton-palette").addEventListener("click", deplacerPalette);
  for (const lien of ["lien-fermer", "special-fermer"]) $(lien).addEventListener("click", fermerLecteur);
  // Sans IndexedDB (navigation privée), fermer l'onglet perdrait la file : le navigateur le demande.
  // (Avec IndexedDB, rien n'est perdu : la file part depuis n'importe quelle page du site.)
  window.addEventListener("beforeunload", (evenement) => {
    if (!file.memoire || !etat.enAttente || fermetureConfirmee) return;
    evenement.preventDefault();
    evenement.returnValue = "";
  });
  for (const bouton of document.querySelectorAll("button[data-outil]")) {
    bouton.addEventListener("click", () => choisirOutil(bouton.dataset.outil));
  }
  $("bouton-annuler").addEventListener("click", () => defaire("annuler"));
  $("bouton-retablir").addEventListener("click", () => defaire("retablir"));
  $("palette-precedente").addEventListener("click", precedente);
  $("palette-suivante").addEventListener("click", suivante);
  $("bouton-options").addEventListener("click", () => montrerOptions($("options").hidden));
  $("case-doigt").addEventListener("change", (evenement) => {
    prefs.doigt = evenement.target.checked;
    enregistrerPreferences();
    majOutils();
    if (majPalette()) adapterALaScene();
  });
  $("case-autres").addEventListener("change", (evenement) => {
    prefs.autres = evenement.target.checked;
    enregistrerPreferences();
    dessinerAnnotations();
  });
  $("bouton-parties").addEventListener("click", ouvrirParties);
  $("special-parties").addEventListener("click", ouvrirParties);
  const sommaire = $("bouton-sommaire");
  if (config.mode === "setlist") {
    sommaire.hidden = false;
    sommaire.addEventListener("click", ouvrirSommaire);
  }
  $("bouton-precedent").addEventListener("click", (evenement) => {
    evenement.stopPropagation();
    precedente();
  });
  $("bouton-suivant").addEventListener("click", (evenement) => {
    evenement.stopPropagation();
    suivante();
  });
}

function texteDans(classe, texte) {
  const zone = document.createElement("span");
  zone.className = classe;
  zone.textContent = texte;
  return zone;
}

function ouvrirSommaire() {
  const liste = $("sommaire-liste");
  liste.replaceChildren();
  etat.setlist.morceaux.forEach((m) => {
    const element = document.createElement("li");
    const bouton = document.createElement("button");
    bouton.type = "button";
    const repere = N.repereMorceau(m);
    const complement = m.etat === "partie" ? m.libelle : m.motif;
    const morceau = document.createElement("span");
    morceau.append(m.titre);
    if (complement) morceau.append(" ", texteDans("sommaire-complement", `– ${complement}`));
    bouton.append(texteDans("sommaire-numero", repere ? `${repere} ` : ""), morceau);
    if (m.cle === etat.e.element) bouton.setAttribute("aria-current", "true");
    bouton.addEventListener("click", () => {
      $("sommaire").close();
      basculerBarre(false);
      commande({ type: "aller_a", element: m.cle });
    });
    element.appendChild(bouton);
    liste.appendChild(element);
  });
  $("sommaire").showModal();
}

// ---------------------------------------------------------------------------------------------
// Autres parties de l'œuvre (CDC L10) : Trompette 2 ↔ Grille ↔ Paroles en un geste
// ---------------------------------------------------------------------------------------------

/** {oeuvre, titre, liste, actuelle} pour le morceau affiché, ou null (pause, texte, partition reçue). */
function selecteurCourant() {
  if (config.mode === "partie") {
    return { oeuvre: config.partie.oeuvre, titre: config.partie.titre, liste: config.autres || [], actuelle: config.partie.uuid };
  }
  const m = morceauCourant();
  if (!m || m.type !== "oeuvre") return null;
  const element = config.setlist.elements.find((e) => e.cle === m.cle);
  const liste = element ? (config.preparation.autres || {})[element.oeuvre] : null;
  return liste ? { oeuvre: element.oeuvre, titre: m.titre, liste, actuelle: m.partie } : null;
}

function majSelecteur() {
  const s = selecteurCourant();
  $("bouton-parties").hidden = !s || !S.aDesAutresParties(s.liste, s.actuelle);
}

function ouvrirParties() {
  const s = selecteurCourant();
  if (!s) return;
  $("parties-oeuvre").textContent = s.titre || "";
  const zone = $("parties-liste");
  zone.replaceChildren();
  for (const groupe of S.groupesSelecteur(s.liste, s.actuelle)) {
    const titre = document.createElement("h3");
    titre.textContent = groupe.titre;
    const liste = document.createElement("ul");
    for (const p of groupe.parties) {
      const element = document.createElement("li");
      const bouton = document.createElement("button");
      bouton.type = "button";
      bouton.textContent = p.libelle;
      if (p.actuelle) bouton.setAttribute("aria-current", "true");
      bouton.addEventListener("click", () => {
        $("parties").close();
        basculerBarre(false);
        choisirPartie(s.oeuvre, p.uuid);
      });
      element.appendChild(bouton);
      liste.appendChild(element);
    }
    zone.append(titre, liste);
  }
  $("parties").showModal();
}

/**
 * Affiche une autre partie de l'œuvre : hors setlist, on ouvre sa page (elle a sa propre position
 * de lecture) ; dans une setlist, elle remplace ma partie pour ce morceau, le temps de la page
 * (rien n'est enregistré : « ma partie » se change sur la fiche du morceau).
 */
async function choisirPartie(oeuvre, uuid) {
  if (config.mode === "partie") {
    if (uuid === config.partie.uuid) return;
    enregistrerLecture();
    window.location.assign(config.adresses.partie.replace("__UUID__", uuid));
    return;
  }
  const preparation = S.avecAutrePartie(config.preparation, oeuvre, uuid);
  if (!preparation || !etat.e) return;
  const cle = etat.e.element;
  if (!etat.parties.has(uuid)) {
    const info = nouvelleInfo(preparation.parties[uuid]);
    etat.parties.set(uuid, info);
    if (info.disponible) {
      $("attente").hidden = false;
      await lireTailles(info, preparation);
    }
  }
  config.preparation = preparation;
  etat.morceaux = morceauxSetlist(preparation);
  etat.setlist = null;
  reconstruire();
  etat.e = etat.setlist.ouvrir(cle);
  afficherMaintenant();
  annoncer(`${preparation.parties[uuid].libelle} : affichée pour ce morceau.`, 3500, { duMorceau: true });
}

// ---------------------------------------------------------------------------------------------
// Démarrage
// ---------------------------------------------------------------------------------------------

async function demarrer() {
  appliquerTheme();
  mesurerEcran();
  initialiserInterface();
  majPalette();
  majBandeauEtat();
  await file.ouvrir();
  await compterEnAttente();
  chargerRessources();
  try {
    if (config.mode === "setlist") await preparerSetlist();
    else await preparerPartie();
  } catch (erreur) {
    console.error(erreur);
    montrerAvis("Le lecteur n'a pas pu démarrer", "Rechargez la page. Si cela recommence, fermez, puis rouvrez la partition.");
    return;
  }
  afficherMaintenant();
  envoyer();
  garderEcranAllume();

  let minuterieTaille = null;
  window.addEventListener("resize", () => {
    clearTimeout(minuterieTaille);
    minuterieTaille = setTimeout(() => {
      majPalette(); // portrait ↔ paysage
      adapterALaScene();
    }, 120);
  });
  window.addEventListener("online", () => {
    passerHorsLigne(false);
    envoyer();
    sonder();
  });
  window.addEventListener("offline", () => passerHorsLigne(true));
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      garderEcranAllume();
      const info = infoDe(morceauCourant());
      if (info) chargerAnnotations(info, true);
      envoyer();
    } else {
      enregistrerLecture();
    }
  });
  window.addEventListener("pagehide", enregistrerLecture);
}

// Pour les tests de bout en bout (Playwright) et le débogage.
window.lecteurPartitions = {
  etat,
  prefs,
  commande,
  envoyer,
  file,
  config,
  enAttente: async () => (moi ? (await file.lister(moi)).length : 0),
  placerBandeauEtat,
};

demarrer();
