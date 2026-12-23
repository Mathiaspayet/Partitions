/*
 * Page d'une formation (web:ensemble) et haut de la fiche d'un morceau (web:oeuvre) :
 * - le bandeau « … archivé pour vous. [Annuler] » s'efface tout seul au bout de 12 secondes, sauf tant que
 *   le doigt, la souris ou le clavier est dessus ;
 * - deux touchers rapprochés : la réponse la plus à jour reste affichée, dans quelque ordre qu'elles arrivent ;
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
