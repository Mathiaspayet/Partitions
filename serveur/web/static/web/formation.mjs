/*
 * Page d'une formation (web:ensemble), en plus de morceaux.js (bandeau « Annuler », réponses dans le désordre, blocs
 * repliés) :
 * - la recherche filtre les morceaux, déjà tous dans la page, pendant la frappe ; « / » y amène le curseur, « Entrée »
 *   ouvre le premier ; le filtre survit à un archivage ou à un favori, qui rechargent la liste par htmx ;
 * - « ⋮ » et « +n » ouvrent le menu du morceau (_actions.html), rempli d'après sa ligne ;
 * - sous une vignette, et dans la liste d'un téléphone, les parties qui ne tiennent pas passent derrière « +n ».
 * Sans JavaScript, le serveur filtre (?q=) et « ⋮ » mène à la fiche.
 */

// ---------------------------------------------------------------------------
// Fonctions pures : mêmes règles que le serveur (essayées par web/tests/js/formation.test.mjs)
// ---------------------------------------------------------------------------

// contrats/normalisation.json
const REMPLACEMENTS = {
  "♭": "b", "♯": "#", "♮": "", œ: "oe", Œ: "oe", æ: "ae", Æ: "ae", ß: "ss", ø: "o", Ø: "o", ł: "l", Ł: "l", đ: "d", Đ: "d", ı: "i",
};

export function normaliser(texte) {
  return [...String(texte ?? "")]
    .map((lettre) => REMPLACEMENTS[lettre] ?? lettre)
    .join("")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^\p{L}0-9#]+/gu, " ")
    .trim();
}

/** Comme web.repertoire.trouver : chaque mot demandé commence un mot du texte ; sinon, il suffit qu'il y soit. */
export function trouver(textes, demande) {
  const mots = normaliser(demande).split(" ").filter(Boolean);
  for (const debut of [" ", ""]) {
    const trouves = textes.map((texte) => mots.every((mot) => ` ${texte}`.includes(debut + mot)));
    if (trouves.includes(true)) return trouves;
  }
  return textes.map(() => false);
}

