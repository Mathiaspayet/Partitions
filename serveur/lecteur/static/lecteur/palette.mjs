/*
 * Le contenu changeant de la palette d'annotation (architecture §8.4) : couleurs et tailles de l'outil
 * choisi, les 25 symboles, les annotations entourées, le formulaire d'un lien de saut. Mêmes choix et mêmes
 * mots que la barre de l'appli (annotations/BarreAnnotations.kt). Aucune fenêtre : tout est dans la palette.
 *
 * Ces fonctions fabriquent des éléments ; lecteur.mjs les place et répond aux touchers.
 */
import { ARRIVEES, LONGUEUR_LIBELLE, OUTILS, SYMBOLES } from "./outils.mjs";

const ESPACE_SVG = "http://www.w3.org/2000/svg";

function element(balise, { classe = "", texte = null, ...attributs } = {}, ...enfants) {
  const resultat = document.createElement(balise);
  if (classe) resultat.className = classe;
  if (texte !== null) resultat.textContent = texte;
  for (const [nom, valeur] of Object.entries(attributs)) resultat.setAttribute(nom, valeur);
  resultat.append(...enfants);
  return resultat;
}

function bouton(classe, options, action, ...enfants) {
  const resultat = element("button", { type: "button", classe, ...options }, ...enfants);
  resultat.addEventListener("click", action);
  return resultat;
}

/** Un choix sans texte : son nom se lit à voix haute et dans l'infobulle. */
function choix(classe, nom, choisi, action, ...enfants) {
  return bouton(classe, { title: nom, "aria-label": nom, "aria-pressed": String(choisi) }, action, ...enfants);
}

function groupe(nom, ...enfants) {
  return element("span", { classe: "groupe", role: "group", "aria-label": nom }, ...enfants);
}

const phrase = (texte) => element("p", { classe: "aide-outil", texte });

function dessin(attributs, ...formes) {
  const svg = document.createElementNS(ESPACE_SVG, "svg");
  for (const [nom, valeur] of Object.entries({ ...attributs, "aria-hidden": "true" })) svg.setAttribute(nom, valeur);
  for (const [balise, nom, valeur] of formes) {
    const forme = document.createElementNS(ESPACE_SVG, balise);
    forme.setAttribute(nom, valeur);
    svg.append(forme);
  }
  return svg;
}

/** Une icône du site (web/icones.html, incluse dans la page). */
const icone = (nom, cote = 22) => dessin({ class: "icone", width: cote, height: cote }, ["use", "href", `#i-${nom}`]);

/** Le dessin d'un symbole (chemins SVG de contrats/symboles, boîte 100 × 100). */
const dessinSymbole = (chemins = [], cote) =>
  dessin({ viewBox: "0 0 100 100", width: cote, height: cote }, ...chemins.map((d) => ["path", "d", d]));

/** Ce qui montre une taille : un trait plus ou moins épais, un « A » ou le symbole plus ou moins grand. */
function dessinMesure(outil, rang, { couleur, symbole }, dessins) {
  if (outil === "symbole") return dessinSymbole(dessins[symbole], [18, 25, 34][rang]);
  if (outil === "texte") return element("span", { classe: "exemple-texte", style: `font-size: ${[14, 19, 26][rang]}px`, texte: "A" });
  const hauteur = outil === "surligneur" ? [8, 14, 20][rang] : [2, 4, 7][rang];
  const fond = outil === "surligneur" ? `; background: ${couleur}` : "";
  return element("span", { classe: "exemple-trait", style: `height: ${hauteur}px${fond}` });
}

/** Les réglages d'un outil et la phrase qui dit comment s'en servir ; changer({couleur} ou {mesure}). */
export function panneauOutil({ outil, choisi, dessins, changer }) {
  const { couleurs, mesures, grandeur, aide } = OUTILS[outil];
  const resultat = [];
  if (couleurs) {
    const pastilles = couleurs.map(([couleur, nom]) => {
      const pastille = choix("couleur", nom, couleur === choisi.couleur, () => changer({ couleur }));
      pastille.style.setProperty("--couleur", couleur);
      return pastille;
    });
    const tailles = mesures.map(([mesure, nom], rang) =>
      choix("outil icone-seule", nom, mesure === choisi.mesure, () => changer({ mesure }), dessinMesure(outil, rang, choisi, dessins)),
    );
    resultat.push(groupe("Couleur", ...pastilles), groupe(grandeur, ...tailles));
  }
  return [...resultat, phrase(aide)];
}

