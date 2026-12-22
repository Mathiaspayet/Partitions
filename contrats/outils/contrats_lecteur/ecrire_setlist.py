"""Contrat contrats/setlist.json : valeurs attendues écrites à la main."""
import sys

from formater import ecrire

G, D, H, B, P, DEF = "gauche", "droite", "haut", "bas", "entiere", "defilement"
S = {"type": "suivante"}
PR = {"type": "precedente"}
RT = {"type": "retour"}
MS = {"type": "morceau_suivant"}
MP = {"type": "morceau_precedent"}
TROMPETTE = "Trompette en Sib 2"
RECUE_AILLEURS = "Partition reçue sur une autre tablette, pas encore rangée"


def ALLER(element, position=None):
    commande = {"type": "aller_a", "element": element}
    if position is not None:
        commande["position"] = position
    return commande


def L(depuis, cible_page, cible_y=0.0):
    return {"type": "lien", "depuis": depuis, "cible_page": cible_page, "cible_y": cible_y}


def R(position, demi=False, decalage=None):
    return {"position": position, "demi": demi, "decalage": decalage}


def BD(texte, note=None, enchainer=False):
    return {"texte": texte, "note": note, "enchainer": enchainer}


def e(element, position, ecran, repere, bandeau=None, demi=False, bord=None, retour=None, decalage=None):
    etape = {"element": element, "position": position, "demi": demi}
    if decalage is not None:
        etape["decalage"] = decalage
    etape.update(retour=retour, bord=bord, ecran=ecran, special=None, repere=repere, bandeau=bandeau)
    return etape


def sp(element, titre, motif, repere, bandeau=None, bord=None):
    return {"element": element, "position": None, "demi": False, "retour": None, "bord": bord, "ecran": [],
            "special": {"titre": titre, "motif": motif}, "repere": repere, "bandeau": bandeau}


def morceau(cle, nature, etat, titre, numero, total, libelle="", note="", enchainer=False, partie=None, positions=None, motif=""):
    return {"cle": cle, "type": nature, "etat": etat, "titre": titre, "libelle": libelle, "numero": numero, "total": total,
            "note": note, "enchainer": enchainer, "partie": partie, "positions": positions, "motif": motif}


