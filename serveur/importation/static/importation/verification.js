/*
 * Page de vérification d'un import (besoins I7 et I8, architecture §5.2).
 *
 * Les données (pages, proposition §5.2, instruments, choix, adresses) arrivent en JSON dans
 * <script id="donnees-verification">. La page montre le document dans l'ordre des pages :
 *   - une fiche « œuvre » avant la première partie de chaque œuvre ;
 *   - une fiche par partie (segment) : bande d'en-tête, vignettes des pages, champs ;
 *   - entre deux pages, une coupure à basculer d'un clic (couper / réunir) ;
 *   - les pages non couvertes (garde, page blanche) en bandeau « Pages ignorées ».
 * Chaque changement est enregistré tout seul (POST …/enregistrer) ; « Valider » confie le rangement au
 * worker et ouvre l'import suivant.
 *
 * Raccourcis (hors des champs) : J/K partie suivante/précédente, N prochaine partie à vérifier,
 * I instrument, P pupitre, T titre de l'œuvre, X écarter la partie, R réunir avec la précédente,
 * C couper avant la page choisie, Entrée agrandir la page, ? aide ; partout : Ctrl+Entrée valider,
 * Échap quitter le champ.
 */
(function () {
  "use strict";

  const racine = document.querySelector("[data-verification]");
  const source = document.getElementById("donnees-verification");
  if (!racine || !source) return;

  const D = JSON.parse(source.textContent);
  const P = D.proposition || {};
  P.oeuvres = Array.isArray(P.oeuvres) ? P.oeuvres : [];
  P.segments = Array.isArray(P.segments) ? P.segments : [];
  P.ensembles = Array.isArray(P.ensembles) ? P.ensembles : [];
  const NB_PAGES = D.import.nb_pages;
  const SEUIL = D.seuil || 0.9;
  const libelleAuto = window.PartitionsLibelles.libelleAuto;

  const barre = document.querySelector("[data-barre]");
  const etatEnregistrement = document.querySelector("[data-etat-enregistrement]");
  const resumeBarre = document.querySelector("[data-resume]");
  const nonRangeesBarre = document.querySelector("[data-non-rangees]");
  const boutonValider = document.querySelector('[data-action="valider"]');
  const dialogueAide = document.getElementById("dialogue-raccourcis");
  const dialoguePage = document.getElementById("dialogue-page");

  const verifiees = new Set(); // débuts des parties touchées par la personne (affichées « Vérifiée »)
  const depliees = new Set(); // débuts des parties dont « Plus de détails » est ouvert : il le reste au rendu suivant
  const partiesOeuvres = new Map(); // uuid d'œuvre existante -> promesse de ses parties
  let courant = 0; // index de la partie mise en avant
  let pageChoisie = null; // page sélectionnée (pour C)
  let minuteurEnregistrement = null;
  let enregistrementEnCours = null;
  let modifie = false;
  let validationEnCours = false;

  /* =========================================================================================
   * Outils
   * ========================================================================================= */

  function normaliser(texte) {
    return (texte || "")
      .toString()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  }

  function el(balise, attributs, enfants) {
    const element = document.createElement(balise);
    Object.entries(attributs || {}).forEach(function ([cle, valeur]) {
      if (valeur === null || valeur === undefined || valeur === false) return;
      if (cle === "classe") element.className = valeur;
      else if (cle === "texte") element.textContent = valeur;
      else if (cle.startsWith("on")) element.addEventListener(cle.slice(2), valeur);
      else element.setAttribute(cle, valeur === true ? "" : valeur);
    });
    (enfants || []).forEach(function (enfant) {
      if (enfant === null || enfant === undefined || enfant === false) return;
      element.appendChild(typeof enfant === "string" ? document.createTextNode(enfant) : enfant);
    });
    return element;
  }

  function icone(nom, taille) {
    const espace = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(espace, "svg");
    svg.setAttribute("class", "icone");
    svg.setAttribute("width", taille || 18);
    svg.setAttribute("height", taille || 18);
    svg.setAttribute("aria-hidden", "true");
    const utilisation = document.createElementNS(espace, "use");
    utilisation.setAttribute("href", "#i-" + nom);
    svg.appendChild(utilisation);
    return svg;
  }

  function imagePage(page, largeur, bande) {
    return D.urls.miniature.replace("__PAGE__", page) + "?largeur=" + largeur + (bande ? "&bande=entete" : "");
  }

  function pages(debut, fin) {
    if (debut === fin) return "page " + (debut + 1);
    return "pages " + (debut + 1) + " à " + (fin + 1);
  }

  function pluriel(nombre, mot, motPluriel) {
    return nombre + " " + (nombre > 1 ? motPluriel || mot + "s" : mot);
  }

  const INSTRUMENTS = D.instruments.map(function (instrument) {
    return Object.assign({}, instrument, {
      cleNom: normaliser(instrument.nom),
      clesSynonymes: (instrument.synonymes || []).map(normaliser),
    });
  });
  const INSTRUMENT_PAR_NOM = new Map(
    INSTRUMENTS.map(function (instrument) {
      return [instrument.cleNom, instrument];
    })
  );

  function instrumentDe(nom) {
    return nom ? INSTRUMENT_PAR_NOM.get(normaliser(nom)) || null : null;
  }

  function chercherInstruments(texte) {
    const cherche = normaliser(texte);
    if (!cherche) return INSTRUMENTS.slice(0, 12);
    const resultats = [];
    INSTRUMENTS.forEach(function (instrument) {
      let rang = null;
      if (instrument.cleNom === cherche) rang = 0;
      else if (instrument.cleNom.startsWith(cherche)) rang = 1;
      else if (instrument.clesSynonymes.some(function (s) { return s === cherche; })) rang = 2;
      else if (instrument.clesSynonymes.some(function (s) { return s.startsWith(cherche); })) rang = 3;
      else if (instrument.cleNom.includes(" " + cherche) || instrument.cleNom.includes(cherche)) rang = 4;
      if (rang !== null) resultats.push([rang, instrument]);
    });
    resultats.sort(function (a, b) {
      return a[0] - b[0] || a[1].nom.localeCompare(b[1].nom, "fr");
    });
    return resultats.slice(0, 12).map(function (paire) {
      return paire[1];
    });
  }

  function libelleAutoDe(segment) {
    const instrument = instrumentDe(segment.instrument);
    return libelleAuto(
      segment,
      instrument ? { nom: instrument.nom, transposition_defaut: instrument.transposition, cle_defaut: instrument.cle } : null
    );
  }

  function libelleSegment(segment) {
    return segment.libelle || libelleAutoDe(segment);
  }

  function oeuvreDe(cle) {
    return P.oeuvres.find(function (oeuvre) {
      return oeuvre.cle === cle;
    });
  }

  function titreOeuvre(oeuvre) {
    if (!oeuvre) return "(morceau inconnu)";
    if (oeuvre.existante && D.existantes[oeuvre.existante]) return D.existantes[oeuvre.existante].titre;
    return oeuvre.titre || "Nouveau morceau sans titre";
  }

  function nouvelleCleOeuvre() {
    let numero = P.oeuvres.length + 1;
    while (oeuvreDe("o" + numero)) numero += 1;
    return "o" + numero;
  }

  function oeuvreVide(cle) {
    return {
      cle: cle, existante: null, titre: "", sous_titre: "", compositeur: "", arrangeur: "", parolier: "",
      genre: "", tonalite: "", annee: null, editeur: "", confiance: {}, candidats: [],
    };
  }

  function segmentVide(debut, fin, oeuvre) {
    return {
      debut: debut, fin: fin, oeuvre: oeuvre, type: "partie", instrument: null, transposition: "", cle: "",
      pupitre: "", tonalite: "", libelle: "", copie_de: null, ecarte: false, remplace: null, couper: null,
      confiance: 0,
    };
  }

  /* Ce que l'analyse a lu sur une page : sert à préremplir une partie créée par une coupure. */
  function preremplir(segment, page) {
    const lu = (D.pages[page] || {}).instrument;
    if (!lu) return segment;
    const instrument = instrumentDe(lu.nom);
    if (!instrument) return segment;
    segment.instrument = instrument.nom;
    segment.transposition = lu.transposition || instrument.transposition || "";
    segment.pupitre = lu.pupitre || "";
    segment.cle = lu.cle || "";
    return segment;
  }

  function trier() {
    P.segments.sort(function (a, b) {
      return a.debut - b.debut || a.fin - b.fin;
    });
  }

  function segmentDeLaPage(page) {
    return P.segments.findIndex(function (segment) {
      return segment.debut <= page && page <= segment.fin;
    });
  }

  function estAVerifier(segment) {
    return !segment.ecarte && !verifiees.has(segment.debut) && (segment.confiance || 0) < SEUIL;
  }

  /* Nombre de feuilles du segment où l'analyse a vu deux pages côte à côte (quoi : « double »), ou plus larges que
     hautes (« paysage »). */
  function compterFeuilles(segment, quoi) {
    return D.pages.slice(segment.debut, segment.fin + 1).filter(function (page) {
      return page[quoi];
    }).length;
  }

  /* Pages doubles coupées en deux ? Le choix de la personne, sinon ce que l'analyse a vu (services.faut_couper). */
  function estCoupee(segment) {
    return typeof segment.couper === "boolean" ? segment.couper : compterFeuilles(segment, "double") > 0;
  }

  /* =========================================================================================
   * Modifications du modèle
   * ========================================================================================= */

  function changer(options) {
    options = options || {};
    modifie = true;
    if (options.segment) {
      options.segment.confiance = 1;
      verifiees.add(options.segment.debut);
    }
    if (options.rendre) rendre(options.focus);
    else mettreAJourResume();
    programmerEnregistrement();
  }

  function couper(page) {
    const index = segmentDeLaPage(page);
    if (index < 0) return;
    const segment = P.segments[index];
    if (page <= segment.debut) return;
    const suite = preremplir(segmentVide(page, segment.fin, segment.oeuvre), page);
    suite.type = segment.type === "conducteur" ? "conducteur" : "partie";
    suite.couper = segment.couper;
    segment.fin = page - 1;
    verifiees.add(segment.debut);
    verifiees.add(page);
    P.segments.splice(index + 1, 0, suite);
    courant = index + 1;
    changer({ rendre: true, focus: "segment-" + page });
    annoncer("Partie coupée avant la page " + (page + 1) + ".");
  }

  function reunir(index) {
    if (index <= 0 || index >= P.segments.length) return;
    const avant = P.segments[index - 1];
    const apres = P.segments[index];
    if (avant.fin + 1 !== apres.debut) return;
    if (typeof avant.couper === "boolean" || typeof apres.couper === "boolean") {
      avant.couper = estCoupee(avant) || estCoupee(apres);
    }
    avant.fin = apres.fin;
    P.segments.splice(index, 1);
    verifiees.delete(apres.debut);
    verifiees.add(avant.debut);
    courant = index - 1;
    changer({ rendre: true, focus: "segment-" + avant.debut });
    annoncer("Pages " + (avant.debut + 1) + " à " + (avant.fin + 1) + " réunies en une seule partie.");
  }

  function basculerCoupure(page) {
    // Une coupure existe avant « page » si une partie commence à cette page et que la précédente finit juste avant.
    const index = P.segments.findIndex(function (segment) {
      return segment.debut === page;
    });
    if (index > 0 && P.segments[index - 1].fin === page - 1) reunir(index);
    else couper(page);
  }

  function ignorerPage(page) {
    const index = segmentDeLaPage(page);
    if (index < 0) return;
    const segment = P.segments[index];
    if (segment.debut === segment.fin) {
      P.segments.splice(index, 1);
    } else if (page === segment.debut) {
      segment.debut += 1;
    } else if (page === segment.fin) {
      segment.fin -= 1;
    } else {
      return;
    }
    changer({ rendre: true, focus: "ignorees-" + page });
    annoncer("La page " + (page + 1) + " est ignorée : elle ne sera pas rangée.");
  }

  function inclure(debut, fin, rattacher) {
    const precedent = P.segments.filter(function (segment) {
      return segment.fin === debut - 1;
    })[0];
    if (rattacher && precedent) {
      precedent.fin = fin;
      verifiees.add(precedent.debut);
      changer({ rendre: true, focus: "segment-" + precedent.debut });
      return;
    }
    let cle = precedent ? precedent.oeuvre : null;
    if (!cle) {
      const suivant = P.segments.find(function (segment) {
        return segment.debut > fin;
      });
      cle = suivant ? suivant.oeuvre : P.oeuvres.length ? P.oeuvres[0].cle : null;
    }
    if (!cle) {
      cle = nouvelleCleOeuvre();
      P.oeuvres.push(oeuvreVide(cle));
    }
    const segment = preremplir(segmentVide(debut, fin, cle), debut);
    segment.confiance = 1;
    verifiees.add(debut);
    P.segments.push(segment);
    trier();
    courant = P.segments.indexOf(segment);
    changer({ rendre: true, focus: "segment-" + debut });
  }

  function basculerEcarte(index) {
    const segment = P.segments[index];
    if (!segment) return;
    segment.ecarte = !segment.ecarte;
    courant = index;
    changer({ rendre: true, focus: "segment-" + segment.debut, segment: segment });
    annoncer(segment.ecarte ? "Partie écartée : elle ne sera pas rangée." : "Partie remise : elle sera rangée.");
  }

  /* =========================================================================================
   * Enregistrement automatique
   * ========================================================================================= */

  function propositionAEnvoyer() {
    // Les œuvres sans partie et sans titre (créées puis abandonnées) ne sont pas envoyées.
    const utilisees = new Set(P.segments.map(function (segment) { return segment.oeuvre; }));
    // Une partie d'une nouvelle œuvre ne remplace rien (le champ n'est montré qu'avec une œuvre existante).
    const rattachees = new Set(
      P.oeuvres.filter(function (oeuvre) { return oeuvre.existante; }).map(function (oeuvre) { return oeuvre.cle; })
    );
    P.segments.forEach(function (segment) {
      if (segment.remplace && !rattachees.has(segment.oeuvre)) segment.remplace = null;
    });
    return {
      oeuvres: P.oeuvres.filter(function (oeuvre) {
        return utilisees.has(oeuvre.cle) || oeuvre.titre || oeuvre.existante;
      }),
      segments: P.segments,
      ensembles: P.ensembles,
    };
  }

  function montrerEtat(texte, genre) {
    if (!etatEnregistrement) return;
    etatEnregistrement.textContent = texte;
    etatEnregistrement.className = "etat-enregistrement" + (genre ? " " + genre : "");
  }

  function programmerEnregistrement() {
    montrerEtat("Pas encore enregistré…", "");
    window.clearTimeout(minuteurEnregistrement);
    minuteurEnregistrement = window.setTimeout(enregistrer, 700);
  }

  async function enregistrer() {
    window.clearTimeout(minuteurEnregistrement);
    if (!modifie) return;
    if (enregistrementEnCours) {
      await enregistrementEnCours.catch(function () {});
    }
    modifie = false;
    montrerEtat("Enregistrement…", "");
    enregistrementEnCours = window.Partitions.requete(D.urls.enregistrer, { donnees: { proposition: propositionAEnvoyer() } });
    try {
      const reponse = await enregistrementEnCours;
      montrerEtat("Enregistré", "succes");
      D.import.sur = Boolean(reponse && reponse.sur);
    } catch (erreur) {
      modifie = true;
      montrerEtat(erreur.message, "danger");
    } finally {
      enregistrementEnCours = null;
    }
  }

  // En quittant la page, ce qui n'est pas encore enregistré part quand même.
  window.addEventListener("pagehide", function () {
    if (!modifie || validationEnCours) return;
    try {
      fetch(D.urls.enregistrer, {
        method: "POST",
        keepalive: true,
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": window.Partitions.jetonCsrf(), Accept: "application/json" },
        body: JSON.stringify({ proposition: propositionAEnvoyer() }),
      });
    } catch (e) {
      /* rien à faire : la page se ferme */
    }
  });

  /* =========================================================================================
   * Rendu
   * ========================================================================================= */

  const zoneAnnonce = el("p", { classe: "visuellement-cache", "aria-live": "polite" });
  document.body.appendChild(zoneAnnonce);
  function annoncer(texte) {
    zoneAnnonce.textContent = texte;
  }

  /* Un champ sous « Plus de détails » replié ne prend pas le curseur : on ouvre d'abord. */
  function deplier(cible) {
    const volet = cible && cible.closest("details");
    if (volet) volet.open = true;
  }

  function rendre(cleFocus) {
    trier();
    const actif = document.activeElement;
    const focusAvant = cleFocus || (actif && actif.dataset ? actif.dataset.focus : null);
    const defilement = window.scrollY;
    const flux = el("div", { classe: "flux-verification" });

    if (D.ensembles.length) flux.appendChild(rendreRepertoire());

    let page = 0;
    const oeuvresMontrees = new Set();
    let oeuvrePrecedente = null;
    P.segments.forEach(function (segment, index) {
      if (segment.debut > page) flux.appendChild(rendreIgnorees(page, segment.debut - 1));
      if (segment.oeuvre !== oeuvrePrecedente) {
        if (!oeuvresMontrees.has(segment.oeuvre)) {
          flux.appendChild(rendreOeuvre(oeuvreDe(segment.oeuvre)));
          oeuvresMontrees.add(segment.oeuvre);
        } else {
          flux.appendChild(rendreRappelOeuvre(oeuvreDe(segment.oeuvre)));
        }
        oeuvrePrecedente = segment.oeuvre;
      }
      if (index > 0 && P.segments[index - 1].fin === segment.debut - 1) {
        flux.appendChild(rendreJonction(index));
      }
      flux.appendChild(rendreSegment(segment, index));
      page = segment.fin + 1;
    });
    if (page < NB_PAGES) flux.appendChild(rendreIgnorees(page, NB_PAGES - 1));
    if (!P.segments.length) {
      flux.appendChild(
        el("div", { classe: "vide compact" }, [
          el("h3", { texte: "Aucune partie à ranger" }),
          el("p", { texte: "Toutes les pages sont ignorées. Faites-en une partie, ou écartez l'import entier." }),
        ])
      );
    }

    racine.replaceChildren(flux);
    window.scrollTo(0, defilement);
    if (focusAvant) {
      const cible = racine.querySelector('[data-focus="' + focusAvant + '"]');
      deplier(cible);
      if (cible) cible.focus({ preventScroll: !cleFocus });
      if (cible && cleFocus) cible.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    marquerCourant(false);
    mettreAJourResume();
  }

  function rendreRepertoire() {
    const cases = D.ensembles.map(function (ensemble) {
      const coche = P.ensembles.includes(ensemble.uuid);
      return el("label", { classe: "puce" + (coche ? " cochee" : "") }, [
        el("input", {
          type: "checkbox",
          checked: coche,
          onchange: function (evenement) {
            if (evenement.target.checked) P.ensembles.push(ensemble.uuid);
            else P.ensembles = P.ensembles.filter(function (u) { return u !== ensemble.uuid; });
            evenement.target.closest(".puce").classList.toggle("cochee", evenement.target.checked);
            changer();
          },
        }),
        ensemble.nom,
      ]);
    });
    return el("div", { classe: "repertoire" }, [
      el("span", { classe: "etiquette", texte: "Ajouter au répertoire de" }),
      el("div", { classe: "puces" }, cases),
    ]);
  }

  function rendreVignette(page, options) {
    options = options || {};
    const infos = D.pages[page] || {};
    const badges = [];
    if (infos.rotation) badges.push(el("span", { classe: "badge", texte: "Tournée " + infos.rotation + "°" }));
    if (infos.double) {
      badges.push(
        options.coupee
          ? el("span", { classe: "badge accent", texte: "En 2 pages" })
          : el("span", { classe: "badge attention", texte: "Page double ?" })
      );
    }
    if (infos.deux_parties) badges.push(el("span", { classe: "badge attention", texte: "Deux parties ?" }));
    const bouton = el(
      "button",
      {
        type: "button",
        classe: "vignette" + (pageChoisie === page ? " choisie" : ""),
        "data-page": page,
        "data-focus": "page-" + page,
        title: "Page " + (page + 1) + " : agrandir (Entrée)",
        "aria-label": "Page " + (page + 1) + (infos.entete ? ". En-tête lu : " + infos.entete : ""),
        onclick: function () {
          pageChoisie = page;
          ouvrirPage(page);
        },
        onfocus: function () {
          pageChoisie = page;
        },
      },
      [
        el("span", { classe: "papier" }, [el("img", { src: imagePage(page, 200), alt: "", loading: "lazy", width: 96, height: 136 })].concat(badges)),
        el("span", { classe: "numero-page", texte: String(page + 1) }),
      ]
    );
    const conteneur = el("div", { classe: "case-vignette" }, [bouton]);
    if (options.ignorable) {
      conteneur.appendChild(
        el("button", {
          type: "button",
          classe: "ignorer-page",
          title: "Ignorer la page " + (page + 1) + " (elle ne sera pas rangée)",
          "aria-label": "Ignorer la page " + (page + 1),
          onclick: function () {
            ignorerPage(page);
          },
        }, [icone("fermer", 14)])
      );
    }
    return conteneur;
  }

  function rendreCoupure(page) {
    return el(
      "button",
      {
        type: "button",
        classe: "coupure",
        "data-focus": "coupure-" + page,
        title: "Couper avant la page " + (page + 1) + " (une nouvelle partie commence)",
        "aria-label": "Couper avant la page " + (page + 1),
        onclick: function () {
          couper(page);
        },
      },
      [el("span", { classe: "ciseaux", "aria-hidden": "true", texte: "✂" })]
    );
  }

  function rendreJonction(index) {
    const avant = P.segments[index - 1];
    const apres = P.segments[index];
    return el("div", { classe: "jonction" }, [
      el(
        "button",
        {
          type: "button",
          classe: "bouton-jonction",
          "data-focus": "jonction-" + apres.debut,
          title: "Supprimer la coupure entre les pages " + (avant.fin + 1) + " et " + (apres.debut + 1) + " (R)",
          "aria-label": "Réunir : supprimer la coupure entre les pages " + (avant.fin + 1) + " et " + (apres.debut + 1),
          onclick: function () {
            reunir(index);
          },
        },
        [el("span", { classe: "ciseaux", "aria-hidden": "true", texte: "✂" }), "Réunir"]
      ),
    ]);
  }

  function rendreIgnorees(debut, fin) {
    const raisons = [];
    for (let page = debut; page <= fin; page += 1) {
      const infos = D.pages[page] || {};
      if (infos.type === "vide") raisons.push("page blanche");
      else if (infos.type === "garde") raisons.push("page de garde");
      else if (infos.sans_portee) raisons.push("sans portée");
    }
    const uniques = Array.from(new Set(raisons));
    const nom = fin > debut ? "Pages " + (debut + 1) + " à " + (fin + 1) + " ignorées" : "Page " + (debut + 1) + " ignorée";
    const vignettes = [];
    for (let page = debut; page <= fin; page += 1) vignettes.push(rendreVignette(page));
    const precedent = P.segments.some(function (segment) {
      return segment.fin === debut - 1;
    });
    return el("section", { classe: "pages-ignorees", "data-focus": "ignorees-" + debut, tabindex: "-1", "aria-label": "Pages ignorées" }, [
      el("div", { classe: "ignorees-entete" }, [
        el("div", {}, [
          el("strong", { texte: nom }),
          uniques.length ? el("span", { classe: "discret", texte: " · " + uniques.join(", ") }) : null,
        ]),
        el("div", { classe: "rangee" }, [
          precedent
            ? el("button", { type: "button", classe: "bouton discret", onclick: function () { inclure(debut, fin, true); } }, ["Ajouter à la partie précédente"])
            : null,
          el("button", { type: "button", classe: "bouton secondaire", onclick: function () { inclure(debut, fin, false); } }, ["En faire une partie"]),
        ]),
      ]),
      el("div", { classe: "pages-segment" }, vignettes),
    ]);
  }

  /* --- Fiche « œuvre » --------------------------------------------------------------------- */

  function champTexte(objet, cle, libelle, options) {
    options = options || {};
    const identifiant = "champ-" + Math.random().toString(36).slice(2, 9);
    const confiance = (objet.confiance || {})[cle];
    const douteux = typeof confiance === "number" && confiance < SEUIL && objet[cle];
    const entree = el("input", {
      id: identifiant,
      type: options.type || "text",
      inputmode: options.inputmode,
      value: objet[cle] === null || objet[cle] === undefined ? "" : String(objet[cle]),
      placeholder: options.placeholder,
      autocomplete: "off",
      maxlength: options.max,
      "data-focus": options.focus,
      "aria-describedby": douteux ? identifiant + "-doute" : null,
      oninput: function (evenement) {
        let valeur = evenement.target.value;
        if (cle === "annee") valeur = valeur.trim() ? parseInt(valeur, 10) || null : null;
        objet[cle] = valeur;
        if (objet.confiance) objet.confiance[cle] = 1;
        if (options.apres) options.apres(valeur);
        changer({ segment: options.segment });
      },
    });
    return el("div", { classe: "champ" + (options.classe ? " " + options.classe : "") }, [
      el("label", { for: identifiant }, [
        libelle,
        douteux ? el("span", { classe: "doute", id: identifiant + "-doute", texte: " · à vérifier" }) : null,
      ]),
      entree,
    ]);
  }

  function rendreOeuvre(oeuvre) {
    if (!oeuvre) return el("div");
    const numero = P.oeuvres.indexOf(oeuvre) + 1;
    const contenu = [];
    if (oeuvre.existante) {
      const existante = D.existantes[oeuvre.existante] || { titre: "Œuvre existante", compositeur: "" };
      contenu.push(
        el("div", { classe: "oeuvre-connue" }, [
          icone("partition", 24),
          el("div", { classe: "texte" }, [
            el("strong", { classe: "titre", texte: existante.titre }),
            el("span", { classe: "valeur", texte: (existante.compositeur ? existante.compositeur + " · " : "") + "Déjà dans la bibliothèque" }),
            el("span", { classe: "valeur petite", texte: "Ses champs vides seront complétés avec ce qui a été lu" }),
          ]),
          el("button", {
            type: "button",
            classe: "bouton discret",
            "data-focus": "oeuvre-" + oeuvre.cle + "-detacher",
            onclick: function () {
              oeuvre.existante_proposee = oeuvre.existante; // vue, et refusée : plus jamais reproposée
              oeuvre.existante = null;
              // Une nouvelle œuvre ne remplace aucune partie : le choix « Nouvelle version d'une
              // partie existante ? » disparaît, sa valeur aussi (sinon elle partirait au serveur).
              oublierRemplacements(oeuvre);
              if (!oeuvre.titre) oeuvre.titre = existante.titre;
              changer({ rendre: true, focus: "oeuvre-" + oeuvre.cle + "-titre" });
            },
          }, ["Créer plutôt un nouveau morceau"]),
        ])
      );
    } else {
      contenu.push(el("p", { classe: "etiquette-oeuvre" }, [el("span", { texte: "Nouveau morceau" })]));
      contenu.push(
        el("div", { classe: "grille-champs oeuvre-champs" }, [
          champTexte(oeuvre, "titre", "Titre", { classe: "large", focus: "oeuvre-" + oeuvre.cle + "-titre", max: 300, apres: rafraichirTitresOeuvre }),
          champTexte(oeuvre, "compositeur", "Compositeur", { max: 200 }),
          champTexte(oeuvre, "arrangeur", "Arrangeur", { max: 200 }),
        ])
      );
      const plus = el("details", { classe: "plus-de-details" }, [
        el("summary", { texte: "Plus de détails" }),
        el("div", { classe: "grille-champs" }, [
          champTexte(oeuvre, "sous_titre", "Sous-titre", { max: 300 }),
          champTexte(oeuvre, "parolier", "Parolier", { max: 200 }),
          champTexte(oeuvre, "genre", "Genre", { max: 100, placeholder: "Marche, jazz, variété…" }),
          champTexte(oeuvre, "tonalite", "Tonalité", { max: 50 }),
          champTexte(oeuvre, "annee", "Année", { type: "text", inputmode: "numeric", max: 4 }),
          champTexte(oeuvre, "editeur", "Éditeur", { max: 200 }),
        ]),
      ]);
      contenu.push(plus);
      contenu.push(rendreCandidats(oeuvre));
    }
    return el("section", { classe: "oeuvre carte", "data-oeuvre": oeuvre.cle, "aria-label": "Œuvre " + numero }, contenu);
  }

  // Les parties de cette œuvre ne remplacent plus rien (œuvre détachée ou rattachée à une autre) :
  // une partie remplacée appartient toujours à l'œuvre existante choisie. La question est à refaire
  // (remplace_propose : ce qui a déjà été proposé, importation/actualisation.py).
  function oublierRemplacement(segment) {
    segment.remplace = null;
    delete segment.remplace_propose;
  }

  function oublierRemplacements(oeuvre) {
    P.segments.forEach(function (segment) {
      if (segment.oeuvre === oeuvre.cle) oublierRemplacement(segment);
    });
  }

  function rattacher(oeuvre, choix) {
    D.existantes[choix.uuid] = { uuid: choix.uuid, titre: choix.titre, compositeur: choix.compositeur || "" };
    if (oeuvre.existante !== choix.uuid) oublierRemplacements(oeuvre);
    oeuvre.existante = choix.uuid;
    changer({ rendre: true, focus: "oeuvre-" + oeuvre.cle + "-detacher" });
    annoncer("Rattaché au morceau « " + choix.titre + " ».");
  }

  function rendreCandidats(oeuvre) {
    const bloc = el("div", { classe: "candidats" });
    const candidats = oeuvre.candidats || [];
    if (candidats.length) {
      bloc.appendChild(el("p", { classe: "etiquette", texte: "Déjà dans la bibliothèque ?" }));
      bloc.appendChild(
        el(
          "div",
          { classe: "puces" },
          candidats.map(function (candidat) {
            return el(
              "button",
              {
                type: "button",
                classe: "puce candidat",
                title: "Ajouter les parties à ce morceau au lieu d'en créer un nouveau",
                onclick: function () {
                  rattacher(oeuvre, candidat);
                },
              },
              [
                icone("lien", 14),
                el("span", { texte: candidat.titre + (candidat.compositeur ? " – " + candidat.compositeur : "") }),
                el("span", { classe: "score", texte: Math.round((candidat.score || 0) * 100) + " %" }),
              ]
            );
          })
        )
      );
    }
    const recherche = el("div", { classe: "recherche-oeuvre", hidden: true }, [
      el("input", {
        type: "search",
        placeholder: "Titre ou compositeur",
        "aria-label": "Chercher un morceau de la bibliothèque",
        oninput: debounce(async function (evenement) {
          const texte = evenement.target.value;
          const resultats = recherche.querySelector(".resultats");
          if (texte.trim().length < 2) {
            resultats.replaceChildren();
            return;
          }
          try {
            const reponse = await window.Partitions.requete(D.urls.chercher_oeuvres + "?q=" + encodeURIComponent(texte));
            resultats.replaceChildren.apply(
              resultats,
              (reponse.oeuvres || []).length
                ? reponse.oeuvres.map(function (choix) {
                    return el("li", {}, [
                      el("button", { type: "button", classe: "bouton-lien", onclick: function () { rattacher(oeuvre, choix); } }, [
                        choix.titre + (choix.compositeur ? " – " + choix.compositeur : ""),
                      ]),
                    ]);
                  })
                : [el("li", { classe: "discret", texte: "Aucun morceau trouvé." })]
            );
          } catch (erreur) {
            resultats.replaceChildren(el("li", { classe: "discret", texte: erreur.message }));
          }
        }, 250),
      }),
      el("ul", { classe: "resultats" }),
    ]);
    bloc.appendChild(
      el("button", {
        type: "button",
        classe: "bouton-lien",
        onclick: function (evenement) {
          recherche.hidden = !recherche.hidden;
          evenement.target.setAttribute("aria-expanded", String(!recherche.hidden));
          if (!recherche.hidden) recherche.querySelector("input").focus();
        },
        "aria-expanded": "false",
      }, [candidats.length ? "Un autre morceau…" : "Rattacher à un morceau existant…"])
    );
    bloc.appendChild(recherche);
    return bloc;
  }

  function rendreRappelOeuvre(oeuvre) {
    return el("p", { classe: "rappel-oeuvre" }, ["Suite de « " + titreOeuvre(oeuvre) + " »"]);
  }

  function rafraichirTitresOeuvre() {
    racine.querySelectorAll("select[data-choix-oeuvre]").forEach(function (liste) {
      Array.from(liste.options).forEach(function (option) {
        const oeuvre = oeuvreDe(option.value);
        if (oeuvre) option.textContent = titreOeuvre(oeuvre);
      });
    });
  }

  /* --- Fiche « partie » ------------------------------------------------------------------- */

  function selectChoix(valeur, choix, options) {
    const identifiant = "champ-" + Math.random().toString(36).slice(2, 9);
    const liste = el(
      "select",
      { id: identifiant, "data-focus": options.focus, onchange: options.onchange },
      choix.map(function (paire) {
        return el("option", { value: paire[0], selected: paire[0] === valeur, texte: paire[1] });
      })
    );
    return el("div", { classe: "champ" + (options.classe ? " " + options.classe : "") }, [el("label", { for: identifiant, texte: options.libelle }), liste]);
  }

  function rendreChampInstrument(segment, index) {
    const identifiant = "instrument-" + index;
    const listeId = "liste-instruments-" + index;
    const entree = el("input", {
      id: identifiant,
      type: "text",
      role: "combobox",
      "aria-autocomplete": "list",
      "aria-expanded": "false",
      "aria-controls": listeId,
      autocomplete: "off",
      spellcheck: "false",
      placeholder: "Choisir",
      value: segment.instrument || "",
      "data-focus": "segment-" + segment.debut + "-instrument",
    });
    const liste = el("ul", { id: listeId, role: "listbox", classe: "combo-liste", hidden: true });
    let actif = -1;
    let resultats = [];

    function ouvrir() {
      resultats = chercherInstruments(entree.value === segment.instrument ? "" : entree.value);
      actif = resultats.length ? 0 : -1;
      liste.replaceChildren.apply(
        liste,
        resultats.length
          ? resultats.map(function (instrument, rang) {
              return el(
                "li",
                {
                  role: "option",
                  id: listeId + "-" + rang,
                  classe: rang === actif ? "actif" : "",
                  "aria-selected": rang === actif ? "true" : "false",
                  onmousedown: function (evenement) {
                    evenement.preventDefault();
                    choisir(instrument);
                  },
                },
                [el("span", { texte: instrument.nom }), el("span", { classe: "famille", texte: instrument.famille })]
              );
            })
          : [el("li", { classe: "aucun", texte: "Aucun instrument de ce nom" })]
      );
      liste.hidden = false;
      entree.setAttribute("aria-expanded", "true");
      entree.setAttribute("aria-activedescendant", actif >= 0 ? listeId + "-" + actif : "");
    }

    function fermer() {
      liste.hidden = true;
      entree.setAttribute("aria-expanded", "false");
      entree.removeAttribute("aria-activedescendant");
    }

    function deplacer(pas) {
      if (liste.hidden) ouvrir();
      if (!resultats.length) return;
      actif = (actif + pas + resultats.length) % resultats.length;
      Array.from(liste.children).forEach(function (option, rang) {
        option.classList.toggle("actif", rang === actif);
        option.setAttribute("aria-selected", rang === actif ? "true" : "false");
      });
      entree.setAttribute("aria-activedescendant", listeId + "-" + actif);
      const option = liste.children[actif];
      if (option) option.scrollIntoView({ block: "nearest" });
    }

    function choisir(instrument) {
      const ancien = instrumentDe(segment.instrument);
      segment.instrument = instrument ? instrument.nom : null;
      entree.value = segment.instrument || "";
      entree.removeAttribute("aria-invalid");
      if (instrument) {
        // La transposition et la clé suivent l'instrument, sauf si elles avaient été choisies à part.
        if (!segment.transposition || (ancien && segment.transposition === ancien.transposition)) {
          segment.transposition = instrument.transposition || "";
        }
        if (!segment.cle || (ancien && segment.cle === ancien.cle)) segment.cle = instrument.cle || "";
      }
      fermer();
      // Mise à jour sur place (pas de nouveau rendu) : le curseur reste où la personne l'a mis.
      const carte = entree.closest("[data-segment]");
      if (carte) {
        const transposition = carte.querySelector('[data-focus="segment-' + segment.debut + '-transposition"]');
        if (transposition) transposition.value = segment.transposition || "";
        const cle = carte.querySelector('[data-focus="segment-' + segment.debut + '-cle"]');
        if (cle) cle.value = segment.cle || "";
      }
      changer({ segment: segment });
      rafraichirTitre(index);
    }

    entree.addEventListener("input", ouvrir);
    entree.addEventListener("focus", function () {
      entree.select();
    });
    entree.addEventListener("keydown", function (evenement) {
      if (evenement.key === "ArrowDown") {
        evenement.preventDefault();
        deplacer(1);
      } else if (evenement.key === "ArrowUp") {
        evenement.preventDefault();
        deplacer(-1);
      } else if (evenement.key === "Enter" && !evenement.ctrlKey && !evenement.metaKey) {
        if (!liste.hidden && resultats[actif]) {
          evenement.preventDefault();
          choisir(resultats[actif]);
        }
      } else if (evenement.key === "Escape" && !liste.hidden) {
        evenement.preventDefault();
        evenement.stopPropagation();
        entree.value = segment.instrument || "";
        fermer();
      }
    });
    entree.addEventListener("blur", function () {
      fermer();
      const texte = entree.value.trim();
      if (texte === (segment.instrument || "")) return;
      if (!texte) {
        choisir(null);
        return;
      }
      const exact = instrumentDe(texte);
      const proches = chercherInstruments(texte);
      if (exact) choisir(exact);
      else if (proches.length === 1) choisir(proches[0]);
      else entree.setAttribute("aria-invalid", "true");
    });

    return el("div", { classe: "champ champ-instrument" }, [
      el("label", { for: identifiant }, ["Instrument ", el("kbd", { texte: "I" })]),
      el("div", { classe: "combo" }, [entree, liste]),
    ]);
  }

  function rendreChampRemplace(segment, oeuvre) {
    const conteneur = el("div", { classe: "champ large" });
    const identifiant = "remplace-" + segment.debut;
    const explication = el("p", { classe: "aide-champ", id: identifiant + "-dates" });
    let connues = [];
    /* De quand sont les deux versions ? Montré pour choisir : la date ne décide jamais toute seule. */
    function expliquer() {
      const enPlace = connues.find(function (partie) { return partie.uuid === segment.remplace; });
      const nouvelle = D.import.date;
      explication.textContent = "";
      explication.hidden = !enPlace || !enPlace.date || !nouvelle; // page ouverte avant une mise à jour : sans dates
      if (explication.hidden) return;
      explication.append("Nouveau : " + nouvelle.texte + " · Déjà rangé : " + enPlace.date.texte + ".");
      // Une date de PDF ne se compare qu'à une date de PDF, une date de fichier qu'à une date de fichier.
      const genre = ["pdf", "fichier"].find(function (g) { return nouvelle[g] && enPlace.date[g]; });
      if (genre && nouvelle[genre] < enPlace.date[genre]) {
        explication.append(
          " ",
          el("strong", { texte: "Ce fichier semble plus ancien." }),
          " Une fois validé, il passera en premier ; la fiche du morceau permet de remettre l'autre en premier."
        );
      }
    }
    const liste = el("select", {
      id: identifiant,
      "aria-describedby": identifiant + "-dates",
      "data-focus": "segment-" + segment.debut + "-remplace",
      onchange: function (evenement) {
        if (segment.remplace) segment.remplace_propose = segment.remplace;
        segment.remplace = evenement.target.value || null;
        changer({ segment: segment });
        expliquer();
        if (!explication.hidden) annoncer(explication.textContent);
      },
    }, [el("option", { value: "", texte: "Non : une partie de plus" })]);
    conteneur.appendChild(el("label", { for: identifiant, texte: "Nouvelle version d'une partie existante ?" }));
    conteneur.appendChild(liste);
    conteneur.appendChild(explication);
    expliquer();
    if (!partiesOeuvres.has(oeuvre.existante)) {
      partiesOeuvres.set(
        oeuvre.existante,
        window.Partitions.requete(D.urls.parties_oeuvre.replace("__UUID__", oeuvre.existante)).then(
          function (reponse) { return reponse.parties || []; },
          function () { return []; }
        )
      );
    }
    partiesOeuvres.get(oeuvre.existante).then(function (parties) {
      parties.forEach(function (partie) {
        liste.appendChild(
          el("option", {
            value: partie.uuid,
            selected: segment.remplace === partie.uuid,
            texte: "Oui, remplace « " + partie.libelle + " » (" + pluriel(partie.nb_pages || 0, "page") + (partie.date ? ", " + partie.date.texte : "") + ")",
          })
        );
      });
      connues = parties;
      expliquer();
    });
    return conteneur;
  }

  /* Deux pages côte à côte sur une feuille A3 : rangées comme deux pages A4, ou laissées telles quelles. Proposé pour
     toute feuille en largeur : l'analyse ne reconnaît pas celle dont une moitié est blanche, ou la pliure mal nette. */
  function rendreCouperEnDeux(segment) {
    const coupee = estCoupee(segment);
    const nombre = segment.fin - segment.debut + 1;
    const pages = nombre + (compterFeuilles(segment, "paysage") || nombre);
    let explication = "Une feuille reste une seule page";
    if (coupee) {
      explication = nombre + (nombre > 1 ? " feuilles → " : " feuille → ") + pages + " pages au plus, sans les moitiés blanches";
    } else if (!compterFeuilles(segment, "double")) {
      explication = "Aucune page double n'a été reconnue ici.";
    }
    const focus = "segment-" + segment.debut + "-couper";
    return el("label", { classe: "couper-en-deux" }, [
      el("input", {
        type: "checkbox",
        checked: coupee,
        "data-focus": focus,
        onchange: function (evenement) {
          segment.couper = evenement.target.checked;
          changer({ rendre: true, focus: focus });
          annoncer(segment.couper ? "Les pages doubles seront coupées en deux." : "Les feuilles resteront entières.");
        },
      }),
      el("span", {}, [
        el("strong", { texte: "Couper les pages doubles en deux" }),
        el("span", { classe: "discret", texte: explication }),
      ]),
    ]);
  }

  /* Où en est la partie. Sûre : rien à dire, le badge est là mais caché. */
  function badgeSegment(segment) {
    let classe = "badge attention point";
    let texte = "";
    if (segment.ecarte) [classe, texte] = ["badge", "Écartée"];
    else if (sansInstrument(segment)) texte = "Instrument à choisir";
    else if (verifiees.has(segment.debut)) [classe, texte] = ["badge accent point", "Vérifiée"];
    else if (estAVerifier(segment)) texte = "À vérifier · " + Math.round((segment.confiance || 0) * 100) + " %";
    return el("span", { classe: classe, texte: texte, hidden: !texte });
  }

  function rendreSegment(segment, index) {
    const titre = libelleSegment(segment);
    const enTete = [
      el("span", { classe: "numero-segment", texte: String(index + 1) }),
      el("div", { classe: "titre-segment" }, [
        el("h3", { texte: titre }),
        el("span", { classe: "discret", texte: pages(segment.debut, segment.fin) }),
      ]),
    ];
    const badges = el("div", { classe: "badges-segment" }, [badgeSegment(segment)]);
    if (segment.copie_de !== null && segment.copie_de !== undefined) {
      badges.appendChild(el("span", { classe: "badge", texte: "Exemplaire en double" }));
    }
    badges.appendChild(
      el("button", {
        type: "button",
        classe: "bouton discret petit-bouton",
        title: segment.ecarte ? "Ranger quand même cette partie (X)" : "Ne pas ranger cette partie (X)",
        onclick: function () {
          basculerEcarte(index);
        },
      }, [segment.ecarte ? "Remettre" : "Écarter"])
    );
    enTete.push(badges);

    // Pages de la partie, avec une coupure possible entre chaque page.
    const vignettes = [];
    for (let page = segment.debut; page <= segment.fin; page += 1) {
      if (page > segment.debut) vignettes.push(rendreCoupure(page));
      vignettes.push(
        rendreVignette(page, {
          ignorable: !segment.ecarte && (page === segment.debut || page === segment.fin),
          coupee: !segment.ecarte && estCoupee(segment),
        })
      );
    }
    const infosDebut = D.pages[segment.debut] || {};
    const visuel = el("div", { classe: "segment-visuel" }, [
      el("button", {
        type: "button",
        classe: "bande-entete",
        title: "Agrandir la page " + (segment.debut + 1),
        "aria-label": "En-tête de la page " + (segment.debut + 1) + (infosDebut.entete ? " : " + infosDebut.entete : ""),
        onclick: function () {
          ouvrirPage(segment.debut);
        },
      }, [el("img", { src: imagePage(segment.debut, 800, true), alt: "", loading: "lazy" })]),
      el("div", { classe: "pages-segment" }, vignettes),
    ]);

    const aCouper = compterFeuilles(segment, "paysage") || compterFeuilles(segment, "double") || estCoupee(segment);
    if (!segment.ecarte && aCouper) {
      visuel.appendChild(rendreCouperEnDeux(segment));
    }

    const corps = [visuel];
    if (!segment.ecarte) {
      const oeuvre = oeuvreDe(segment.oeuvre);
      const choixOeuvres = P.oeuvres.map(function (o) {
        return [o.cle, titreOeuvre(o)];
      });
      choixOeuvres.push(["__nouvelle__", "+ Nouveau morceau…"]);
      const champs = [
        rendreChampInstrument(segment, index),
        selectChoix(segment.transposition || "", D.choix.transpositions, {
          libelle: "Transposition",
          focus: "segment-" + segment.debut + "-transposition",
          onchange: function (evenement) {
            segment.transposition = evenement.target.value;
            changer({ segment: segment });
            rafraichirTitre(index);
          },
        }),
        champTexte(segment, "pupitre", "Pupitre", {
          focus: "segment-" + segment.debut + "-pupitre",
          placeholder: "1, 2, 1 & 2…",
          max: 20,
          segment: segment,
          apres: function () { rafraichirTitre(index); },
        }),
        selectChoix(segment.cle || "", D.choix.cles, {
          libelle: "Clé",
          focus: "segment-" + segment.debut + "-cle",
          onchange: function (evenement) {
            segment.cle = evenement.target.value;
            changer({ segment: segment });
            rafraichirTitre(index);
          },
        }),
        selectChoix(segment.type || "partie", D.choix.types, {
          libelle: "Type",
          focus: "segment-" + segment.debut + "-type",
          onchange: function (evenement) {
            segment.type = evenement.target.value;
            changer({ segment: segment });
            rafraichirTitre(index);
          },
        }),
        champTexte(segment, "tonalite", "Tonalité", {
          focus: "segment-" + segment.debut + "-tonalite",
          placeholder: "Pour une grille : Sol, Fa mineur…",
          max: 50,
          segment: segment,
          apres: function () { rafraichirTitre(index); },
        }),
        selectChoix(segment.oeuvre, choixOeuvres, {
          libelle: "Œuvre",
          classe: "large",
          focus: "segment-" + segment.debut + "-oeuvre",
          onchange: function (evenement) {
            let cle = evenement.target.value;
            let focus = "segment-" + segment.debut + "-oeuvre";
            if (cle === "__nouvelle__") {
              cle = nouvelleCleOeuvre();
              P.oeuvres.push(oeuvreVide(cle));
              focus = "oeuvre-" + cle + "-titre";
            }
            segment.oeuvre = cle;
            oublierRemplacement(segment);
            changer({ rendre: true, focus: focus, segment: segment });
          },
        }),
        champTexte(segment, "libelle", "Libellé affiché", {
          focus: "segment-" + segment.debut + "-libelle",
          placeholder: libelleAutoDe(segment),
          max: 200,
          classe: "large",
          segment: segment,
          apres: function () { rafraichirTitre(index); },
        }),
      ];
      champs[1].querySelector("select").setAttribute("data-choix", "transposition");
      champs[6].querySelector("select").setAttribute("data-choix-oeuvre", "");
      champs[2].querySelector("label").appendChild(el("kbd", { texte: "P" }));
      // Ce qui se vérifie à chaque partie reste visible ; le reste se déplie, ouvert s'il dit quelque chose de particulier.
      const ouvert = depliees.has(segment.debut) || segment.type !== "partie" || segment.tonalite || segment.libelle;
      const plus = el("details", { classe: "plus-de-details", open: Boolean(ouvert) }, [
        el("summary", { texte: "Plus de détails" }),
        el("div", { classe: "grille-champs" }, champs.slice(4)),
      ]);
      plus.addEventListener("toggle", function () {
        if (plus.open) depliees.add(segment.debut);
        else depliees.delete(segment.debut);
      });
      corps.push(
        el("div", { classe: "segment-champs" }, [
          el("div", { classe: "grille-champs" }, champs.slice(0, 4).concat(oeuvre && oeuvre.existante ? [rendreChampRemplace(segment, oeuvre)] : [])),
          plus,
        ])
      );
    } else {
      corps.push(
        el("p", { classe: "segment-ecarte discret" }, [
          segment.copie_de !== null && segment.copie_de !== undefined
            ? "Exemplaire en double : il ne sera pas rangé."
            : "Cette partie ne sera pas rangée.",
        ])
      );
    }

    return el(
      "article",
      {
        classe: "fiche-partie carte" + (segment.ecarte ? " ecarte" : "") + (estAVerifier(segment) ? " a-verifier" : ""),
        "data-segment": index,
        "data-focus": "segment-" + segment.debut,
        tabindex: "-1",
        "aria-label": "Partie " + (index + 1) + " : " + titre + ", " + pages(segment.debut, segment.fin),
        onfocusin: function () {
          if (courant !== index) {
            courant = index;
            marquerCourant(false);
          }
        },
      },
      [el("header", { classe: "segment-entete" }, enTete), el("div", { classe: "segment-corps" }, corps)]
    );
  }

  /* Une partie d'instrument sans instrument : rangée quand même (« Partie »), mais signalée. */
  function sansInstrument(segment) {
    return segment.type === "partie" && !segment.instrument;
  }

  function rafraichirTitre(index) {
    const segment = P.segments[index];
    const carte = racine.querySelector('[data-segment="' + index + '"]');
    if (!segment || !carte) return;
    const titre = libelleSegment(segment);
    carte.querySelector(".titre-segment h3").textContent = titre;
    const libelle = carte.querySelector('[data-focus="segment-' + segment.debut + '-libelle"]');
    if (libelle) libelle.placeholder = libelleAutoDe(segment);
    const badge = carte.querySelector(".badges-segment .badge");
    if (badge && !segment.ecarte) badge.replaceWith(badgeSegment(segment));
    carte.classList.remove("a-verifier");
  }

  function marquerCourant(defiler) {
    racine.querySelectorAll(".fiche-partie.courant").forEach(function (carte) {
      carte.classList.remove("courant");
    });
    const carte = racine.querySelector('[data-segment="' + courant + '"]');
    if (!carte) return;
    carte.classList.add("courant");
    if (defiler) {
      carte.focus({ preventScroll: true });
      carte.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  function mettreAJourResume() {
    const gardees = P.segments.filter(function (segment) { return !segment.ecarte; });
    const oeuvres = new Set(gardees.map(function (segment) { return segment.oeuvre; }));
    let couvertes = 0;
    P.segments.forEach(function (segment) { couvertes += segment.fin - segment.debut + 1; });
    const ignorees = NB_PAGES - couvertes;
    const aVerifier = P.segments.filter(estAVerifier).length;
    const ecartees = P.segments.length - gardees.length;
    const nonRangees = [];
    if (ignorees > 0) nonRangees.push(pluriel(ignorees, "page ignorée", "pages ignorées"));
    if (ecartees > 0) nonRangees.push(pluriel(ecartees, "partie écartée", "parties écartées"));
    if (resumeBarre) {
      resumeBarre.replaceChildren(
        el("strong", { texte: pluriel(gardees.length, "partie") + (oeuvres.size > 1 ? ", " + oeuvres.size + " morceaux" : "") }),
        aVerifier ? el("span", { classe: "badge attention point marge-gauche", texte: pluriel(aVerifier, "à vérifier", "à vérifier") }) : ""
      );
    }
    // Ce qui ne sera pas rangé se lit à côté de « Valider », au téléphone aussi.
    if (nonRangeesBarre) nonRangeesBarre.textContent = nonRangees.join(" · ");
    if (boutonValider) boutonValider.disabled = gardees.length === 0 || validationEnCours;
  }

  /* =========================================================================================
   * Agrandissement d'une page
   * ========================================================================================= */

  let pageOuverte = null;

  function ouvrirPage(page) {
    if (!dialoguePage) return;
    pageOuverte = page;
    pageChoisie = page;
    const image = dialoguePage.querySelector("[data-image-page]");
    image.src = imagePage(page, 800);
    image.alt = "Page " + (page + 1);
    const index = segmentDeLaPage(page);
    const infos = D.pages[page] || {};
    dialoguePage.querySelector("[data-titre-page]").textContent =
      "Page " + (page + 1) + " sur " + NB_PAGES + (index >= 0 ? " · partie " + (index + 1) + " : " + libelleSegment(P.segments[index]) : " · ignorée");
    dialoguePage.querySelector("[data-entete-page]").textContent = infos.entete ? "En-tête lu : " + infos.entete : "";
    const coupe = page > 0 && P.segments.some(function (segment, rang) {
      return segment.debut === page && rang > 0 && P.segments[rang - 1].fin === page - 1;
    });
    const boutonCoupure = dialoguePage.querySelector("[data-coupure-page]");
    boutonCoupure.hidden = page === 0 || index < 0;
    boutonCoupure.textContent = coupe ? "Réunir avec la page précédente (C)" : "Couper avant cette page (C)";
    dialoguePage.querySelector('[data-page-pas="-1"]').disabled = page === 0;
    dialoguePage.querySelector('[data-page-pas="1"]').disabled = page >= NB_PAGES - 1;
    if (!dialoguePage.open) dialoguePage.showModal();
  }

  if (dialoguePage) {
    dialoguePage.addEventListener("click", function (evenement) {
      const pas = evenement.target.closest("[data-page-pas]");
      if (pas && pageOuverte !== null) {
        ouvrirPage(Math.min(NB_PAGES - 1, Math.max(0, pageOuverte + parseInt(pas.dataset.pagePas, 10))));
        return;
      }
      if (evenement.target.closest("[data-coupure-page]") && pageOuverte !== null) {
        basculerCoupure(pageOuverte);
        ouvrirPage(pageOuverte);
      }
    });
    dialoguePage.addEventListener("keydown", function (evenement) {
      if (pageOuverte === null) return;
      if (evenement.key === "ArrowRight" && pageOuverte < NB_PAGES - 1) {
        evenement.preventDefault();
        ouvrirPage(pageOuverte + 1);
      } else if (evenement.key === "ArrowLeft" && pageOuverte > 0) {
        evenement.preventDefault();
        ouvrirPage(pageOuverte - 1);
      } else if ((evenement.key === "c" || evenement.key === "C") && pageOuverte > 0 && segmentDeLaPage(pageOuverte) >= 0) {
        evenement.preventDefault();
        basculerCoupure(pageOuverte);
        ouvrirPage(pageOuverte);
      }
    });
    dialoguePage.addEventListener("close", function () {
      const vignette = racine.querySelector('[data-focus="page-' + pageOuverte + '"]');
      if (vignette) vignette.focus();
      pageOuverte = null;
    });
  }

  /* =========================================================================================
   * Validation et écart
   * ========================================================================================= */

  async function valider() {
    if (validationEnCours) return;
    const invalide = racine.querySelector('input[aria-invalid="true"]');
    if (invalide) {
      invalide.focus();
      window.Partitions.message("Un instrument n'est pas dans la liste : choisissez-le dans la liste proposée, puis validez.", "error");
      return;
    }
    const sansTitre = P.oeuvres.find(function (oeuvre) {
      return !oeuvre.existante && !(oeuvre.titre || "").trim() && P.segments.some(function (s) { return s.oeuvre === oeuvre.cle && !s.ecarte; });
    });
    if (sansTitre) {
      const champ = racine.querySelector('[data-focus="oeuvre-' + sansTitre.cle + '-titre"]');
      if (champ) champ.focus();
      window.Partitions.message("Un morceau n'a pas de titre : donnez-lui un titre ou rattachez-le à un morceau existant.", "error");
      return;
    }
    validationEnCours = true;
    window.clearTimeout(minuteurEnregistrement);
    boutonValider.disabled = true;
    boutonValider.classList.add("en-cours");
    montrerEtat("Validation…", "");
    try {
      const reponse = await window.Partitions.requete(D.urls.valider, { donnees: { proposition: propositionAEnvoyer() } });
      modifie = false;
      window.location.assign(reponse.suivant || D.urls.liste);
    } catch (erreur) {
      validationEnCours = false;
      boutonValider.disabled = false;
      boutonValider.classList.remove("en-cours");
      montrerEtat("Pas encore validé", "danger");
      window.Partitions.message(erreur.message, "error");
    }
  }

  async function ecarterImport() {
    const accord = await window.Partitions.confirmer(
      "Rien de cet import ne sera rangé dans la bibliothèque. L'original reste dans le dossier Originaux, et vous pourrez reprendre l'import plus tard.",
      { titre: "Écarter cet import ?", bouton: "Écarter l'import", danger: true }
    );
    if (!accord) return;
    validationEnCours = true;
    try {
      const reponse = await window.Partitions.requete(D.urls.ecarter, { methode: "POST", donnees: {} });
      window.location.assign(reponse.suivant || D.urls.liste);
    } catch (erreur) {
      validationEnCours = false;
      window.Partitions.message(erreur.message, "error");
    }
  }

  document.addEventListener("click", function (evenement) {
    const action = evenement.target.closest("[data-action]");
    if (!action) return;
    if (action.dataset.action === "valider") valider();
    else if (action.dataset.action === "ecarter-import") ecarterImport();
    else if (action.dataset.action === "raccourcis" && dialogueAide) dialogueAide.showModal();
  });

  /* =========================================================================================
   * Clavier
   * ========================================================================================= */

  function allerA(index) {
    if (!P.segments.length) return;
    courant = Math.max(0, Math.min(P.segments.length - 1, index));
    marquerCourant(true);
  }

  function focaliser(cle) {
    const cible = racine.querySelector('[data-focus="' + cle + '"]');
    deplier(cible);
    if (cible) {
      cible.focus();
      cible.scrollIntoView({ block: "center", behavior: "smooth" });
      return true;
    }
    return false;
  }

  document.addEventListener("keydown", function (evenement) {
    if ((evenement.ctrlKey || evenement.metaKey) && evenement.key === "Enter") {
      evenement.preventDefault();
      valider();
      return;
    }
    if (document.querySelector("dialog[open]")) return;
    const cible = evenement.target;
    const dansChamp = cible.closest && cible.closest("input, select, textarea, [contenteditable]");
    if (dansChamp) {
      if (evenement.key === "Escape") {
        const carte = cible.closest("[data-segment]") || cible.closest(".oeuvre");
        cible.blur();
        if (carte && carte.matches("[data-segment]")) carte.focus({ preventScroll: true });
      }
      return;
    }
    if (evenement.ctrlKey || evenement.metaKey || evenement.altKey) return;
    const segment = P.segments[courant];
    switch (evenement.key) {
      case "j":
      case "J":
        evenement.preventDefault();
        allerA(courant + 1);
        break;
      case "k":
      case "K":
        evenement.preventDefault();
        allerA(courant - 1);
        break;
      case "n":
      case "N": {
        evenement.preventDefault();
        const total = P.segments.length;
        for (let pas = 1; pas <= total; pas += 1) {
          const rang = (courant + pas) % total;
          if (estAVerifier(P.segments[rang])) {
            allerA(rang);
            return;
          }
        }
        annoncer("Plus aucune partie à vérifier.");
        window.Partitions.message("Toutes les parties ont été vérifiées : vous pouvez valider (Ctrl + Entrée).", "success");
        break;
      }
      case "i":
      case "I":
        if (segment) {
          evenement.preventDefault();
          focaliser("segment-" + segment.debut + "-instrument");
        }
        break;
      case "p":
      case "P":
        if (segment) {
          evenement.preventDefault();
          focaliser("segment-" + segment.debut + "-pupitre");
        }
        break;
      case "t":
      case "T":
        if (segment) {
          evenement.preventDefault();
          if (!focaliser("oeuvre-" + segment.oeuvre + "-titre")) focaliser("segment-" + segment.debut + "-oeuvre");
        }
        break;
      case "x":
      case "X":
        if (segment) {
          evenement.preventDefault();
          basculerEcarte(courant);
        }
        break;
      case "r":
      case "R":
        if (segment) {
          evenement.preventDefault();
          reunir(courant);
        }
        break;
      case "c":
      case "C":
        if (pageChoisie !== null && pageChoisie > 0 && segmentDeLaPage(pageChoisie) >= 0) {
          evenement.preventDefault();
          basculerCoupure(pageChoisie);
        }
        break;
      case "?":
        if (dialogueAide) {
          evenement.preventDefault();
          dialogueAide.showModal();
        }
        break;
      default:
        break;
    }
  });

  function debounce(fonction, delai) {
    let minuteur = null;
    return function () {
      const argumentsRecus = arguments;
      const contexte = this;
      window.clearTimeout(minuteur);
      minuteur = window.setTimeout(function () {
        fonction.apply(contexte, argumentsRecus);
      }, delai);
    };
  }

  /* --- Démarrage ----------------------------------------------------------------------------- */
  courant = Math.max(0, P.segments.findIndex(estAVerifier));
  rendre();
  if (barre) barre.hidden = false;
  montrerEtat("", "");
})();
