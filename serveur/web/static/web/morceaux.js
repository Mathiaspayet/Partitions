/*
 * Page d'une formation (web:ensemble) et haut de la fiche d'un morceau (web:oeuvre) :
 * - le bandeau « … archivé pour vous. [Annuler] » s'efface tout seul au bout de 12 secondes, sauf tant que
 *   le doigt, la souris ou le clavier est dessus ;
 * - un lien ou un retour vers un endroit replié (#membres, dans « Gérer la formation ») le déplie d'abord.
 * L'archivage lui-même est fait par htmx (hx-post des formulaires) ; sans JavaScript, la page se recharge.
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
    if (lien) deplier(lien.getAttribute("href"));
  });
  document.addEventListener("DOMContentLoaded", function () {
    deplier(location.hash);
  });
})();