# --- Préparation --------------------------------------------------------------------------------
TOUS = {
    "elements": [
        {"cle": "e1", "type": "oeuvre", "oeuvre": "o1", "note": "Départ au signe", "enchainer": True},
        {"cle": "e2", "type": "pause", "texte": "Entracte"},
        {"cle": "e3", "type": "oeuvre", "oeuvre": "o2", "note": ""},
        {"cle": "e4", "type": "oeuvre", "oeuvre": "o3"},
        {"cle": "e5", "type": "oeuvre", "oeuvre": "o4"},
        {"cle": "e6", "type": "oeuvre", "oeuvre": "o5"},
        {"cle": "e7", "type": "oeuvre", "oeuvre": "o6"},
        {"cle": "e8", "type": "fichier", "import": "i1", "titre": "Africa (reçue)"},
        {"cle": "e9", "type": "fichier", "import": "i2", "titre": "Gabriel's Oboe (reçue)"},
        {"cle": "e10", "type": "texte", "texte": "Présentation des musiciens"},
        {"cle": "e11", "type": "video", "adresse": "inconnue"},
        {"cle": "e12", "type": "pause"},
        {"cle": "e13", "type": "oeuvre", "oeuvre": "o7"},
    ],
    "oeuvres": {
        "o1": {"titre": "Africa", "supprime": False},
        "o2": {"titre": "Boléro", "supprime": False},
        "o3": {"titre": "Caravan", "supprime": False},
        "o4": {"titre": "Duke's Place", "supprime": False},
        "o5": {"titre": "Europa", "supprime": True},
        "o7": {"titre": "Fly Me to the Moon", "supprime": False},
    },
    "ma_partie": {"o1": "p1", "o2": "tacet", "o3": None, "o4": "p4", "o5": "p5", "o6": "p6", "o7": "p7"},
    "parties": {
        "p1": {"libelle": TROMPETTE, "nb_pages": 2, "ordre_lecture": None, "disponible": True},
        "p4": {"libelle": "Trompette en Sib 1", "nb_pages": 3, "ordre_lecture": None, "disponible": False},
        "p5": {"libelle": TROMPETTE, "nb_pages": 1, "ordre_lecture": None, "disponible": True},
        "p6": {"libelle": TROMPETTE, "nb_pages": 1, "ordre_lecture": None, "disponible": True},
        "p7": {"libelle": TROMPETTE, "nb_pages": 3, "ordre_lecture": [0, 1, 0, 2], "disponible": True},
    },
    "recues": {"i1": {"nb_pages": 1}},
}
PREPARATION = [
    {"nom": "tous les états d'élément", "entree": TOUS, "attendu": [
        morceau("e1", "oeuvre", "partie", "Africa", 1, 9, libelle=TROMPETTE, note="Départ au signe", enchainer=True, partie="p1", positions=[0, 1]),
        morceau("e2", "pause", "pause", "Entracte", None, 9),
        morceau("e3", "oeuvre", "tacet", "Boléro", 2, 9, motif="Tacet"),
        morceau("e4", "oeuvre", "sans_partie", "Caravan", 3, 9, motif="Pas de partie"),
        morceau("e5", "oeuvre", "fichier_manquant", "Duke's Place", 4, 9, libelle="Trompette en Sib 1", partie="p4", motif="Partition manquante"),
        morceau("e6", "oeuvre", "corbeille", "Europa", 5, 9, motif="À la corbeille"),
        morceau("e7", "oeuvre", "supprimee", "Œuvre supprimée", 6, 9),
        morceau("e8", "fichier", "recue", "Africa (reçue)", 7, 9, positions=[0]),
        morceau("e9", "fichier", "recue_absente", "Gabriel's Oboe (reçue)", 8, 9, motif=RECUE_AILLEURS),
        morceau("e10", "texte", "texte", "Présentation des musiciens", None, 9),
        morceau("e12", "pause", "pause", "Pause", None, 9),
        morceau("e13", "oeuvre", "partie", "Fly Me to the Moon", 9, 9, libelle=TROMPETTE, partie="p7", positions=[0, 1, 0, 2]),
    ], "explication": (
        "e11 (type inconnu) est sauté. Seuls les éléments « oeuvre » et « fichier » sont numérotés. Une œuvre à la "
        "corbeille l'emporte sur sa partie ; une œuvre purgée (absente) devient « Œuvre supprimée ».")},
    {"nom": "setlist vide", "entree": {"elements": [], "oeuvres": {}, "ma_partie": {}, "parties": {}, "recues": {}}, "attendu": []},
    {"nom": "seulement des types inconnus", "entree": {
        "elements": [{"cle": "x", "type": "video"}, {"cle": "y", "type": "pupitre"}], "oeuvres": {}, "ma_partie": {}, "parties": {}, "recues": {}},
        "attendu": []},
    {"nom": "valeurs par défaut : note vide, sans enchaîner, texte vide", "entree": {
        "elements": [{"cle": "a", "type": "oeuvre", "oeuvre": "o1", "note": None}, {"cle": "b", "type": "texte"}],
        "oeuvres": {"o1": {"titre": "Africa", "supprime": False}}, "ma_partie": {"o1": "p1"},
        "parties": {"p1": {"libelle": "", "nb_pages": 1, "ordre_lecture": [], "disponible": True}}, "recues": {}},
        "attendu": [
            morceau("a", "oeuvre", "partie", "Africa", 1, 1, partie="p1", positions=[0]),
            morceau("b", "texte", "texte", "", None, 1),
        ], "explication": "Un ordre de lecture vide vaut toutes les pages dans l'ordre."},
    {"nom": "partie choisie absente des parties connues", "entree": {
        "elements": [{"cle": "a", "type": "oeuvre", "oeuvre": "o1"}], "oeuvres": {"o1": {"titre": "Africa", "supprime": False}},
        "ma_partie": {"o1": "p9"}, "parties": {}, "recues": {}},
        "attendu": [morceau("a", "oeuvre", "fichier_manquant", "Africa", 1, 1, partie="p9", motif="Partition manquante")]},
    {"nom": "même œuvre deux fois", "entree": {
        "elements": [{"cle": "a", "type": "oeuvre", "oeuvre": "o1"}, {"cle": "b", "type": "oeuvre", "oeuvre": "o1", "note": "Bis"}],
        "oeuvres": {"o1": {"titre": "Africa", "supprime": False}}, "ma_partie": {"o1": "p1"},
        "parties": {"p1": {"libelle": TROMPETTE, "nb_pages": 2, "ordre_lecture": None, "disponible": True}}, "recues": {}},
        "attendu": [
            morceau("a", "oeuvre", "partie", "Africa", 1, 2, libelle=TROMPETTE, partie="p1", positions=[0, 1]),
            morceau("b", "oeuvre", "partie", "Africa", 2, 2, libelle=TROMPETTE, note="Bis", partie="p1", positions=[0, 1]),
        ]},
]

