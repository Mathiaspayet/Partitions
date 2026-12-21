"""Contrat contrats/modes_de_page.json : valeurs attendues écrites à la main (pas calculées)."""
import sys

from formater import ecrire

G, D, H, B, P, DEF = "gauche", "droite", "haut", "bas", "entiere", "defilement"
S = {"type": "suivante"}
PR = {"type": "precedente"}
RT = {"type": "retour"}


def A(position, y=None):
    commande = {"type": "aller_a", "position": position}
    if y is not None:
        commande["y"] = y
    return commande


def L(depuis, cible_page, cible_y=0.0):
    return {"type": "lien", "depuis": depuis, "cible_page": cible_page, "cible_y": cible_y}


def M(mode, defilement=None):
    commande = {"type": "changer_mode", "mode": mode}
    if defilement:
        commande["defilement"] = defilement
    return commande


def R(position, demi=False, decalage=None):
    return {"position": position, "demi": demi, "decalage": decalage}


def e(position, ecran, demi=False, bord=None, retour=None, decalage=None):
    etape = {"position": position, "demi": demi}
    if decalage is not None:
        etape["decalage"] = decalage
    etape.update(retour=retour, bord=bord, ecran=ecran)
    return etape


UNE = {"type": "une_page"}
DEUX1 = {"type": "deux_pages", "avance": 1}
DEUX2 = {"type": "deux_pages", "avance": 2}
DEMI = {"type": "demi_page"}
DEFIL = {"type": "defilement"}


def pages(*hauteurs, y0=0.0, y1=1.0):
    return [{"hauteur": h, "y0": y0, "y1": y1} for h in hauteurs]


def cas(nom, positions, mode, commandes, attendu, depart=0, defilement=None, explication=None):
    entree = {"positions": positions, "mode": mode}
    if defilement:
        entree["defilement"] = defilement
    entree["depart"] = depart if isinstance(depart, dict) else {"position": depart}
    entree["commandes"] = commandes
    resultat = {"nom": nom}
    if explication:
        resultat["explication"] = explication
    resultat.update(entree=entree, attendu=attendu)
    return resultat


C = []

# --- Une page -----------------------------------------------------------------------------------
C.append(cas("une page : avancer, reculer et les deux bords", [0, 1, 2], UNE, [PR, S, S, S, PR], [
    e(0, [[0, 0, P]]),
    e(0, [[0, 0, P]], bord="debut"),
    e(1, [[1, 1, P]]),
    e(2, [[2, 2, P]]),
    e(2, [[2, 2, P]], bord="fin"),
    e(1, [[1, 1, P]]),
]))
C.append(cas("une page : ordre de lecture avec reprise « 1-3, 1-2, 4 »", [0, 1, 2, 0, 1, 3], UNE, [S, S, S, S, S, S, PR, PR], [
    e(0, [[0, 0, P]]), e(1, [[1, 1, P]]), e(2, [[2, 2, P]]), e(3, [[3, 0, P]]), e(4, [[4, 1, P]]),
    e(5, [[5, 3, P]]), e(5, [[5, 3, P]], bord="fin"), e(4, [[4, 1, P]]), e(3, [[3, 0, P]]),
], explication="« Suivante » suit les positions, pas les numéros de page : la page 1 revient en position 3."))
C.append(cas("une page : ouvrir à une position, aller à une position hors limites", [0, 1, 2, 3], UNE, [A(9), A(-1)], [
    e(2, [[2, 2, P]]), e(3, [[3, 3, P]]), e(0, [[0, 0, P]]),
], depart=2, explication="Une position hors limites est ramenée entre 0 et n − 1."))

