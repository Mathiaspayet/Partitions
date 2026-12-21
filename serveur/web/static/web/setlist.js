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

  function relier(champ) {
    const liste = document.getElementById(champ.getAttribute("list"));
    const cache = champ.form.querySelector("[data-uuid-oeuvre]");
    function mettreAJour() {
      const option = Array.from(liste.options).find(function (o) { return o.value === champ.value; });
      cache.value = option ? option.dataset.uuid : "";
    }
    champ.addEventListener("input", mettreAJour);
    champ.addEventListener("change", mettreAJour);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-choix-oeuvre]").forEach(relier);
  });
})();