# --- Navigation ---------------------------------------------------------------------------------
CONCERT = {
    "elements": [
        {"cle": "a", "type": "oeuvre", "oeuvre": "oa"},
        {"cle": "b", "type": "pause", "texte": "Entracte"},
        {"cle": "c", "type": "oeuvre", "oeuvre": "oc", "note": "Sourdine"},
        {"cle": "d", "type": "oeuvre", "oeuvre": "od", "note": "En Fa", "enchainer": True},
        {"cle": "e", "type": "oeuvre", "oeuvre": "oe"},
    ],
    "oeuvres": {
        "oa": {"titre": "Africa", "supprime": False}, "oc": {"titre": "Boléro", "supprime": False},
        "od": {"titre": "Caravan", "supprime": False}, "oe": {"titre": "Europa", "supprime": False},
    },
    "ma_partie": {"oa": "pa", "oc": "tacet", "od": "pd", "oe": "pe"},
    "parties": {
        "pa": {"libelle": TROMPETTE, "nb_pages": 3, "ordre_lecture": None, "disponible": True},
        "pd": {"libelle": TROMPETTE, "nb_pages": 2, "ordre_lecture": None, "disponible": True},
        "pe": {"libelle": TROMPETTE, "nb_pages": 1, "ordre_lecture": None, "disponible": True},
    },
    "recues": {},
}
B_ENTRACTE = BD("Ensuite : Entracte")
B_BOLERO = BD("Ensuite : 2/4 Boléro – Tacet", "Sourdine")
B_CARAVAN = BD("Ensuite : 3/4 Caravan – " + TROMPETTE, "En Fa")
B_EUROPA = BD("Ensuite : 4/4 Europa – " + TROMPETTE, None, True)
SP_B = sp("b", "Entracte", "", None, B_BOLERO)
SP_C = sp("c", "Boléro", "Tacet", "2/4", B_CARAVAN)


def nav(nom, preparation, mode, commandes, attendu, depart=None, hauteur_ecran=None, pages_defilement=None, explication=None):
    entree = {"preparation": preparation, "mode": mode}
    if hauteur_ecran is not None:
        entree["hauteur_ecran"] = hauteur_ecran
        entree["pages_defilement"] = pages_defilement
    entree["depart"] = depart or {"element": None, "position": None}
    entree["commandes"] = commandes
    resultat = {"nom": nom}
    if explication:
        resultat["explication"] = explication
    resultat.update(entree=entree, attendu=attendu)
    return resultat