# --- Deux pages ---------------------------------------------------------------------------------
C.append(cas("deux pages, avancer d'une page, nombre impair de positions", [0, 1, 2, 3, 4], DEUX1, [S, S, S, S, PR, PR, PR, PR], [
    e(0, [[0, 0, G], [1, 1, D]]), e(1, [[1, 1, G], [2, 2, D]]), e(2, [[2, 2, G], [3, 3, D]]),
    e(3, [[3, 3, G], [4, 4, D]]), e(3, [[3, 3, G], [4, 4, D]], bord="fin"),
    e(2, [[2, 2, G], [3, 3, D]]), e(1, [[1, 1, G], [2, 2, D]]), e(0, [[0, 0, G], [1, 1, D]]),
    e(0, [[0, 0, G], [1, 1, D]], bord="debut"),
], explication="La page de droite passe à gauche ; le dernier écran montre les deux dernières positions."))
C.append(cas("deux pages, avancer de deux pages, nombre impair de positions", [0, 1, 2, 3, 4], DEUX2, [S, S, S, PR, PR, PR], [
    e(0, [[0, 0, G], [1, 1, D]]), e(2, [[2, 2, G], [3, 3, D]]), e(4, [[4, 4, G]]),
    e(4, [[4, 4, G]], bord="fin"), e(2, [[2, 2, G], [3, 3, D]]), e(0, [[0, 0, G], [1, 1, D]]),
    e(0, [[0, 0, G], [1, 1, D]], bord="debut"),
], explication="La dernière position, seule, s'affiche à gauche ; la moitié droite reste vide."))
C.append(cas("deux pages, avancer de deux pages, nombre pair de positions", [0, 1, 2, 3], DEUX2, [S, S, PR], [
    e(0, [[0, 0, G], [1, 1, D]]), e(2, [[2, 2, G], [3, 3, D]]), e(2, [[2, 2, G], [3, 3, D]], bord="fin"),
    e(0, [[0, 0, G], [1, 1, D]]),
]))
C.append(cas("deux pages, avancer d'une page : aller à la dernière position", [0, 1, 2, 3], DEUX1, [A(0), A(3)], [
    e(2, [[2, 2, G], [3, 3, D]]), e(0, [[0, 0, G], [1, 1, D]]), e(2, [[2, 2, G], [3, 3, D]]),
], depart=3, explication="En avançant d'une page, la dernière position n'est jamais seule à gauche : on montre (n − 2, n − 1)."))
C.append(cas("deux pages : partie d'une seule page", [0], DEUX1, [S, PR], [
    e(0, [[0, 0, G]]), e(0, [[0, 0, G]], bord="fin"), e(0, [[0, 0, G]], bord="debut"),
]))
C.append(cas("deux pages, avancer de deux pages depuis une position impaire", [0, 1, 2, 3, 4, 5], DEUX2, [S, S, PR, PR, PR, PR], [
    e(3, [[3, 3, G], [4, 4, D]]), e(5, [[5, 5, G]]), e(5, [[5, 5, G]], bord="fin"), e(3, [[3, 3, G], [4, 4, D]]),
    e(1, [[1, 1, G], [2, 2, D]]), e(0, [[0, 0, G], [1, 1, D]]), e(0, [[0, 0, G], [1, 1, D]], bord="debut"),
], depart=3, explication="Après un « aller à » sur une position impaire, on avance et recule de 2 sans réaligner ; on ne recule jamais avant 0."))
C.append(cas("deux pages sans réglage d'avance : une page", [0, 1, 2], {"type": "deux_pages"}, [S, S], [
    e(0, [[0, 0, G], [1, 1, D]]), e(1, [[1, 1, G], [2, 2, D]]), e(1, [[1, 1, G], [2, 2, D]], bord="fin"),
]))
C.append(cas("deux pages avec reprise", [0, 1, 0, 2], DEUX1, [S, S, S], [
    e(0, [[0, 0, G], [1, 1, D]]), e(1, [[1, 1, G], [2, 0, D]]), e(2, [[2, 0, G], [3, 2, D]]),
    e(2, [[2, 0, G], [3, 2, D]], bord="fin"),
]))

# --- Demi-page ----------------------------------------------------------------------------------
C.append(cas("demi-page : aller jusqu'au bout et revenir", [0, 1, 2], DEMI, [S, S, S, S, S, PR, PR, PR, PR, PR], [
    e(0, [[0, 0, P]]),
    e(0, [[1, 1, H], [0, 0, B]], demi=True),
    e(1, [[1, 1, P]]),
    e(1, [[2, 2, H], [1, 1, B]], demi=True),
    e(2, [[2, 2, P]]),
    e(2, [[2, 2, P]], bord="fin"),
    e(1, [[2, 2, H], [1, 1, B]], demi=True),
    e(1, [[1, 1, P]]),
    e(0, [[1, 1, H], [0, 0, B]], demi=True),
    e(0, [[0, 0, P]]),
    e(0, [[0, 0, P]], bord="debut"),
], explication="« demi » : en haut la position suivante (jusqu'à sa coupure), en bas la position courante sous sa coupure. « Précédente » défait exactement la dernière étape."))
C.append(cas("demi-page avec reprise", [0, 1, 0, 2], DEMI, [S, S, S], [
    e(1, [[1, 1, P]]), e(1, [[2, 0, H], [1, 1, B]], demi=True), e(2, [[2, 0, P]]), e(2, [[3, 2, H], [2, 0, B]], demi=True),
], depart=1))
C.append(cas("demi-page : partie d'une seule page", [0], DEMI, [S, PR], [
    e(0, [[0, 0, P]]), e(0, [[0, 0, P]], bord="fin"), e(0, [[0, 0, P]], bord="debut"),
]))

