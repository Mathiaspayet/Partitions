/*
 * Page d'une setlist (web:setlist) :
 * - glisser-déposer : le nouvel ordre est envoyé au serveur (action=ordre) avec l'ordre que la page
 *   affichait (data-ordre-affiche, écrit par le serveur à chaque rendu de la liste). Si la setlist a
 *   changé ailleurs entre-temps, le serveur refuse (rien n'est écrit, §8.3) : le message s'affiche et la
 *   liste du NAS est remise à l'écran, car Sortable a déjà déplacé les lignes ;
 * - « Ajouter le morceau » : le titre choisi dans la liste proposée donne l'uuid du morceau.
 */
(function () {
  "use strict";

  document.addEventListener("partitions:ordre", function (evenement) {
    const zone = evenement.target.closest("#elements");
    if (!zone || typeof window.htmx === "undefined") return;
    window.htmx.ajax("POST", zone.dataset.adresse, {
      source: zone,
      target: "#elements",
      swap: "outerHTML",
      // Lu dans l'attribut rendu par le serveur, jamais dans les lignes que Sortable vient de déplacer.
      values: { action: "ordre", ordre: JSON.stringify(evenement.detail.ordre), avant: zone.dataset.ordreAffiche || "" },
    });
  });

  // Déplacement refusé : on remontre la liste telle qu'elle est sur le NAS (une seule fois : seulement
  // après l'envoi de l'ordre, jamais après cette relecture elle-même).
  function remettreLaListeDuNas(evenement) {
    const detail = evenement.detail || {};
    const zone = detail.elt;
    if (!zone || zone.id !== "elements" || !zone.dataset.adresse || typeof window.htmx === "undefined") return;
    if (!detail.requestConfig || String(detail.requestConfig.verb).toLowerCase() !== "post") return;
    window.htmx.ajax("GET", zone.dataset.adresse, {
      source: zone, target: "#elements", select: "#elements", selectOOB: "#lire-setlist", swap: "outerHTML",
    });
  }
  document.addEventListener("htmx:responseError", remettreLaListeDuNas);

  // Chaque proposition est unique (le serveur précise les homonymes : arrangeur, formations…) ; par
  // prudence, un texte qui correspondrait à plusieurs propositions ne désigne aucun morceau.
  function relier(champ) {
    const liste = document.getElementById(champ.getAttribute("list"));
    const cache = champ.form.querySelector("[data-uuid-oeuvre]");
    function mettreAJour() {
      const options = Array.from(liste.options).filter(function (o) { return o.value === champ.value; });
      cache.value = options.length === 1 ? options[0].dataset.uuid : "";
      champ.setCustomValidity(
        champ.value && !cache.value ? "Choisissez un morceau parmi ceux proposés sous le champ." : ""
      );
    }
    champ.addEventListener("input", mettreAJour);
    champ.addEventListener("change", mettreAJour);
    // Champ vide : la bulle du navigateur le dit en français, quelle que soit la langue de l'appareil.
    champ.addEventListener("invalid", function () {
      if (champ.validity.valueMissing) champ.setCustomValidity("Tapez le titre d'un morceau, puis choisissez-le dans la liste.");
    });
    // Après un ajout, le formulaire est remis à zéro : l'œuvre choisie aussi (un champ caché garde sinon
    // sa valeur, et un second clic ajouterait encore la même œuvre).
    champ.form.addEventListener("reset", function () {
      cache.value = "";
      champ.setCustomValidity("");
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-choix-oeuvre]").forEach(relier);
  });
})();