NAV = []
NAV.append(nav("une page : enchaînement, pages spéciales, morceau suivant et précédent", CONCERT, {"type": "une_page"},
    [PR, S, S, S, S, S, S, S, S, PR, PR, PR, PR, PR, MP, MS, MS, MP, ALLER("d", 1), ALLER("zz")], [
    e("a", 0, [[0, 0, P]], "1/4"),
    e("a", 0, [[0, 0, P]], "1/4", bord="debut"),
    e("a", 1, [[1, 1, P]], "1/4"),
    e("a", 2, [[2, 2, P]], "1/4", B_ENTRACTE),
    SP_B,
    SP_C,
    e("d", 0, [[0, 0, P]], "3/4"),
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
    e("e", 0, [[0, 0, P]], "4/4"),
    e("e", 0, [[0, 0, P]], "4/4", bord="fin"),
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
    e("d", 0, [[0, 0, P]], "3/4"),
    SP_C,
    SP_B,
    e("a", 2, [[2, 2, P]], "1/4", B_ENTRACTE),
    e("a", 2, [[2, 2, P]], "1/4", B_ENTRACTE, bord="debut"),
    SP_B,
    SP_C,
    SP_B,
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
], explication=(
    "Le bandeau « Ensuite » apparaît sur le dernier écran d'un élément quand un autre suit : note de l'élément suivant, "
    "« enchaîner » de l'élément courant. Une page spéciale est passée d'une pression ; « précédente » revient au dernier écran "
    "de l'élément précédent. « Morceau précédent » va au début de l'élément précédent.")))
