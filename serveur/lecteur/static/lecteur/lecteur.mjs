/*
 * Lecteur web (cahier des charges W5, architecture §8.4) : lecture en ligne sur iPad ou ordinateur.
 *
 * Ce fichier assemble les modules :
 * - geometrie.mjs, navigation.mjs, ordre_lecture.mjs : les règles d'affichage et de navigation,
 *   traduites de bibliotheque/*.py et vérifiées par les mêmes cas que Python et Kotlin (contrats/) ;
 * - rendu.mjs : pdf.js et les thèmes ; annotations.mjs : dessin et toucher des annotations ;
 * - file_envoi.mjs : la file IndexedDB des modifications pas encore acquittées par le serveur ;
 * - selecteur.mjs : le menu « Autres parties » et les partitions reçues (lecture seule).
 *
 * Une partie s'affiche comme une setlist d'un seul morceau : un seul chemin pour les deux pages.
 * Commandes : clavier et pédale (flèches, Page précédente/suivante, espace), zones tactiles
 * (tiers gauche : page précédente ; reste : page suivante ; bande du haut : menu), glissements,
 * molette, liens de saut et « ← retour ».
 */
import * as G from "./geometrie.mjs";
import * as N from "./navigation.mjs";
import { THEMES, couleurFond, estInverse } from "./themes.mjs";
import { arrondirPoints, dessinerAnnotation, OPACITE_SURLIGNEUR, ordreDeDessin, POLICE_TEXTE, simplifier, touche, HAUTEUR_LIGNE } from "./annotations.mjs";
import { changementAEnvoyer, enregistrementPour, envoyerLot as envoyerLotPartage, FileEnvoi, issue, lots, nouvelUuid } from "./file_envoi.mjs";
import { ErreurFichier, Rendu } from "./rendu.mjs";
import * as S from "./selecteur.mjs";

const config = JSON.parse(document.getElementById("config-lecteur").textContent);
const moi = config.moi.uuid;
const jetonCsrf = document.querySelector('meta[name="csrf-token"]').content;

// ---------------------------------------------------------------------------------------------
// Préférences de cet appareil (localStorage)
// ---------------------------------------------------------------------------------------------

const CLE_PREFS = "partitions-lecteur:preferences";
const COULEURS = { noir: "#000000", rouge: "#C62828", bleu: "#1565C0", vert: "#2E7D32" };
const OUTILS = {
  stylo: { type: "trait", epaisseur: 0.003, opacite: 1.0 },
  surligneur: { type: "surligneur", epaisseur: 0.018, opacite: OPACITE_SURLIGNEUR, couleur: "#FFD400" },
};
const TAILLE_TEXTE = 0.025;
const DELAI_LECTURE_MS = 4000;
const ANTI_REBOND_MS = 250;

function lirePreferences() {
  // palette : null = selon l'orientation (en bas en portrait, en haut en paysage), ou "haut" / "bas".
  const defaut = { mode: "une_page", avance: 1, theme: "original", autres: true, doigt: null, couleur: "rouge", stylet_vu: false, palette: null };
  try {
    return { ...defaut, ...(JSON.parse(localStorage.getItem(CLE_PREFS)) || {}) };
  } catch (_erreur) {
    return defaut;
  }
}

const prefs = lirePreferences();
if (!N.MODES.includes(prefs.mode)) prefs.mode = "une_page";
if (!THEMES[prefs.theme]) prefs.theme = "original";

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
  affiches: [], // [{morceau, info}] de l'écran actuel (toucher, gomme, liens)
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
  symboles: new Map(),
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
    annotations: new Map(),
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

