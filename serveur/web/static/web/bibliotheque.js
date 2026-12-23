/*
 * Bibliothèque (web:bibliotheque) : la recherche et les filtres. La recherche elle-même est faite par htmx.
 * - « Filtres » ouvre et replie le panneau (sans JavaScript, il est ouvert : <noscript> de liste.html) ;
 * - la touche « / » amène le curseur dans la recherche ;
 * - « Retour » et « Suivant » du navigateur : les champs redisent ce qui est dans l'adresse.
 */
(function () {
  "use strict";

  document.addEventListener("click", function (evenement) {
    const bouton = evenement.target.closest(".bouton-filtres");
    if (!bouton) return;
    const panneau = document.getElementById("panneau-filtres");
    panneau.hidden = !panneau.hidden;
    bouton.setAttribute("aria-expanded", String(!panneau.hidden));
    // La bande suit la page, pas le panneau : ouvert depuis le milieu de la liste, il est ramené à l'écran.
    if (!panneau.hidden) panneau.scrollIntoView({ block: "nearest" });
  });

  document.addEventListener("keydown", function (evenement) {
    if (evenement.key !== "/" || evenement.ctrlKey || evenement.metaKey || evenement.altKey) return;
    if (evenement.target.closest("input, select, textarea, [contenteditable], dialog[open]")) return;
    evenement.preventDefault();
    document.getElementById("recherche-q").select();
  });

  // htmx garde la page en mémoire telle qu'écrite par le serveur : ce qui a été tapé ou choisi depuis n'y est pas.
  document.addEventListener("htmx:historyRestore", function () {
    const formulaire = document.querySelector(".recherche-morceaux");
    if (!formulaire) return;
    const demande = new URLSearchParams(location.search);
    for (const champ of formulaire.elements) {
      if (!champ.name) continue;
      const valeur = demande.get(champ.name) || "";
      if (champ.type === "checkbox") champ.checked = valeur === champ.value;
      else champ.value = valeur || (champ.name === "tri" ? "titre" : "");
      if (champ.hasAttribute("data-statut-formation")) champ.disabled = !demande.get("formation");
    }
  });
})();