NAV.append(nav("deux pages, avancer d'une page : chaque morceau commence sur un nouvel écran", CONCERT, {"type": "deux_pages", "avance": 1},
    [S, S, S, S, S, S, PR, PR, PR, PR], [
    e("a", 0, [[0, 0, G], [1, 1, D]], "1/4"),
    e("a", 1, [[1, 1, G], [2, 2, D]], "1/4", B_ENTRACTE),
    SP_B,
    SP_C,
    e("d", 0, [[0, 0, G], [1, 1, D]], "3/4", B_EUROPA),
    e("e", 0, [[0, 0, G]], "4/4"),
    e("e", 0, [[0, 0, G]], "4/4", bord="fin"),
    e("d", 0, [[0, 0, G], [1, 1, D]], "3/4", B_EUROPA),
    SP_C,
    SP_B,
    e("a", 1, [[1, 1, G], [2, 2, D]], "1/4", B_ENTRACTE),
]))
NAV.append(nav("deux pages, avancer de deux pages : retour au dernier écran du morceau précédent", CONCERT, {"type": "deux_pages", "avance": 2},
    [S, S, PR, PR, PR], [
    e("a", 0, [[0, 0, G], [1, 1, D]], "1/4"),
    e("a", 2, [[2, 2, G]], "1/4", B_ENTRACTE),
    SP_B,
    e("a", 2, [[2, 2, G]], "1/4", B_ENTRACTE),
    e("a", 0, [[0, 0, G], [1, 1, D]], "1/4"),
    e("a", 0, [[0, 0, G], [1, 1, D]], "1/4", bord="debut"),
], explication="Dernier écran en avançant de deux pages : la position 2·⌊(n − 1)/2⌋."))
NAV.append(nav("demi-page : jamais d'écran partagé entre deux morceaux", CONCERT, {"type": "demi_page"},
    [S, S, S, S, S, PR, PR, ALLER("d"), S, S, S, PR], [
    e("a", 0, [[0, 0, P]], "1/4"),
    e("a", 0, [[1, 1, H], [0, 0, B]], "1/4", demi=True),
    e("a", 1, [[1, 1, P]], "1/4"),
    e("a", 1, [[2, 2, H], [1, 1, B]], "1/4", demi=True),
    e("a", 2, [[2, 2, P]], "1/4", B_ENTRACTE),
    SP_B,
    e("a", 2, [[2, 2, P]], "1/4", B_ENTRACTE),
    e("a", 1, [[2, 2, H], [1, 1, B]], "1/4", demi=True),
    e("d", 0, [[0, 0, P]], "3/4"),
    e("d", 0, [[1, 1, H], [0, 0, B]], "3/4", demi=True),
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
    e("e", 0, [[0, 0, P]], "4/4"),
    e("d", 1, [[1, 1, P]], "3/4", B_EUROPA),
]))
NAV.append(nav("défilement : chaque morceau défile à part", CONCERT, {"type": "defilement"},
    [S, S, S, S, S, S, S, S, PR, PR, PR], [
    e("a", 0, [[0, 0, DEF, 0]], "1/4", decalage=0),
    e("a", 0, [[0, 0, DEF, -900], [1, 1, DEF, 300]], "1/4", decalage=900),
    e("a", 1, [[1, 1, DEF, -600], [2, 2, DEF, 600]], "1/4", decalage=1800),
    e("a", 2, [[2, 2, DEF, -200]], "1/4", B_ENTRACTE, decalage=2600),
    SP_B,
    SP_C,
    e("d", 0, [[0, 0, DEF, 0], [1, 1, DEF, 600]], "3/4", decalage=0),
    e("d", 0, [[0, 0, DEF, -200], [1, 1, DEF, 400]], "3/4", B_EUROPA, decalage=200),
    e("e", 0, [[0, 0, DEF, 0]], "4/4", decalage=0),
    e("d", 0, [[0, 0, DEF, -200], [1, 1, DEF, 400]], "3/4", B_EUROPA, decalage=200),
    e("d", 0, [[0, 0, DEF, 0], [1, 1, DEF, 600]], "3/4", decalage=0),
    SP_C,
], hauteur_ecran=1000, pages_defilement={
    "a": [{"hauteur": 1200, "y0": 0.0, "y1": 1.0}] * 3,
    "d": [{"hauteur": 600, "y0": 0.0, "y1": 1.0}] * 2,
    "e": [{"hauteur": 800, "y0": 0.0, "y1": 1.0}],
}, explication="pages_defilement : pour chaque élément jouable, la hauteur affichée et les bornes de chaque page (indexées par page)."))
RECUES = {
    "elements": [
        {"cle": "r", "type": "fichier", "import": "i1", "titre": "Africa (reçue)"},
        {"cle": "m", "type": "oeuvre", "oeuvre": "ob"},
        {"cle": "x", "type": "fichier", "import": "i2", "titre": "Caravan (reçue)"},
    ],
    "oeuvres": {"ob": {"titre": "Boléro", "supprime": False}},
    "ma_partie": {"ob": "pb"},
    "parties": {"pb": {"libelle": "Trombone 1", "nb_pages": 4, "ordre_lecture": None, "disponible": False}},
    "recues": {"i1": {"nb_pages": 2}},
}
NAV.append(nav("partition reçue, partition manquante, reçue sur une autre tablette", RECUES, {"type": "une_page"}, [S, S, S, S], [
    e("r", 0, [[0, 0, P]], "1/3"),
    e("r", 1, [[1, 1, P]], "1/3", BD("Ensuite : 2/3 Boléro – Partition manquante")),
    sp("m", "Boléro", "Partition manquante", "2/3", BD("Ensuite : 3/3 Caravan (reçue) – " + RECUE_AILLEURS)),
    sp("x", "Caravan (reçue)", RECUE_AILLEURS, "3/3"),
    sp("x", "Caravan (reçue)", RECUE_AILLEURS, "3/3", bord="fin"),
], explication="Dans le bandeau : le libellé de la partie pour un morceau jouable, sinon le motif de la page spéciale."))
LIENS = {
    "elements": [{"cle": "x", "type": "oeuvre", "oeuvre": "ox"}, {"cle": "p", "type": "pause"}],
    "oeuvres": {"ox": {"titre": "Libertango", "supprime": False}},
    "ma_partie": {"ox": "px"},
    "parties": {"px": {"libelle": TROMPETTE, "nb_pages": 3, "ordre_lecture": None, "disponible": True}},
    "recues": {},
}
B_PAUSE = BD("Ensuite : Pause")
NAV.append(nav("liens de saut dans un morceau ; le retour se perd en changeant d'élément", LIENS, {"type": "une_page"},
    [L(2, 0), PR, L(2, 0), MS, PR, RT, MS, L(0, 0)], [
    e("x", 2, [[2, 2, P]], "1/1", B_PAUSE),
    e("x", 0, [[0, 0, P]], "1/1", retour=R(2)),
    e("x", 2, [[2, 2, P]], "1/1", B_PAUSE),
    e("x", 0, [[0, 0, P]], "1/1", retour=R(2)),
    sp("p", "Pause", "", None),
    e("x", 2, [[2, 2, P]], "1/1", B_PAUSE),
    e("x", 2, [[2, 2, P]], "1/1", B_PAUSE),
    sp("p", "Pause", "", None),
    sp("p", "Pause", "", None),
], depart={"element": "x", "position": 2}, explication="« précédente » avec un retour en attente revient au départ du lien, pas au morceau précédent. Un lien sur une page spéciale ne fait rien."))
NAV.append(nav("un seul élément, tacet", {
    "elements": [{"cle": "c", "type": "oeuvre", "oeuvre": "oc"}], "oeuvres": {"oc": {"titre": "Boléro", "supprime": False}},
    "ma_partie": {"oc": "tacet"}, "parties": {}, "recues": {}}, {"type": "une_page"}, [S, PR, MS, MP], [
    sp("c", "Boléro", "Tacet", "1/1"),
    sp("c", "Boléro", "Tacet", "1/1", bord="fin"),
    sp("c", "Boléro", "Tacet", "1/1", bord="debut"),
    sp("c", "Boléro", "Tacet", "1/1", bord="fin"),
    sp("c", "Boléro", "Tacet", "1/1", bord="debut"),
]))
VIDE = {"element": None, "position": None, "demi": False, "retour": None, "bord": None, "ecran": [], "special": None, "repere": None, "bandeau": None}
NAV.append(nav("setlist vide", {"elements": [], "oeuvres": {}, "ma_partie": {}, "parties": {}, "recues": {}}, {"type": "une_page"}, [S, PR, MS, MP], [
    VIDE, dict(VIDE, bord="fin"), dict(VIDE, bord="debut"), dict(VIDE, bord="fin"), dict(VIDE, bord="debut"),
], explication="Rien à afficher (element null) : on est à la fois au début et à la fin."))
NAV.append(nav("ouvrir à un élément et une position", CONCERT, {"type": "deux_pages", "avance": 1}, [ALLER("a", 2), ALLER("c", 1)], [
    e("d", 0, [[0, 0, G], [1, 1, D]], "3/4", B_EUROPA),
    e("a", 1, [[1, 1, G], [2, 2, D]], "1/4", B_ENTRACTE),
    SP_C,
], depart={"element": "d", "position": 1}, explication="Comme « aller à » dans une partie (deux pages, avance 1 : la dernière position affiche (n − 2, n − 1)) ; la position est ignorée sur une page spéciale."))

