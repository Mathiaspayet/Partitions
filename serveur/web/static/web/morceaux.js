/*
 * Page d'une formation (web:ensemble) et haut de la fiche d'un morceau (web:oeuvre) :
 * - le bandeau « … archivé pour vous. [Annuler] » s'efface tout seul au bout de 12 secondes, sauf tant que
 *   le doigt, la souris ou le clavier est dessus ;
 * - deux touchers rapprochés : la réponse la plus à jour reste affichée, dans quelque ordre qu'elles arrivent ;
 * - « Setlist » ouvre en fenêtre les setlists où mettre ce morceau, demandées au NAS à ce moment-là ;
 * - un lien ou un retour vers un endroit replié (#membres, dans « Gérer la formation ») le déplie d'abord.
 * L'archivage lui-même est fait par htmx (hx-post des formulaires) ; sans JavaScript, la page se recharge.
 * Ce qui est propre à la page d'une formation (recherche, menu d'un morceau) est dans formation.mjs.
 */
(function () {
  "use strict";

  const DUREE = 12000;
  let minuterie = null;

  function effacerPlusTard() {
    window.clearTimeout(minuterie);
    minuterie = window.setTimeout(function () {
      const zone = document.getElementById("bandeau-annuler");
      if (!zone) return;
      if (zone.matches(":hover") || zone.contains(document.activeElement)) effacerPlusTard();
      else zone.replaceChildren();
    }, DUREE);
  }
  document.addEventListener("htmx:oobAfterSwap", effacerPlusTard);

  // Deux demandes en route en même temps : une réponse lue par le NAS avant celle déjà affichée est ignorée. Son
  // changement est enregistré, et déjà compris dans l'autre. Des demandes l'une après l'autre ne sont pas comparées.
  let affichee = null;
  document.addEventListener("htmx:beforeRequest", function (evenement) {
    evenement.detail.xhr.partieA = performance.now();
  });
  document.addEventListener("htmx:beforeSwap", function (evenement) {
    const xhr = evenement.detail.xhr;
    const lueA = Number(xhr.getResponseHeader("Partitions-Lu-A"));
    if (!lueA) return;
    if (affichee && xhr.partieA < affichee.recueA && lueA < affichee.lueA) evenement.detail.shouldSwap = false;
    else affichee = { lueA: lueA, recueA: performance.now() };
  });

  // « Setlist » (menu d'un morceau, fiche) est un lien vers une page (web:ajouter_a_une_setlist) ; ici, il ouvre une fenêtre
  // avec le même contenu. Le menu reste ouvert jusqu'à ce qu'elle soit prête : jamais une fenêtre vide.
  // Un double toucher ne compte qu'une fois : ni sur ce qui vient de s'ouvrir sous le doigt, ni sur ce que la fenêtre cachait.
  const DOUBLE_TOUCHER = 400;
  const fenetre = document.getElementById("dialogue-setlists");
  const choix = document.getElementById("choix-setlist");
  let envoi = 0; // l'heure du toucher, tant qu'un ajout attend sa réponse
  if (fenetre && choix && window.HTMLDialogElement) {
    for (const lien of document.querySelectorAll("[data-choisir-setlist]")) {
      lien.setAttribute("role", "button");
      lien.setAttribute("aria-haspopup", "dialog");
      lien.addEventListener("click", function (evenement) {
        if (!window.htmx || evenement.ctrlKey || evenement.metaKey || evenement.shiftKey) return;
        evenement.preventDefault();
        if (envoi) {
          // Un ajout attend encore sa réponse : la fenêtre le montre.
          document.getElementById("actions-morceau")?.close();
          if (!fenetre.open) fenetre.showModal();
          return;
        }
        window.htmx.ajax("GET", lien.href, { source: choix, target: choix, swap: "innerHTML" });
      });
      lien.addEventListener("keydown", function (evenement) {
        if (evenement.key !== " ") return;
        evenement.preventDefault();
        lien.click();
      });
    }
    // Rien à montrer (session terminée, refus) : pas de fenêtre.
    choix.addEventListener("htmx:afterSwap", function (evenement) {
      if (evenement.target !== choix) return;
      choix.dataset.fige = "";
      if (!fenetre.open) fenetre.showModal();
      fenetre.scrollTop = 0;
      window.setTimeout(function () {
        if (!envoi) delete choix.dataset.fige;
      }, DOUBLE_TOUCHER);
    });
    // Le bouton touché est parfois au-dessus de la fenêtre : le second toucher, sur le voile, la refermerait.
    fenetre.addEventListener("click", function (evenement) {
      if (evenement.target === fenetre && "fige" in choix.dataset) evenement.stopPropagation();
    }, true);
    // Un ajout : la rangée touchée montre qu'on attend, le reste ne répond plus ; la réponse arrive dans la page.
    choix.addEventListener("htmx:beforeRequest", function (evenement) {
      if (evenement.target === choix) return;
      if (envoi) {
        evenement.preventDefault(); // au clavier, un second « Entrée » avant que la fenêtre se referme
        return;
      }
      envoi = performance.now();
      choix.dataset.fige = "";
      const attente = document.createElement("span");
      attente.className = "indicateur actif";
      evenement.detail.requestConfig.triggeringEvent?.submitter?.append(attente);
    });
    choix.addEventListener("htmx:afterRequest", function (evenement) {
      if (evenement.target === choix) {
        document.getElementById("actions-morceau")?.close(); // un refus s'écrit dans la page, derrière le menu
        return;
      }
      window.setTimeout(function () {
        envoi = 0;
        fenetre.close();
      }, Math.max(0, envoi + DOUBLE_TOUCHER - performance.now()));
    });
    fenetre.addEventListener("toggle", function (evenement) {
      if (!evenement.target.matches(".nouvelle-setlist[open]")) return;
      evenement.target.scrollIntoView({ block: "start" }); // le formulaire entier, pas sa première ligne
      evenement.target.querySelector('[name="titre"]').focus({ preventScroll: true });
    }, true);
  }

  function deplier(ancre) {
    const cible = ancre.length > 1 ? document.getElementById(decodeURIComponent(ancre.slice(1))) : null;
    if (!cible) return;
    let ouvert = false;
    for (let bloc = cible.closest("details"); bloc; bloc = bloc.parentElement.closest("details")) {
      if (!bloc.open) ouvert = bloc.open = true;
    }
    if (ouvert) cible.scrollIntoView();
  }
  document.addEventListener("click", function (evenement) {
    const lien = evenement.target.closest('a[href^="#"]');
    if (!lien) return;
    lien.closest("details.deroulant")?.removeAttribute("open"); // « Gérer la formation », dans le menu des formations
    deplier(lien.getAttribute("href"));
  });
  document.addEventListener("DOMContentLoaded", function () {
    deplier(location.hash);
  });
})();
