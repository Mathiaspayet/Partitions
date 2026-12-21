"""Contrats contrats/minutage.json (T5) et contrats/gestes_tete.json (T4) : valeurs écrites à la main."""
import sys

from formater import ecrire

UNE = {"type": "une_page"}
DEUX1 = {"type": "deux_pages", "avance": 1}
DEUX2 = {"type": "deux_pages", "avance": 2}
DEMI = {"type": "demi_page"}
DEFIL = {"type": "defilement"}


def ev(t, nature, premiere=None, derniere=None):
    evenement = {"t": t, "type": nature}
    if premiere is not None:
        evenement.update(premiere=premiere, derniere=premiere if derniere is None else derniere)
    return evenement


def apprentissage(nom, positions, evenements, attendu, explication=None):
    cas = {"nom": nom}
    if explication:
        cas["explication"] = explication
    cas["entree"] = {"positions": positions, "evenements": evenements}
    cas["attendu"] = {"durees_ms": attendu} if isinstance(attendu, list) else {"erreur": attendu}
    return cas


APPRENTISSAGE = [
    apprentissage("une page", [0, 1, 2], [ev(1000, "debut", 0), ev(13000, "ecran", 1), ev(20500, "ecran", 2), ev(31000, "fin")],
                  [12000, 7500, 10500]),
    apprentissage("deux pages, avancer d'une page", [0, 1, 2, 3],
                  [ev(0, "debut", 0, 1), ev(8000, "ecran", 1, 2), ev(15000, "ecran", 2, 3), ev(30001, "fin")],
                  [8000, 7000, 7501, 7500],
                  "Le dernier écran (2, 3) est partagé à parts égales ; la milliseconde en trop va à la première position."),
    apprentissage("deux pages, avancer de deux pages", [0, 1, 2, 3, 4],
                  [ev(0, "debut", 0, 1), ev(20001, "ecran", 2, 3), ev(40000, "ecran", 4, 4), ev(50000, "fin")],
                  [10001, 10000, 10000, 9999, 10000]),
    apprentissage("demi-page", [0, 1, 2],
                  [ev(0, "debut", 0), ev(6000, "ecran", 0, 1), ev(10000, "ecran", 1), ev(15000, "ecran", 1, 2), ev(18000, "ecran", 2), ev(25000, "fin")],
                  [10000, 8000, 7000],
                  "L'écran partagé (0, 1) garde 0 comme première position : son temps compte encore pour la position 0."),
    apprentissage("ordre de lecture avec reprise", [0, 1, 0, 2],
                  [ev(0, "debut", 0), ev(5000, "ecran", 1), ev(9000, "ecran", 2), ev(14000, "ecran", 3), ev(20000, "fin")],
                  [5000, 4000, 5000, 6000], "Les durées sont par position : la page 0 a deux durées."),
    apprentissage("défilement", [0, 1, 2],
                  [ev(0, "debut", 0, 1), ev(3000, "ecran", 0, 1), ev(7000, "ecran", 1, 2), ev(9000, "ecran", 1, 2), ev(12000, "ecran", 2), ev(15000, "fin")],
                  [7000, 5000, 3000], "Le temps change de position quand la page du haut change."),
    apprentissage("une seule page", [0], [ev(0, "debut", 0), ev(4000, "fin")], [4000]),
    apprentissage("pressions sans changement de page", [0, 1],
                  [ev(0, "debut", 0), ev(1000, "ecran", 0), ev(3000, "ecran", 1), ev(4000, "fin")], [3000, 1000]),
    apprentissage("retour en arrière", [0, 1, 2], [ev(0, "debut", 0), ev(5000, "ecran", 1), ev(8000, "ecran", 0)], "retour_en_arriere"),
    apprentissage("page sautée", [0, 1, 2], [ev(0, "debut", 0), ev(5000, "ecran", 2)], "saut",
                  "La position 1 n'a jamais été affichée : sa durée serait inconnue."),
    apprentissage("page sautée par un lien", [0, 1, 2, 3], [ev(0, "debut", 0), ev(3000, "ecran", 1), ev(5000, "ecran", 3)], "saut"),
    apprentissage("arrêté avant la dernière page", [0, 1, 2], [ev(0, "debut", 0), ev(5000, "ecran", 1), ev(9000, "fin")], "incomplet"),
    apprentissage("jamais terminé", [0, 1], [ev(0, "debut", 0), ev(5000, "ecran", 1)], "incomplet"),
    apprentissage("interrompu", [0, 1], [ev(0, "debut", 0), ev(5000, "ecran", 1), ev(6000, "interruption")], "interrompu",
                  "Sortie du lecteur, mise en veille, appel… pendant le filage."),
    apprentissage("horloge qui recule", [0, 1], [ev(1000, "debut", 0), ev(500, "ecran", 1), ev(2000, "fin")], "horloge"),
    apprentissage("filage commencé ailleurs qu'au début", [0, 1, 2], [ev(0, "debut", 1), ev(5000, "ecran", 2), ev(9000, "fin")], "debut"),
    apprentissage("filage pas lancé", [0, 1], [ev(0, "ecran", 1), ev(5000, "fin")], "sequence"),
    apprentissage("filage lancé deux fois", [0, 1], [ev(0, "debut", 0), ev(10, "debut", 0), ev(5000, "fin")], "sequence"),
]