function annotationLocale(objet) {
  const d = objet.donnees || {};
  return {
    uuid: objet.uuid,
    revision: objet.revision,
    utilisateur: d.utilisateur,
    page: d.page,
    type: d.type,
    donnees: d.donnees || {},
    enAttente: false,
  };
}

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
  const reponse = await requeteJson(url);
  if (reponse.reseau || reponse.statut !== 200 || !reponse.corps) return;
  const enAttente = new Map(Array.from(info.annotations.values()).filter((a) => a.enAttente).map((a) => [a.uuid, a]));
  info.annotations = new Map();
  for (const objet of reponse.corps.objets || []) info.annotations.set(objet.uuid, annotationLocale(objet));
  for (const [uuid, annotation] of enAttente) {
    if (annotation.supprimee) info.annotations.delete(uuid);
    else info.annotations.set(uuid, annotation);
  }
  await appliquerFileLocale(info);
  info.annotationsChargees = true;
  dessinerAnnotations();
}

/** Les modifications pas encore acquittées (IndexedDB) s'affichent comme si elles l'étaient. */
async function appliquerFileLocale(info) {
  if (!moi) return;
  const enregistrements = await file.lister(moi);
  for (const enregistrement of enregistrements) {
    const c = enregistrement.changement;
    if (c.type === "annotation" && enregistrement.partie === info.uuid) {
      if (c.supprime) {
        const existante = info.annotations.get(c.uuid);
        if (existante) {
          existante.supprimee = true;
          existante.enAttente = true;
          info.annotations.delete(c.uuid);
        }
      } else if (c.donnees && c.donnees.type) {
        info.annotations.set(c.uuid, {
          uuid: c.uuid,
          revision: 0,
          utilisateur: moi,
          page: c.donnees.page,
          type: c.donnees.type,
          donnees: c.donnees.donnees,
          enAttente: true,
        });
      }
    } else if (c.type === "partie" && c.uuid === info.uuid && c.donnees && c.donnees.pages) {
      appliquerPagesLocales(info, c.donnees.pages);
    }
  }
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
    if (objet.supprime) info.annotations.delete(objet.uuid);
    else info.annotations.set(objet.uuid, annotationLocale(objet));
    dessinerAnnotations();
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
  await file.ajouter(enregistrementPour(changement, { compte: moi, partie }));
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
  for (const resultat of bilan.resultats) {
    if (issue(resultat) === "refuse") {
      annoncer(texteErreur(resultat.erreur, resultat.message), 6000);
      if (!resultat.objet) retirerAnnotationLocale(resultat.uuid);
    } else if (resultat.statut === "conflit" && resultat.message) {
      annoncer(resultat.message, 5000);
    }
  }
  if (bilan.resultats.length) {
    const restants = await file.lister(moi);
    for (const resultat of bilan.resultats) if (resultat.objet) appliquerObjet(resultat.objet, restants);
  }
  if (bilan.suite === "reessayer") {
    planifierReessai(bilan.attente);
    return false;
  }
  return true;
}