CONTRAT = {
    "version": 1,
    "description": (
        "Setlist dans le lecteur (architecture §12.6) : préparation des éléments de Setlist.elements (§5.4) pour une tablette, "
        "puis un seul flux de pages avec pages spéciales, bandeau « Ensuite » et repère n°/total. Implémentation de référence : "
        "serveur/bibliotheque/navigation.py (preparer_setlist, Setlist) ; la navigation dans chaque morceau suit modes_de_page.json."
    ),
    "regles": [
        "Préparation : éléments de type inconnu sautés (§6.7). Seuls les éléments « oeuvre » et « fichier » sont numérotés (numero de 1 à total) ; pause et texte n'ont pas de numéro.",
        "État d'un élément « oeuvre » : œuvre absente des données → supprimee (titre « Œuvre supprimée ») ; œuvre à la corbeille → corbeille ; ma partie (§7.2) = \"tacet\" → tacet ; aucune partie → sans_partie ; partie présente et vérifiée sur la tablette (disponible) → partie, sinon fichier_manquant (libellé et uuid de la partie gardés).",
        "« fichier » : import reçu sur cette tablette → recue (positions = toutes ses pages), sinon recue_absente. « pause » : titre = texte, ou « Pause » ; « texte » : titre = texte (vide si absent).",
        "Motifs : tacet « Tacet », sans_partie « Pas de partie », fichier_manquant « Partition manquante », corbeille « À la corbeille », recue_absente « Partition reçue sur une autre tablette, pas encore rangée » ; vide pour les autres états.",
        "Éléments jouables : partie et recue (leurs positions viennent de l'ordre de lecture, §5.3). Tous les autres deviennent une page plein écran (« special » : titre en gros et motif) passée d'une pression.",
        "Dans un morceau, la navigation est celle d'une partie (modes_de_page.json). Au bout d'un élément, « suivante » ouvre l'élément suivant à son début (jamais d'écran partagé ni de double page entre deux morceaux) ; au début d'un élément, « précédente » ouvre l'élément précédent sur son dernier écran : une page n − 1, deux pages avance 1 max(0, n − 2), avance 2 2·⌊(n − 1)/2⌋, demi-page la page entière n − 1, défilement le décalage maximal.",
        "Bord \"fin\" seulement au bout du dernier élément, \"debut\" seulement au début du premier. « Précédente » avec un retour de lien en attente revient d'abord au départ du lien.",
        "Morceau suivant : début de l'élément suivant (bord \"fin\" sur le dernier). Morceau précédent : début de l'élément précédent (bord \"debut\" sur le premier, sans bouger). Aller à {element, position} : comme « aller à » dans la partie ; élément inconnu : rien. Changer d'élément efface le retour de lien.",
        "Bandeau (dernier écran d'un élément, page spéciale comprise, quand un autre élément suit) : texte « Ensuite : » + « n/total » si l'élément suivant est numéroté + son titre + « – » et le libellé de sa partie (état partie, libellé non vide) ou son motif (autres états, motif non vide) ; note = note de l'élément suivant (null si vide) ; enchainer = « enchaîner » de l'élément courant (« → enchaîner » en gros).",
        "Repère : « numero/total » de l'élément courant, null pour une pause ou un texte.",
        "En setlist, chaque élément s'ouvre à sa première position : la reprise de Lecture.derniere_position (L11) ne s'applique pas.",
    ],
    "format": {
        "preparation": "entree {elements (§5.4), oeuvres {uuid: {titre, supprime}}, ma_partie {uuid œuvre: uuid partie | \"tacet\" | null}, parties {uuid: {libelle, nb_pages, ordre_lecture, disponible}}, recues {uuid import: {nb_pages}}} → morceaux [{cle, type, etat, titre, libelle, numero, total, note, enchainer, partie, positions, motif}].",
        "navigation": "entree {preparation, mode, hauteur_ecran et pages_defilement {cle: pages} en défilement, depart {element, position} (null : début de la setlist), commandes} → un élément pour l'état initial puis un par commande : {element, position (null sur une page spéciale), demi, decalage (défilement seulement), retour, bord, ecran (comme modes_de_page.json), special {titre, motif} ou null, repere, bandeau {texte, note, enchainer} ou null}.",
        "commandes": "suivante, precedente, retour, lien {depuis, cible_page, cible_y}, morceau_suivant, morceau_precedent, aller_a {element, position facultative}.",
    },
    "tolerance": 1e-6,
    "preparation": PREPARATION,
    "navigation": NAV,
}

ecrire(sys.argv[1], CONTRAT)
print(len(PREPARATION), "préparations,", len(NAV), "navigations")