MINUTAGE = {"positions": [0, 1, 2, 3], "durees_ms": [8000, 6000, 10000, 4000]}
VALIDITE = [
    {"nom": "même ordre de lecture", "entree": {"minutage": MINUTAGE, "positions": [0, 1, 2, 3]}, "attendu": True},
    {"nom": "ordre de lecture changé", "entree": {"minutage": MINUTAGE, "positions": [0, 1, 2, 3, 2]}, "attendu": False},
    {"nom": "même longueur, autre ordre", "entree": {"minutage": MINUTAGE, "positions": [0, 1, 3, 2]}, "attendu": False},
    {"nom": "pas de minutage", "entree": {"minutage": None, "positions": [0, 1, 2, 3]}, "attendu": False},
    {"nom": "durées en nombre différent", "entree": {"minutage": {"positions": [0, 1], "durees_ms": [1000]}, "positions": [0, 1]}, "attendu": False},
    {"nom": "durée négative", "entree": {"minutage": {"positions": [0, 1], "durees_ms": [1000, -1]}, "positions": [0, 1]}, "attendu": False},
    {"nom": "durée qui n'est pas un nombre", "entree": {"minutage": {"positions": [0, 1], "durees_ms": [1000, "2000"]}, "positions": [0, 1]}, "attendu": False},
    {"nom": "durée nulle acceptée", "entree": {"minutage": {"positions": [0, 1], "durees_ms": [0, 2000]}, "positions": [0, 1]}, "attendu": True},
]


def delai(nom, mode, position, attendu, demi=False, vitesse=100, fraction=None, minutage=MINUTAGE, positions=(0, 1, 2, 3), defilement=None):
    entree = {"minutage": minutage, "positions": list(positions), "mode": mode, "etat": {"position": position, "demi": demi}, "vitesse": vitesse}
    if fraction is not None:
        entree["fraction_coupure"] = fraction
    if defilement:
        entree["defilement"] = defilement
    return {"nom": nom, "entree": entree, "attendu": attendu}


