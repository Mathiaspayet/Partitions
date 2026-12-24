"""Contrat contrats/familles.json (§7.4) : valeurs attendues écrites à la main."""
import sys

from formater import ecrire

INST = {
    # nom: (n, groupe, transposition, clé, ordre)
    "Flûte": (1, "Flûtes", "ut", "sol", 20),
    "Clarinette": (2, "Clarinettes", "sib", "sol", 100),
    "Clarinette basse": (3, "Clarinettes", "sib", "sol", 120),
    "Saxophone soprano": (4, "Saxophones", "sib", "sol", 150),
    "Saxophone alto": (5, "Saxophones", "mib", "sol", 160),
    "Saxophone ténor": (6, "Saxophones", "sib", "sol", 170),
    "Saxophone baryton": (7, "Saxophones", "mib", "sol", 180),
    "Trompette": (8, "Trompettes", "sib", "sol", 220),
    "Cor": (9, "", "fa", "sol", 230),
    "Trombone": (10, "Trombones", "ut", "fa", 250),
    "Trombone basse": (11, "Trombones", "ut", "fa", 260),
    "Batterie": (12, "Percussions", "", "percussion", 360),
    "Percussions": (13, "Percussions", "", "percussion", 370),
    "Tuba wagnérien": (14, "Tubas rares", "fa", "fa", 290),
}


def I(nom):
    return f"a1a1a1a1-0000-4000-8000-0000000000{INST[nom][0]:02d}"


def P(n):
    return f"b2b2b2b2-0000-4000-8000-0000000000{n:02d}"


U, V = "c3c3c3c3-0000-4000-8000-000000000001", "c3c3c3c3-0000-4000-8000-000000000002"
E1, E2 = "d4d4d4d4-0000-4000-8000-000000000001", "d4d4d4d4-0000-4000-8000-000000000002"


def partie(n, instrument=None, pupitre="", ordre=0, **champs):
    base = {"uuid": P(n), "type": "partie", "instrument": I(instrument) if instrument else None}
    base["transposition"] = champs.pop("transposition", INST[instrument][2] if instrument else "")
    base.update({"cle": "", "pupitre": pupitre, "tonalite": "", "libelle": "", "ordre": ordre, "remplacee_par": None, "supprime": False})
    base.update(champs)
    return {cle: valeur for cle, valeur in base.items() if valeur or cle in ("uuid", "type")}


def pupitre(n, utilisateur, ensemble, instrument, **champs):
    return {"uuid": f"e5e5e5e5-0000-4000-8000-0000000000{n:02d}", "utilisateur": utilisateur, "ensemble": ensemble, "instrument": I(instrument), **champs}


def cas(nom, parties, groupes, ma_partie, attendu_ma_partie, libelles, total, miens=()):
    """libelles : [(n, libellé)] dans l'ordre ; miens : les noms de mes instruments."""
    return {
        "nom": nom, "parties": parties, "groupes": groupes, "ma_partie": ma_partie,
        **({"mes_instruments": [I(instrument) for instrument in miens]} if miens else {}),
        "attendu": {
            "ma_partie": attendu_ma_partie,
            "parties": [{"uuid": P(n), "libelle": libelle, "mienne": P(n) == attendu_ma_partie} for n, libelle in libelles],
            "total": total,
        },
    }