# --- Liens de saut ------------------------------------------------------------------------------
CODA = [0, 1, 2, 3, 1, 2, 4]  # « 1-4, 2-3, 5 » : D.S. puis coda
C.append(cas("lien : saut en avant, « précédente » ramène au départ du lien", CODA, UNE, [L(2, 1, 0.25), PR, PR], [
    e(2, [[2, 2, P]]),
    e(4, [[4, 1, P]], retour=R(2)),
    e(2, [[2, 2, P]]),
    e(1, [[1, 1, P]]),
], depart=2, explication="Depuis la position 2, la première position après elle dont la page est 1 est la position 4."))
C.append(cas("lien vers la coda, puis bouton « ← retour »", CODA, UNE, [L(5, 4, 0.6), S, RT, RT], [
    e(5, [[5, 2, P]]),
    e(6, [[6, 4, P]], retour=R(5)),
    e(6, [[6, 4, P]], retour=R(5), bord="fin"),
    e(5, [[5, 2, P]]),
    e(5, [[5, 2, P]]),
], depart=5, explication="Au bout, la page ne change pas : le retour reste proposé. « Retour » sans retour en attente ne fait rien."))
C.append(cas("lien sans position après le départ : première position de la page", CODA, UNE, [L(5, 1), S, PR], [
    e(5, [[5, 2, P]]),
    e(1, [[1, 1, P]], retour=R(5)),
    e(2, [[2, 2, P]]),
    e(1, [[1, 1, P]]),
], depart=5, explication="Le retour disparaît au premier changement de page ; « précédente » redevient normale."))
C.append(cas("lien vers une page absente de l'ordre de lecture", [0, 2, 3], UNE, [L(0, 1), L(0, 3)], [
    e(0, [[0, 0, P]]),
    e(0, [[0, 0, P]]),
    e(2, [[2, 3, P]], retour=R(0)),
], explication="Page 1 sautée par l'ordre de lecture : le lien ne fait rien."))
C.append(cas("liens enchaînés : un seul niveau de retour", [0, 1, 2, 3, 4], UNE, [L(0, 2), L(2, 4), PR, PR], [
    e(0, [[0, 0, P]]),
    e(2, [[2, 2, P]], retour=R(0)),
    e(4, [[4, 4, P]], retour=R(2)),
    e(2, [[2, 2, P]]),
    e(1, [[1, 1, P]]),
]))
C.append(cas("lien vers sa propre page", [0, 1, 2], UNE, [L(1, 1), S], [
    e(1, [[1, 1, P]]),
    e(1, [[1, 1, P]], retour=R(1)),
    e(2, [[2, 2, P]]),
], depart=1))
C.append(cas("lien vers une page répétée : strictement après le départ", [0, 1, 0, 1], UNE, [L(1, 1), PR, L(1, 0)], [
    e(1, [[1, 1, P]]),
    e(3, [[3, 1, P]], retour=R(1)),
    e(1, [[1, 1, P]]),
    e(2, [[2, 0, P]], retour=R(1)),
], depart=1, explication="« Après » est strict : depuis la position 1 (page 1), la cible page 1 est la position 3, pas la position 1."))
C.append(cas("lien en mode deux pages", [0, 1, 2, 3], DEUX1, [L(1, 3), PR], [
    e(0, [[0, 0, G], [1, 1, D]]),
    e(2, [[2, 2, G], [3, 3, D]], retour=R(0)),
    e(0, [[0, 0, G], [1, 1, D]]),
], explication="La cible est affichée comme par « aller à » (ici ramenée à l'écran (n − 2, n − 1))."))
C.append(cas("lien depuis l'écran partagé de la demi-page", [0, 1, 2, 3], DEMI, [S, L(1, 3), PR, PR], [
    e(0, [[0, 0, P]]),
    e(0, [[1, 1, H], [0, 0, B]], demi=True),
    e(3, [[3, 3, P]], retour=R(0, demi=True)),
    e(0, [[1, 1, H], [0, 0, B]], demi=True),
    e(0, [[0, 0, P]]),
], explication="« depuis » est la position où le lien est dessiné (ici la page du haut) ; le retour rend l'écran partagé."))