DELAIS = [
    delai("une page, première position", UNE, 0, 8000),
    delai("une page, deuxième position", UNE, 1, 6000),
    delai("une page, dernière position : rien", UNE, 3, None),
    delai("vitesse 125 %", UNE, 0, 6400),
    delai("vitesse 50 %", UNE, 0, 16000),
    delai("vitesse 30 % ramenée à 50 %", UNE, 0, 16000, vitesse=30),
    delai("vitesse 250 % ramenée à 200 %", UNE, 0, 4000, vitesse=250),
    delai("deux pages, avance 1", DEUX1, 1, 6000),
    delai("deux pages, avance 1, dernier écran : rien", DEUX1, 2, None),
    delai("deux pages, avance 2 : les deux positions qui partent", DEUX2, 0, 14000),
    delai("deux pages, avance 2, dernier écran : rien", DEUX2, 2, None),
    delai("demi-page, page entière : jusqu'à la coupure", DEMI, 0, 3200, fraction=0.4),
    delai("demi-page, écran partagé : le reste de la page", DEMI, 0, 4800, demi=True, fraction=0.4),
    delai("demi-page sans coupure connue : moitié", DEMI, 1, 3000),
    delai("demi-page, dernière position : rien", DEMI, 3, None, fraction=0.4),
    delai("défilement : pas de tourne-page minuté", DEFIL, 0, None,
          defilement={"hauteur_ecran": 1000, "pages": [{"hauteur": 1200, "y0": 0.0, "y1": 1.0}] * 4}),
    delai("minutage d'un autre ordre de lecture : rien", UNE, 0, None, positions=(0, 1, 2, 3, 2)),
    delai("sans minutage : rien", UNE, 0, None, minutage=None),
]
for cas in DELAIS:
    if cas["nom"] == "vitesse 125 %":
        cas["entree"]["vitesse"] = 125
    if cas["nom"] == "vitesse 50 %":
        cas["entree"]["vitesse"] = 50

BARRE = [
    {"nom": f"{profil}, {ecoule} ms sur {d}", "entree": {"ecoule": ecoule, "delai": d, "profil": profil}, "attendu": attendu}
    for profil, ecoule, d, attendu in [
        ("classique", 0, 8000, 0.0), ("classique", 2000, 8000, 0.25), ("classique", 9000, 8000, 1.0), ("classique", -5, 8000, 0.0),
        ("classique", 100, None, None), ("classique", 100, 0, None),
        ("eink", 0, 8000, 0.0), ("eink", 799, 8000, 0.0), ("eink", 800, 8000, 0.1), ("eink", 7999, 8000, 0.9),
        ("eink", 8000, 8000, 1.0), ("eink", 12000, 8000, 1.0), ("eink", 100, None, None),
    ]
]


def simu(nom, mode, durees, evenements, attendu, jusqu_a=60000, vitesse=100, fractions=None, depart=0, explication=None):
    positions = list(range(len(durees)))
    entree = {"minutage": {"positions": positions, "durees_ms": durees}, "positions": positions, "mode": mode,
              "depart": {"position": depart}, "vitesse": vitesse, "evenements": evenements, "jusqu_a": jusqu_a}
    if fractions is not None:
        entree["fractions_coupure"] = fractions
    cas = {"nom": nom}
    if explication:
        cas["explication"] = explication
    cas.update(entree=entree, attendu=[{"t": t, "origine": o, "position": p, "demi": d} for t, o, p, d in attendu])
    return cas


A, MAN = "auto", "manuel"
D4 = [8000, 6000, 10000, 4000]
SIMULATIONS = [
    simu("sans intervention", UNE, D4, [], [(8000, A, 1, False), (14000, A, 2, False), (24000, A, 3, False)],
         explication="Chaque écran lance son délai ; rien après la dernière position."),
    simu("pression en avance : le minutage se recale", UNE, D4, [{"t": 5000, "commande": "suivante"}],
         [(5000, MAN, 1, False), (11000, A, 2, False), (21000, A, 3, False)]),
    simu("retour en arrière à la pédale", UNE, D4, [{"t": 10000, "commande": "precedente"}],
         [(8000, A, 1, False), (10000, MAN, 0, False), (18000, A, 1, False), (24000, A, 2, False), (34000, A, 3, False)]),
    simu("pression sans effet : le délai repart quand même", UNE, D4, [{"t": 3000, "commande": "precedente"}],
         [(3000, MAN, 0, False), (11000, A, 1, False), (17000, A, 2, False), (27000, A, 3, False)]),
    simu("vitesse 200 %", UNE, D4, [], [(4000, A, 1, False), (7000, A, 2, False), (12000, A, 3, False)], vitesse=200),
    simu("demi-page avec coupures", DEMI, [10000, 8000, 7000], [],
         [(6000, A, 0, True), (10000, A, 1, False), (12000, A, 1, True), (18000, A, 2, False)], fractions=[0.6, 0.25, None],
         explication="fractions_coupure est indexé par page (null : 0,5)."),
    simu("arrêt de l'observation", UNE, D4, [], [(8000, A, 1, False), (14000, A, 2, False)], jusqu_a=14000,
         explication="Une pression à l'instant jusqu_a est encore comptée."),
    simu("deux pages, avance 2", DEUX2, [5000, 5000, 6000, 4000, 3000], [], [(10000, A, 2, False), (20000, A, 4, False)]),
    simu("pression manuelle au même instant que l'automatique : la pression gagne", UNE, D4, [{"t": 8000, "commande": "suivante"}],
         [(8000, MAN, 1, False), (14000, A, 2, False), (24000, A, 3, False)]),
    simu("départ au milieu", UNE, D4, [], [(10000, A, 3, False)], depart=2),
]

