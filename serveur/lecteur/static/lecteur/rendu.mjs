/*
 * Rendu des pages par pdf.js (version 6.5.438, construction « legacy » pour Safari d'iPad), avec
 * le thème de lecture appliqué aux pixels (themes.mjs).
 *
 * - Documents : chargés par fetch() (on lit nous-mêmes les erreurs JSON du serveur : session
 *   expirée, fichier altéré ou indisponible), gardés pour les 4 dernières parties ouvertes. La clé
 *   d'un document est l'empreinte du PDF, ou « import:<uuid> » pour une partition reçue.
 * - Pages : chaque page est rendue une fois, sur la boîte affichée (rognage compris) à la bonne
 *   échelle, dans un canevas gardé en cache (les 8 derniers) ; l'affichage ne fait que le placer.
 *   Le canevas est limité à 8 millions de pixels (Safari refuse les très grands canevas).
 * - Page agrandie (zoom.mjs) : le même canevas, étiré, plus un « détail » net de la seule partie
 *   visible, donc jamais plus grand que l'écran ; les 4 derniers détails sont gardés.
 *
 * Transformation (architecture §5.3, §5.5) : pdf.js, à l'échelle 1 et sans rotation demandée, rend
 * la page dans le repère des annotations en points (CropBox ∩ MediaBox, /Rotate compris), le même
 * que PDFium. La « matrice » de geometrie.mjs passe de ce repère à l'écran ; on la décale du coin
 * de la boîte affichée et on la multiplie par la densité de pixels.
 */
import { adresseDocument } from "./selecteur.mjs";
import { appliquerMatrice, histogramme, LARGEUR_ANALYSE, matriceTheme, seuilOtsu } from "./themes.mjs";

export const MAX_DOCUMENTS = 4;
export const MAX_CANEVAS = 8;
export const MAX_DETAILS = 4;
export const MAX_PIXELS = 8_000_000;
export const DENSITE_MAX = 2;

/** Erreur de chargement d'un PDF : « code » de contrats/erreurs.json, ou « reseau ». */
export class ErreurFichier extends Error {
  constructor(code, message, statut = null) {
    super(message);
    this.code = code;
    this.statut = statut;
  }
}

/** Densité de pixels du canevas d'une boîte de largeur × hauteur pixels CSS. */
export function densitePour(largeur, hauteur, densiteEcran = 1) {
  const voulue = Math.min(Math.max(densiteEcran || 1, 1), DENSITE_MAX);
  const surface = Math.max(1, largeur * hauteur);
  return Math.max(0.25, Math.min(voulue, Math.sqrt(MAX_PIXELS / surface)));
}

/** Transformation à donner à pdf.js pour rendre la boîte d'un placement dans son propre canevas. */
export function transformationRendu(placement, densite) {
  const [a, b, c, d, e, f] = placement.matrice;
  return [densite * a, densite * b, densite * c, densite * d, densite * (e - placement.x), densite * (f - placement.y)];
}

export class Rendu {
  constructor(config) {
    this.config = config; // {pdfjs: {...}, adresses: {fichier}}
    this.pdfjs = null;
    this.documents = new Map(); // sha -> Promise<PDFDocumentProxy>
    this.canevas = new Map(); // clé -> {canevas, pret: Promise}
    this.details = new Map(); // clé -> {canevas, pret, fini, tache} : parties visibles d'une page agrandie
    this.seuils = new Map(); // sha:page -> seuil d'Otsu (contraste élevé)
  }

  async chargerPdfjs() {
    if (!this.pdfjs) {
      this.pdfjs = await import(this.config.pdfjs.module);
      this.pdfjs.GlobalWorkerOptions.workerSrc = this.config.pdfjs.worker;
    }
    return this.pdfjs;
  }

  /** Le PDF d'empreinte « sha » (Promise<PDFDocumentProxy>), téléchargé une fois. */
  document(sha) {
    if (this.documents.has(sha)) {
      const promesse = this.documents.get(sha);
      this.documents.delete(sha);
      this.documents.set(sha, promesse); // le plus récent à la fin
      return promesse;
    }
    const promesse = this._charger(sha);
    promesse.catch(() => this.documents.delete(sha));
    this.documents.set(sha, promesse);
    while (this.documents.size > MAX_DOCUMENTS) {
      const [ancien, sa] = this.documents.entries().next().value;
      this.documents.delete(ancien);
      sa.then((doc) => doc.destroy()).catch(() => {});
      for (const cle of Array.from(this.canevas.keys())) if (cle.startsWith(`${ancien}|`)) this._liberer(cle);
      for (const cle of Array.from(this.details.keys())) if (cle.startsWith(`${ancien}|`)) this._libererDetail(cle);
    }
    return promesse;
  }