function retirerAnnotationLocale(uuid) {
  for (const info of etat.parties.values()) {
    if (info.annotations.delete(uuid)) dessinerAnnotations();
  }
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
  if (!etat.setlist) {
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
}

/** Les morceaux de la setlist (navigation.preparerSetlist), rattachés aux PDF déjà mesurés. */
function morceauxSetlist(preparation) {
  const morceaux = S.relierRecues(N.preparerSetlist(config.setlist.elements, preparation), config.setlist.elements, preparation.recues);
  for (const m of morceaux) {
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
  scene.style.background = couleurFond(prefs.theme);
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
    $("special-titre").textContent = aff.special.titre || "";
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
  etat.affiches = [];
  for (const m of morceaux) {
    const [x0, y0, x1, y1] = m.decoupe;
    if (x1 - x0 < 0.5 || y1 - y0 < 0.5) continue;
    const cadre = document.createElement("div");
    cadre.className = "cadre-page";
    Object.assign(cadre.style, { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` });
    const entree = rendu.canevasPage(info.sha256, m.page, m.placement, prefs.theme, densite);
    let canevas = entree.canevas;
    if (utilises.has(canevas)) {
      // Même page deux fois à l'écran (ordre de lecture qui la répète) : une copie.
      const copie = document.createElement("canvas");
      copie.width = canevas.width;
      copie.height = canevas.height;
      copie.className = "page-rendue";
      entree.pret.then(() => copie.getContext("2d").drawImage(canevas, 0, 0));
      canevas = copie;
    }
    utilises.add(entree.canevas);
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
    etat.affiches.push({ morceau: m, info });
  }
  const pages = $("pages");
  pages.appendChild(couche);
  const anciennes = Array.from(pages.children).filter((enfant) => enfant !== couche);
  const nettoyer = () => {
    if (generation !== etat.generation) return;
    for (const ancienne of anciennes) ancienne.remove();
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
  majCoupure();
  majBandeaux(aff);
  dessinerAnnotations();
  if (info && !info.annotationsChargees) chargerAnnotations(info);
  const dataset = document.body.dataset;
  dataset.element = etat.e.element;
  dataset.position = etat.e.position === null ? "" : String(etat.e.position);
  dataset.demi = etat.e.demi ? "1" : "0";
  dataset.mode = prefs.mode;
  dataset.pages = morceaux.map((m) => m.page).join(",");
}

/**
 * Une page n'a pas pu être rendue (PDF plus en mémoire et NAS injoignable, le plus souvent) : au lieu
 * d'une page blanche, un message dans son cadre, sans fenêtre (WL-01). Une erreur de réseau fait
 * passer hors ligne, ce qui lance la sonde (toutes les 15 s, même si le Wi-Fi est là) ; au retour,
 * passerHorsLigne(false) réaffiche la page : le cache a oublié l'échec, le PDF est redemandé.
 */
function pageEchouee(cadre, erreur, generation) {
  if (generation !== etat.generation) return;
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

function dessinerAnnotations() {
  const contexte = calqueAnnotations.getContext("2d");
  const densite = window.devicePixelRatio || 1;
  contexte.setTransform(1, 0, 0, 1, 0, 0);
  contexte.clearRect(0, 0, calqueAnnotations.width, calqueAnnotations.height);
  contexte.setTransform(densite, 0, 0, densite, 0, 0);
  for (const { morceau, info } of etat.affiches) {
    const rotation = reglagesPage(info, morceau.page).rotation ?? 0;
    const taille = info.tailles[morceau.page];
    const [x0, y0, x1, y1] = morceau.decoupe;
    contexte.save();
    contexte.beginPath();
    contexte.rect(x0, y0, x1 - x0, y1 - y0);
    contexte.clip();
    const dePage = Array.from(info.annotations.values()).filter((annotation) => annotation.page === morceau.page);
    // L'autre compte dessous et pâle, puis les miennes ; surligneurs sous le reste (§5.5, WL-04).
    for (const { annotation, attenuation } of ordreDeDessin(dePage, moi, prefs.autres)) {
      dessinerAnnotation(contexte, annotation, morceau, rotation, taille, symbole, attenuation);
    }
    contexte.restore();
  }
}

function symbole(nom) {
  return etat.symboles.get(nom) || null;
}

async function chargerRessources() {
  try {
    const reponse = await fetch(config.adresses.symboles, { credentials: "same-origin" });
    const corps = await reponse.json();
    for (const [nom, chemins] of Object.entries(corps.symboles || {})) {
      etat.symboles.set(nom, chemins.map((d) => new Path2D(d)));
    }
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
  const [nouveau, bord] = etat.setlist.appliquer(etat.e, c);
  etat.e = nouveau;
  if (bord === "fin") annoncer(config.mode === "setlist" ? "Fin de la setlist" : "Dernière page", 1500);
  else if (bord === "debut") annoncer(config.mode === "setlist" ? "Début de la setlist" : "Première page", 1500);
  afficher();
  memoriserLecture();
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
      basculerBarre(false);
      return;
    }
    if (!pourLaPedale(cible, evenement.key)) return;
    cible.blur();
  } else if (cible && (cible.tagName === "INPUT" || cible.tagName === "TEXTAREA" || cible.isContentEditable)) return;
  if (cible && cible.closest && cible.closest("dialog[open]")) return; // sommaire ou autres parties ouverts
  if (evenement.altKey || evenement.ctrlKey || evenement.metaKey) return;
  const touche = evenement.key;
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
    if (etat.outil) choisirOutil(null);
    else basculerBarre(false);
  } else if (action === "debut") commande({ type: "aller_a", element: etat.e.element, position: 0 });
  else commande({ type: action });
});

// ---------------------------------------------------------------------------------------------
// Toucher : zones, glissements, liens, défilement, dessin
// ---------------------------------------------------------------------------------------------

const geste = { pointeur: null, x: 0, y: 0, t: 0, decalage: 0, glisse: false, autres: 0 };
let trait = null; // {pointeur, genre, morceau, info, points: [[u, v, p]], ecran: [[x, y, l]]}
let gommeActive = null; // {pointeur, genre}
let saisieDemandee = null; // pointeur qui ouvrira une saisie de texte en se relevant
let styletActif = false;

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

scene.addEventListener("pointerdown", (evenement) => {
  if (evenement.pointerType === "pen" && !prefs.stylet_vu) {
    prefs.stylet_vu = true;
    enregistrerPreferences();
    majOutils();
  }
  if (evenement.target.closest(".saisie-texte, .special button")) return;
  const doigt = evenement.pointerType === "touch";
  // Un doigt posé pendant que le stylet écrit (la paume), ou pendant un trait ou un gommage déjà en
  // cours (second doigt) : ignoré, même avec « Dessiner au doigt » (§8.4). Le trait en cours continue.
  if (doigt && (styletActif || trait || gommeActive)) {
    if (pointeurDessine(evenement)) evenement.preventDefault();
    return;
  }
  const point = pointDe(evenement);
  if (pointeurDessine(evenement)) {
    evenement.preventDefault();
    if (evenement.pointerType === "pen") {
      styletActif = true;
      // La main s'est posée juste avant le stylet (« Dessiner au doigt ») : sa tache est abandonnée.
      if (trait && trait.genre === "touch") abandonnerTrait();
      // Le doigt ne dessine pas : la main posée juste avant le stylet avait commencé un geste, annulé
      // (en glissant pendant l'écriture puis en se relevant, elle tournerait la page).
      if (geste.pointeur !== null) geste.autres += 1;
      if (gommeActive && gommeActive.genre === "touch") gommeActive = null;
      if (saisieDemandee !== null && saisieDemandee !== evenement.pointerId) saisieDemandee = null;
    }
    // Jamais deux traits à la fois : un trait resté ouvert (relâcher perdu) est terminé d'abord.
    if (trait && trait.pointeur !== evenement.pointerId) {
      terminerTrait();
      abandonnerTrait();
    }
    if (etat.outil === "texte") {
      saisieDemandee = evenement.pointerId; // la saisie s'ouvre au relâcher
      return;
    }
    const affiche = affichePour(point);
    if (!affiche || !modifiable(affiche.info)) return;
    capturer(scene, evenement.pointerId);
    if (etat.outil === "gomme") {
      gommeActive = { pointeur: evenement.pointerId, genre: evenement.pointerType };
      gommer(point);
    } else {
      trait = { pointeur: evenement.pointerId, genre: evenement.pointerType, ...affiche, points: [], ecran: [] };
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
  capturer(scene, evenement.pointerId);
});

scene.addEventListener("pointermove", (evenement) => {
  if (trait && evenement.pointerId === trait.pointeur) {
    const evenements = evenement.getCoalescedEvents ? evenement.getCoalescedEvents() : [evenement];
    for (const e of evenements.length ? evenements : [evenement]) ajouterPointTrait(e);
    return;
  }
  if (gommeActive && evenement.pointerId === gommeActive.pointeur) {
    gommer(pointDe(evenement));
    return;
  }
  if (evenement.pointerId !== geste.pointeur || geste.autres) return;
  const [x, y] = pointDe(evenement);
  const dx = x - geste.x;
  const dy = y - geste.y;
  if (!geste.glisse && Math.hypot(dx, dy) > 10) geste.glisse = true;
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
  if (trait && evenement.pointerId === trait.pointeur) {
    if (!annule) terminerTrait();
    trait = null;
    effacerEncre();
    if (evenement.pointerType === "pen") setTimeout(() => (styletActif = false), 400);
    return;
  }
  if (gommeActive && evenement.pointerId === gommeActive.pointeur) {
    gommeActive = null;
    return;
  }
  if (etat.outil === "texte" && saisieDemandee === evenement.pointerId) {
    saisieDemandee = null;
    if (!annule && pointeurDessine(evenement)) ouvrirSaisieTexte(pointDe(evenement));
    if (evenement.pointerType === "pen") setTimeout(() => (styletActif = false), 400);
    return;
  }
  if (evenement.pointerType === "pen") setTimeout(() => (styletActif = false), 400);
  if (evenement.pointerId !== geste.pointeur) return;
  geste.pointeur = null;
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

scene.addEventListener("pointerup", (evenement) => finGeste(evenement));
scene.addEventListener("pointercancel", (evenement) => finGeste(evenement, true));
// Safari : pas de zoom par pincement ni de loupe sur la partition.
document.addEventListener("gesturestart", (evenement) => evenement.preventDefault());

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
    const rotation = reglagesPage(affiche.info, affiche.morceau.page).rotation ?? 0;
    const taille = affiche.info.tailles[affiche.morceau.page];
    for (const annotation of affiche.info.annotations.values()) {
      if (annotation.type !== "lien" || annotation.page !== affiche.morceau.page) continue;
      if (!prefs.autres && annotation.utilisateur !== moi) continue;
      if (touche(annotation, point, affiche.morceau, rotation, taille, 4)) {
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

// --- Dessin --------------------------------------------------------------------------------

function ajouterPointTrait(evenement) {
  const point = pointDe(evenement);
  const { morceau, info } = trait;
  const rotation = reglagesPage(info, morceau.page).rotation ?? 0;
  const [u, v] = G.ecranVersRepere(point, morceau, rotation);
  const pression = evenement.pointerType === "pen" && evenement.pressure > 0 ? evenement.pressure : 1.0;
  trait.points.push([Math.min(1, Math.max(0, u)), Math.min(1, Math.max(0, v)), pression]);
  trait.ecran.push(point);
  dessinerEncre();
}

function reglageOutil() {
  const outil = OUTILS[etat.outil];
  return { ...outil, couleur: outil.couleur || COULEURS[prefs.couleur] || COULEURS.rouge };
}

function dessinerEncre() {
  const contexte = calqueEncre.getContext("2d");
  const densite = window.devicePixelRatio || 1;
  contexte.setTransform(1, 0, 0, 1, 0, 0);
  contexte.clearRect(0, 0, calqueEncre.width, calqueEncre.height);
  contexte.setTransform(densite, 0, 0, densite, 0, 0);
  if (!trait || !trait.points.length) return;
  const { morceau, info } = trait;
  const rotation = reglagesPage(info, morceau.page).rotation ?? 0;
  const reglage = reglageOutil();
  dessinerAnnotation(
    contexte,
    { type: reglage.type, donnees: { points: trait.points, couleur: reglage.couleur, epaisseur: reglage.epaisseur, opacite: reglage.opacite } },
    morceau,
    rotation,
    info.tailles[morceau.page],
  );
}

/** Oublie le trait en cours sans l'enregistrer (tache de la paume posée avant le stylet). */
function abandonnerTrait() {
  trait = null;
  effacerEncre();
}

function effacerEncre() {
  const contexte = calqueEncre.getContext("2d");
  contexte.setTransform(1, 0, 0, 1, 0, 0);
  contexte.clearRect(0, 0, calqueEncre.width, calqueEncre.height);
}

function terminerTrait() {
  if (!trait || !trait.points.length) return;
  const { morceau, info } = trait;
  const reglage = reglageOutil();
  const points = arrondirPoints(simplifier(trait.points));
  creerAnnotation(info, morceau.page, reglage.type, {
    points,
    couleur: reglage.couleur,
    epaisseur: reglage.epaisseur,
    opacite: reglage.opacite,
  });
}

function maintenantIso() {
  return new Date().toISOString();
}

/** Faux (avec un message) pour une partition reçue : on la lit, sans rien y écrire. */
function modifiable(info) {
  if (!info || !info.recue) return true;
  annoncer("Partition reçue, pas encore rangée : lecture seule. Rangez-la depuis la page Import pour l'annoter.", 6000, { duMorceau: true });
  return false;
}

function creerAnnotation(info, page, type, donnees) {
  if (!modifiable(info)) return;
  const uuid = nouvelUuid();
  const quand = maintenantIso();
  info.annotations.set(uuid, { uuid, revision: 0, utilisateur: moi, page, type, donnees, enAttente: true });
  dessinerAnnotations();
  ajouterChangement(
    {
      type: "annotation",
      uuid,
      id_changement: nouvelUuid(),
      supprime: false,
      base_revision: null,
      modifie_le: quand,
      donnees: { utilisateur: moi, partie: info.uuid, page, type, donnees, cree_le_client: quand },
    },
    info.uuid,
  );
}

function gommer(point) {
  const affiche = affichePour(point);
  if (!affiche) return;
  const { morceau, info } = affiche;
  const rotation = reglagesPage(info, morceau.page).rotation ?? 0;
  const taille = info.tailles[morceau.page];
  for (const annotation of Array.from(info.annotations.values())) {
    if (annotation.page !== morceau.page || !touche(annotation, point, morceau, rotation, taille, 12)) continue;
    if (annotation.utilisateur !== moi) {
      // Seulement les miennes (§8.4). Celle de l'autre compte, visible, reste : on dit pourquoi,
      // une fois par geste, sans fenêtre (WL-04).
      if (prefs.autres && gommeActive && !gommeActive.annonce) {
        gommeActive.annonce = true;
        const nom = config.comptes[annotation.utilisateur]?.nom || "l'autre compte";
        annoncer(`Cette annotation est celle de ${nom} : vous ne pouvez gommer que les vôtres.`, 3500, { duMorceau: true });
      }
      continue;
    }
    info.annotations.delete(annotation.uuid);
    dessinerAnnotations();
    ajouterChangement(
      {
        type: "annotation",
        uuid: annotation.uuid,
        id_changement: nouvelUuid(),
        supprime: true,
        base_revision: annotation.revision || null,
        modifie_le: maintenantIso(),
        donnees: {},
      },
      info.uuid,
    );
  }
}

function ouvrirSaisieTexte(point) {
  const affiche = affichePour(point);
  if (!affiche || !modifiable(affiche.info)) return;
  fermerSaisieTexte();
  const { morceau, info } = affiche;
  const rotation = reglagesPage(info, morceau.page).rotation ?? 0;
  const [u, v] = G.ecranVersRepere(point, morceau, rotation);
  const hauteur = G.tailleAnnotation(TAILLE_TEXTE, info.tailles[morceau.page][0], morceau.echelle);
  const zone = document.createElement("textarea");
  zone.className = "saisie-texte";
  zone.rows = 1;
  zone.setAttribute("aria-label", "Texte de l'annotation");
  zone.placeholder = "Texte…";
  Object.assign(zone.style, {
    left: `${point[0]}px`,
    top: `${point[1]}px`,
    fontSize: `${hauteur / HAUTEUR_LIGNE}px`,
    lineHeight: `${hauteur}px`,
    color: COULEURS[prefs.couleur] || COULEURS.rouge,
  });
  // Un seul point de sortie, qui ne sert qu'une fois : retirer la zone qui a le focus déclenche
  // « blur » pendant le remove() (Chromium, WebKit), qui ne doit ni enregistrer ni la retirer à nouveau.
  let finie = false;
  const terminer = (garder) => {
    if (finie) return;
    finie = true;
    const texte = zone.value.replace(/\s+$/u, "");
    if (zone.isConnected) zone.remove();
    if (garder && texte.trim()) {
      creerAnnotation(info, morceau.page, "texte", {
        x: Math.round(u * 1e5) / 1e5,
        y: Math.round(v * 1e5) / 1e5,
        texte,
        taille: TAILLE_TEXTE,
        couleur: COULEURS[prefs.couleur] || COULEURS.rouge,
      });
    }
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
  const rotation = ((reglagesPage(info, morceau.page).rotation ?? 0) + 90) % 360;
  modifierPage(info, morceau.page, { rotation });
}

function majCoupure() {
  const poignee = $("coupure");
  if (etat.separation === null || etat.outil) {
    poignee.hidden = true;
    return;
  }
  poignee.hidden = false;
  poignee.style.top = `${etat.separation}px`;
}

let coupureGlissee = null;

$("coupure").addEventListener("pointerdown", (evenement) => {
  evenement.stopPropagation();
  evenement.preventDefault();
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
  const bouton = $("bouton-palette");
  const libelle = position === "haut" ? "Mettre la palette en bas de l'écran" : "Mettre la palette en haut de l'écran";
  bouton.title = libelle;
  bouton.setAttribute("aria-label", libelle);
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
  if (mesurerEcran()) reconstruire();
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
  etat.outil = outil;
  fermerSaisieTexte();
  document.body.dataset.outil = outil || "";
  $("palette").hidden = !outil;
  if (majPalette()) adapterALaScene();
  if (outil) basculerBarre(false);
  majOutils();
  majCoupure();
}

function majOutils() {
  for (const bouton of document.querySelectorAll("[data-outil]")) {
    bouton.setAttribute("aria-pressed", bouton.dataset.outil === etat.outil ? "true" : "false");
    bouton.disabled = etat.horsLigne;
  }
  for (const bouton of document.querySelectorAll("[data-couleur]")) {
    bouton.setAttribute("aria-pressed", bouton.dataset.couleur === prefs.couleur ? "true" : "false");
  }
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
  const pleinEcran = $("bouton-plein-ecran");
  if (!(document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen)) pleinEcran.hidden = true;
  pleinEcran.addEventListener("click", basculerPleinEcran);
  $("bouton-retour").addEventListener("click", () => commande({ type: "retour" }));
  $("bouton-annoter").addEventListener("click", () => choisirOutil("stylo"));
  $("bouton-terminer").addEventListener("click", () => choisirOutil(null));
  $("bouton-palette").addEventListener("click", deplacerPalette);
  $("lien-fermer").addEventListener("click", fermerLecteur);
  // Sans IndexedDB (navigation privée), fermer l'onglet perdrait la file : le navigateur le demande.
  // (Avec IndexedDB, rien n'est perdu : la file part depuis n'importe quelle page du site.)
  window.addEventListener("beforeunload", (evenement) => {
    if (!file.memoire || !etat.enAttente || fermetureConfirmee) return;
    evenement.preventDefault();
    evenement.returnValue = "";
  });
  for (const bouton of document.querySelectorAll("[data-outil]")) {
    bouton.addEventListener("click", () => choisirOutil(bouton.dataset.outil));
  }
  for (const bouton of document.querySelectorAll("[data-couleur]")) {
    bouton.addEventListener("click", () => {
      prefs.couleur = bouton.dataset.couleur;
      enregistrerPreferences();
      majOutils();
    });
  }
  $("case-doigt").addEventListener("change", (evenement) => {
    prefs.doigt = evenement.target.checked;
    enregistrerPreferences();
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

function ouvrirSommaire() {
  const liste = $("sommaire-liste");
  liste.replaceChildren();
  etat.setlist.morceaux.forEach((m) => {
    const element = document.createElement("li");
    const bouton = document.createElement("button");
    bouton.type = "button";
    const repere = N.repereMorceau(m);
    const complement = m.etat === "partie" ? m.libelle : m.motif;
    bouton.textContent = [repere, m.titre, complement ? `– ${complement}` : ""].filter(Boolean).join(" ");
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
    annoncer("Le lecteur n'a pas pu démarrer. Rechargez la page.", 10000);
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