/** Les passages [début, fin[ d'un texte affiché à surligner : le début des mots qui répondent à la demande. */
export function passages(texte, demande) {
  const mots = normaliser(demande).split(" ").filter(Boolean);
  const trouves = [];
  for (const { 0: mot, index } of texte.matchAll(/[\p{L}\p{M}\p{N}#♭♯]+/gu)) {
    const cherche = mots.filter((m) => normaliser(mot).startsWith(m)).sort((a, b) => b.length - a.length)[0];
    if (!cherche) continue;
    let fin = 1;
    while (fin < mot.length && normaliser(mot.slice(0, fin)).length < cherche.length) fin += 1;
    while (/^\p{M}/u.test(mot.slice(fin))) fin += 1; // un accent écrit à part reste avec sa lettre
    trouves.push([index, index + fin]);
  }
  return trouves;
}

// ---------------------------------------------------------------------------
// La page
// ---------------------------------------------------------------------------

function brancher() {
  const repertoire = document.getElementById("repertoire");
  const champ = document.getElementById("chercher-morceau");
  const menu = document.getElementById("actions-morceau");
  if (!repertoire || !champ) return; // répertoire vide

  const lignes = () => [...repertoire.querySelectorAll("li.morceau")];

  // --- Rechercher -----------------------------------------------------------

  function surligner(ligne, demande) {
    for (const marque of ligne.querySelectorAll("mark")) {
      const parent = marque.parentNode;
      marque.replaceWith(marque.textContent);
      parent.normalize();
    }
    if (!demande) return;
    for (const zone of ligne.querySelectorAll(".titre, .auteur")) {
      for (const noeud of [...zone.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE)) {
        const texte = noeud.data;
        const morceaux = [];
        let suite = 0;
        for (const [debut, fin] of passages(texte, demande)) {
          const marque = document.createElement("mark");
          marque.textContent = texte.slice(debut, fin);
          morceaux.push(texte.slice(suite, debut), marque);
          suite = fin;
        }
        if (morceaux.length) noeud.replaceWith(...morceaux, texte.slice(suite));
      }
    }
  }

  function filtrer() {
    const demande = champ.value.trim();
    const toutes = lignes();
    const trouves = trouver(toutes.map((ligne) => ligne.dataset.cherche), demande);
    toutes.forEach((ligne, rang) => {
      ligne.hidden = !trouves[rang];
      surligner(ligne, trouves[rang] ? demande : "");
    });
    const nombre = trouves.filter(Boolean).length;
    const archives = repertoire.querySelector(".morceaux-archives");
    if (archives) {
      const nombreArchives = archives.querySelectorAll("li.morceau:not([hidden])").length;
      archives.hidden = !nombreArchives;
      archives.querySelector("[data-nombre]").textContent = nombreArchives; // pendant une recherche : ceux qu'elle montre
    }
    const toutArchive = repertoire.querySelector(".tout-archive");
    if (toutArchive) toutArchive.hidden = Boolean(demande);
    const aucun = repertoire.querySelector(".aucun-morceau");
    if (aucun) {
      aucun.hidden = nombre > 0 || !toutes.length;
      aucun.querySelector("[data-demande]").textContent = demande;
      const ailleurs = aucun.querySelector("a");
      ailleurs.href = `${ailleurs.pathname}?${new URLSearchParams({ q: demande })}`;
    }
    replier();
    return { demande, nombre };
  }

  // La recherche reste dans l'adresse : on la retrouve en revenant d'une partition, et en changeant d'affichage.
  let minuterie = 0;
  function retenir({ demande, nombre }) {
    const adresse = new URL(location.href);
    if (demande) adresse.searchParams.set("q", demande);
    else adresse.searchParams.delete("q");
    if (adresse.href !== location.href) {
      adresse.hash = "";
      history.replaceState(history.state, "", adresse);
    }
    for (const lien of document.querySelectorAll(".affichage a")) {
      const suite = new URL(lien.href);
      if (demande) suite.searchParams.set("q", demande);
      else suite.searchParams.delete("q");
      lien.href = suite;
    }
    document.getElementById("annonce-recherche").textContent = !demande
      ? "" : nombre ? `${nombre} morceau${nombre > 1 ? "x" : ""}` : `Aucun morceau « ${demande} »`;
  }

  champ.addEventListener("input", () => {
    const etat = filtrer();
    // Collée en haut, la bande suit la page : la liste réduite recommence juste dessous, pas au-dessus de l'écran.
    const debut = repertoire.getBoundingClientRect().top - champ.closest(".bande-page").getBoundingClientRect().bottom;
    if (debut < 0) window.scrollBy(0, debut);
    window.clearTimeout(minuterie);
    minuterie = window.setTimeout(retenir, 300, etat);
  });
  champ.form.addEventListener("submit", (evenement) => {
    evenement.preventDefault();
    if (!champ.value.trim()) return;
    filtrer();
    retenir({ demande: champ.value.trim(), nombre: 1 });
    repertoire.querySelector("li.morceau:not([hidden]) .titre")?.click();
  });
  document.addEventListener("keydown", (evenement) => {
    if (evenement.key !== "/" || evenement.ctrlKey || evenement.metaKey || evenement.altKey) return;
    if (evenement.target.closest?.("input, select, textarea, [contenteditable], dialog[open]")) return;
    evenement.preventDefault();
    champ.focus();
    champ.select();
  });
  // Retour du navigateur : il a pu remettre ce qui était tapé sans rien annoncer.
  window.addEventListener("pageshow", () => retenir(filtrer()));

  // --- Ce qui ne tient pas sur une rangée passe derrière « +n » ----------------

  const telephone = window.matchMedia("(max-width: 45em)"); // comme formation.css

  // Toutes les lignes à la fois : mesurées l'une après l'autre, 300 lignes referaient 300 fois la mise en page. D'abord ce
  // qui tient sur la première rangée, puis une partie de moins à chaque tour, le temps de loger « +n ». La première reste
  // toujours, quitte à être abrégée (« seule »). Une ligne réglée le reste tant que l'écran garde sa largeur.
  let reglees = new WeakSet();
  function replier() {
    // Une liste, sur un écran plus large : des colonnes, réglées par le serveur.
    let zones = [...repertoire.querySelectorAll(`${telephone.matches ? "" : ".en-vignettes "}li.morceau:not([hidden]) .autres`)]
      .filter((zone) => !reglees.has(zone))
      .map((zone) => {
        reglees.add(zone);
        zone.classList.remove("seule");
        const toutes = [...zone.querySelectorAll(".partie:not(.plus)")];
        for (const partie of toutes) partie.classList.remove("hors");
        const montrees = toutes.filter((partie) => !partie.classList.contains("variante"));
        return { zone, plus: zone.querySelector(".plus.mesure"), total: toutes.length, montrees };
      });
    const rangees = zones.map(({ montrees }) => montrees.findIndex((partie) => partie.offsetTop !== montrees[0].offsetTop));
    zones.forEach(({ montrees }, rang) => {
      if (rangees[rang] > 0) for (const partie of montrees.splice(rangees[rang])) partie.classList.add("hors");
    });
    while (zones.length) {
      for (const { plus, total, montrees } of zones) {
        plus.hidden = total === montrees.length;
        plus.firstElementChild.textContent = `+${total - montrees.length}`;
      }
      zones = zones.filter(({ zone, plus, montrees }) => {
        const derniere = plus.hidden ? montrees.at(-1) : plus;
        return montrees.length && !zone.classList.contains("seule") && derniere.offsetTop !== montrees[0].offsetTop;
      });
      for (const { zone, montrees } of zones) {
        if (montrees.length === 1) zone.classList.add("seule");
        else montrees.pop().classList.add("hors");
      }
    }
  }
  function toutReplier() {
    reglees = new WeakSet();
    replier();
  }
  let largeur = window.innerWidth;
  window.addEventListener("resize", () => {
    if (window.innerWidth !== largeur) toutReplier(); // la barre d'un navigateur de téléphone ne change que la hauteur
    largeur = window.innerWidth;
  });
  document.fonts.ready.then(toutReplier); // mesurées d'abord, peut-être, avec une police de remplacement

  // --- Le menu d'un morceau ----------------------------------------------------

  function montrer(cas, oui, non) {
    menu.querySelector(`[data-si="${oui}"]`).hidden = !cas;
    menu.querySelector(`[data-si="${non}"]`).hidden = cas;
  }
  function remplir(ligne) {
    const titre = ligne.querySelector(".titre");
    const archive = ligne.classList.contains("archive");
    const favori = "favori" in ligne.dataset;
    menu.querySelector("h2").textContent = titre.textContent;
    menu.querySelector(".auteur").textContent = ligne.querySelector(".auteur")?.textContent ?? "";
    const apercu = ligne.querySelector(".apercu").firstElementChild;
    menu.querySelector(".apercu").hidden = !apercu.matches("img"); // pas encore de page, ou « Tacet » : rien à montrer
    menu.querySelector(".apercu").replaceChildren(apercu.cloneNode(true));
    const mienne = ligne.dataset.mienne;
    const ouvrirMaPartie = menu.querySelector(".ouvrir");
    ouvrirMaPartie.hidden = !mienne;
    ouvrirMaPartie.href = titre.href;
    ouvrirMaPartie.querySelector("b").textContent = mienne ?? "";
    const autres = [...ligne.querySelectorAll(".autres .partie:not(.plus)")].map((partie) =>
      Object.assign(document.createElement("a"), { href: partie.href, textContent: partie.textContent.trim() }));
    menu.querySelector(".parties").hidden = !autres.length;
    menu.querySelector(".parties").replaceChildren(...autres);
    const total = Number(ligne.dataset.total);
    const encore = total > Math.max(1, autres.length + (mienne ? 1 : 0)); // d'autres instruments, montrés par la fiche
    menu.querySelector(".fiche").href = ligne.querySelector(".points").href;
    menu.querySelector(".fiche .total").textContent = encore ? total : "";
    const ajout = new URL(menu.querySelector(".fiche").href); // sous l'adresse de la fiche (web:ajouter_a_une_setlist)
    ajout.pathname += "setlist/";
    menu.querySelector("[data-choisir-setlist]").href = ajout;
    montrer(encore, "toutes", "fiche");
    menu.toggleAttribute("data-favori", favori);
    montrer(favori, "retirer", "ajouter");
    montrer(archive, "remettre", "archiver");
    for (const oeuvre of menu.querySelectorAll('[name="oeuvre"]')) oeuvre.value = ligne.id.replace("morceau-", "");
    menu.querySelector('[name="favori"]').value = favori ? "0" : "1";
    menu.querySelector('[name="archive"]').value = archive ? "0" : "1";
  }
  function ouvrir(bouton) {
    remplir(bouton.closest("li.morceau"));
    // Déjà à l'écran quand il s'ouvre : le navigateur y met le curseur, et ferait défiler la page jusqu'à lui.
    menu.style.setProperty("--haut", `${window.scrollY + 12}px`);
    menu.showModal();
    menu.scrollTop = 0;
    // Écran large : sous le bouton, ou au-dessus s'il n'y a pas la place (téléphone : une feuille en bas, formation.css).
    const { top, bottom, right } = bouton.getBoundingClientRect();
    const [large, haut] = [menu.offsetWidth, menu.offsetHeight];
    const dessous = bottom + haut + 12 <= window.innerHeight;
    const y = dessous ? bottom : Math.max(12, Math.min(top - haut, window.innerHeight - haut - 12));
    menu.style.setProperty("--haut", `${y + window.scrollY}px`);
    menu.style.setProperty("--gauche", `${Math.max(12, Math.min(right, window.innerWidth - 12) - large)}px`);
  }

  repertoire.addEventListener("click", (evenement) => {
    const bouton = evenement.target.closest("[data-actions]");
    if (!bouton || evenement.ctrlKey || evenement.metaKey || evenement.shiftKey) return; // la fiche, dans un nouvel onglet
    evenement.preventDefault();
    ouvrir(bouton);
  });
  // « ⋮ » est un lien vers la fiche ; ici, il se comporte comme le bouton d'un menu, « Espace » compris.
  repertoire.addEventListener("keydown", (evenement) => {
    if (evenement.key !== " " || !evenement.target.closest("[data-actions]")) return;
    evenement.preventDefault();
    evenement.target.click();
  });
  menu.addEventListener("keydown", (evenement) => {
    const pas = { ArrowDown: 1, ArrowUp: -1 }[evenement.key];
    if (!pas) return;
    evenement.preventDefault();
    const entrees = [...menu.querySelectorAll("a, button")].filter((e) => e.offsetParent !== null);
    entrees.at((entrees.indexOf(document.activeElement) + pas) % entrees.length).focus();
  });
  // Le menu ressert aussitôt pour un autre morceau : la demande emporte ce que disait le formulaire, et attend son tour
  // derrière les précédentes (hx-sync de #repertoire). Sans htmx, la page se recharge.
  menu.addEventListener("submit", (evenement) => {
    menu.close();
    if (!window.htmx) return;
    evenement.preventDefault();
    const formulaire = evenement.target;
    const values = Object.fromEntries(new FormData(formulaire));
    window.htmx.ajax("POST", formulaire.getAttribute("action"), { source: repertoire, target: repertoire, values });
  });

  // --- Après chaque réponse du serveur -----------------------------------------

  function preparer() {
    for (const bouton of repertoire.querySelectorAll("[data-actions]")) {
      bouton.setAttribute("role", "button");
      bouton.setAttribute("aria-haspopup", "dialog");
    }
  }
  document.addEventListener("htmx:afterSwap", (evenement) => {
    if (evenement.detail.target !== repertoire) return;
    preparer();
    filtrer();
  });
  preparer();
  filtrer();
}

if (typeof document !== "undefined") brancher();