/** Les 25 symboles, dessinés comme sur la page. */
export function panneauSymboles({ choisi, dessins, choisir }) {
  return SYMBOLES.map(([nom, libelle]) => choix("outil icone-seule", libelle, nom === choisi, () => choisir(nom), dessinSymbole(dessins[nom], 34)));
}

/** Les annotations entourées au lasso : combien, et ce qu'on peut en faire. */
export function panneauSelection({ nombre, supprimer, deselectionner }) {
  const compte = nombre > 1 ? `${nombre} annotations sélectionnées` : "1 annotation sélectionnée";
  return [
    element("span", { classe: "selection" }, element("strong", { classe: "titre-panneau", texte: compte }), phrase("Faites glisser le cadre pour déplacer.")),
    bouton("outil", { texte: "Supprimer" }, supprimer),
    bouton("outil icone-seule", { title: "Désélectionner", "aria-label": "Désélectionner" }, deselectionner, icone("fermer")),
  ];
}

/**
 * Le formulaire d'un lien de saut. lien = {cible_page, cible_y, libelle}, pages comptées à partir de 0 ;
 * « existe » : il est déjà sur la page. valider({cible_page, cible_y, libelle}), supprimer(), fermer().
 */
export function formulaireLien({ existe, lien, nbPages, valider, supprimer, fermer }) {
  const liste = element("select", { id: "lien-page" });
  for (let page = 0; page < nbPages; page += 1) liste.append(element("option", { value: String(page), texte: `Page ${page + 1} sur ${nbPages}` }));
  liste.value = String(Math.min(lien.cible_page, nbPages - 1));

  // Une hauteur choisie ailleurs (0,42…) reste telle quelle tant qu'on n'y touche pas.
  let hauteur = lien.cible_y;
  const ecart = ([valeur]) => Math.abs(valeur - (lien.cible_y ?? 0));
  const depart = ARRIVEES.reduce((a, b) => (ecart(b) < ecart(a) ? b : a));
  const arrivees = ARRIVEES.map(([valeur, nom]) => {
    const arrivee = bouton("outil", { texte: nom, "aria-pressed": String(valeur === depart[0]) }, () => {
      hauteur = valeur;
      for (const b of arrivees) b.setAttribute("aria-pressed", String(b === arrivee));
    });
    return arrivee;
  });

  const libelle = element("input", {
    type: "text",
    id: "lien-libelle",
    maxlength: LONGUEUR_LIBELLE,
    autocomplete: "off",
    placeholder: "Libellé (facultatif)",
    "aria-label": "Libellé (facultatif)",
    title: "Par exemple « D.S. », « Coda », « Au signe ».",
  });
  libelle.value = lien.libelle || "";

  const actions = [element("button", { type: "submit", classe: "outil principal", texte: existe ? "Enregistrer" : "Créer le lien" })];
  if (existe) actions.push(bouton("outil", { texte: "Supprimer le lien" }, supprimer));
  actions.push(bouton("outil", { texte: "Fermer" }, fermer));

  const formulaire = element(
    "form",
    { classe: "formulaire-lien", "aria-label": existe ? "Modifier le lien" : "Lien de saut" },
    element("strong", { classe: "titre-panneau", texte: existe ? "Modifier le lien" : "Lien de saut" }),
    element("label", { classe: "choix" }, "Mène à la page", liste),
    element("span", { classe: "choix" }, element("span", { texte: "Arrivée sur la page" }), groupe("Arrivée sur la page", ...arrivees)),
    libelle,
    ...actions,
  );
  formulaire.addEventListener("submit", (evenement) => {
    evenement.preventDefault();
    valider({ cible_page: Number(liste.value), cible_y: hauteur, libelle: libelle.value.trim() });
  });
  return [formulaire];
}
