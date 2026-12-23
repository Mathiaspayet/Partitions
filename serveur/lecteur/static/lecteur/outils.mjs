/*
 * Les outils d'annotation du lecteur web et leurs choix (architecture §8.4) : les mêmes que dans l'appli
 * (annotations/Outils.kt et Symboles.kt : mêmes couleurs, mêmes tailles, mêmes noms), pour qu'une
 * annotation faite sur l'iPad ressemble à celles de la tablette. tests/js/outils_annotation.test.mjs
 * compare les deux fichiers.
 *
 * Épaisseurs et tailles sont en fraction de la largeur de la page (§5.5).
 */
import { OPACITE_SURLIGNEUR } from "./annotations.mjs";

const NOIR = "#000000";

/** Stylo, texte et symboles. */
export const COULEURS = [
  [NOIR, "Noir"],
  ["#1F4E79", "Bleu"],
  ["#9B2C2C", "Rouge"],
  ["#2F6B3F", "Vert"],
  ["#7A4FA0", "Violet"],
  ["#555555", "Gris"],
];

export const COULEURS_SURLIGNEUR = [
  ["#F2C200", "Jaune"],
  ["#7CC576", "Vert"],
  ["#F49AC1", "Rose"],
  ["#7FB2E5", "Bleu"],
];

export const EPAISSEURS_STYLO = [
  [0.002, "Fin"],
  [0.003, "Moyen"],
  [0.005, "Épais"],
];
export const EPAISSEURS_SURLIGNEUR = [
  [0.012, "Fin"],
  [0.02, "Moyen"],
  [0.03, "Large"],
];
export const TAILLES_TEXTE = [
  [0.02, "Petit"],
  [0.025, "Moyen"],
  [0.035, "Grand"],
];
export const TAILLES_SYMBOLE = [
  [0.03, "Petit"],
  [0.04, "Moyen"],
  [0.06, "Grand"],
];

/** Les dessins de contrats/symboles, dans l'ordre de la palette. */
export const SYMBOLES = [
  ["pp", "Pianissimo"],
  ["p", "Piano"],
  ["mp", "Mezzo piano"],
  ["mf", "Mezzo forte"],
  ["f", "Forte"],
  ["ff", "Fortissimo"],
  ["fff", "Fortississimo"],
  ["sfz", "Sforzando"],
  ["crescendo", "Crescendo"],
  ["decrescendo", "Decrescendo"],
  ["respiration", "Respiration"],
  ["point_orgue", "Point d'orgue"],
  ["accent", "Accent"],
  ["regard", "Regarder le chef"],
  ["fleche_haut", "Flèche vers le haut"],
  ["fleche_bas", "Flèche vers le bas"],
  ["cercle", "Cercle"],
  ["doigte_1", "Doigté 1"],
  ["doigte_2", "Doigté 2"],
  ["doigte_3", "Doigté 3"],
  ["doigte_4", "Doigté 4"],
  ["doigte_5", "Doigté 5"],
  ["diese", "Dièse"],
  ["bemol", "Bémol"],
  ["becarre", "Bécarre"],
];

/** Où un lien arrive sur sa page : hauteur (repère de lecture) et nom. */
export const ARRIVEES = [
  [0.0, "En haut"],
  [0.35, "Au milieu"],
  [0.65, "En bas"],
];
export const LONGUEUR_LIBELLE = 40;

/**
 * Chaque outil : ses choix (couleurs, mesures), le nom de sa taille, et la phrase qui dit comment s'en
 * servir. « geste » : ce que fait un doigt qui glisse (null : il ne sert qu'à toucher la page).
 */
export const OUTILS = {
  stylo: { geste: "encre", type: "trait", couleurs: COULEURS, mesures: EPAISSEURS_STYLO, grandeur: "Épaisseur", aide: "Écrivez sur la page." },
  surligneur: {
    geste: "encre",
    type: "surligneur",
    couleurs: COULEURS_SURLIGNEUR,
    mesures: EPAISSEURS_SURLIGNEUR,
    grandeur: "Épaisseur",
    aide: "Passez sur les mesures à mettre en valeur.",
  },
  gomme: { geste: "gomme", aide: "Passez sur une annotation : elle est effacée en entier." },
  selection: { geste: "lasso", aide: "Entourez des annotations pour les déplacer ou les supprimer." },
  texte: {
    geste: null,
    type: "texte",
    couleurs: COULEURS,
    mesures: TAILLES_TEXTE,
    grandeur: "Taille",
    aide: "Touchez la page à l'endroit du texte, ou un texte à modifier.",
  },
  symbole: {
    geste: null,
    type: "symbole",
    couleurs: COULEURS,
    mesures: TAILLES_SYMBOLE,
    grandeur: "Taille",
    aide: "Touchez la page pour poser le symbole choisi.",
  },
  lien: { geste: "rectangle", type: "lien", aide: "Tracez un rectangle (sur « D.S. », « Coda »…), puis choisissez où il mène." },
};

/** Les choix au départ, comme dans l'appli (ChoixOutils). */
const CHOIX = {
  stylo: { couleur: NOIR, mesure: 0.003 },
  surligneur: { couleur: "#F2C200", mesure: 0.02 },
  texte: { couleur: NOIR, mesure: 0.025 },
  symbole: { couleur: NOIR, mesure: 0.04, symbole: "respiration" },
};

const permise = (choix, valeur) => choix.some(([v]) => v === valeur);

/**
 * Les choix retenus par cet appareil, complétés et vérifiés : {stylo: {couleur, mesure}, …}. « ancienne » :
 * la couleur que retenait la palette d'avant (« rouge »…), gardée pour le stylo et le texte.
 */
export function choixOutils(retenus, ancienne = null) {
  const nom = typeof ancienne === "string" ? ancienne.toLowerCase() : null;
  const reprise = COULEURS.find(([, libelle]) => libelle.toLowerCase() === nom)?.[0];
  const resultat = {};
  for (const [outil, defaut] of Object.entries(CHOIX)) {
    const recu = retenus?.[outil] || {};
    const { couleurs, mesures } = OUTILS[outil];
    const depart = reprise && ["stylo", "texte"].includes(outil) ? { ...defaut, couleur: reprise } : defaut;
    resultat[outil] = {
      couleur: permise(couleurs, recu.couleur) ? recu.couleur : depart.couleur,
      mesure: permise(mesures, recu.mesure) ? recu.mesure : depart.mesure,
    };
    if (outil === "symbole") resultat[outil].symbole = permise(SYMBOLES, recu.symbole) ? recu.symbole : defaut.symbole;
  }
  return resultat;
}

/** Le style d'un trait du stylo ou du surligneur, tel qu'il est enregistré (§5.5). */
export function styleEncre(outil, choix) {
  const { couleur, mesure } = choix[outil];
  return { couleur, epaisseur: mesure, opacite: outil === "surligneur" ? OPACITE_SURLIGNEUR : 1.0 };
}