# --- Défilement ---------------------------------------------------------------------------------
EGALES = {"hauteur_ecran": 1000, "pages": pages(1200, 1200, 1200)}
C.append(cas("défilement : pages de même hauteur", [0, 1, 2], DEFIL, [S, S, S, S, PR, PR, PR, PR], [
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(0, [[0, 0, DEF, -900], [1, 1, DEF, 300]], decalage=900),
    e(1, [[1, 1, DEF, -600], [2, 2, DEF, 600]], decalage=1800),
    e(2, [[2, 2, DEF, -200]], decalage=2600),
    e(2, [[2, 2, DEF, -200]], decalage=2600, bord="fin"),
    e(1, [[1, 1, DEF, -500], [2, 2, DEF, 700]], decalage=1700),
    e(0, [[0, 0, DEF, -800], [1, 1, DEF, 400]], decalage=800),
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(0, [[0, 0, DEF, 0]], decalage=0, bord="debut"),
], defilement=EGALES, explication="Pas = 90 % de 1000 = 900 px ; décalage maximal = 3600 − 1000 = 2600. La position est celle de la page en haut de l'écran."))
C.append(cas("défilement : pages de hauteurs différentes", [0, 1, 2], DEFIL, [S, S, S, S, PR, PR, PR], [
    e(0, [[0, 0, DEF, 0], [1, 1, DEF, 500]], decalage=0),
    e(1, [[1, 1, DEF, -220]], decalage=720),
    e(1, [[1, 1, DEF, -940], [2, 2, DEF, 560]], decalage=1440),
    e(1, [[1, 1, DEF, -1000], [2, 2, DEF, 500]], decalage=1500),
    e(1, [[1, 1, DEF, -1000], [2, 2, DEF, 500]], decalage=1500, bord="fin"),
    e(1, [[1, 1, DEF, -280]], decalage=780),
    e(0, [[0, 0, DEF, -60], [1, 1, DEF, 440]], decalage=60),
    e(0, [[0, 0, DEF, 0], [1, 1, DEF, 500]], decalage=0),
], defilement={"hauteur_ecran": 800, "pages": pages(500, 1500, 300)},
    explication="Pas = 720 px ; hauts des pages : 0, 500, 2000 ; décalage maximal = 2300 − 800 = 1500."))
C.append(cas("défilement : jonction exacte et « aller à » avec une hauteur", [0, 1, 2], DEFIL, [A(2), A(0, 0.5)], [
    e(1, [[1, 1, DEF, 0]], decalage=1200),
    e(2, [[2, 2, DEF, 0]], decalage=2400),
    e(0, [[0, 0, DEF, -600], [1, 1, DEF, 600]], decalage=600),
], depart=1, defilement=EGALES, explication="À une jonction, la position est celle de la page qui commence ; une page qui finit pile en haut de l'écran n'est plus affichée."))
ROGNEE = {"hauteur_ecran": 1000, "pages": [
    {"hauteur": 1200, "y0": 0.0, "y1": 1.0}, {"hauteur": 1200, "y0": 0.1, "y1": 0.9}, {"hauteur": 1200, "y0": 0.0, "y1": 1.0}]}
