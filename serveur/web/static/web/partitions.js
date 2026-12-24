/*
 * Partitions — petites aides JavaScript communes à toutes les pages du site.
 *
 *   Partitions.requete(url, { methode, donnees, formulaire })  fetch avec le jeton CSRF ; renvoie le JSON
 *   Partitions.message(texte, "success" | "error" | "warning" | "info")  affiche un message en haut de page
 *   Partitions.confirmer(texte, { titre, bouton, danger })     Promise<boolean>, dialogue de confirmation
 *
 * Comportements automatiques (attributs HTML, voir /aide/styles/) :
 *   data-fermer-message              ferme le message qui contient le bouton
 *   data-ouvrir-dialogue="id"        ouvre le <dialog id="…"> ; data-fermer-dialogue le referme
 *   data-confirmer="texte"           sur un <form> : demande confirmation avant l'envoi
 *                                    (data-confirmer-bouton="Mettre à la corbeille", data-danger)
 *   data-zone-depot                  zone de dépôt : surbrillance au survol, fichiers déposés
 *                                    placés dans le <input type="file"> qu'elle contient
 *   data-triable                     liste réordonnable (Sortable) : événement « partitions:ordre »
 *   <dialog data-ouvrir>             dialogue ouvert dès le chargement (formulaire renvoyé avec ses erreurs)
 *   data-statut-formation            sur un <select> : actif seulement si le <select name="formation">
 *                                    du même formulaire a une valeur (sinon vidé et désactivé)
 *
 * Aucune dépendance ; htmx (si présent) reçoit lui aussi le jeton CSRF (attribut hx-headers du <body>).
 */