FRACTIONS = [
    {"nom": nom, "entree": {"boite_lecture": boite, "coupure": coupure}, "attendu": attendu}
    for nom, boite, coupure, attendu in [
        ("page entière", [0.0, 0.0, 1.0, 1.0], 0.4, 0.4),
        ("boîte rognée", [0.1, 0.2, 0.9, 0.8], 0.5, 0.5),
        ("coupure au-dessus de la boîte", [0.0, 0.2, 1.0, 0.8], 0.1, 0.0),
        ("coupure sous la boîte", [0.0, 0.2, 1.0, 0.8], 0.95, 1.0),
        ("boîte de la moitié haute", [0.0, 0.0, 1.0, 0.5], 0.25, 0.5),
    ]
]

CONTRAT_MINUTAGE = {
    "version": 1,
    "description": (
        "Tourne-page minuté (T5, architecture §12.7) : apprentissage d'un filage, validité du minutage enregistré "
        "(Lecture.minutage), délai avant la prochaine page, barre de progression, et déroulé avec pressions manuelles. "
        "Implémentation de référence : serveur/bibliotheque/navigation.py."
    ),
    "regles": [
        "Filage : évènements {t en ms, type debut | ecran | fin | interruption, premiere et derniere = première et dernière positions affichées}. « debut » une seule fois et en premier, sur la position 0 ; t ne décroît jamais.",
        "Le temps passé depuis le dernier changement est attribué quand la première position affichée avance : partagé à parts égales (en ms entières) entre les positions qui quittent l'écran ; le reste de la division va aux premières. « fin » partage de même le temps du dernier écran entre ses positions.",
        "Erreurs (le filage est refusé, rien n'est enregistré) : sequence (pas de debut, ou deux), debut (ne commence pas en position 0), horloge (t qui recule), retour_en_arriere (première position qui recule), saut (première position > dernière position déjà affichée + 1), incomplet (fin avant d'avoir affiché la dernière position, ou pas de fin), interrompu.",
        "Validité : minutage.positions identique à l'ordre de lecture actuel, autant de durées que de positions, durées entières ≥ 0. Sinon le minutage est ignoré.",
        "Délai depuis l'arrivée sur un écran = durée × 100 / vitesse, vitesse en % ramenée dans [50, 200]. Une page : durée de la position. Deux pages : somme des durées des positions qui quittent l'écran (avance 1 : la gauche ; avance 2 : les deux). Demi-page : page entière p → fraction × durée(p) ; écran partagé (p, demi) → (1 − fraction) × durée(p), fraction = part de la boîte de la page p au-dessus de sa coupure (0,5 si inconnue). Aucun délai sur le dernier écran, en défilement, ou sans minutage valable.",
        "fraction_coupure (demi-page) = (coupure ramenée dans [y0, y1] − y0) / (y1 − y0), avec la boîte et la coupure de la page dans le repère de lecture (geometrie_page.json, coupure_page).",
        "Barre : classique = écoulé / délai ramené dans [0, 1] ; e-ink = ⌊écoulé × 10 / délai⌋ / 10 ramené dans [0, 1] (10 crans). Pas de barre sans délai.",
        "Déroulé : à t = 0 l'écran de départ s'affiche. Une pression manuelle (pédale, toucher) passe toujours avant l'automatique, même au même instant, et relance le délai depuis la pression, même si l'écran n'a pas changé.",
    ],
    "tolerance": 1e-6,
    "apprentissage": APPRENTISSAGE,
    "validite": VALIDITE,
    "delai": DELAIS,
    "barre": BARRE,
    "simulation": SIMULATIONS,
    "fraction_coupure": FRACTIONS,
}