  async _charger(sha) {
    const pdfjs = await this.chargerPdfjs();
    let reponse;
    try {
      reponse = await fetch(adresseDocument(this.config.adresses, sha), {
        credentials: "same-origin",
        headers: { Accept: "application/pdf" },
      });
    } catch (erreur) {
      throw new ErreurFichier("reseau", "Le serveur ne répond pas.");
    }
    if (!reponse.ok) {
      let code = "erreur";
      let message = `Erreur ${reponse.status}`;
      try {
        const corps = await reponse.json();
        code = corps.erreur || code;
        message = corps.message || message;
      } catch (_ignore) {
        /* corps illisible */
      }
      throw new ErreurFichier(code, message, reponse.status);
    }
    const donnees = new Uint8Array(await reponse.arrayBuffer());
    const p = this.config.pdfjs;
    return pdfjs.getDocument({
      data: donnees,
      cMapUrl: p.cmaps,
      cMapPacked: true,
      standardFontDataUrl: p.polices,
      wasmUrl: p.wasm,
      iccUrl: p.iccs,
      isEvalSupported: false,
      enableXfa: false,
    }).promise;
  }

  /** Taille de chaque page dans le repère des annotations, en points : [[largeur, hauteur], …]. */
  async tailles(sha) {
    const doc = await this.document(sha);
    const resultat = [];
    for (let numero = 1; numero <= doc.numPages; numero += 1) {
      const page = await doc.getPage(numero);
      const vue = page.getViewport({ scale: 1 });
      resultat.push([vue.width, vue.height]);
    }
    return resultat;
  }

  /** Clé du cache : indépendante de l'endroit de l'écran où la boîte est posée (défilement, deux pages). */
  cle(sha, page, placement, theme, densite) {
    const [a, b, c, d, e, f] = placement.matrice;
    const m = [a, b, c, d, e - placement.x, f - placement.y].map((v) => v.toFixed(3)).join(",");
    return `${sha}|${page}|${theme}|${densite.toFixed(3)}|${placement.largeur.toFixed(2)}x${placement.hauteur.toFixed(2)}|${m}`;
  }

  /**
   * Le canevas de la boîte affichée d'une page (placement de geometrie.miseEnPage, non décalé),
   * rendu au thème voulu : {canevas, pret}. « pret » se résout quand le rendu est fini.
   */
  canevasPage(sha, page, placement, theme, densiteEcran) {
    const densite = densitePour(placement.largeur, placement.hauteur, densiteEcran);
    const cle = this.cle(sha, page, placement, theme, densite);
    if (this.canevas.has(cle)) {
      const entree = this.canevas.get(cle);
      this.canevas.delete(cle);
      this.canevas.set(cle, entree);
      return entree;
    }
    const canevas = document.createElement("canvas");
    canevas.width = Math.max(1, Math.round(placement.largeur * densite));
    canevas.height = Math.max(1, Math.round(placement.hauteur * densite));
    canevas.className = "page-rendue";
    canevas.dataset.page = String(page);
    const entree = { canevas, cle, pret: null, fini: false };
    entree.pret = this._rendre(sha, page, placement, theme, densite, canevas).then(() => {
      entree.fini = true;
      return canevas;
    });
    entree.pret.catch(() => this.canevas.delete(cle));
    this.canevas.set(cle, entree);
    while (this.canevas.size > MAX_CANEVAS) this._liberer(this.canevas.keys().next().value);
    return entree;
  }