(function () {
  "use strict";

  function jetonCsrf() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content && meta.content !== "NOTPROVIDED") {
      return meta.content;
    }
    const cookie = document.cookie.split("; ").find(function (morceau) {
      return morceau.startsWith("partitions_csrftoken=");
    });
    return cookie ? decodeURIComponent(cookie.split("=")[1]) : "";
  }

  /* Erreur renvoyée par le serveur : { erreur: "<code>", message: "<phrase>" } (contrats/erreurs.json). */
  class ErreurRequete extends Error {
    constructor(message, code, statut, reponse) {
      super(message);
      this.code = code;
      this.statut = statut;
      this.reponse = reponse;
    }
  }

  async function requete(url, options) {
    options = options || {};
    const methode = (options.methode || (options.donnees || options.formulaire ? "POST" : "GET")).toUpperCase();
    const entetes = { Accept: "application/json" };
    let corps;
    if (methode !== "GET" && methode !== "HEAD") {
      entetes["X-CSRFToken"] = jetonCsrf();
    }
    if (options.formulaire) {
      corps = options.formulaire instanceof FormData ? options.formulaire : new FormData(options.formulaire);
    } else if (options.donnees !== undefined) {
      entetes["Content-Type"] = "application/json";
      corps = JSON.stringify(options.donnees);
    }
    let reponse;
    try {
      reponse = await fetch(url, { method: methode, headers: entetes, body: corps, credentials: "same-origin" });
    } catch (erreur) {
      throw new ErreurRequete(
        "Le serveur ne répond pas. Vérifiez la connexion au réseau, puis réessayez.",
        "reseau",
        0,
        null
      );
    }
    const type = reponse.headers.get("Content-Type") || "";
    const contenu = type.includes("application/json") ? await reponse.json().catch(function () { return null; }) : null;
    if (!reponse.ok) {
      const message =
        (contenu && contenu.message) ||
        (reponse.status === 403
          ? "La page a expiré : rechargez-la, puis recommencez."
          : "Le serveur a refusé la demande (erreur " + reponse.status + "). Réessayez dans un instant.");
      throw new ErreurRequete(message, contenu && contenu.erreur, reponse.status, contenu);
    }
    return contenu;
  }

  const ICONES_MESSAGE = { success: "succes", error: "erreur", warning: "attention", info: "info" };

  function icone(nom, taille) {
    const espace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(espace, "svg");
    svg.setAttribute("class", "icone");
    svg.setAttribute("width", taille || 20);
    svg.setAttribute("height", taille || 20);
    svg.setAttribute("aria-hidden", "true");
    const utilisation = document.createElementNS(espace, "use");
    utilisation.setAttribute("href", "#i-" + nom);
    svg.appendChild(utilisation);
    return svg;
  }

  function message(texte, genre) {
    genre = ICONES_MESSAGE[genre] ? genre : "info";
    let zone = document.getElementById("messages");
    if (!zone) {
      zone = document.createElement("div");
      zone.id = "messages";
      zone.className = "messages";
      zone.setAttribute("role", "status");
      zone.setAttribute("aria-live", "polite");
      (document.querySelector("main") || document.body).prepend(zone);
    }
    const bloc = document.createElement("div");
    bloc.className = "message " + genre;
    bloc.appendChild(icone(ICONES_MESSAGE[genre]));
    const span = document.createElement("span");
    span.className = "texte-message";
    span.textContent = texte;
    bloc.appendChild(span);
    const fermer = document.createElement("button");
    fermer.type = "button";
    fermer.className = "bouton-icone";
    fermer.title = "Fermer";
    fermer.setAttribute("aria-label", "Fermer");
    fermer.setAttribute("data-fermer-message", "");
    fermer.appendChild(icone("fermer", 18));
    bloc.appendChild(fermer);
    zone.appendChild(bloc);
    bloc.scrollIntoView({ block: "nearest", behavior: "smooth" });
    return bloc;
  }

  function confirmer(texte, options) {
    options = options || {};
    const dialogue = document.getElementById("dialogue-confirmation");
    if (!dialogue || typeof dialogue.showModal !== "function") {
      return Promise.resolve(window.confirm(texte));
    }
    dialogue.querySelector("h2").textContent = options.titre || "Confirmer";
    dialogue.querySelector("[data-texte]").textContent = texte;
    const oui = dialogue.querySelector("[data-bouton-oui]");
    oui.textContent = options.bouton || "Confirmer";
    oui.classList.toggle("danger", Boolean(options.danger));
    dialogue.returnValue = "";
    return new Promise(function (resoudre) {
      dialogue.addEventListener(
        "close",
        function () {
          resoudre(dialogue.returnValue === "oui");
        },
        { once: true }
      );
      dialogue.showModal();
      oui.focus();
    });
  }

  /* --- Comportements automatiques --------------------------------------------------------- */

  document.addEventListener("click", function (evenement) {
    const cible = evenement.target;

    const fermerMessage = cible.closest("[data-fermer-message]");
    if (fermerMessage) {
      const bloc = fermerMessage.closest(".message");
      if (bloc) bloc.remove();
      return;
    }

    const ouvrir = cible.closest("[data-ouvrir-dialogue]");
    if (ouvrir) {
      const dialogue = document.getElementById(ouvrir.getAttribute("data-ouvrir-dialogue"));
      if (dialogue && typeof dialogue.showModal === "function") {
        evenement.preventDefault();
        // Ouvert depuis un menu : il se replie, et le curseur revient sur son bouton quand on ferme le dialogue.
        const menu = ouvrir.closest("details.deroulant[open]");
        if (menu) {
          menu.querySelector("summary").focus();
          menu.removeAttribute("open");
        }
        dialogue.showModal();
      }
      return;
    }

    const fermerDialogue = cible.closest("[data-fermer-dialogue]");
    if (fermerDialogue) {
      const dialogue = fermerDialogue.closest("dialog");
      if (dialogue) dialogue.close();
      return;
    }

    // Un clic sur le voile (hors de la boîte) ferme le dialogue.
    if (cible instanceof HTMLDialogElement && cible.open) {
      const boite = cible.getBoundingClientRect();
      const dedans =
        evenement.clientX >= boite.left &&
        evenement.clientX <= boite.right &&
        evenement.clientY >= boite.top &&
        evenement.clientY <= boite.bottom;
      if (!dedans) cible.close();
    }

    // Un clic ailleurs referme les menus <details class="deroulant"> ouverts.
    document.querySelectorAll("details.deroulant[open]").forEach(function (menu) {
      if (!menu.contains(cible)) menu.removeAttribute("open");
    });
  });

  document.addEventListener("keydown", function (evenement) {
    if (evenement.key !== "Escape") return;
    document.querySelectorAll("details.deroulant[open]").forEach(function (menu) {
      menu.removeAttribute("open");
      const resume = menu.querySelector("summary");
      if (resume) resume.focus();
    });
  });

  document.addEventListener("submit", function (evenement) {
    const formulaire = evenement.target;
    if (!(formulaire instanceof HTMLFormElement) || !formulaire.hasAttribute("data-confirmer")) return;
    if (formulaire.dataset.confirme === "oui") return;
    evenement.preventDefault();
    const declencheur = evenement.submitter;
    confirmer(formulaire.getAttribute("data-confirmer"), {
      titre: formulaire.getAttribute("data-confirmer-titre") || undefined,
      bouton: formulaire.getAttribute("data-confirmer-bouton") || undefined,
      danger: formulaire.hasAttribute("data-danger"),
    }).then(function (accord) {
      if (!accord) return;
      formulaire.dataset.confirme = "oui";
      if (formulaire.requestSubmit) {
        formulaire.requestSubmit(declencheur || undefined);
      } else {
        formulaire.submit();
      }
      delete formulaire.dataset.confirme;
    });
  });

  function preparerZoneDepot(zone) {
    if (zone.dataset.prete) return;
    zone.dataset.prete = "oui";
    const champ = zone.querySelector('input[type="file"]');
    const resume = zone.querySelector(".fichiers-choisis");
    function afficher() {
      if (!champ || !resume) return;
      const nombre = champ.files.length;
      resume.textContent =
        nombre === 0 ? "" : nombre === 1 ? champ.files[0].name : nombre + " fichiers choisis";
    }
    ["dragenter", "dragover"].forEach(function (nom) {
      zone.addEventListener(nom, function (evenement) {
        evenement.preventDefault();
        zone.classList.add("survol");
      });
    });
    ["dragleave", "dragend", "drop"].forEach(function (nom) {
      zone.addEventListener(nom, function (evenement) {
        if (nom === "dragleave" && zone.contains(evenement.relatedTarget)) return;
        zone.classList.remove("survol");
      });
    });
    zone.addEventListener("drop", function (evenement) {
      evenement.preventDefault();
      if (champ && evenement.dataTransfer && evenement.dataTransfer.files.length) {
        champ.files = evenement.dataTransfer.files;
        champ.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
    if (champ) champ.addEventListener("change", afficher);
  }

  /* « Remplacer le PDF » : la date du fichier choisi, que le formulaire seul n'envoie pas (importation/dates.py). */
  document.addEventListener("change", function (evenement) {
    const champ = evenement.target;
    const date = champ.type === "file" && champ.form && champ.form.querySelector("[data-date-du-fichier]");
    if (date) date.value = champ.files.length ? champ.files[0].lastModified : "";
  });

  /*
   * Listes réordonnables à la main ou au doigt (Sortable, à charger dans la page) :
   *   <ul class="liste" data-triable> <li data-uuid="…"> <span class="poignee">…</span> … </li> </ul>
   * Après un déplacement, la liste émet l'événement « partitions:ordre » avec detail.ordre =
   * la liste des data-uuid dans le nouvel ordre ; à la page de l'enregistrer.
   */
  function preparerListeTriable(liste) {
    if (liste.dataset.prete || typeof window.Sortable === "undefined") return;
    liste.dataset.prete = "oui";
    liste.classList.add("glisser-actif");
    window.Sortable.create(liste, {
      handle: liste.querySelector(".poignee") ? ".poignee" : undefined,
      animation: 150,
      onEnd: function () {
        const ordre = Array.from(liste.children).map(function (element) {
          return element.dataset.uuid;
        });
        liste.dispatchEvent(new CustomEvent("partitions:ordre", { bubbles: true, detail: { ordre: ordre } }));
      },
    });
  }

  function preparer(racine) {
    (racine || document).querySelectorAll("[data-zone-depot]").forEach(preparerZoneDepot);
    (racine || document).querySelectorAll("[data-triable]").forEach(preparerListeTriable);
  }

  /* Le filtre « Statut » dépend de la formation choisie. Écouté à la capture : il est à jour avant que
     htmx ne relise le formulaire (même événement « change »). */
  function majStatutFormation(formulaire) {
    const formation = formulaire.querySelector('select[name="formation"]');
    formulaire.querySelectorAll("[data-statut-formation]").forEach(function (statut) {
      const actif = !!(formation && formation.value);
      statut.disabled = !actif;
      if (!actif) statut.value = "";
      // Tant que le filtre est grisé, son premier choix dit pourquoi.
      statut.options[0].textContent = actif ? "Tous" : "Par formation";
    });
  }

  document.addEventListener(
    "change",
    function (evenement) {
      const cible = evenement.target;
      if (cible instanceof HTMLSelectElement && cible.name === "formation" && cible.form) {
        majStatutFormation(cible.form);
      }
    },
    true
  );

  /*
   * Une page rouverte à un endroit précis (« /comptes/#compte-3 ») a son message tout en haut, hors de l'écran : il
   * suit la page (classe « suivent ») une dizaine de secondes. Une erreur suit jusqu'à ce qu'on la ferme.
   */
  function suivreLaPage(zone) {
    zone.classList.add("suivent");
    document.documentElement.style.setProperty("--haut-messages", zone.offsetHeight + 24 + "px");
  }

  function montrerMessages() {
    const zone = document.getElementById("messages");
    if (!zone || location.hash.length < 2 || !zone.querySelector(".message")) return;
    suivreLaPage(zone);
    const cible = document.getElementById(location.hash.slice(1));
    if (cible) cible.scrollIntoView(); // le navigateur l'avait amenée en haut, là où est maintenant le message
    if (zone.querySelector(".message.error, .message.warning")) return;
    window.setTimeout(function () {
      zone.classList.remove("suivent");
    }, 12000);
  }

  /*
   * Un formulaire refusé revient avec ses erreurs. La première est amenée à l'écran, son champ prêt à être corrigé,
   * même au bas d'une longue page, sous un volet replié ou plus bas dans un dialogue rouvert.
   */
  function montrerErreur() {
    const erreurs = Array.from(document.querySelectorAll(".en-erreur:not([data-exemple]), .erreurs-formulaire")).filter(
      function (element) { return !element.closest("dialog:not([open])"); }
    );
    const cible = erreurs.find(function (element) { return element.classList.contains("en-erreur"); }) || erreurs[0];
    if (!cible) return;
    for (let volet = cible.closest("details"); volet; volet = volet.parentElement.closest("details")) volet.open = true;
    const saisie = cible.querySelector("input:not([type=hidden]), select, textarea");
    if (saisie) saisie.focus({ preventScroll: true });
    const zone = document.getElementById("messages");
    if (zone && zone.querySelector(".message.error")) suivreLaPage(zone);
    const place = cible.getBoundingClientRect();
    const libre = zone && zone.classList.contains("suivent") ? zone.getBoundingClientRect().bottom : 0;
    if (cible.closest("dialog") || place.top < libre || place.bottom > window.innerHeight) cible.scrollIntoView({ block: "center" });
  }

  /*
   * Fenêtres : la barre de boutons reste collée en bas (partitions.css) ; un trait au-dessus dit qu'il reste quelque
   * chose dessous. Mesuré quand la fenêtre s'ouvre, défile, ou que son contenu change de taille.
   */
  function majTrait(fenetre) {
    fenetre.classList.toggle("reste-a-defiler", fenetre.scrollHeight - fenetre.clientHeight - fenetre.scrollTop > 1);
  }

  const mesures = "ResizeObserver" in window && new ResizeObserver(function (entrees) {
    entrees.forEach(function (entree) { majTrait(entree.target.closest("dialog")); });
  });

  function preparerFenetre(fenetre) {
    if (!mesures) return;
    [fenetre].concat(Array.from(fenetre.children)).forEach(function (element) { mesures.observe(element); });
    fenetre.addEventListener("scroll", function () { majTrait(fenetre); }, { passive: true });
  }

  /*
   * Le clavier d'un téléphone couvre le bas de la page sans la raccourcir : la fenêtre se tient dans ce qui reste
   * visible, et le champ où l'on écrit y revient. Page agrandie avec deux doigts : rien ne bouge.
   */
  function suivreLeClavier() {
    const vue = window.visualViewport;
    const page = Math.max(window.innerHeight, document.documentElement.clientHeight);
    const cache = vue.scale > 1.01 ? 0 : page - vue.height;
    const couvert = cache > 1;
    const poser = function (nom, valeur) {
      if (couvert) document.documentElement.style.setProperty(nom, Math.round(valeur) + "px");
      else document.documentElement.style.removeProperty(nom);
    };
    poser("--hauteur-visible", vue.height);
    poser("--haut-cache", vue.offsetTop);
    poser("--bas-cache", cache - vue.offsetTop);
    const champ = document.activeElement;
    if (couvert && champ && champ.closest("dialog.dialogue[open]")) champ.scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("DOMContentLoaded", function () {
    preparer(document);
    document.querySelectorAll("dialog.dialogue").forEach(preparerFenetre);
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", suivreLeClavier);
      window.visualViewport.addEventListener("scroll", suivreLeClavier);
    }
    // « /comptes/#ajouter » : la rangée visée s'ouvre.
    const visee = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
    if (visee && visee.matches("details[data-ouvrir-ancre]")) visee.open = true;
    montrerMessages();
    // Un formulaire renvoyé avec ses erreurs dans un dialogue : le dialogue se rouvre tout seul.
    document.querySelectorAll("dialog[data-ouvrir]").forEach(function (dialogue) {
      if (!dialogue.open && typeof dialogue.showModal === "function") dialogue.showModal();
    });
    montrerErreur();
    // Avec une ancre dans l'adresse, le navigateur retire ensuite le champ des mains : on le rend, page chargée.
    if (location.hash.length > 1) {
      window.addEventListener("load", function () {
        if (document.activeElement === document.body) montrerErreur();
      });
    }
  });
  /*
   * « Retour » après un changement d'apparence : le navigateur (Safari surtout) ressort la page gardée en mémoire, dans
   * les couleurs d'avant. Elle se recharge si une page plus récente de l'onglet n'a pas les mêmes.
   */
  window.addEventListener("pageshow", function (evenement) {
    const ici = document.querySelector('meta[name="color-scheme"]').content;
    try {
      if (evenement.persisted && sessionStorage.getItem("apparence") !== ici) location.reload();
      else sessionStorage.setItem("apparence", ici);
    } catch (erreur) {
      // Stockage refusé par le navigateur : la page garde ses couleurs jusqu'au prochain chargement.
    }
  });

  // Contenus ajoutés par htmx.
  document.addEventListener("htmx:load", function (evenement) {
    preparer(evenement.target);
  });
  /*
   * Session terminée pendant que la page était ouverte (déconnexion dans un autre onglet, NAS
   * redémarré…) : le serveur renvoie vers la page de connexion. Elle ne doit pas s'afficher à la place
   * d'un morceau de page : on y va pour de bon, avec le retour vers la page en cours.
   */
  function adresseConnexion() {
    return (document.body && document.body.dataset.adresseConnexion) || "/comptes/connexion/";
  }

  document.addEventListener("htmx:beforeSwap", function (evenement) {
    const ADRESSE_CONNEXION = adresseConnexion();
    const xhr = evenement.detail.xhr;
    let adresse = null;
    try {
      adresse = xhr && xhr.responseURL ? new URL(xhr.responseURL) : null;
    } catch (erreur) {
      adresse = null;
    }
    if (!adresse || adresse.origin !== location.origin || adresse.pathname !== ADRESSE_CONNEXION) return;
    if (location.pathname === ADRESSE_CONNEXION) return;
    evenement.detail.shouldSwap = false;
    evenement.detail.isError = false;
    location.assign(ADRESSE_CONNEXION + "?next=" + encodeURIComponent(location.pathname + location.search));
  });

  // Une erreur htmx s'affiche comme un message, avec la phrase du serveur si elle existe.
  document.addEventListener("htmx:responseError", function (evenement) {
    const xhr = evenement.detail.xhr;
    let texte =
      xhr && xhr.status === 403
        ? "La page a expiré : rechargez-la, puis recommencez."
        : "Le serveur a refusé la demande. Réessayez dans un instant.";
    try {
      const contenu = JSON.parse(xhr.responseText);
      if (contenu && contenu.message) texte = contenu.message;
    } catch (erreur) {
      /* réponse non JSON : message générique */
    }
    message(texte, "error");
  });
  document.addEventListener("htmx:sendError", function () {
    message("Le serveur ne répond pas. Vérifiez la connexion au réseau, puis réessayez.", "error");
  });

  window.Partitions = {
    jetonCsrf: jetonCsrf,
    requete: requete,
    message: message,
    confirmer: confirmer,
    ErreurRequete: ErreurRequete,
    majStatutFormation: majStatutFormation,
  };
})();