# --- Gestes de tête -----------------------------------------------------------------------------


def suite(*paires):
    return [[t, a] for t, a in paires]


def geste(nom, echantillons, attendu, explication=None):
    cas = {"nom": nom}
    if explication:
        cas["explication"] = explication
    cas.update(entree=echantillons, attendu=[{"t": t, "geste": g} for t, g in attendu])
    return cas


TENU = [(t, 30) for t in range(100, 2201, 100)]
GESTES = [
    geste("geste à droite", suite((0, 0), (100, 2), (200, 30), (300, 32), (400, 31), (500, 5)), [(500, "droite")],
          "Tournée au-delà de 25° à 200 ms, encore à 400 ms (≥ 150 ms), revenue sous 10° à 500 ms."),
    geste("geste à gauche", suite((0, 0), (100, -2), (200, -30), (300, -32), (400, -31), (500, -5)), [(500, "gauche")]),
    geste("trop court", suite((0, 0), (100, 30), (200, 30), (300, 0)), [],
          "Deux images à plus de 25° espacées de 100 ms seulement."),
    geste("150 ms tout juste", suite((0, 0), (50, 30), (200, 30), (250, 0)), [(250, "droite")]),
    geste("25° ne suffit pas", suite((0, 0), (100, 25), (200, 25), (300, 25), (400, 0)), []),
    geste("retour à 10° pile ne suffit pas", suite((0, 0), (100, 30), (200, 30), (300, 30), (400, 12), (500, 11), (600, 10), (700, 9)),
          [(700, "droite")]),
    geste("tête tournée trop longtemps", suite((0, 0), *TENU, (2300, 0)), [],
          "Au-delà de 2 s après le début, on considère que la personne regarde ailleurs ; il faut revenir face à l'écran."),
    geste("retour 2 s tout juste après le début", suite((0, 0), *TENU[:-2], (2100, 0)), [(2100, "droite")]),
    geste("retour 2,001 s après le début", suite((0, 0), *TENU[:-2], (2101, 0), (2200, 0)), []),
    geste("pause d'une seconde après un geste", suite(
        (0, 0), (200, 30), (300, 30), (400, 30), (500, 0),
        (600, 30), (700, 30), (800, 30), (900, 0),
        (1500, 0), (1600, 30), (1700, 30), (1800, 30), (1900, 0)), [(500, "droite"), (1900, "droite")],
          "Les images de 600 à 900 ms tombent dans la pause."),
    geste("après la pause, il faut d'abord revenir face à l'écran", suite(
        (0, 0), (200, 30), (300, 30), (400, 30), (500, 0),
        (1500, 30), (1600, 30), (1700, 30), (1800, 5)), [(500, "droite")]),
    geste("visage perdu plus de 500 ms", suite((0, 0), (100, 30), (200, 30), (300, 30), (400, None), (500, None),
                                               (600, None), (700, None), (800, None), (900, None), (1000, 0)), []),
    geste("visage perdu 500 ms tout juste", suite((0, 0), (100, 30), (200, 30), (300, 30), (400, None), (500, None),
                                                  (600, None), (700, None), (800, 0)), [(800, "droite")],
          "ML Kit perd souvent le visage quand la tête est très tournée : une absence courte ne coupe pas le geste."),
    geste("au démarrage, il faut d'abord être face à l'écran", suite(
        (0, 30), (100, 30), (200, 30), (300, 0), (400, 30), (500, 30), (600, 30), (700, 0)), [(700, "droite")]),
    geste("changement de côté pendant la rotation", suite((0, 0), (100, 30), (200, -30), (300, -30), (400, -30), (500, 0)),
          [(500, "gauche")]),
    geste("passage de l'autre côté après le maintien", suite((0, 0), (100, 30), (200, 30), (300, 30), (400, -30), (500, -30),
                                                             (600, -30), (700, 0)), [(700, "gauche")]),
    geste("images en retard ignorées", suite((0, 0), (100, 30), (200, 30), (300, 30), (250, 0), (300, 0), (400, 0)),
          [(400, "droite")], "Une image dont l'horodatage ne dépasse pas celui de la précédente est ignorée."),
    geste("retombée entre 10° et 25° avant 150 ms", suite((0, 0), (100, 30), (200, 15), (300, 30), (400, 30), (500, 0)), []),
    geste("visage perdu brièvement pendant la rotation", suite((0, 0), (100, 30), (200, None), (300, 30), (400, 0)),
          [(400, "droite")]),
    geste("aucune image pendant plus de 500 ms", suite((0, 0), (100, 30), (200, 30), (300, 30), (1000, 0)), [],
          "Le délai d'absence se compte depuis la dernière image avec visage, qu'il y ait eu des images sans visage ou aucune image."),
    geste("jamais de visage", suite((0, None), (100, None), (200, None)), []),
    geste("approche lente du neutre au démarrage", suite((0, 15), (100, 12), (200, 9), (300, 30), (400, 30), (500, 30), (600, 0)),
          [(600, "droite")]),
    geste("visage revenu après une longue absence, tête tournée", suite(
        (0, 0), (100, None), (700, None), (800, 30), (900, 30), (1000, 30), (1100, 0)), [],
          "Après plus de 500 ms sans visage, le détecteur attend de nouveau un retour face à l'écran."),
]