  /**
   * Le « détail » net d'une page agrandie : la région visible (zoom.regionVisible), rendue après la page
   * entière (« placement »), qui s'affiche d'abord et dont vient le seuil du thème « contraste élevé ».
   * Même forme que canevasPage : {canevas, pret, fini}.
   */
  detail(sha, page, placement, region, theme, densiteEcran) {
    const densite = densitePour(region.largeur, region.hauteur, densiteEcran);
    const cle = this.cle(sha, page, region, theme, densite);
    if (this.details.has(cle)) {
      const entree = this.details.get(cle);
      this.details.delete(cle);
      this.details.set(cle, entree);
      return entree;
    }
    const canevas = document.createElement("canvas");
    canevas.width = Math.max(1, Math.round(region.largeur * densite));
    canevas.height = Math.max(1, Math.round(region.hauteur * densite));
    canevas.className = "page-rendue";
    const entree = { canevas, cle, pret: null, fini: false, annulee: false, tache: null };
    entree.pret = this.canevasPage(sha, page, placement, theme, densiteEcran)
      .pret.then(() => this._rendre(sha, page, region, theme, densite, canevas, entree))
      .then(() => {
        entree.fini = true;
        return canevas;
      });
    entree.pret.catch(() => this.details.get(cle) === entree && this.details.delete(cle));
    this.details.set(cle, entree);
    while (this.details.size > MAX_DETAILS) this._libererDetail(this.details.keys().next().value);
    return entree;
  }

  /** Arrête les détails en cours de rendu, sauf « gardes » : les doigts sont déjà ailleurs. */
  annulerDetails(gardes = []) {
    for (const [cle, entree] of Array.from(this.details)) if (!entree.fini && !gardes.includes(entree)) this._libererDetail(cle);
  }

  /** Un canevas retiré de l'écran : sa mémoire est rendue, sauf s'il est encore gardé en cache. */
  rendreMemoire(canevas) {
    for (const cache of [this.canevas, this.details]) for (const entree of cache.values()) if (entree.canevas === canevas) return;
    canevas.width = 0;
    canevas.height = 0;
  }

  _libererDetail(cle) {
    const entree = this.details.get(cle);
    this.details.delete(cle);
    entree.annulee = !entree.fini;
    if (entree.annulee && entree.tache) entree.tache.cancel();
    if (!entree.canevas.isConnected) this.rendreMemoire(entree.canevas);
  }

  _liberer(cle) {
    const entree = this.canevas.get(cle);
    this.canevas.delete(cle);
    // Rendre la mémoire tout de suite (Safari plafonne la mémoire totale des canevas).
    if (entree && !entree.canevas.isConnected) this.rendreMemoire(entree.canevas);
  }

  /** « entree » : celle d'un détail, qu'on peut annuler en route. */
  async _rendre(sha, page, placement, theme, densite, canevas, entree = null) {
    const doc = await this.document(sha);
    const pagePdf = await doc.getPage(page + 1);
    if (entree && entree.annulee) throw new Error("Détail abandonné : la page a encore bougé.");
    const vue = pagePdf.getViewport({ scale: 1 });
    const contexte = canevas.getContext("2d", { alpha: false, willReadFrequently: theme !== "original" });
    contexte.fillStyle = "#ffffff";
    contexte.fillRect(0, 0, canevas.width, canevas.height);
    const tache = pagePdf.render({
      canvasContext: contexte,
      canvas: canevas,
      viewport: vue,
      transform: transformationRendu(placement, densite),
      background: "#ffffff",
    });
    if (entree) entree.tache = tache;
    await tache.promise;
    if (theme !== "original") {
      let seuil = 127;
      if (theme === "contraste") seuil = this.seuil(sha, page, canevas);
      const image = contexte.getImageData(0, 0, canevas.width, canevas.height);
      appliquerMatrice(image.data, matriceTheme(theme, seuil));
      contexte.putImageData(image, 0, 0);
    }
  }

  /** Seuil d'Otsu de la page (sur une copie de 256 px de large), gardé pour la page. */
  seuil(sha, page, canevas) {
    const cle = `${sha}:${page}`;
    if (this.seuils.has(cle)) return this.seuils.get(cle);
    const largeur = Math.min(LARGEUR_ANALYSE, canevas.width);
    const hauteur = Math.max(1, Math.round((canevas.height * largeur) / canevas.width));
    const copie = document.createElement("canvas");
    copie.width = largeur;
    copie.height = hauteur;
    const contexte = copie.getContext("2d", { willReadFrequently: true });
    contexte.drawImage(canevas, 0, 0, largeur, hauteur);
    const valeur = seuilOtsu(histogramme(contexte.getImageData(0, 0, largeur, hauteur).data));
    copie.width = 0;
    copie.height = 0;
    this.seuils.set(cle, valeur);
    return valeur;
  }

  /** Oublie les canevas d'une empreinte (rotation ou rognage changés : nouvelles clés de toute façon). */
  vider() {
    for (const cle of Array.from(this.canevas.keys())) this._liberer(cle);
    for (const cle of Array.from(this.details.keys())) this._libererDetail(cle);
  }
}