HARMONIE = [
    partie(1, type="conducteur", ordre=0),
    partie(2, "Flûte", ordre=10),
    partie(3, "Clarinette", "2", 20),
    partie(4, "Clarinette", "1", 30),
    partie(5, "Saxophone alto", "2", 40),
    partie(6, "Saxophone baryton", "", 50),
    partie(7, "Saxophone alto", "1", 60),
    partie(8, "Saxophone ténor", "", 70),
    partie(9, "Trompette", "1 & 2", 80),
    partie(10, "Cor", "", 90),
    partie(11, ordre=100),
]
SAX = ["Saxophones"]
ALTO, TENOR = "Saxophone alto", "Saxophone ténor"
# Tous les saxophones, soprano compris (rare, et le plus haut du conducteur).
SAXOPHONES = [
    partie(1, "Saxophone soprano", ordre=0),
    partie(2, ALTO, "1", 10),
    partie(3, ALTO, "2", 20),
    partie(4, TENOR, "1", 30),
    partie(5, TENOR, "2", 40),
    partie(6, "Saxophone baryton", ordre=50),
    partie(7, "Clarinette", "1", 60),
    partie(8, "Clarinette basse", ordre=70),
    partie(9, type="grille", ordre=80),
]
SANS_ALTO = [p for p in SAXOPHONES if p.get("instrument") != I(ALTO)]
contrat = {
    "version": 1,
    "description": "Les parties montrées pour un morceau dans une formation (architecture §7.4) : la mienne, puis celles de ma famille de pupitres (« tous les saxophones ») ou d'une famille choisie. Mêmes cas pour Python (bibliotheque/familles.py) et Kotlin (noyau, Familles). Les objets ont les champs des « donnees » de la synchro (§6.2), plus « uuid » et « supprime » ; les instruments sont TOUS ceux du dictionnaire.",
    "precisions": [
        "Un champ absent est vide (texte vide, 0, null ou faux).",
        "Famille d'un instrument : son « groupe », sinon son nom.",
        "Ordre du conducteur : « ordre » de l'instrument, puis son uuid.",
        "Sélecteur : « mes » (Mes instruments), « tous » (toutes les parties) ou le nom d'une famille présente ; une famille disparue ou un choix vide valent « mes » ; « mes » sans aucun pupitre vaut « tous » (groupes = null).",
        "Ordre des parties : la mienne, puis (rang de l'instrument, ordre de l'instrument, plus petit numéro du pupitre ou 0, ordre de la partie, uuid), puis grilles, lead sheets et paroles sans instrument, puis (seulement si groupes = null) les parties d'instrument inconnu, et le conducteur en dernier.",
        "Rang de l'instrument : 0 l'instrument de départ, 1 ceux de sa famille dont l'ordre est égal ou plus grand, 2 ceux dont l'ordre est plus petit, 3 les autres familles ; sans instrument de départ, tous 0.",
        "Instrument de départ : celui de ma partie, sinon le premier de mes_instruments, dont la famille est parmi les groupes montrés ; aucun, ou groupes = null : pas de départ.",
        "Mes instruments : ceux des mêmes pupitres que mes familles, sans doublon : pupitres principaux d'abord, puis ordre du conducteur.",
        "Nom court : le premier mot est enlevé si tous les instruments en service du même « groupe » (au moins deux) commencent par lui (casse ignorée) et ont encore un mot après ; la première lettre devient majuscule.",
        "Libellé court : un libellé écrit à la main ne change pas ; le nom court n'est employé que si toutes les parties d'instrument montrées sont d'une seule famille ; transposition et clé écrites seulement si elles diffèrent de celles de l'instrument (« en Ut » compris) ; les autres types gardent leur libellé automatique (libelles.json) ; des libellés courts identiques reprennent leur libellé automatique.",
        "« total » compte toutes les parties en service du morceau, conducteur compris."
    ],
    "instruments": [
        {"uuid": I(nom), "nom": nom, "groupe": g, "transposition_defaut": t, "cle_defaut": c, "ordre": o}
        for nom, (_n, g, t, c, o) in INST.items()
    ],
    "noms_courts": [
        {"instrument": I(nom), "attendu": attendu}
        for nom, attendu in (
            ("Saxophone soprano", "Soprano"), ("Saxophone alto", "Alto"), ("Saxophone ténor", "Ténor"),
            ("Saxophone baryton", "Baryton"), ("Clarinette", "Clarinette"), ("Clarinette basse", "Clarinette basse"),
            ("Trombone basse", "Trombone basse"), ("Flûte", "Flûte"), ("Cor", "Cor"), ("Batterie", "Batterie"),
            ("Tuba wagnérien", "Tuba wagnérien"),
        )
    ],
    "groupes_presents": [
        {"nom": "ordre du conducteur, un instrument sans groupe forme le sien", "parties": HARMONIE,
         "attendu": ["Flûtes", "Clarinettes", "Saxophones", "Trompettes", "Cor"]},
        {"nom": "corbeille, anciennes versions et conducteur ne comptent pas",
         "parties": [partie(1, "Flûte", supprime=True), partie(2, "Cor", remplacee_par=P(3)), partie(3, "Trombone"),
                     partie(4, "Clarinette", type="conducteur"), partie(5, type="grille")],
         "attendu": ["Trombones"]},
        {"nom": "aucune partie", "parties": [], "attendu": []},
    ],
    "mes_groupes": [
        {"nom": "pupitres de cette formation seulement",
         "pupitres": [pupitre(1, U, E1, "Saxophone alto"), pupitre(2, U, E2, "Flûte"), pupitre(3, V, E1, "Trompette")],
         "utilisateur": U, "ensemble": E1, "attendu": ["Saxophones"]},
        {"nom": "deux instruments, dans l'ordre du conducteur, une famille une seule fois",
         "pupitres": [pupitre(1, U, E1, "Trompette"), pupitre(2, U, E1, "Clarinette basse"), pupitre(3, U, E1, "Clarinette")],
         "utilisateur": U, "ensemble": E1, "attendu": ["Clarinettes", "Trompettes"]},
        {"nom": "aucun pupitre ici : tous les siens",
         "pupitres": [pupitre(1, U, E2, "Flûte"), pupitre(2, V, E1, "Trompette")],
         "utilisateur": U, "ensemble": E1, "attendu": ["Flûtes"]},
        {"nom": "pupitre retiré : ne compte plus",
         "pupitres": [pupitre(1, U, E1, "Trompette", supprime=True), pupitre(2, U, E2, "Cor")],
         "utilisateur": U, "ensemble": E1, "attendu": ["Cor"]},
        {"nom": "sans formation : tous ses pupitres",
         "pupitres": [pupitre(1, U, E1, "Trombone"), pupitre(2, U, E2, "Flûte")],
         "utilisateur": U, "ensemble": None, "attendu": ["Flûtes", "Trombones"]},
        {"nom": "aucun pupitre nulle part", "pupitres": [pupitre(1, V, E1, "Trompette")],
         "utilisateur": U, "ensemble": E1, "attendu": []},
    ],
    "mes_instruments": [
        {"nom": "l'instrument d'un pupitre principal, puis l'ordre du conducteur, un instrument une seule fois",
         "pupitres": [pupitre(1, U, E1, "Trompette"), pupitre(2, U, E1, "Clarinette basse"), pupitre(3, U, E1, "Trompette", pupitre="2", principal=True),
                      pupitre(4, U, E1, "Clarinette"), pupitre(5, V, E1, "Flûte"), pupitre(6, U, E2, "Cor")],
         "utilisateur": U, "ensemble": E1, "attendu": [I("Trompette"), I("Clarinette"), I("Clarinette basse")]},
        {"nom": "aucun pupitre ici : tous les siens, sauf ceux à la corbeille",
         "pupitres": [pupitre(1, U, E2, "Trombone"), pupitre(2, U, E2, "Flûte"), pupitre(3, U, E1, "Cor", supprime=True)],
         "utilisateur": U, "ensemble": E1, "attendu": [I("Flûte"), I("Trombone")]},
        {"nom": "aucun pupitre nulle part", "pupitres": [pupitre(1, V, E1, "Trompette", principal=True)],
         "utilisateur": U, "ensemble": E1, "attendu": []},
    ],
    "groupes_choisis": [
        {"nom": "mes instruments", "choix": "mes", "miens": SAX, "presents": ["Flûtes", "Saxophones"], "attendu": SAX},
        {"nom": "pas encore de choix", "choix": "", "miens": SAX, "presents": ["Flûtes", "Saxophones"], "attendu": SAX},
        {"nom": "tous", "choix": "tous", "miens": SAX, "presents": ["Flûtes", "Saxophones"], "attendu": None},
        {"nom": "une autre famille", "choix": "Flûtes", "miens": SAX, "presents": ["Flûtes", "Saxophones"], "attendu": ["Flûtes"]},
        {"nom": "famille disparue de la formation", "choix": "Trompettes", "miens": SAX, "presents": ["Flûtes"], "attendu": SAX},
        {"nom": "mes instruments, sans pupitre : tout", "choix": "mes", "miens": [], "presents": ["Flûtes"], "attendu": None},
    ],
    "parties_montrees": [
        cas("saxophoniste : la mienne, puis tous les saxophones", HARMONIE, SAX, P(5), P(5),
            [(5, "Alto 2"), (7, "Alto 1"), (8, "Ténor"), (6, "Baryton")], 11),
        cas("sans partie à moi : le pupitre 1 avant le 2", HARMONIE, SAX, None, None,
            [(7, "Alto 1"), (5, "Alto 2"), (8, "Ténor"), (6, "Baryton")], 11),
        cas("je ne joue pas ce morceau", HARMONIE, ["Clarinettes"], "tacet", "tacet",
            [(4, "Clarinette 1"), (3, "Clarinette 2")], 11),
        cas("ma partie reste en tête d'une autre famille : noms complets", HARMONIE, ["Trompettes"], P(8), P(8),
            [(8, "Saxophone ténor"), (9, "Trompette 1 & 2")], 11),
        cas("deux familles : noms complets", HARMONIE, ["Clarinettes", "Saxophones"], P(4), P(4),
            [(4, "Clarinette 1"), (3, "Clarinette 2"), (7, "Saxophone alto 1"), (5, "Saxophone alto 2"), (8, "Saxophone ténor"),
             (6, "Saxophone baryton")], 11),
        cas("toutes : instrument inconnu puis conducteur à la fin", HARMONIE, None, P(9), P(9),
            [(9, "Trompette 1 & 2"), (2, "Flûte"), (4, "Clarinette 1"), (3, "Clarinette 2"), (7, "Saxophone alto 1"),
             (5, "Saxophone alto 2"), (8, "Saxophone ténor"), (6, "Saxophone baryton"), (10, "Cor"), (11, "Partie"),
             (1, "Conducteur")], 11),
        cas("grilles, lead sheets et paroles suivent ma famille",
            [partie(1, type="paroles", ordre=0), partie(2, type="grille", ordre=10, tonalite="Sol"),
             partie(3, type="lead_sheet", ordre=20), partie(4, "Saxophone alto", ordre=30), partie(5, "Trompette", ordre=40),
             partie(6, type="grille", ordre=5), partie(7, type="tablature", ordre=50)],
            SAX, None, None, [(4, "Alto"), (6, "Grille"), (2, "Grille – Sol"), (3, "Lead sheet"), (1, "Paroles")], 7),
        cas("une grille peut être ma partie",
            [partie(1, type="grille", ordre=10), partie(2, "Saxophone alto", ordre=0)],
            SAX, P(1), P(1), [(1, "Grille"), (2, "Alto")], 2),
        cas("une grille d'instrument suit sa famille",
            [partie(1, "Batterie", type="grille", ordre=0), partie(2, "Saxophone alto", ordre=10)],
            ["Percussions"], None, None, [(1, "Grille batterie")], 2),
        cas("le conducteur choisi comme ma partie est montré", HARMONIE, SAX, P(1), P(1),
            [(1, "Conducteur"), (7, "Alto 1"), (5, "Alto 2"), (8, "Ténor"), (6, "Baryton")], 11),
        cas("transposition, clé et tonalité inhabituelles écrites, libellé à la main gardé",
            [partie(1, "Saxophone alto", "1", 0), partie(2, "Saxophone alto", "2", 10, transposition="ut"),
             partie(3, "Saxophone ténor", "", 20, transposition="mib"), partie(4, "Saxophone baryton", "", 30, cle="fa"),
             partie(5, "Saxophone soprano", "", 40, tonalite="La"),
             partie(6, "Saxophone baryton", "", 50, libelle="Bari (facile)")],
            SAX, None, None,
            [(5, "Soprano – La"), (1, "Alto 1"), (2, "Alto en Ut 2"), (3, "Ténor en Mi♭"), (4, "Baryton (clé de fa)"),
             (6, "Bari (facile)")], 6),
        cas("transposition vide : rien à écrire", [partie(1, "Saxophone alto", "1", 0, transposition="")],
            SAX, None, None, [(1, "Alto 1")], 1),
        cas("deux libellés courts identiques : libellés complets",
            [partie(1, "Saxophone alto", "1", 0), partie(2, "Saxophone alto", "1", 10), partie(3, "Saxophone ténor", "", 20)],
            SAX, None, None, [(1, "Saxophone alto en Mi♭ 1"), (2, "Saxophone alto en Mi♭ 1"), (3, "Ténor")], 3),
        cas("solo et pupitre vide avant les numéros, « 1 & 2 » avec les premiers",
            [partie(1, "Clarinette", "3", 0), partie(2, "Clarinette", "1 & 2", 10), partie(3, "Clarinette", "solo", 30),
             partie(4, "Clarinette", "", 20), partie(5, "Clarinette", "II", 5)],
            ["Clarinettes"], None, None,
            [(4, "Clarinette"), (3, "Clarinette solo"), (2, "Clarinette 1 & 2"), (5, "Clarinette II"), (1, "Clarinette 3")], 5),
        cas("un exposant n'est pas un numéro : avec les pupitres sans numéro",
            [partie(1, "Clarinette", "1", 0), partie(2, "Clarinette", "²", 10)],
            ["Clarinettes"], None, None, [(2, "Clarinette ²"), (1, "Clarinette 1")], 2),
        cas("anciennes versions et corbeille jamais montrées",
            [partie(1, "Saxophone alto", "1", 0, remplacee_par=P(2)), partie(2, "Saxophone alto", "1", 10),
             partie(3, "Saxophone alto", "2", 20, supprime=True)],
            SAX, P(3), None, [(2, "Alto 1")], 1),
        cas("aucune partie de cette famille", [partie(1, "Trompette", "1", 0)], SAX, None, None, [], 1),
        cas("égalité parfaite : l'uuid départage",
            [partie(2, "Clarinette", "1", 0, libelle="B"), partie(1, "Clarinette", "1", 0, libelle="A")],
            ["Clarinettes"], None, None, [(1, "A"), (2, "B")], 2),
        cas("alto : l'autre alto, les saxophones qui le suivent, puis le soprano qui le précède", SAXOPHONES, SAX, P(2), P(2),
            [(2, "Alto 1"), (3, "Alto 2"), (4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano"), (9, "Grille")], 9, [ALTO]),
        cas("second alto : le premier alto juste après le mien", SAXOPHONES, SAX, P(3), P(3),
            [(3, "Alto 2"), (2, "Alto 1"), (4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano"), (9, "Grille")], 9, [ALTO]),
        cas("baryton, le dernier de sa famille : tous les autres le précèdent, dans l'ordre du conducteur", SAXOPHONES, SAX, P(6), P(6),
            [(6, "Baryton"), (1, "Soprano"), (2, "Alto 1"), (3, "Alto 2"), (4, "Ténor 1"), (5, "Ténor 2"), (9, "Grille")], 9,
            ["Saxophone baryton"]),
        cas("deux instruments à moi : à partir de celui de ma partie", SAXOPHONES, SAX, P(4), P(4),
            [(4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano"), (2, "Alto 1"), (3, "Alto 2"), (9, "Grille")], 9, [ALTO, TENOR]),
        cas("pas de partie pour moi : à partir de mon instrument, comme les autres morceaux", SANS_ALTO, SAX, None, None,
            [(4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano"), (9, "Grille")], 7, [ALTO]),
        cas("tacet, deux instruments à moi : à partir du premier", SAXOPHONES, SAX, "tacet", "tacet",
            [(4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano"), (2, "Alto 1"), (3, "Alto 2"), (9, "Grille")], 9, [TENOR, ALTO]),
        cas("ma partie est une grille : à partir de mon instrument", SAXOPHONES, SAX, P(9), P(9),
            [(9, "Grille"), (2, "Alto 1"), (3, "Alto 2"), (4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (1, "Soprano")], 9, [ALTO]),
        cas("aucun instrument à moi : l'ordre du conducteur", SAXOPHONES, SAX, None, None,
            [(1, "Soprano"), (2, "Alto 1"), (3, "Alto 2"), (4, "Ténor 1"), (5, "Ténor 2"), (6, "Baryton"), (9, "Grille")], 9),
        cas("une autre famille choisie : l'ordre du conducteur", SAXOPHONES, SAX, P(8), P(8),
            [(8, "Clarinette basse"), (1, "Saxophone soprano"), (2, "Saxophone alto 1"), (3, "Saxophone alto 2"), (4, "Saxophone ténor 1"),
             (5, "Saxophone ténor 2"), (6, "Saxophone baryton"), (9, "Grille")], 9, ["Clarinette basse"]),
        cas("toutes les parties : l'ordre du conducteur", SAXOPHONES, None, P(2), P(2),
            [(2, "Saxophone alto 1"), (7, "Clarinette 1"), (8, "Clarinette basse"), (1, "Saxophone soprano"), (3, "Saxophone alto 2"),
             (4, "Saxophone ténor 1"), (5, "Saxophone ténor 2"), (6, "Saxophone baryton"), (9, "Grille")], 9, [ALTO]),
        cas("deux familles à moi : celle de ma partie d'abord", SAXOPHONES, ["Clarinettes", "Saxophones"], P(2), P(2),
            [(2, "Saxophone alto 1"), (3, "Saxophone alto 2"), (4, "Saxophone ténor 1"), (5, "Saxophone ténor 2"), (6, "Saxophone baryton"),
             (1, "Saxophone soprano"), (7, "Clarinette 1"), (8, "Clarinette basse"), (9, "Grille")], 9, ["Clarinette", ALTO]),
        cas("même règle pour une autre famille : clarinette basse", [*HARMONIE, partie(12, "Clarinette basse", ordre=110)], ["Clarinettes"], P(12), P(12),
            [(12, "Clarinette basse"), (4, "Clarinette 1"), (3, "Clarinette 2")], 12, ["Clarinette basse"]),
    ],
}
ecrire(sys.argv[1], contrat)