CONTRAT_GESTES = {
    "version": 1,
    "description": (
        "Geste de la tête (T4, architecture §12.7) : machine à états DetecteurGesteTete nourrie d'images de la caméra frontale "
        "(horodatage en ms, angle de lacet en degrés ou null sans visage). Implémentation de référence : "
        "serveur/bibliotheque/navigation.py (DetecteurGesteTete)."
    ),
    "regles": [
        "Angle positif = tête tournée vers la droite de la personne → geste \"droite\" = page suivante ; négatif → \"gauche\" = page précédente. L'adaptateur Android règle le signe (caméra frontale en miroir).",
        "États : attente_neutre (au démarrage, après une pause, une absence ou un maintien trop long), repos, tourne, maintenu, pause.",
        "attente_neutre → repos dès que |angle| < 10°. repos → tourne (début = t, côté = signe) dès que |angle| > 25°.",
        "tourne : |angle| > 25° du même côté et t − début ≥ 150 ms → maintenu ; > 25° de l'autre côté → tourne de ce côté (début = t) ; sinon → repos (sans geste).",
        "maintenu : t − début > 2000 ms → attente_neutre (sans geste) ; > 25° de l'autre côté → tourne de ce côté ; |angle| < 10° → GESTE du côté mémorisé, puis pause jusqu'à t + 1000 ms ; sinon on attend.",
        "pause : images ignorées tant que t < fin de pause ; ensuite attente_neutre (l'image est traitée).",
        "Visage absent (angle null) : rien ne se passe ; mais si plus de 500 ms séparent l'image de la dernière image avec visage, repos, tourne et maintenu retombent en attente_neutre avant de la traiter.",
        "Une image dont t ne dépasse pas celui de l'image précédente est ignorée (sans rien changer).",
        "Seuils stricts : > 25°, < 10°, ≥ 150 ms, > 2000 ms, > 500 ms.",
    ],
    "format": "entree : liste d'images [t, angle | null] dans l'ordre d'arrivée ; attendu : les gestes reconnus [{t, geste}].",
    "cas": GESTES,
}

ecrire(sys.argv[1], CONTRAT_MINUTAGE)
ecrire(sys.argv[2], CONTRAT_GESTES)
print(len(APPRENTISSAGE), len(VALIDITE), len(DELAIS), len(BARRE), len(SIMULATIONS), "/", len(GESTES))