C.append(cas("défilement : lien à la hauteur cible_y d'une page rognée", [0, 1, 2], DEFIL, [L(0, 1, 0.5), PR, L(0, 1, 0.05), RT, L(0, 2, 0.9)], [
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(1, [[1, 1, DEF, -600], [2, 2, DEF, 600]], decalage=1800, retour=R(0, decalage=0)),
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(1, [[1, 1, DEF, 0]], decalage=1200, retour=R(0, decalage=0)),
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(2, [[2, 2, DEF, -200]], decalage=2600, retour=R(0, decalage=0)),
], defilement=ROGNEE, explication="cible_y (repère de lecture) est ramené dans [y0, y1] de la boîte : 1200 + (0,5 − 0,1) / 0,8 × 1200 = 1800 ; le décalage reste ≤ 2600."))
C.append(cas("défilement : le retour reste tant que la page du haut ne change pas", [0, 1, 2], DEFIL, [L(2, 0, 0.2), S, S, PR], [
    e(2, [[2, 2, DEF, 0]], decalage=2400),
    e(0, [[0, 0, DEF, -240], [1, 1, DEF, 960]], decalage=240, retour=R(2, decalage=2400)),
    e(0, [[0, 0, DEF, -1140], [1, 1, DEF, 60]], decalage=1140, retour=R(2, decalage=2400)),
    e(1, [[1, 1, DEF, -840], [2, 2, DEF, 360]], decalage=2040),
    e(0, [[0, 0, DEF, -1140], [1, 1, DEF, 60]], decalage=1140),
], depart=2, defilement=EGALES))
C.append(cas("défilement : tout tient dans l'écran", [0], DEFIL, [S, PR], [
    e(0, [[0, 0, DEF, 0]], decalage=0),
    e(0, [[0, 0, DEF, 0]], decalage=0, bord="fin"),
    e(0, [[0, 0, DEF, 0]], decalage=0, bord="debut"),
], defilement={"hauteur_ecran": 1000, "pages": pages(600)}))
C.append(cas("défilement avec reprise", [0, 1, 0], DEFIL, [S, S, PR], [
    e(2, [[2, 0, DEF, 0]], decalage=1500),
    e(2, [[2, 0, DEF, -200]], decalage=1700),
    e(2, [[2, 0, DEF, -200]], decalage=1700, bord="fin"),
    e(0, [[0, 0, DEF, -980], [1, 1, DEF, 20], [2, 0, DEF, 520]], decalage=980),
], depart=2, defilement={"hauteur_ecran": 800, "pages": pages(1000, 500)},
    explication="« pages » est indexé par numéro de page ; la page 0 revient en position 2 (hauts : 0, 1000, 1500)."))

# --- Changement de mode -------------------------------------------------------------------------
CINQ = {"hauteur_ecran": 1000, "pages": pages(1200, 1200, 1200, 1200, 1200)}
C.append(cas("changer de mode garde la position", [0, 1, 2, 3, 4], UNE, [
    M(DEUX1), M(DEMI), S, M(UNE), M(DEUX2), A(4), M(DEUX1), M(DEFIL, CINQ), M(UNE)], [
    e(3, [[3, 3, P]]),
    e(3, [[3, 3, G], [4, 4, D]]),
    e(3, [[3, 3, P]]),
    e(3, [[4, 4, H], [3, 3, B]], demi=True),
    e(3, [[3, 3, P]]),
    e(3, [[3, 3, G], [4, 4, D]]),
    e(4, [[4, 4, G]]),
    e(3, [[3, 3, G], [4, 4, D]]),
    e(3, [[3, 3, DEF, 0]], decalage=3600),
    e(3, [[3, 3, P]]),
], depart=3, explication="Le nouvel état est « aller à » la position courante dans le nouveau mode (l'écran partagé de la demi-page est quitté)."))
C.append(cas("changer de mode efface le retour", [0, 1, 2, 3], UNE, [L(0, 3), M(DEUX1), PR], [
    e(0, [[0, 0, P]]),
    e(3, [[3, 3, P]], retour=R(0)),
    e(2, [[2, 2, G], [3, 3, D]]),
    e(1, [[1, 1, G], [2, 2, D]]),
]))

ERREURS = [
    {"nom": "mode inconnu", "entree": {"positions": [0, 1], "mode": {"type": "accordeon"}}, "attendu": {"erreur": "mode_inconnu"}},
    {"nom": "partie sans page", "entree": {"positions": [], "mode": UNE}, "attendu": {"erreur": "partie_vide"}},
    {"nom": "défilement sans hauteurs", "entree": {"positions": [0], "mode": DEFIL}, "attendu": {"erreur": "defilement_incomplet"}},
]

