/*
 * Page d'une setlist (web:setlist) :
 * - glisser-déposer : le nouvel ordre est envoyé au serveur (action=ordre), qui renvoie la liste à jour ;
 * - « Ajouter l'œuvre » : le titre choisi dans la liste proposée donne l'uuid de l'œuvre.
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
      values: { action: "ordre", ordre: JSON.stringify(evenement.detail.ordre) },
    });
  });

  // Chaque proposition est unique (le serveur précise les homonymes : arrangeur, formations…) ; par
  // prudence, un texte qui correspondrait à plusieurs propositions ne désigne aucune œuvre.
  function relier(champ) {
    const liste = document.getElementById(champ.getAttribute("list"));
    const cache = champ.form.querySelector("[data-uuid-oeuvre]");
    function mettreAJour() {
      const options = Array.from(liste.options).filter(function (o) { return o.value === champ.value; });
      cache.value = options.length === 1 ? options[0].dataset.uuid : "";
      champ.setCustomValidity(
        champ.value && !cache.value ? "Choisissez une œuvre parmi celles proposées sous le champ." : ""
      );
    }
    champ.addEventListener("input", mettreAJour);
    champ.addEventListener("change", mettreAJour);
    // Champ vide : la bulle du navigateur le dit en français, quelle que soit la langue de l'appareil.
    champ.addEventListener("invalid", function () {
      if (champ.validity.valueMissing) champ.setCustomValidity("Tapez le titre d'une œuvre, puis choisissez-la dans la liste.");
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