CONTRAT = {
    "version": 1,
    "description": (
        "Navigation dans une partie (architecture §12.6) : une page, deux pages (avancer d'une ou de deux pages), "
        "demi-page, défilement continu, liens de saut et bouton « ← retour ». Implémentation de référence : "
        "serveur/bibliotheque/navigation.py ; même comportement attendu du noyau Kotlin et du lecteur web."
    ),
    "regles": [
        "positions : les pages dans l'ordre de lecture (§5.3, voir ordre_lecture.json) ; « suivante » et « précédente » suivent les positions dans tous les modes.",
        "État : {position, demi, decalage, retour}. demi n'est vrai qu'en demi-page, decalage (pixels défilés depuis le haut de la première position) n'existe qu'en défilement, retour est l'état de départ du dernier lien suivi ou null.",
        "bord : \"fin\" quand « suivante » ne peut plus avancer, \"debut\" quand « précédente » ne peut plus reculer ; l'état ne change pas. En setlist, c'est là qu'on passe au morceau voisin (setlist.json).",
        "Une page : position ± 1.",
        "Deux pages, avance 1 : suivante p → p + 1 tant que p + 2 ≤ n − 1 ; précédente p → p − 1 ; dernier écran (n − 2, n − 1). « Aller à » la dernière position affiche (n − 2, n − 1).",
        "Deux pages, avance 2 : suivante p → p + 2 tant que p + 2 ≤ n − 1 ; précédente p → max(0, p − 2) ; la dernière position peut être seule à gauche. Avance absente ou autre que 2 : 1.",
        "Demi-page : page entière p → écran partagé (p, demi) si p < n − 1 → page entière p + 1. L'écran partagé montre en haut la position p + 1 (place \"haut\") et en bas la position p (place \"bas\"). « Précédente » défait exactement la dernière étape.",
        "Défilement : pas = 90 % de la hauteur de l'écran ; decalage ramené dans [0, max(0, hauteur totale − hauteur écran)]. Au bout quand decalage ≥ max − 0,5 ; au début quand decalage ≤ 0,5. La position est celle dont la page couvre le haut de l'écran (à une jonction exacte : celle qui commence). Une page est à l'écran si haut < decalage + hauteur écran et haut + hauteur > decalage ; y = haut − decalage.",
        "Défilement : defilement.pages est indexé par numéro de page ({hauteur affichée en pixels, y0, y1 = bornes verticales de la boîte dans le repère de lecture}, voir geometrie.pages_defilement). « Aller à » (position, y) met la hauteur y de la page en haut de l'écran : haut + (clamp(y, y0, y1) − y0) / (y1 − y0) × hauteur, puis ramené dans [0, max].",
        "« Aller à » : position ramenée dans [0, n − 1] ; état neuf (demi faux, sans retour). Hors défilement, y est ignoré : la page est affichée entière.",
        "Lien {depuis, cible_page, cible_y} : cible = la première position après « depuis » dont la page est cible_page, à défaut la première position de cette page ; page absente de l'ordre de lecture : rien ne se passe. Sinon : « aller à » (cible, cible_y) et retour = l'état de départ (sans son propre retour : un seul niveau).",
        "Le retour reste tant que la page affichée ne change pas : hors défilement, tant que (position, demi) ne change pas ; en défilement, tant que la position (page du haut) ne change pas. « Précédente » avec un retour en attente rend l'état de départ du lien ; la commande « retour » aussi ; « retour » sans retour en attente ne fait rien.",
        "Changer de mode : « aller à » la position courante dans le nouveau mode ; le retour est perdu.",
    ],
    "format": {
        "entree": "positions, mode {type: une_page | deux_pages (avance 1 ou 2) | demi_page | defilement}, defilement {hauteur_ecran, pages} si besoin, depart {position, y facultatif} (état initial = « aller à »), commandes.",
        "commandes": "{type: suivante | precedente | retour}, {type: aller_a, position, y facultatif}, {type: lien, depuis, cible_page, cible_y}, {type: changer_mode, mode, defilement facultatif}.",
        "attendu": "Un élément pour l'état initial puis un par commande : {position, demi, decalage (défilement seulement ; absent = null), retour {position, demi, decalage} ou null, bord, ecran}. Chaque entrée d'écran : [position, page, place] avec place entiere | gauche | droite | haut | bas, ou [position, page, \"defilement\", y en pixels].",
        "erreurs": "mode_inconnu, partie_vide (aucune position), defilement_incomplet (mode défilement sans hauteur d'écran ni hauteurs de page).",
    },
    "tolerance": 1e-6,
    "cas": C,
    "erreurs": ERREURS,
}

ecrire(sys.argv[1], CONTRAT)
print(len(C), "cas")
