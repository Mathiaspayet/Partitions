"""
Régénère les scénarios de synchro contrats/synchro/*.json (format : synchro/LISEZMOI.md).

Les fichiers JSON sont le contrat : Python (bibliotheque/tests/test_echanges_scenarios.py) et Kotlin
les rejouent. Pour ajouter ou corriger un scénario, modifiez ce script puis relancez-le :
    python -I generer_scenarios_synchro.py ../synchro
Un test du serveur vérifie que les fichiers sont à jour avec ce script.

Les uuid sont fixes et lisibles : profils c0…, appareils ad…, formations e0…, œuvres 0e…, parties 9a…,
setlists 5e…, annotations a0…, id_changement 1d…. Les uuid déterministes (favori, choix de partie,
lecture, morceau archivé) sont calculés comme dans contrats/uuid.json.
"""
import json
import sys
import uuid
from pathlib import Path

ESPACE_FAVORI = uuid.UUID("8fbeb775-afcd-5c21-86ae-a6909cdb4dc5")
ESPACE_CHOIX = uuid.UUID("c8acbc03-b999-5585-8926-30ff48da4f85")
ESPACE_LECTURE = uuid.UUID("636d3fb0-af70-5243-8ce9-9d728ba69333")
ESPACE_MORCEAU_ARCHIVE = uuid.UUID("a7c104e4-3c50-5ccb-956a-4202a3274acd")

MAINTENANT = "2026-12-22T19:00:00Z"
P_CAMILLE = "c0000000-0000-4000-8000-000000000001"
P_SACHA = "c0000000-0000-4000-8000-000000000002"
ENS = "e0000000-0000-4000-8000-000000000001"
ENS2 = "e0000000-0000-4000-8000-000000000002"
O1 = "0e000000-0000-4000-8000-000000000001"
O2 = "0e000000-0000-4000-8000-000000000002"
O3 = "0e000000-0000-4000-8000-000000000003"
PA1 = "9a000000-0000-4000-8000-000000000001"
PA2 = "9a000000-0000-4000-8000-000000000002"
PA3 = "9a000000-0000-4000-8000-000000000003"
PA4 = "9a000000-0000-4000-8000-000000000004"
PA_NOUVELLE = "9a000000-0000-4000-8000-000000000010"
S1 = "5e000000-0000-4000-8000-000000000001"
S2 = "5e000000-0000-4000-8000-000000000002"
INCONNU = "ffffffff-0000-4000-8000-000000000000"


def A(n):
    return f"a0000000-0000-4000-8000-{n:012d}"


def ID(n):
    return f"1d000000-0000-4000-8000-{n:012d}"


def favori(profil, oeuvre):
    return str(uuid.uuid5(ESPACE_FAVORI, f"{profil}:{oeuvre}"))


def choix(profil, oeuvre, ensemble=None):
    return str(uuid.uuid5(ESPACE_CHOIX, f"{profil}:{oeuvre}:{ensemble or '-'}"))


def lecture(profil, partie):
    return str(uuid.uuid5(ESPACE_LECTURE, f"{profil}:{partie}"))


def morceau_archive(profil, ensemble, oeuvre):
    return str(uuid.uuid5(ESPACE_MORCEAU_ARCHIVE, f"{profil}:{ensemble}:{oeuvre}"))


COMPTES = [
    {"nom": "camille", "profil": P_CAMILLE, "nom_affiche": "Camille"},
    {"nom": "sacha", "profil": P_SACHA, "nom_affiche": "Sacha"},
]
APPAREILS = [
    {"nom": "Tablette de Camille", "uuid": "ad000000-0000-4000-8000-000000000001", "compte": "camille"},
    {"nom": "Liseuse de Camille", "uuid": "ad000000-0000-4000-8000-000000000002", "compte": "camille"},
    {"nom": "Tablette de Sacha", "uuid": "ad000000-0000-4000-8000-000000000003", "compte": "sacha"},
]
TAB = "Tablette de Camille"
LIS = "Liseuse de Camille"
TAB_S = "Tablette de Sacha"


def bibliotheque(*, setlist=True):
    """Une formation, trois œuvres, quatre parties, une setlist."""
    objets = [
        {"type": "ensemble", "uuid": ENS, "donnees": {"nom": "Harmonie", "type": "harmonie"}},
        {"type": "ensemble", "uuid": ENS2, "donnees": {"nom": "Big band", "type": "big_band"}},
        {"type": "oeuvre", "uuid": O1, "donnees": {"titre": "Africa", "compositeur": "Toto"}},
        {"type": "oeuvre", "uuid": O2, "donnees": {"titre": "Marche des Volontaires", "compositeur": "Louis Ganne"}},
        {"type": "oeuvre", "uuid": O3, "donnees": {"titre": "Greensleeves"}},
        {"type": "partie", "uuid": PA1, "donnees": {"oeuvre": O1, "type": "partie", "instrument": "Trompette",
                                                    "transposition": "sib", "pupitre": "2",
                                                    "fichier": {"sha256": "a1" * 32, "nb_pages": 3}}},
        {"type": "partie", "uuid": PA2, "donnees": {"oeuvre": O1, "type": "grille", "instrument": None,
                                                    "fichier": {"sha256": "a2" * 32, "nb_pages": 1}}},
        {"type": "partie", "uuid": PA3, "donnees": {"oeuvre": O2, "type": "partie", "instrument": "Clarinette",
                                                    "transposition": "sib", "pupitre": "1",
                                                    "fichier": {"sha256": "a3" * 32, "nb_pages": 2}}},
        {"type": "partie", "uuid": PA4, "donnees": {"oeuvre": O3, "type": "lead_sheet", "instrument": None,
                                                    "fichier": {"sha256": "a4" * 32, "nb_pages": 1}}},
    ]
    if setlist:
        objets.append({
            "type": "setlist", "uuid": S1,
            "modifie_le_contenu": "2026-12-22T17:00:00Z",
            "donnees": {"titre": "Concert de printemps", "ensemble": ENS, "type": "concert", "date": "2027-04-10",
                        "heure": "20:00", "lieu": "Salle des fêtes", "notes": "",
                        "elements": [{"cle": "e1", "type": "oeuvre", "oeuvre": O1, "note": "", "enchainer": True},
                                     {"cle": "e2", "type": "pause", "texte": "Entracte"},
                                     {"cle": "e3", "type": "oeuvre", "oeuvre": O2}],
                        "proprietaire": P_CAMILLE}})
    return objets


def etat(objets=None, *, tablettes=None, series=None, setlist=True):
    resultat = {"comptes": COMPTES, "appareils": APPAREILS, "objets": bibliotheque(setlist=setlist) + (objets or [])}
    if series:
        resultat["series"] = series
    if tablettes:
        resultat["tablettes"] = tablettes
    return resultat


def ann_donnees(*, partie=PA1, page=0, utilisateur=P_CAMILLE, type_="trait", x=0.1, texte=None):
    if type_ == "texte":
        donnees = {"x": x, "y": 0.2, "texte": texte or "rit.", "taille": 0.025, "couleur": "#000000"}
    else:
        donnees = {"points": [[x, 0.2, 1.0], [x + 0.1, 0.25, 0.8]], "couleur": "#C00000", "epaisseur": 0.003, "opacite": 1.0}
    return {"utilisateur": utilisateur, "partie": partie, "page": page, "type": type_, "donnees": donnees,
            "cree_le_client": "2026-12-22T18:30:00Z"}


def annotation_objet(n, **kwargs):
    extra = {k: kwargs.pop(k) for k in ("supprime", "suppression_directe", "modifie_le_contenu") if k in kwargs}
    return {"type": "annotation", "uuid": A(n), "donnees": ann_donnees(**kwargs), **extra}


def changement(type_, uuid_, id_, donnees, *, base=None, base_revision=None, supprime=False, age_ms=60000, modifie_le=None):
    resultat = {"type": type_, "uuid": uuid_, "id_changement": id_, "supprime": supprime,
                "base_revision": base_revision, "modifie_le": modifie_le, "age_ms": age_ms, "donnees": donnees}
    if base is not None:
        resultat["base"] = base
    return resultat


def envoyer(changements, *, compte="camille", appareil=TAB, horloge="2026-12-22T19:00:00Z", attendu=None, via=None):
    etape = {"action": "envoyer", "compte": compte, "appareil": appareil,
             "corps": {"horloge_envoi": horloge, "changements": changements}}
    if appareil is None:
        etape["via"] = via or "web"
    if attendu is not None:
        etape["attendu"] = attendu
    return etape


def res(uuid_, statut, **autres):
    return {"uuid": uuid_, "statut": statut, **autres}


def scenario(nom, description, regles, etat_initial, etapes, attendu_final=None, maintenant=MAINTENANT):
    resultat = {"nom": nom, "description": description, "regles": regles, "maintenant": maintenant,
                "etat_initial": etat_initial, "etapes": etapes}
    if attendu_final:
        resultat["attendu_final"] = attendu_final
    return resultat


# ===========================================================================
# tirage.json (§6.2, §6.3)
# ===========================================================================

TIRAGE = [
    scenario(
        "600_annotations_puis_100_oeuvres",
        "600 annotations puis 100 œuvres, limite 500 : les 700 objets arrivent, chacun une seule fois, "
        "en plusieurs pages ; la première page est pleine et s'arrête à la révision de son dernier objet.",
        ["§6.2"],
        etat(series=[
            {"type": "annotation", "nombre": 600, "uuid": "a1000000-0000-4000-8000-{n12}",
             "donnees": ann_donnees(x=0.001)},
            {"type": "oeuvre", "nombre": 100, "uuid": "0e100000-0000-4000-8000-{n12}",
             "donnees": {"titre": "Œuvre n° {n}"}},
        ]),
        [
            {"action": "tirer", "depuis": 0, "limite": 500,
             "attendu": {"encore": True, "reinitialiser": False, "nombre": 500, "revision": "dernier_objet"}},
            {"action": "tirer_tout", "depuis": 0, "limite": 500,
             "attendu": {"par_type": {"annotation": 600, "oeuvre": 103}, "uuids_distincts": True}},
            {"action": "tirer_tout", "depuis": 0, "limite": 1000,
             "attendu": {"par_type": {"annotation": 600, "oeuvre": 103}, "uuids_distincts": True}},
        ],
    ),
    scenario(
        "tri_global_et_curseur",
        "Des objets de types différents écrits en alternance sortent triés par révision, tous types "
        "confondus ; avec limite 3, « revision » est celle du 3e objet, et la page suivante repart de là.",
        ["§6.2"],
        etat(),
        [
            {"action": "marquer", "nom": "debut"},
            {"action": "creer", "type": "oeuvre", "uuid": "0e200000-0000-4000-8000-000000000001", "donnees": {"titre": "Un"}},
            {"action": "creer", "type": "annotation", "uuid": A(201), "donnees": ann_donnees()},
            {"action": "creer", "type": "oeuvre", "uuid": "0e200000-0000-4000-8000-000000000002", "donnees": {"titre": "Deux"}},
            {"action": "creer", "type": "annotation", "uuid": A(202), "donnees": ann_donnees()},
            {"action": "creer", "type": "ensemble", "uuid": "e0200000-0000-4000-8000-000000000001", "donnees": {"nom": "Quintette"}},
            {"action": "tirer", "depuis": "marque:debut", "limite": 3,
             "attendu": {"encore": True, "nombre": 3, "revision": "dernier_objet",
                         "uuids": ["0e200000-0000-4000-8000-000000000001", A(201), "0e200000-0000-4000-8000-000000000002"]}},
            {"action": "tirer_tout", "depuis": "marque:debut", "limite": 2,
             "attendu": {"pages": 3, "par_type": {"oeuvre": 2, "annotation": 2, "ensemble": 1}, "uuids_distincts": True}},
            {"action": "tirer", "depuis": "actuelle:e0200000-0000-4000-8000-000000000001", "limite": 500,
             "attendu": {"encore": False, "nombre": 0, "revision": "plafond"}},
        ],
    ),
    scenario(
        "ecriture_pendant_le_tirage",
        "Un objet modifié entre deux pages d'un tirage revient plus loin avec sa nouvelle révision : rien n'est raté.",
        ["§6.2", "§4.0.1"],
        etat([annotation_objet(1)], series=[
            {"type": "oeuvre", "nombre": 30, "uuid": "0e300000-0000-4000-8000-{n12}", "donnees": {"titre": "Pièce {n}"}}]),
        [
            {"action": "tirer_tout", "depuis": 0, "limite": 50,
             "pendant": [
                 {"apres_page": 1, "action": "envoyer", "compte": "camille", "appareil": TAB,
                  "corps": {"horloge_envoi": MAINTENANT, "changements": [
                      changement("annotation", A(1), ID(1), {"page": 2}, base={"page": 0},
                                 base_revision="actuelle:" + A(1))]}},
                 {"apres_page": 1, "action": "creer", "type": "oeuvre", "uuid": "0e300000-0000-4000-8000-000000000999",
                  "donnees": {"titre": "Arrivée pendant le tirage"}},
             ],
             "attendu": {"contient": [A(1), "0e300000-0000-4000-8000-000000000999"]}},
            {"action": "verifier", "objets": [{"type": "annotation", "uuid": A(1), "donnees": {"page": 2}}]},
        ],
    ),
    scenario(
        "limite_de_deux_mo",
        "Des objets lourds (300 Ko chacun) : une page s'arrête avant 2 Mo, avec « encore » ; tous finissent par arriver.",
        ["§6.2"],
        etat(series=[{"type": "annotation", "nombre": 12, "uuid": "a4000000-0000-4000-8000-{n12}",
                      "donnees": ann_donnees(), "bourrage_octets": 300000}]),
        [
            {"action": "marquer", "nom": "apres"},
            {"action": "tirer", "depuis": 0, "limite": 1000,
             "attendu": {"encore": True, "revision": "dernier_objet"}},
            {"action": "tirer_tout", "depuis": 0, "limite": 1000,
             "attendu": {"par_type": {"annotation": 12}, "uuids_distincts": True}},
        ],
    ),
    scenario(
        "pierres_tombales_et_mode_complet",
        "Une annotation gommée est tirée comme pierre tombale (supprime=true, avec ses données) ; le mode "
        "complet ne renvoie que les objets non supprimés et ne demande jamais de réinitialisation.",
        ["§6.2", "§6.3"],
        etat([annotation_objet(1), annotation_objet(2, supprime=True, suppression_directe=True)]),
        [
            {"action": "tirer", "depuis": 0, "limite": 1000,
             "attendu": {"encore": False, "objets": [
                 {"uuid": A(2), "type": "annotation", "supprime": True, "donnees": {"partie": PA1, "page": 0}},
                 {"uuid": A(1), "supprime": False}]}},
            {"action": "tirer", "depuis": 0, "limite": 1000, "complet": True,
             "attendu": {"encore": False, "reinitialiser": False, "objets": [{"uuid": A(1)}], "absents": [A(2)]}},
        ],
    ),
    scenario(
        "suppression_pendant_une_reinitialisation_interrompue",
        "Une réinitialisation coupée après une page (entrée en scène, NAS éteint) reprend plus tard depuis "
        "la révision de cette page : une setlist livrée par la première page puis mise à la corbeille avant "
        "la reprise arrive comme pierre tombale, sinon la tablette la garderait pour toujours. La première "
        "page d'un tirage complet (depuis 0) n'envoie toujours aucune pierre tombale.",
        ["§6.2 étape 3", "§6.3"],
        etat(),
        [
            {"action": "marquer", "nom": "avant"},
            {"action": "creer", "type": "setlist", "uuid": S2,
             "donnees": {"titre": "Concert d'été", "ensemble": ENS, "type": "concert", "date": "2027-06-21",
                         "elements": [], "proprietaire": P_CAMILLE}},
            {"action": "marquer", "nom": "apres_la_setlist"},
            {"action": "creer", "type": "annotation", "uuid": A(301), "donnees": ann_donnees()},
            {"action": "tirer", "depuis": "marque:avant", "limite": 1, "complet": True,
             "attendu": {"encore": True, "reinitialiser": False, "nombre": 1, "revision": "dernier_objet",
                         "objets": [{"uuid": S2, "supprime": False}]}},
            {"action": "mettre_a_la_corbeille", "type": "setlist", "uuid": S2, "compte": "camille"},
            {"action": "tirer", "depuis": "marque:apres_la_setlist", "limite": 500, "complet": True,
             "attendu": {"encore": False, "reinitialiser": False, "uuids": [A(301), S2],
                         "objets": [{"uuid": A(301), "supprime": False}, {"uuid": S2, "supprime": True}]}},
            {"action": "tirer", "depuis": 0, "limite": 1000, "complet": True,
             "attendu": {"encore": False, "objets": [{"uuid": A(301)}], "absents": [S2]}},
        ],
    ),
    scenario(
        "reinitialisation_sous_le_seuil",
        "Vider la corbeille relève le seuil des révisions conservées : une tablette dont le curseur est "
        "sous le seuil reçoit « reinitialiser » sans objet ; depuis=0 (première synchro), le mode complet "
        "et un curseur à jour ne la reçoivent pas ; un curseur au-delà du compteur la reçoit aussi.",
        ["§6.2 étape 1", "§6.3", "§4.0.5"],
        etat([annotation_objet(1)]),
        [
            {"action": "marquer", "nom": "ancien_curseur"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "camille"},
            {"action": "vider_corbeille", "compte": "camille"},
            {"action": "tirer", "depuis": "marque:ancien_curseur", "limite": 500,
             "attendu": {"reinitialiser": True, "nombre": 0, "revision": 0}},
            {"action": "tirer", "depuis": 0, "limite": 500, "attendu": {"reinitialiser": False}},
            {"action": "tirer", "depuis": "marque:ancien_curseur", "limite": 500, "complet": True,
             "attendu": {"reinitialiser": False, "absents": [A(1), O1, PA1, PA2]}},
            {"action": "marquer", "nom": "a_jour"},
            {"action": "tirer", "depuis": "marque:a_jour", "limite": 500,
             "attendu": {"reinitialiser": False, "encore": False, "nombre": 0}},
            {"action": "tirer", "depuis": 999999999, "limite": 500, "attendu": {"reinitialiser": True, "nombre": 0}},
        ],
        {"seuil": "positif", "absents": [{"type": "annotation", "uuid": A(1)}, {"type": "oeuvre", "uuid": O1}]},
    ),
]

# ===========================================================================
# envoi.json (§6.4)
# ===========================================================================

d_lecture = lecture(P_CAMILLE, PA1)
d_choix = choix(P_CAMILLE, O1, ENS)
d_favori = favori(P_CAMILLE, O1)
d_archive = morceau_archive(P_CAMILLE, ENS, O1)
DONNEES_ARCHIVE = {"utilisateur": P_CAMILLE, "ensemble": ENS, "oeuvre": O1}

ENVOI = [
    scenario(
        "creation_d_une_annotation",
        "Une annotation créée hors ligne est appliquée telle quelle ; la réponse donne l'objet serveur au "
        "format du tirage ; l'envoi mesure le décalage d'horloge de la tablette.",
        ["§6.4", "§6.4.4"],
        etat(),
        [envoyer([changement("annotation", A(1), ID(1), ann_donnees(type_="texte", texte="rit."), age_ms=1800000)],
                 horloge="2026-12-22T19:02:00Z",
                 attendu={"resultats": [res(A(1), "applique", id_changement=ID(1), objet={
                     "type": "annotation", "uuid": A(1), "supprime": False,
                     "modifie_le_contenu": "2026-12-22T18:30:00Z",
                     "donnees": {"utilisateur": P_CAMILLE, "partie": PA1, "page": 0, "type": "texte",
                                 "donnees": {"texte": "rit."}, "cree_le_client": "2026-12-22T18:30:00Z"}})],
                     "decalage_horloge_s": -120})],
        {"historique": [{"action": "synchro", "nombre": 1}]},
    ),
    scenario(
        "renvoi_d_un_changement_deja_applique",
        "Coupure : la tablette n'a pas reçu la réponse et renvoie le même lot. Le second envoi répond "
        "« applique » avec la même révision, sans rien écrire ni créer de doublon.",
        ["§6.4.3 étape 2", "recette n° 8"],
        etat(),
        [
            envoyer([changement("annotation", A(1), ID(1), ann_donnees()),
                     changement("setlist", S2, ID(2), {"titre": "Répétition", "ensemble": ENS, "type": "repetition",
                                                        "date": "2027-01-07", "heure": "20:30", "lieu": "", "notes": "",
                                                        "elements": [], "proprietaire": P_CAMILLE})],
                    attendu={"resultats": [res(A(1), "applique"), res(S2, "applique")]}),
            envoyer([changement("annotation", A(1), ID(1), ann_donnees()),
                     changement("setlist", S2, ID(2), {"titre": "Répétition", "ensemble": ENS, "type": "repetition",
                                                        "date": "2027-01-07", "heure": "20:30", "lieu": "", "notes": "",
                                                        "elements": [], "proprietaire": P_CAMILLE})],
                    attendu={"resultats": [res(A(1), "applique", revision_inchangee=True),
                                           res(S2, "applique", revision_inchangee=True)]}),
        ],
        {"compter": [{"type": "annotation", "nombre": 1}, {"type": "setlist", "titre_contient": "Répétition", "nombre": 1}],
         "historique": [{"action": "creer", "objet_uuid": S2, "nombre": 1}]},
    ),
    scenario(
        "renvoi_apres_un_autre_changement",
        "La réponse d'une modification de setlist est perdue, une autre tablette modifie la setlist, puis "
        "la première renvoie son changement : il est reconnu comme déjà appliqué (aucune copie, aucun conflit).",
        ["§6.4.3 étape 2", "§6.4.3 étape 6"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle B"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base")]),
            envoyer([changement("setlist", S1, ID(2), {"notes": "Tenue noire"}, base={"notes": ""},
                                base_revision="actuelle:" + S1)], appareil=LIS),
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle B"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base")],
                    attendu={"resultats": [res(S1, "applique", revision_inchangee=True,
                                               objet={"donnees": {"lieu": "Salle B", "notes": "Tenue noire"}})]}),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "(version de", "nombre": 0}],
         "historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "donnees_identiques_sans_nouvelle_revision",
        "Un changement dont les valeurs sont déjà celles du serveur est « applique » sans nouvelle révision ni historique.",
        ["§6.4.3 étape 4"],
        etat([annotation_objet(1)]),
        [envoyer([changement("annotation", A(1), ID(5), {"page": 0, "type": "trait"}, base={"page": 0, "type": "trait"},
                             base_revision=1)],
                 attendu={"resultats": [res(A(1), "applique", revision_inchangee=True)]})],
        {"historique": [{"action": "synchro", "nombre": 0}]},
    ),
    scenario(
        "validation_et_refus",
        "Chaque changement est validé seul : type non modifiable, champ inconnu, champ de partie réservé, "
        "suppression d'une partie, uuid déterministe faux, annotation au nom de l'autre compte, "
        "annotation de l'autre compte : « refuse » avec le bon code, sans bloquer les autres.",
        ["§6.4.1", "§6.4.3 étape 1", "§4.0.4"],
        etat([annotation_objet(9, utilisateur=P_SACHA)]),
        [envoyer([
            changement("oeuvre", O1, ID(1), {"titre": "Autre titre"}, base={"titre": "Africa"}, base_revision=1),
            changement("annotation", A(1), ID(2), {**ann_donnees(), "couleur": "#000000"}),
            changement("partie", PA1, ID(3), {"libelle": "Trompette solo"}, base={"libelle": ""}, base_revision=1),
            changement("partie", PA1, ID(4), {}, supprime=True, base_revision=1),
            changement("favori", INCONNU, ID(5), {"utilisateur": P_CAMILLE, "oeuvre": O1}),
            changement("annotation", A(2), ID(6), ann_donnees(utilisateur=P_SACHA)),
            changement("annotation", A(9), ID(7), {"page": 1}, base={"page": 0}, base_revision="actuelle:" + A(9)),
            changement("annotation", A(3), ID(8), {**ann_donnees(), "page": -1}),
            changement("annotation", A(4), ID(9), ann_donnees()),
        ], attendu={"resultats": [
            res(O1, "refuse", erreur="changement_invalide"),
            res(A(1), "refuse", erreur="changement_invalide", objet=None),
            res(PA1, "refuse", erreur="changement_invalide", objet={"uuid": PA1}),
            res(PA1, "refuse", erreur="changement_invalide"),
            res(INCONNU, "refuse", erreur="changement_invalide", objet=None),
            res(A(2), "refuse", erreur="proprietaire", objet=None),
            res(A(9), "refuse", erreur="proprietaire", objet={"donnees": {"page": 0}}),
            res(A(3), "refuse", erreur="changement_invalide"),
            res(A(4), "applique"),
        ]})],
        {"objets": [{"type": "annotation", "uuid": A(9), "donnees": {"page": 0}},
                    {"type": "oeuvre", "uuid": O1, "donnees": {"titre": "Africa"}}],
         "absents": [{"type": "annotation", "uuid": A(1)}, {"type": "annotation", "uuid": A(2)}],
         "historique": [{"action": "rejet", "nombre": 8}]},
    ),
    scenario(
        "uuid_inconnu",
        "Objet inconnu du serveur : une suppression est « applique » sans rien créer (pas d'objet dans la "
        "réponse) ; une partie inconnue est refusée (« objet_efface ») ; une annotation sur une partie "
        "effacée définitivement est refusée (« parent_efface ») et ses données sont copiées dans l'historique.",
        ["§6.4.3 étape 3"],
        etat(),
        [envoyer([
            changement("annotation", A(1), ID(1), ann_donnees(), supprime=True),
            changement("partie", INCONNU, ID(2), {"rognage_independant": True}, base={"rognage_independant": False}, base_revision=3),
            changement("annotation", A(2), ID(3), ann_donnees(partie=INCONNU, texte="à garder", type_="texte")),
        ], attendu={"resultats": [
            res(A(1), "applique", objet=None),
            res(INCONNU, "refuse", erreur="objet_efface", objet=None),
            res(A(2), "refuse", erreur="parent_efface", objet=None),
        ]})],
        {"absents": [{"type": "annotation", "uuid": A(1)}, {"type": "annotation", "uuid": A(2)}],
         "historique": [{"action": "rejet", "objet_uuid": A(2), "nombre": 1, "details_contient": "à garder"}]},
    ),
    scenario(
        "annotation_sur_une_partie_a_la_corbeille",
        "Une annotation faite hors ligne sur une partie mise à la corbeille entre-temps est créée dans le "
        "lot de la partie (supprimée, non directe) : la restauration de l'œuvre la rend.",
        ["§6.4.3 étape 3", "§4.0.5", "recette n° 9"],
        etat(),
        [
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            envoyer([changement("annotation", A(1), ID(1), ann_donnees(texte="pp subito", type_="texte"))],
                    attendu={"resultats": [res(A(1), "applique", objet={"supprime": True})]}),
            {"action": "verifier", "objets": [{"type": "annotation", "uuid": A(1), "supprime": True, "suppression_directe": False}]},
            {"action": "restaurer", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": False, "donnees": {"donnees": {"texte": "pp subito"}}},
                    {"type": "partie", "uuid": PA1, "supprime": False}]},
    ),
    scenario(
        "modification_sans_conflit",
        "Personne n'a modifié l'objet depuis la version de base de la tablette : la modification s'applique.",
        ["§6.4.3 étape 5"],
        etat([annotation_objet(1)]),
        [envoyer([changement("annotation", A(1), ID(1), {"page": 2, "donnees": {"points": [[0.5, 0.5, 1.0]], "couleur": "#000000", "epaisseur": 0.004, "opacite": 1.0}},
                             base={"page": 0, "donnees": ann_donnees()["donnees"]}, base_revision="actuelle:" + A(1))],
                 attendu={"resultats": [res(A(1), "applique", objet={"donnees": {"page": 2}})]})],
    ),
    scenario(
        "fusion_par_champ",
        "Le site a changé le lieu, la tablette (partie d'une version plus ancienne) a changé les notes et "
        "l'heure : les deux modifications sont gardées, sans conflit.",
        ["§6.4.3 étape 6 (fusion par champ)"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle B"}, "compte": "sacha"},
            envoyer([changement("setlist", S1, ID(1), {"notes": "Tenue noire", "heure": "20:30"},
                                base={"notes": "", "heure": "20:00"}, base_revision="marque:base")],
                    attendu={"resultats": [res(S1, "applique", objet={"donnees": {"lieu": "Salle B", "notes": "Tenue noire", "heure": "20:30"}})]}),
        ],
        {"compter": [{"type": "setlist", "nombre": 1}], "historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "meme_champ_la_tablette_plus_recente_gagne",
        "Même champ modifié des deux côtés : la tablette l'a changé 10 minutes après le site, sa valeur "
        "gagne ; la version du site devient la setlist « (version de Sacha, site web) » (le compte qui l'a "
        "écrite sur le site) et le conflit est tracé.",
        ["§6.4.3 étape 6", "§6.4.4"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle B"}, "compte": "sacha"},
            {"action": "avancer", "secondes": 1800},
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle C"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=1200000)],
                    horloge="2026-12-22T19:30:00Z",
                    attendu={"resultats": [res(S1, "applique", objet={"donnees": {"lieu": "Salle C"}})]}),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Sacha, site web)", "nombre": 1},
                     {"type": "setlist", "titre_contient": "(version de web)", "nombre": 0}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1, "details_contient": "Salle B"}]},
    ),
    scenario(
        "meme_champ_la_tablette_plus_ancienne_perd",
        "Même champ modifié des deux côtés : la modification de la tablette est plus ancienne, le serveur "
        "garde la sienne (« conflit ») et la version de la tablette devient une nouvelle setlist "
        "« (version de Tablette de Camille) », même formation, même date.",
        ["§6.4.3 étape 6", "recette n° 7"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "avancer", "secondes": 600},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle B"}, "compte": "sacha"},
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle C", "elements": [{"cle": "e3", "type": "oeuvre", "oeuvre": O2}]},
                                base={"lieu": "Salle des fêtes", "elements": [
                                    {"cle": "e1", "type": "oeuvre", "oeuvre": O1, "note": "", "enchainer": True},
                                    {"cle": "e2", "type": "pause", "texte": "Entracte"},
                                    {"cle": "e3", "type": "oeuvre", "oeuvre": O2}]},
                                base_revision="marque:base", age_ms=900000)],
                    attendu={"resultats": [res(S1, "conflit", message_contient="(version de Tablette de Camille)",
                                               objet={"donnees": {"lieu": "Salle B", "elements": [
                                                   {"cle": "e3", "type": "oeuvre", "oeuvre": O2}]}})]}),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Tablette de Camille)", "nombre": 1}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1, "details_contient": "Salle C"}]},
    ),
    scenario(
        "egalite_le_serveur_garde_la_sienne",
        "Même champ, même date (à la milliseconde) : le serveur garde sa valeur.",
        ["§6.4.3 étape 6"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle B"}, "compte": "sacha"},
            {"action": "avancer", "secondes": 60},
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle C"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=60000)],
                    attendu={"resultats": [res(S1, "conflit", objet={"donnees": {"lieu": "Salle B"}})]}),
        ],
    ),
    scenario(
        "horloges_decalees",
        "Deux tablettes aux horloges fausses (+1 h et −30 min), redémarrées (pas d'age_ms) : la date de "
        "chaque changement est recalée sur l'heure du serveur (modifie_le + maintenant − horloge_envoi). "
        "La liseuse a changé le lieu 10 minutes APRÈS la tablette, même si son horloge affiche plus tôt : elle gagne.",
        ["§6.4.4"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("setlist", S1, ID(2), {"lieu": "Salle de la liseuse"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=None, modifie_le="2026-12-22T18:20:00Z")],
                    appareil=LIS, horloge="2026-12-22T18:30:00Z",
                    attendu={"resultats": [res(S1, "applique")], "decalage_horloge_s": 1800}),
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle de la tablette"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=None, modifie_le="2026-12-22T19:40:00Z")],
                    horloge="2026-12-22T20:00:00Z",
                    attendu={"resultats": [res(S1, "conflit", objet={"donnees": {"lieu": "Salle de la liseuse"}})],
                             "decalage_horloge_s": -3600}),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "modifie_le_contenu": "2026-12-22T18:50:00Z"}],
         "compter": [{"type": "setlist", "titre_contient": "(version de Tablette de Camille)", "nombre": 1}]},
    ),
    scenario(
        "date_plafonnee_a_l_heure_du_serveur",
        "Une tablette en avance sans horloge d'envoi : la date de son changement ne dépasse jamais l'heure du serveur.",
        ["§6.4.4"],
        etat(),
        [envoyer([changement("annotation", A(1), ID(1), ann_donnees(), age_ms=None, modifie_le="2027-06-01T00:00:00Z")],
                 horloge=None,
                 attendu={"resultats": [res(A(1), "applique", objet={"modifie_le_contenu": MAINTENANT})]})],
    ),
    scenario(
        "annotation_suppression_contre_modification",
        "La liseuse a déplacé une annotation, la tablette (base plus ancienne) l'a gommée : la suppression "
        "gagne ; la version modifiée reste lisible dans l'historique du conflit.",
        ["§6.4.3 étape 6"],
        etat([annotation_objet(1)]),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("annotation", A(1), ID(1), {"page": 1}, base={"page": 0}, base_revision="marque:base")], appareil=LIS),
            envoyer([changement("annotation", A(1), ID(2), {}, supprime=True, base_revision="marque:base")],
                    attendu={"resultats": [res(A(1), "applique", objet={"supprime": True})]}),
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": True, "suppression_directe": True}],
         "historique": [{"action": "conflit", "objet_uuid": A(1), "nombre": 1}]},
    ),
    scenario(
        "annotation_modifiee_alors_qu_elle_etait_gommee",
        "Une annotation gommée sur la liseuse et modifiée sur la tablette (base plus ancienne) : la "
        "suppression gagne (« conflit ») ; la modification reçue est notée dans l'historique.",
        ["§6.4.3 étape 6"],
        etat([annotation_objet(1)]),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("annotation", A(1), ID(1), {}, supprime=True, base_revision="marque:base")], appareil=LIS),
            envoyer([changement("annotation", A(1), ID(2), {"page": 2}, base={"page": 0}, base_revision="marque:base")],
                    attendu={"resultats": [res(A(1), "conflit", objet={"supprime": True, "donnees": {"page": 0}})]}),
        ],
        {"historique": [{"action": "conflit", "objet_uuid": A(1), "nombre": 1, "details_contient": "\"page\": 2"}]},
    ),
    scenario(
        "annotation_modifiee_dans_la_corbeille",
        "Une annotation modifiée hors ligne alors que son œuvre a été mise à la corbeille : la modification "
        "s'applique, l'annotation reste dans le lot ; la restauration de l'œuvre la rend modifiée.",
        ["§6.4.3 étape 6", "§4.0.5"],
        etat([annotation_objet(1)]),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            envoyer([changement("annotation", A(1), ID(1), {"page": 1}, base={"page": 0}, base_revision="marque:base")],
                    attendu={"resultats": [res(A(1), "applique", objet={"supprime": True, "donnees": {"page": 1}})]}),
            {"action": "restaurer", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": False, "donnees": {"page": 1}}]},
    ),
    scenario(
        "annotation_gommee_dans_la_corbeille",
        "Une annotation gommée sur la tablette alors que son œuvre est à la corbeille devient une suppression "
        "directe : restaurer l'œuvre ne la fait pas revenir.",
        ["§6.4.3 étape 6", "§4.0.5"],
        etat([annotation_objet(1), annotation_objet(2)]),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            envoyer([changement("annotation", A(1), ID(1), {}, supprime=True, base_revision="marque:base")],
                    attendu={"resultats": [res(A(1), "applique", objet={"supprime": True})]}),
            {"action": "restaurer", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": True, "suppression_directe": True},
                    {"type": "annotation", "uuid": A(2), "supprime": False}]},
    ),
    scenario(
        "setlist_suppression_contre_modification",
        "Une setlist modifiée sur le site et supprimée sur la tablette (base plus ancienne) : la "
        "modification gagne (« conflit ») et la tablette récupère la setlist.",
        ["§6.4.3 étape 6"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle B"}, "compte": "sacha"},
            envoyer([changement("setlist", S1, ID(1), {}, supprime=True, base_revision="marque:base")],
                    attendu={"resultats": [res(S1, "conflit", objet={"supprime": False, "donnees": {"lieu": "Salle B"}})]}),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "supprime": False}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1}]},
    ),
    scenario(
        "setlist_modifiee_alors_qu_elle_etait_supprimee",
        "Une setlist mise à la corbeille sur le site et modifiée hors ligne sur la tablette : elle sort de "
        "la corbeille avec la modification, et l'historique dit « restaurée par une modification de … ».",
        ["§6.4.3 étape 6"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "mettre_a_la_corbeille", "type": "setlist", "uuid": S1, "compte": "sacha"},
            envoyer([changement("setlist", S1, ID(1), {"notes": "Tenue noire"}, base={"notes": ""}, base_revision="marque:base")],
                    attendu={"resultats": [res(S1, "applique", objet={"supprime": False, "donnees": {"notes": "Tenue noire"}})]}),
        ],
        {"historique": [{"action": "restaurer", "objet_uuid": S1, "nombre": 1, "details_contient": ID(1)}]},
    ),
    scenario(
        "setlist_supprimee_puis_purgee_puis_modifiee",
        "Une setlist purgée (corbeille vidée) puis modifiée hors ligne : la modification seule (quelques "
        "champs) est refusée « objet_efface », pour que la tablette la renvoie en entier ; renvoyée entière "
        "(création, même uuid), elle est recréée.",
        ["§6.4.3 étape 3"],
        etat(),
        [
            {"action": "mettre_a_la_corbeille", "type": "setlist", "uuid": S1, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            envoyer([changement("setlist", S1, ID(1), {"notes": "Tenue noire"}, base={"notes": ""}, base_revision=5)],
                    attendu={"resultats": [res(S1, "refuse", erreur="objet_efface", objet=None)]}),
            envoyer([changement("setlist", S1, ID(2), {"titre": "Concert de printemps", "ensemble": ENS, "type": "concert",
                                                        "date": "2027-04-10", "heure": "20:00", "lieu": "Salle des fêtes",
                                                        "notes": "Tenue noire", "elements": [], "proprietaire": P_CAMILLE})],
                    attendu={"resultats": [res(S1, "applique", objet={"supprime": False, "donnees": {"notes": "Tenue noire"}})]}),
        ],
    ),
    scenario(
        "setlist_avec_formation_effacee",
        "Une setlist créée hors ligne pour une formation effacée définitivement entre-temps est créée sans formation.",
        ["§6.4.3 étape 3", "§4.0.5"],
        etat(),
        [
            {"action": "mettre_a_la_corbeille", "type": "ensemble", "uuid": ENS2, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            envoyer([changement("setlist", S2, ID(1), {"titre": "Bal", "ensemble": ENS2, "type": "concert", "date": None,
                                                        "heure": None, "lieu": "", "notes": "", "elements": [],
                                                        "proprietaire": P_CAMILLE})],
                    attendu={"resultats": [res(S2, "applique", objet={"donnees": {"titre": "Bal", "ensemble": None}})]}),
        ],
    ),
    scenario(
        "favori_retire_puis_remis",
        "Favori (uuid déterministe) : retiré sur la liseuse, remis sur la tablette avec une base plus "
        "ancienne : l'état reçu s'applique, sans conflit ; retiré à nouveau : appliqué.",
        ["§6.4.3 étape 6", "§4.0.4"],
        etat([{"type": "favori", "uuid": d_favori, "donnees": {"utilisateur": P_CAMILLE, "oeuvre": O1}}]),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("favori", d_favori, ID(1), {}, supprime=True, base_revision="marque:base")], appareil=LIS),
            envoyer([changement("favori", d_favori, ID(2), {"utilisateur": P_CAMILLE, "oeuvre": O1}, supprime=False, base_revision="marque:base")],
                    attendu={"resultats": [res(d_favori, "applique", objet={"supprime": False})]}),
            envoyer([changement("favori", d_favori, ID(3), {}, supprime=True, base_revision="marque:base")],
                    attendu={"resultats": [res(d_favori, "applique", objet={"supprime": True})]}),
        ],
        {"historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "morceau_archive_sur_deux_tablettes",
        "« Archiver pour moi » dans une formation, hors ligne sur deux tablettes : une seule ligne sur le NAS. "
        "Remis en cours sur la liseuse puis archivé de nouveau sur la tablette avec une base plus ancienne : "
        "l'état reçu s'applique, sans conflit. Le même morceau dans une autre formation est un autre objet. "
        "Archiver au nom de l'autre compte est refusé, comme un uuid qui ne vient pas des trois références.",
        ["§4.0.4", "§4.1", "§6.4.1", "§6.4.3 étape 6"],
        etat(),
        [
            envoyer([changement("morceau_archive", d_archive, ID(1), DONNEES_ARCHIVE)], appareil=LIS,
                    attendu={"resultats": [res(d_archive, "applique", objet={"supprime": False, "donnees": DONNEES_ARCHIVE})]}),
            {"action": "marquer", "nom": "base"},
            envoyer([changement("morceau_archive", d_archive, ID(2), DONNEES_ARCHIVE)],
                    attendu={"resultats": [res(d_archive, "applique", revision_inchangee=True)]}),
            envoyer([changement("morceau_archive", d_archive, ID(3), {}, supprime=True, base_revision="marque:base")], appareil=LIS,
                    attendu={"resultats": [res(d_archive, "applique", objet={"supprime": True})]}),
            envoyer([changement("morceau_archive", d_archive, ID(4), DONNEES_ARCHIVE, supprime=False, base_revision="marque:base")],
                    attendu={"resultats": [res(d_archive, "applique", objet={"supprime": False})]}),
            envoyer([
                changement("morceau_archive", morceau_archive(P_CAMILLE, ENS2, O1), ID(5), {**DONNEES_ARCHIVE, "ensemble": ENS2}),
                changement("morceau_archive", morceau_archive(P_SACHA, ENS, O1), ID(6), {**DONNEES_ARCHIVE, "utilisateur": P_SACHA}),
                changement("morceau_archive", INCONNU, ID(7), DONNEES_ARCHIVE),
            ], attendu={"resultats": [
                res(morceau_archive(P_CAMILLE, ENS2, O1), "applique"),
                res(morceau_archive(P_SACHA, ENS, O1), "refuse", erreur="proprietaire", objet=None),
                res(INCONNU, "refuse", erreur="changement_invalide", objet=None),
            ]}),
        ],
        {"objets": [{"type": "morceau_archive", "uuid": d_archive, "supprime": False}],
         "compter": [{"type": "morceau_archive", "nombre": 2}],
         "historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "lecture_la_plus_recente_gagne",
        "Reprise de lecture modifiée sur deux tablettes : la position lue le plus récemment gagne, quelle "
        "que soit l'ordre d'arrivée.",
        ["§6.4.3 étape 6", "§4.0.4"],
        etat([{"type": "lecture", "uuid": d_lecture, "donnees": {"utilisateur": P_CAMILLE, "partie": PA1, "derniere_position": 0}}]),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("lecture", d_lecture, ID(1), {"derniere_position": 2}, base={"derniere_position": 0},
                                base_revision="marque:base", age_ms=60000)], appareil=LIS),
            envoyer([changement("lecture", d_lecture, ID(2), {"derniere_position": 1}, base={"derniere_position": 0},
                                base_revision="marque:base", age_ms=600000)],
                    attendu={"resultats": [res(d_lecture, "conflit", objet={"donnees": {"derniere_position": 2}})]}),
        ],
    ),
    scenario(
        "choix_de_partie_suppression_plus_ancienne",
        "Un choix de partie changé sur la liseuse puis retiré plus tôt sur la tablette : la suppression, "
        "plus ancienne, est refusée (« conflit ») ; plus récente, elle est appliquée.",
        ["§6.4.3 étape 6"],
        etat([{"type": "choix_partie", "uuid": d_choix, "donnees": {"utilisateur": P_CAMILLE, "oeuvre": O1, "ensemble": ENS, "partie": PA1}}]),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("choix_partie", d_choix, ID(1), {"partie": PA2}, base={"partie": PA1},
                                base_revision="marque:base", age_ms=60000)], appareil=LIS),
            envoyer([changement("choix_partie", d_choix, ID(2), {}, supprime=True, base_revision="marque:base", age_ms=600000)],
                    attendu={"resultats": [res(d_choix, "conflit", objet={"supprime": False, "donnees": {"partie": PA2}})]}),
            envoyer([changement("choix_partie", d_choix, ID(3), {}, supprime=True, base_revision="marque:base", age_ms=0)],
                    attendu={"resultats": [res(d_choix, "applique", objet={"supprime": True})]}),
        ],
    ),
    scenario(
        "choix_de_partie_d_une_autre_oeuvre",
        "Un choix de partie qui désigne une partie d'une autre œuvre est refusé ; « je ne joue pas ce morceau » (partie nulle) est permis.",
        ["§6.4.1", "§7.2"],
        etat(),
        [envoyer([
            changement("choix_partie", choix(P_CAMILLE, O1, None), ID(1), {"utilisateur": P_CAMILLE, "oeuvre": O1, "ensemble": None, "partie": PA3}),
            changement("choix_partie", choix(P_CAMILLE, O2, ENS), ID(2), {"utilisateur": P_CAMILLE, "oeuvre": O2, "ensemble": ENS, "partie": None}),
        ], attendu={"resultats": [
            res(choix(P_CAMILLE, O1, None), "refuse", erreur="changement_invalide"),
            res(choix(P_CAMILLE, O2, ENS), "applique", objet={"donnees": {"partie": None, "ensemble": ENS}}),
        ]})],
    ),
    scenario(
        "partie_reglages_page_par_page",
        "Rotation de la page 1 sur la tablette, coupure de la page 1 et rotation de la page 0 sur la "
        "liseuse, à partir de la même base : tout est gardé (fusion page par page, réglages envoyés seuls) ; "
        "la même page tournée différemment des deux côtés : la plus récente gagne. Une page qui n'existe pas est refusée.",
        ["§6.4.1", "§6.4.2", "§6.4.3 étape 6", "§5.3"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("partie", PA1, ID(1), {"pages": {"1": {"rotation": 90}}}, base={"pages": {"1": {"rotation": 0}}},
                                base_revision="marque:base", age_ms=120000)]),
            envoyer([changement("partie", PA1, ID(2), {"pages": {"1": {"coupure": 0.45}, "0": {"rotation": 180}}},
                                base={"pages": {"1": {"coupure": None}, "0": {"rotation": 0}}}, base_revision="marque:base",
                                age_ms=60000)], appareil=LIS,
                    attendu={"resultats": [res(PA1, "applique", objet={"donnees": {"pages": [
                        {"rotation": 180, "coupure": None}, {"rotation": 90, "coupure": 0.45}, {"rotation": 0}]}})]}),
            envoyer([changement("partie", PA1, ID(3), {"pages": {"1": {"rotation": 270}}}, base={"pages": {"1": {"rotation": 0}}},
                                base_revision="marque:base", age_ms=30000)], compte="sacha", appareil=TAB_S,
                    attendu={"resultats": [res(PA1, "applique", objet={"donnees": {"pages": [
                        {"rotation": 180}, {"rotation": 270, "coupure": 0.45}, {"rotation": 0}]}})]}),
            envoyer([changement("partie", PA1, ID(4), {"pages": {"3": {"rotation": 90}}}, base={"pages": {"3": {"rotation": 0}}},
                                base_revision="actuelle:" + PA1),
                     changement("partie", PA1, ID(5), {"ordre_lecture": [0, 1, 2, 0, 1, 3]}, base={"ordre_lecture": None},
                                base_revision="actuelle:" + PA1),
                     changement("partie", PA1, ID(6), {"ordre_lecture": [0, 1, 2, 0, 1], "rognage_independant": True},
                                base={"ordre_lecture": None, "rognage_independant": False}, base_revision="actuelle:" + PA1)],
                    attendu={"resultats": [res(PA1, "refuse", erreur="changement_invalide"),
                                           res(PA1, "refuse", erreur="changement_invalide"),
                                           res(PA1, "applique", objet={"donnees": {"ordre_lecture": [0, 1, 2, 0, 1],
                                                                                    "rognage_independant": True}})]}),
        ],
    ),
    scenario(
        "creation_rejouee_sur_un_objet_existant",
        "Un favori créé hors ligne sur deux tablettes a le même uuid : une seule ligne sur le NAS. Une "
        "lecture « créée » par une tablette alors qu'elle existe déjà : les champs différents sont en "
        "conflit, la date la plus récente gagne.",
        ["§4.0.4", "§6.4.3 étape 6"],
        etat([{"type": "lecture", "uuid": d_lecture, "donnees": {"utilisateur": P_CAMILLE, "partie": PA1, "derniere_position": 2},
               "modifie_le_contenu": "2026-12-22T18:00:00Z"}]),
        [
            envoyer([changement("favori", d_favori, ID(1), {"utilisateur": P_CAMILLE, "oeuvre": O1})], appareil=LIS),
            envoyer([changement("favori", d_favori, ID(2), {"utilisateur": P_CAMILLE, "oeuvre": O1})],
                    attendu={"resultats": [res(d_favori, "applique", revision_inchangee=True)]}),
            envoyer([changement("lecture", d_lecture, ID(3), {"utilisateur": P_CAMILLE, "partie": PA1, "derniere_position": 1,
                                                               "minutage": None}, age_ms=7200000)],
                    attendu={"resultats": [res(d_lecture, "conflit", objet={"donnees": {"derniere_position": 2}})]}),
            envoyer([changement("lecture", d_lecture, ID(4), {"utilisateur": P_CAMILLE, "partie": PA1, "derniere_position": 0,
                                                               "minutage": None}, age_ms=60000)],
                    attendu={"resultats": [res(d_lecture, "applique", objet={"donnees": {"derniere_position": 0}})]}),
        ],
        {"compter": [{"type": "favori", "nombre": 1}]},
    ),
    scenario(
        "lecteur_web",
        "Le lecteur web envoie le même corps que la tablette, sans appareil (via « web ») : mêmes règles, "
        "la copie de sa version perdante porte le nom du compte : « (version de Camille, site web) ».",
        ["§8.4", "§6.4"],
        etat(),
        [
            {"action": "marquer", "nom": "base"},
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Salle B"}, base={"lieu": "Salle des fêtes"}, base_revision="marque:base")],
                    appareil=LIS),
            envoyer([changement("annotation", A(1), ID(2), ann_donnees(), age_ms=None, modifie_le=None),
                     changement("setlist", S1, ID(3), {"lieu": "Salle C"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=3600000)],
                    appareil=None, horloge=None,
                    attendu={"resultats": [res(A(1), "applique", objet={"modifie_le_contenu": MAINTENANT}),
                                           res(S1, "conflit", message_contient="(version de Camille, site web)")]}),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Camille, site web)", "nombre": 1},
                     {"type": "setlist", "titre_contient": "(version de web)", "nombre": 0}],
         "historique": [{"action": "synchro", "nombre": 2}]},
    ),
]

# ===========================================================================
# corbeille.json (§4.0.5, §6.3)
# ===========================================================================

CORBEILLE = [
    scenario(
        "oeuvre_restauree_avec_ses_annotations",
        "Supprimer une œuvre met dans un même lot ses parties, annotations, favoris, choix, lectures et archivages ; "
        "une annotation déjà gommée garde son propre lot. Pendant que l'œuvre est à la corbeille, une "
        "tablette crée une annotation et en modifie une autre. Restaurer l'œuvre rend tout, y compris ce "
        "qui a été fait hors ligne, mais pas l'annotation gommée.",
        ["§4.0.5", "§6.4.3", "recette n° 9"],
        etat([
            annotation_objet(1), annotation_objet(2, partie=PA2),
            annotation_objet(3, supprime=True, suppression_directe=True),
            annotation_objet(4, partie=PA3),
            {"type": "favori", "uuid": d_favori, "donnees": {"utilisateur": P_CAMILLE, "oeuvre": O1}},
            {"type": "choix_partie", "uuid": d_choix, "donnees": {"utilisateur": P_CAMILLE, "oeuvre": O1, "ensemble": ENS, "partie": PA1}},
            {"type": "lecture", "uuid": d_lecture, "donnees": {"utilisateur": P_CAMILLE, "partie": PA1, "derniere_position": 1}},
            {"type": "repertoire", "uuid": "7e000000-0000-4000-8000-000000000001", "donnees": {"ensemble": ENS, "oeuvre": O1, "statut": "actuel"}},
            {"type": "morceau_archive", "uuid": d_archive, "donnees": DONNEES_ARCHIVE},
        ]),
        [
            {"action": "marquer", "nom": "base"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            {"action": "verifier", "objets": [
                {"type": "oeuvre", "uuid": O1, "supprime": True, "suppression_directe": True},
                {"type": "partie", "uuid": PA1, "supprime": True, "suppression_directe": False},
                {"type": "partie", "uuid": PA2, "supprime": True, "suppression_directe": False},
                {"type": "annotation", "uuid": A(1), "supprime": True, "suppression_directe": False},
                {"type": "annotation", "uuid": A(2), "supprime": True},
                {"type": "favori", "uuid": d_favori, "supprime": True},
                {"type": "choix_partie", "uuid": d_choix, "supprime": True},
                {"type": "lecture", "uuid": d_lecture, "supprime": True},
                {"type": "morceau_archive", "uuid": d_archive, "supprime": True, "suppression_directe": False},
                {"type": "repertoire", "uuid": "7e000000-0000-4000-8000-000000000001", "supprime": True},
                {"type": "annotation", "uuid": A(4), "supprime": False},
                {"type": "setlist", "uuid": S1, "supprime": False}]},
            envoyer([changement("annotation", A(5), ID(1), ann_donnees(page=1, type_="texte", texte="respirer")),
                     changement("annotation", A(1), ID(2), {"page": 2}, base={"page": 0}, base_revision="marque:base")],
                    attendu={"resultats": [res(A(5), "applique", objet={"supprime": True}),
                                           res(A(1), "applique", objet={"supprime": True, "donnees": {"page": 2}})]}),
            {"action": "restaurer", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
        ],
        {"objets": [
            {"type": "oeuvre", "uuid": O1, "supprime": False},
            {"type": "partie", "uuid": PA1, "supprime": False},
            {"type": "partie", "uuid": PA2, "supprime": False},
            {"type": "annotation", "uuid": A(1), "supprime": False, "donnees": {"page": 2}},
            {"type": "annotation", "uuid": A(2), "supprime": False},
            {"type": "annotation", "uuid": A(3), "supprime": True, "suppression_directe": True},
            {"type": "annotation", "uuid": A(5), "supprime": False, "donnees": {"page": 1}},
            {"type": "favori", "uuid": d_favori, "supprime": False},
            {"type": "choix_partie", "uuid": d_choix, "supprime": False},
            {"type": "lecture", "uuid": d_lecture, "supprime": False},
            {"type": "morceau_archive", "uuid": d_archive, "supprime": False},
            {"type": "repertoire", "uuid": "7e000000-0000-4000-8000-000000000001", "supprime": False}],
         "historique": [{"action": "corbeille", "objet_uuid": O1, "nombre": 1}, {"action": "restaurer", "objet_uuid": O1, "nombre": 1}]},
    ),
    scenario(
        "partie_restauree_avec_son_oeuvre",
        "Une partie supprimée seule, puis son œuvre : restaurer la partie restaure d'abord l'œuvre (sinon "
        "la partie serait invisible).",
        ["§4.0.5"],
        etat(),
        [
            {"action": "mettre_a_la_corbeille", "type": "partie", "uuid": PA1, "compte": "camille"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "camille"},
            {"action": "verifier", "objets": [{"type": "partie", "uuid": PA1, "supprime": True, "suppression_directe": True},
                                              {"type": "partie", "uuid": PA2, "supprime": True, "suppression_directe": False}]},
            {"action": "restaurer", "type": "partie", "uuid": PA1, "compte": "camille"},
        ],
        {"objets": [{"type": "partie", "uuid": PA1, "supprime": False}, {"type": "oeuvre", "uuid": O1, "supprime": False},
                    {"type": "partie", "uuid": PA2, "supprime": False}]},
    ),
    scenario(
        "reglages_d_une_partie_mise_seule_a_la_corbeille",
        "Une partie mise seule à la corbeille (avec les annotations des deux comptes dans son lot) reçoit deux "
        "rotations du lecteur web, la seconde sur la base de la pierre tombale : les réglages sont gardés sur "
        "la ligne supprimée, jamais la partie ne sort seule de la corbeille, et la restauration rend la "
        "partie, ses réglages et toutes ses annotations.",
        ["§6.4.1", "§6.4.3 étape 6", "§4.0.5"],
        etat([annotation_objet(1), annotation_objet(2, utilisateur=P_SACHA)]),
        [
            {"action": "marquer", "nom": "ouverture"},
            {"action": "mettre_a_la_corbeille", "type": "partie", "uuid": PA1, "compte": "sacha"},
            envoyer([changement("partie", PA1, ID(1), {"pages": {"0": {"rotation": 90}}}, base={"pages": {"0": {"rotation": 0}}},
                                base_revision="marque:ouverture")],
                    appareil=None,
                    attendu={"resultats": [res(PA1, "applique", message_contient="corbeille", objet={"supprime": True})]}),
            envoyer([changement("partie", PA1, ID(2), {"pages": {"1": {"rotation": 90}}}, base={"pages": {"1": {"rotation": 0}}},
                                base_revision="actuelle:" + PA1)],
                    appareil=None,
                    attendu={"resultats": [res(PA1, "applique", objet={"supprime": True})]}),
            {"action": "verifier", "objets": [
                {"type": "partie", "uuid": PA1, "supprime": True, "suppression_directe": True},
                {"type": "annotation", "uuid": A(1), "supprime": True, "suppression_directe": False},
                {"type": "annotation", "uuid": A(2), "supprime": True, "suppression_directe": False}]},
            {"action": "restaurer", "type": "partie", "uuid": PA1, "compte": "camille"},
        ],
        {"objets": [{"type": "partie", "uuid": PA1, "supprime": False,
                     "donnees": {"pages": [{"rotation": 90}, {"rotation": 90}, {"rotation": 0}]}},
                    {"type": "annotation", "uuid": A(1), "supprime": False},
                    {"type": "annotation", "uuid": A(2), "supprime": False}]},
    ),
    scenario(
        "formation_a_la_corbeille",
        "Supprimer une formation met à la corbeille ses pupitres, son répertoire, les choix de partie et les "
        "archivages faits pour elle, pas ses setlists ; la vider détache ses setlists (formation nulle) sans les effacer.",
        ["§4.0.5"],
        etat([
            {"type": "pupitre", "uuid": "b0000000-0000-4000-8000-000000000001",
             "donnees": {"ensemble": ENS, "utilisateur": P_CAMILLE, "instrument": "Trompette", "pupitre": "2", "principal": True}},
            {"type": "repertoire", "uuid": "7e000000-0000-4000-8000-000000000001", "donnees": {"ensemble": ENS, "oeuvre": O1}},
            {"type": "choix_partie", "uuid": d_choix, "donnees": {"utilisateur": P_CAMILLE, "oeuvre": O1, "ensemble": ENS, "partie": PA1}},
            {"type": "morceau_archive", "uuid": d_archive, "donnees": DONNEES_ARCHIVE},
        ]),
        [
            {"action": "mettre_a_la_corbeille", "type": "ensemble", "uuid": ENS, "compte": "camille"},
            {"action": "verifier", "objets": [
                {"type": "pupitre", "uuid": "b0000000-0000-4000-8000-000000000001", "supprime": True},
                {"type": "repertoire", "uuid": "7e000000-0000-4000-8000-000000000001", "supprime": True},
                {"type": "choix_partie", "uuid": d_choix, "supprime": True},
                {"type": "morceau_archive", "uuid": d_archive, "supprime": True},
                {"type": "setlist", "uuid": S1, "supprime": False, "donnees": {"ensemble": ENS}},
                {"type": "oeuvre", "uuid": O1, "supprime": False}]},
            {"action": "vider_corbeille", "compte": "camille", "attendu": {"lignes": {"ensemble": 1, "pupitre": 1, "repertoire": 1, "choix_partie": 1, "morceau_archive": 1}}},
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "supprime": False, "donnees": {"ensemble": None, "titre": "Concert de printemps"}},
                    {"type": "oeuvre", "uuid": O1, "supprime": False}],
         "absents": [{"type": "ensemble", "uuid": ENS}, {"type": "choix_partie", "uuid": d_choix},
                     {"type": "morceau_archive", "uuid": d_archive}]},
    ),
    scenario(
        "vider_la_corbeille",
        "Vider la corbeille efface les lots des œuvres, parties, formations et setlists supprimées, plus "
        "les pierres tombales qui les désignent ; les petits objets gommés ailleurs restent ; les setlists "
        "qui citent une œuvre effacée gardent leur élément ; le seuil des révisions monte.",
        ["§4.0.5", "§6.3"],
        etat([
            annotation_objet(1), annotation_objet(2, supprime=True, suppression_directe=True),
            annotation_objet(3, partie=PA3, supprime=True, suppression_directe=True),
            {"type": "setlist", "uuid": S2, "donnees": {"titre": "Ancienne", "type": "autre"}},
        ]),
        [
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "camille"},
            {"action": "mettre_a_la_corbeille", "type": "setlist", "uuid": S2, "compte": "camille"},
            {"action": "vider_corbeille", "compte": "camille",
             "attendu": {"lignes": {"oeuvre": 1, "partie": 2, "annotation": 2, "setlist": 1}}},
            {"action": "vider_corbeille", "compte": "camille", "attendu": {"lignes": {}}},
        ],
        {"absents": [{"type": "oeuvre", "uuid": O1}, {"type": "partie", "uuid": PA1}, {"type": "partie", "uuid": PA2},
                     {"type": "annotation", "uuid": A(1)}, {"type": "annotation", "uuid": A(2)}, {"type": "setlist", "uuid": S2}],
         "objets": [{"type": "annotation", "uuid": A(3), "supprime": True},
                    {"type": "setlist", "uuid": S1, "supprime": False, "donnees": {"elements": [
                        {"cle": "e1", "type": "oeuvre", "oeuvre": O1, "note": "", "enchainer": True},
                        {"cle": "e2", "type": "pause", "texte": "Entracte"},
                        {"cle": "e3", "type": "oeuvre", "oeuvre": O2}]}}],
         "seuil": "positif",
         "historique": [{"action": "vider_corbeille", "nombre": 1}]},
    ),
    scenario(
        "ancienne_version_gardee_quand_la_nouvelle_est_effacee",
        "Une partie remplacée par une nouvelle version garde ses annotations ; si la nouvelle version est "
        "mise à la corbeille puis effacée, l'ancienne redevient la version courante, annotations intactes.",
        ["§4.1", "§4.0.5"],
        etat([annotation_objet(1)]),
        [
            {"action": "remplacer_partie", "uuid": PA1, "nouvel_uuid": PA_NOUVELLE, "fichier": {"sha256": "b1" * 32, "nb_pages": 3},
             "compte": "camille"},
            {"action": "verifier", "objets": [{"type": "partie", "uuid": PA1, "donnees": {"remplacee_par": PA_NOUVELLE}}]},
            {"action": "mettre_a_la_corbeille", "type": "partie", "uuid": PA_NOUVELLE, "compte": "camille"},
            {"action": "vider_corbeille", "compte": "camille"},
        ],
        {"objets": [{"type": "partie", "uuid": PA1, "supprime": False, "donnees": {"remplacee_par": None}},
                    {"type": "annotation", "uuid": A(1), "supprime": False}],
         "absents": [{"type": "partie", "uuid": PA_NOUVELLE}]},
    ),
]

# ===========================================================================
# tablettes.json (§12.3, §6.3, §6.5 : moteur de la tablette)
# ===========================================================================

TABLETTES_DEUX = [
    {"nom": "A", "appareil": TAB, "compte": "camille"},
    {"nom": "B", "appareil": LIS, "compte": "camille"},
]


def t(nom, action, **autres):
    return {"tablette": nom, "action": action, **autres}


def restauration_annotation_web_de_l_autre_compte(*, verifier_explicite=True, tiree_par_son_auteur=False):
    """
    Camille annote sur le lecteur web après la sauvegarde du matin ; la tablette de Sacha (qui reçoit les
    parties et les annotations de Camille) la tire ; puis le NAS est restauré. Variante « tirée par son
    auteur » (témoin) : la tablette de Camille l'a tirée aussi et se synchronise la première après la
    restauration. Sans verifier_explicite, seul le contrôle final « aucune annotation perdue » des bancs
    peut voir une perte.
    """
    x = A(30)
    a_x = {"uuid": x, "donnees": {"utilisateur": P_CAMILLE, "donnees": {"texte": "rit."}}}
    etapes = [
        t("A", "synchroniser"), t("S", "synchroniser"),
        {"action": "sauvegarder"},
        {"action": "avancer", "secondes": 3600},
        envoyer([changement("annotation", x, ID(30), ann_donnees(type_="texte", texte="rit."), age_ms=None)],
                compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(x, "applique")]}),
        t("S", "synchroniser"),
        t("S", "verifier", objets=[{"uuid": x, "en_attente": False}], en_attente=0),
    ]
    if tiree_par_son_auteur:
        etapes.append(t("A", "synchroniser"))
    etapes += [{"action": "restaurer_sauvegarde"}, {"action": "avancer", "secondes": 600}]
    for nom in ("A", "S") if tiree_par_son_auteur else ("S", "A"):
        etapes.append(t(nom, "synchroniser"))
        if verifier_explicite:
            etapes.append(t(nom, "verifier", objets=[a_x], en_attente=0, rejets=0))
    etapes.append(t("S" if tiree_par_son_auteur else "A", "synchroniser"))
    final = None
    if verifier_explicite:
        final = {"objets": [{"type": "annotation", "supprime": False, **a_x}],
                 "historique": [{"action": "rejet", "nombre": 0}],
                 "tablettes": {"A": {"objets": [a_x], "en_attente": 0}, "S": {"objets": [a_x], "en_attente": 0}}}
        if not tiree_par_son_auteur:
            final["historique"].append({"action": "creer", "objet_uuid": x, "nombre": 1, "details_contient": "Tablette de Sacha"})
    if tiree_par_son_auteur:
        nom = "restauration_annotation_web_deja_tiree_par_son_auteur"
        description = (
            "Témoin : Camille annote sur le lecteur web après la sauvegarde du matin, et sa tablette comme celle "
            "de Sacha tirent l'annotation. Le NAS est restauré ; la tablette de Camille se synchronise la "
            "première et la renvoie comme création ; la tablette de Sacha la retrouve sur le NAS.")
    else:
        nom = "restauration_annotation_web_de_l_autre_compte"
        description = (
            "Camille annote sur le lecteur web (iPad) après la sauvegarde du matin ; seule la tablette de Sacha "
            "l'a tirée. Le NAS est restauré : la tablette de Sacha ne retire jamais l'annotation de Camille (elle "
            "en a la seule copie) et la restitue au NAS, qui l'accepte pour Camille (uuid inconnu, marque de "
            "restitution) et le trace ; la tablette de Camille la reçoit. Règle d'or n° 5.")
    if not verifier_explicite:
        nom += "_sans_verification"
    return scenario(
        nom, description, ["§12.3 règle 8 c", "§6.4.1", "§6.5", "règle d'or n° 5", "recette n° 11"],
        etat(tablettes=[{"nom": "A", "appareil": TAB, "compte": "camille"},
                        {"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        etapes, final,
    )


def texte_annote(texte):
    """Les « donnees » d'une annotation « Texte », comme ann_donnees(type_="texte", texte=…)."""
    return ann_donnees(type_="texte", texte=texte)["donnees"]


def restauration_copie_perimee(nom, description, *, avant, final, ordre=("S", "A"), reperes=(), **camille):
    """
    La tablette de Sacha a gardé une ancienne version d'un objet de Camille, corrigé depuis ; puis le NAS
    revient à la sauvegarde du matin, qui n'a ni l'une ni l'autre. `avant` : ce qui se passe entre la
    sauvegarde et la restauration ; `ordre` : qui se synchronise d'abord ensuite ; `camille` : réglages de
    l'horloge de sa tablette. La dernière correction doit être partout à la fin.
    """
    etapes = [t("A", "synchroniser"), t("S", "synchroniser"), {"action": "sauvegarder"}, {"action": "avancer", "secondes": 3600}]
    etapes += avant
    etapes += [{"action": "avancer", "secondes": 3600}, {"action": "restaurer_sauvegarde"}, {"action": "avancer", "secondes": 600}]
    for qui in (*ordre, *ordre):  # deux tours : chaque tablette reçoit aussi ce que l'autre a rendu
        etapes += [t(qui, "synchroniser"), {"action": "avancer", "secondes": 60}]
    attendu = {"uuid": final["uuid"], "donnees": final["donnees"]}
    return scenario(
        nom, description, ["§12.3 règle 8", "§6.4.1", "§6.5", "règle d'or n° 5", *reperes],
        etat(tablettes=[{"nom": "A", "appareil": TAB, "compte": "camille", **camille},
                        {"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        etapes,
        {"objets": [{**final, "supprime": False}],
         "historique": [{"action": "rejet", "nombre": 0}],
         "tablettes": {"A": {"objets": [attendu], "en_attente": 0, "rejets": 0},
                       "S": {"objets": [attendu], "en_attente": 0, "rejets": 0}}},
    )


def corrigee_sur_la_tablette(n, *, puis_hors_ligne=None):
    """Camille écrit « rit. » sur sa tablette (reçu par Sacha), puis le corrige en « rit. molto »."""
    etapes = [
        t("A", "creer", type="annotation", uuid=A(n), donnees=ann_donnees(type_="texte", texte="rit.")),
        t("A", "synchroniser"), t("S", "synchroniser"),
        {"action": "avancer", "secondes": 3600},
        t("A", "modifier", uuid=A(n), donnees={"donnees": texte_annote("rit. molto")}),
        t("A", "synchroniser"), t("A", "verifier", en_attente=0),
    ]
    if puis_hors_ligne:
        etapes += [{"action": "avancer", "secondes": 60},
                   t("A", "modifier", uuid=A(n), donnees={"donnees": texte_annote(puis_hors_ligne)})]
    return etapes


def corrigee_sur_le_site(n, *, premiere, seconde):
    """
    Camille écrit « rit. » sur le lecteur web (iPad), la tablette `premiere` le tire ; elle le corrige en
    « rit. molto », toujours sur l'iPad, et la tablette `seconde` tire la correction.
    """
    return [
        envoyer([changement("annotation", A(n), ID(n), ann_donnees(type_="texte", texte="rit."), age_ms=None)],
                compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(A(n), "applique")]}),
        t(premiere, "synchroniser"),
        {"action": "avancer", "secondes": 3600},
        envoyer([changement("annotation", A(n), ID(n + 100), {"donnees": texte_annote("rit. molto")},
                            base={"donnees": texte_annote("rit.")}, base_revision="actuelle:" + A(n), age_ms=None)],
                compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(A(n), "applique")]}),
        t(seconde, "synchroniser"),
        t(seconde, "verifier", objets=[{"uuid": A(n), "donnees": {"donnees": {"texte": "rit. molto"}}}], en_attente=0),
    ]


def annotation_finale(n, texte="rit. molto"):
    return {"type": "annotation", "uuid": A(n), "donnees": {"utilisateur": P_CAMILLE, "donnees": {"texte": texte}}}


def mauvaise_sauvegarde_puis_la_bonne():
    """
    La mauvaise sauvegarde (d'avant l'import de la partie) est restaurée d'abord : l'annotation de Camille,
    dont la tablette de Sacha a la seule copie, est refusée « parent_efface ». Puis la bonne sauvegarde
    ramène la partie (jouée ici par sa création avec le même uuid) : l'annotation doit être rendue.
    """
    partie = {"action": "creer", "type": "partie", "uuid": PA_NOUVELLE,
              "donnees": {"oeuvre": O1, "type": "partie", "instrument": "Trompette", "transposition": "sib", "pupitre": "1",
                          "fichier": {"sha256": "b7" * 32, "nb_pages": 1}}}
    de_camille = {"uuid": A(50), "donnees": {"utilisateur": P_CAMILLE, "donnees": {"texte": "rit."}}}
    de_sacha = {"uuid": A(51), "donnees": {"utilisateur": P_SACHA}}
    return scenario(
        "restauration_mauvaise_sauvegarde_puis_la_bonne",
        "Une nouvelle partie est importée après une vieille sauvegarde ; Camille l'annote sur l'iPad, Sacha sur sa "
        "tablette, qui reçoit tout. La vieille sauvegarde est restaurée par erreur : la partie n'existe plus, les "
        "annotations sont refusées (« parent_efface ») et gardées sur la tablette. La bonne sauvegarde est restaurée "
        "ensuite : la partie revient, et la tablette rend les deux annotations, la sienne comme celle de Camille. Un "
        "second refus identique ne s'ajoute pas aux rejets.",
        ["§12.3 règle 8 c", "§6.4.1", "§6.5", "règle d'or n° 5"],
        etat(tablettes=[{"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        [
            {"action": "sauvegarder"},
            partie,
            envoyer([changement("annotation", A(50), ID(50), ann_donnees(partie=PA_NOUVELLE, type_="texte", texte="rit."), age_ms=None)],
                    compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(A(50), "applique")]}),
            t("S", "synchroniser"),
            t("S", "creer", type="annotation", uuid=A(51), donnees=ann_donnees(partie=PA_NOUVELLE, utilisateur=P_SACHA)),
            t("S", "synchroniser"),
            {"action": "avancer", "secondes": 600},
            {"action": "restaurer_sauvegarde"},
            t("S", "synchroniser", attendu={"resultats": [res(A(50), "refuse", erreur="parent_efface")]}),
            t("S", "verifier", objets=[de_camille, de_sacha], en_attente=0, rejets=2),
            {"action": "verifier", "absents": [{"type": "annotation", "uuid": A(50)}, {"type": "annotation", "uuid": A(51)}]},
            {"action": "avancer", "secondes": 600},
            partie,
            {"action": "sauvegarder"},
            {"action": "restaurer_sauvegarde"},
            t("S", "synchroniser", attendu={"resultats": [res(A(50), "applique"), res(A(51), "applique")]}),
            t("S", "verifier", objets=[de_camille, de_sacha], en_attente=0, rejets=2),
        ],
        {"objets": [{"type": "annotation", "supprime": False, **de_camille}, {"type": "annotation", "supprime": False, **de_sacha}],
         "historique": [{"action": "creer", "objet_uuid": A(50), "nombre": 1, "details_contient": "restitution"}]},
    )


def choix_donnees(partie):
    return {"utilisateur": P_CAMILLE, "oeuvre": O1, "ensemble": None, "partie": partie}


COPIES_PERIMEES = [
    restauration_copie_perimee(
        "restauration_copie_perimee_rendue_avant_la_correction_de_l_auteur",
        "Camille écrit « rit. », que la tablette de Sacha reçoit, puis le corrige en « rit. molto ». Le NAS est "
        "restauré depuis la sauvegarde du matin ; la tablette de Sacha, qui n'a que « rit. », se synchronise la "
        "première et le rend au NAS, daté de sa vraie écriture. La correction de Camille est plus récente : elle gagne.",
        avant=corrigee_sur_la_tablette(40), final=annotation_finale(40)),
    restauration_copie_perimee(
        "restauration_copie_perimee_apres_la_correction_de_l_auteur",
        "Témoin : le même, mais la tablette de Camille se synchronise la première ; celle de Sacha prend sa correction.",
        avant=corrigee_sur_la_tablette(41), final=annotation_finale(41), ordre=("A", "S")),
    restauration_copie_perimee(
        "restauration_ancien_choix_de_partie_rendu_par_l_autre_tablette",
        "Camille choisit une partie, puis en change ; la tablette de Sacha n'a reçu que le premier choix et le rend "
        "au NAS restauré. Camille garde sa dernière partie.",
        avant=[
            t("A", "creer", type="choix_partie", uuid=choix(P_CAMILLE, O1), donnees=choix_donnees(PA1)),
            t("A", "synchroniser"), t("S", "synchroniser"),
            {"action": "avancer", "secondes": 3600},
            t("A", "modifier", uuid=choix(P_CAMILLE, O1), donnees={"partie": PA2}), t("A", "synchroniser"),
        ],
        final={"type": "choix_partie", "uuid": choix(P_CAMILLE, O1), "donnees": {"partie": PA2}}),
    restauration_copie_perimee(
        "restauration_copie_perimee_contre_une_correction_hors_ligne",
        "Camille a corrigé deux fois son annotation, la seconde fois hors ligne ; la tablette de Sacha rend la "
        "toute première version au NAS restauré. La correction pas encore envoyée gagne.",
        avant=corrigee_sur_la_tablette(42, puis_hors_ligne="rit. molto, regarder le chef"),
        final=annotation_finale(42, "rit. molto, regarder le chef")),
    restauration_copie_perimee(
        "restauration_correction_du_site_tiree_par_la_tablette_de_l_auteur",
        "Camille annote puis corrige sur l'iPad ; sa tablette a la correction, celle de Sacha l'ancienne version, "
        "qu'elle rend la première au NAS restauré. La tablette de Camille compare les dates données par le NAS et "
        "renvoie la correction (elle ne l'a pas écrite elle-même). Son horloge avance de deux heures : une date "
        "donnée par le NAS repart telle quelle, sans être décalée.",
        avant=corrigee_sur_le_site(43, premiere="S", seconde="A"), final=annotation_finale(43),
        reperes=("§6.4.4",), decalage_s=7200),
    restauration_copie_perimee(
        "restauration_correction_du_site_rendue_par_l_autre_tablette",
        "L'inverse : seule la tablette de Sacha a la correction faite sur l'iPad ; celle de Camille en est restée à "
        "l'ancienne version. Rendue au NAS avec sa vraie date, la correction n'est pas défaite par la vieille copie "
        "de l'auteur.",
        avant=corrigee_sur_le_site(44, premiere="A", seconde="S"), final=annotation_finale(44)),
    restauration_copie_perimee(
        "restauration_version_de_la_tablette_corrigee_sur_le_site_et_rendue_par_l_autre",
        "Comme le précédent, mais la première version a été écrite sur la tablette de Camille (c'est la dernière "
        "qu'elle a fait accepter) : elle la renvoie, et le NAS garde la correction, plus récente.",
        avant=[
            t("A", "creer", type="annotation", uuid=A(45), donnees=ann_donnees(type_="texte", texte="rit.")),
            t("A", "synchroniser"),
            {"action": "avancer", "secondes": 3600},
            envoyer([changement("annotation", A(45), ID(45), {"donnees": texte_annote("rit. molto")},
                                base={"donnees": texte_annote("rit.")}, base_revision="actuelle:" + A(45), age_ms=None)],
                    compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(A(45), "applique")]}),
            t("S", "synchroniser"),
        ],
        final=annotation_finale(45)),
]


TABLETTES = [
    scenario(
        "deux_appareils_annotent_la_meme_page_hors_ligne",
        "Deux appareils annotent la même page hors ligne ; après les synchros, les deux jeux d'annotations "
        "sont partout et rien n'est perdu.",
        ["recette n° 7", "§12.3"],
        etat(tablettes=TABLETTES_DEUX + [{"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        [
            t("A", "synchroniser"), t("B", "synchroniser"), t("S", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(x=0.1)),
            t("A", "creer", type="annotation", uuid=A(2), donnees=ann_donnees(x=0.3, type_="texte", texte="f")),
            t("B", "creer", type="annotation", uuid=A(3), donnees=ann_donnees(x=0.5)),
            t("S", "creer", type="annotation", uuid=A(4), donnees=ann_donnees(x=0.7, utilisateur=P_SACHA)),
            {"action": "avancer", "secondes": 600},
            t("B", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 2}}),
            t("S", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("B", "synchroniser"), t("A", "synchroniser"),
            t("A", "verifier", objets=[{"uuid": A(1)}, {"uuid": A(2)}, {"uuid": A(3)}, {"uuid": A(4)}], en_attente=0),
            t("B", "verifier", objets=[{"uuid": A(1)}, {"uuid": A(2)}, {"uuid": A(3)}, {"uuid": A(4)}], en_attente=0),
            t("S", "verifier", objets=[{"uuid": A(1)}, {"uuid": A(3)}, {"uuid": A(4)}], en_attente=0),
        ],
        {"compter": [{"type": "annotation", "supprime": False, "nombre": 4}]},
    ),
    scenario(
        "deux_tablettes_modifient_la_meme_setlist",
        "Le soir, hors ligne, la tablette et la liseuse modifient la même setlist : la liseuse ajoute un "
        "morceau, la tablette change le lieu et retire la pause. Rien n'est perdu : les champs différents "
        "sont fusionnés, et la version perdante du champ commun devient « (version de …) ».",
        ["recette n° 7", "§6.4.3 étape 6", "L8 bis"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("B", "modifier", uuid=S1, donnees={"elements": [
                {"cle": "e1", "type": "oeuvre", "oeuvre": O1, "note": "", "enchainer": True},
                {"cle": "e2", "type": "pause", "texte": "Entracte"},
                {"cle": "e3", "type": "oeuvre", "oeuvre": O2},
                {"cle": "e4", "type": "oeuvre", "oeuvre": O3}]}),
            {"action": "avancer", "secondes": 300},
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque", "elements": [
                {"cle": "e1", "type": "oeuvre", "oeuvre": O1, "note": "", "enchainer": True},
                {"cle": "e3", "type": "oeuvre", "oeuvre": O2}]}),
            {"action": "avancer", "secondes": 3600},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("B", "synchroniser", attendu={"statuts": {"conflit": 1}}),
            t("A", "synchroniser"),
            t("A", "verifier", nombre={"setlist": 2}, en_attente=0,
              objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque"}}]),
            t("B", "verifier", nombre={"setlist": 2}, en_attente=0, rejets=0,
              objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque"}}]),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Liseuse de Camille)", "nombre": 1}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1}]},
    ),
    scenario(
        "coupure_pendant_l_envoi",
        "La réponse d'un envoi se perd (coupure) ; la tablette modifie encore l'annotation, puis "
        "resynchronise : aucun doublon sur le NAS, la dernière version y est.",
        ["recette n° 8", "§6.4.3 étape 2", "§12.3 règle 4"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(type_="texte", texte="rit.")),
            t("A", "creer", type="setlist", uuid=S2, donnees={"titre": "Bal", "ensemble": None, "type": "concert", "date": None,
                                                              "heure": None, "lieu": "", "notes": "", "elements": [],
                                                              "proprietaire": P_CAMILLE}),
            t("A", "envoyer", perdre_reponse=True),
            t("A", "verifier", en_attente=2),
            t("A", "synchroniser", attendu={"statuts": {"applique": 2}}),
            t("A", "modifier", uuid=A(1), donnees={"page": 1}),
            t("A", "envoyer", perdre_reponse=True),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0, objets=[{"uuid": A(1), "donnees": {"page": 1}}]),
            t("B", "synchroniser"),
            t("B", "verifier", objets=[{"uuid": A(1), "donnees": {"page": 1}}, {"uuid": S2}]),
        ],
        {"compter": [{"type": "annotation", "nombre": 1}, {"type": "setlist", "titre_contient": "Bal", "nombre": 1}]},
    ),
    scenario(
        "modification_locale_pendant_l_envoi",
        "La personne modifie une setlist pendant que l'envoi est en cours : à l'accusé, la ligne est "
        "rebasée (sa modification est gardée et reste en attente), puis part au prochain envoi.",
        ["§12.3 règle 4"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque"}),
            t("A", "envoyer", pendant=[t("A", "modifier", uuid=S1, donnees={"notes": "Tenue noire"})],
              attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=1, objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque", "notes": "Tenue noire"}, "en_attente": True}]),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "donnees": {"lieu": "Kiosque", "notes": "Tenue noire"}}],
         "historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "version_d_un_autre_appareil_tiree_sur_une_ligne_en_attente",
        "La tablette a une modification en attente ; elle tire d'abord la version de la liseuse : la ligne "
        "en attente n'est pas touchée ; à l'envoi, le serveur fusionne les deux.",
        ["§12.3 règle 5", "§6.4.3 étape 6"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque"}),
            t("B", "modifier", uuid=S1, donnees={"notes": "Tenue noire"}),
            t("B", "synchroniser"),
            t("A", "tirer"),
            t("A", "verifier", objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque", "notes": ""}, "en_attente": True}]),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque", "notes": "Tenue noire"}, "en_attente": False}]),
        ],
    ),
    scenario(
        "annotation_sur_une_partie_mise_a_la_corbeille_puis_restauree",
        "La tablette annote hors ligne une partie que le site met à la corbeille : l'annotation part dans "
        "le lot de l'œuvre ; à la restauration, elle revient sur les deux appareils.",
        ["§6.4.3 étape 3", "recette n° 9"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(type_="texte", texte="cresc.")),
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", absents=[A(1), PA1]),
            {"action": "restaurer", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "verifier", objets=[{"uuid": A(1), "donnees": {"donnees": {"texte": "cresc."}}}, {"uuid": PA1}]),
            t("B", "verifier", objets=[{"uuid": A(1)}]),
        ],
    ),
    scenario(
        "annotation_sur_une_partie_effacee_definitivement",
        "La tablette annote hors ligne une partie dont la corbeille est vidée entre-temps : refus "
        "« parent_efface », l'annotation reste dans les rejets de la tablette et ses données dans "
        "l'historique ; puis la tablette, sous le seuil, se réinitialise et retire la partie effacée.",
        ["§6.4.3 étape 3", "§6.3"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(partie=PA4, type_="texte", texte="à garder")),
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O3, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            t("A", "synchroniser", attendu={"resultats": [{"uuid": A(1), "statut": "refuse", "erreur": "parent_efface"}]}),
            t("A", "verifier", rejets=1, absents=[PA4, O3], objets=[{"uuid": PA1}, {"uuid": PA2}, {"uuid": PA3}],
              curseur="serveur"),
        ],
        {"historique": [{"action": "rejet", "objet_uuid": A(1), "details_contient": "à garder"}]},
    ),
    scenario(
        "annotation_modifiee_sur_une_partie_effacee_definitivement",
        "La tablette modifie hors ligne une de ses annotations ; entre-temps la partie est mise à la "
        "corbeille et la corbeille vidée. Le serveur refuse la modification (« objet_efface ») ; la "
        "tablette la renvoie en entier comme création ; refusée à son tour (« parent_efface »), elle "
        "reste dans les rejets de la tablette et ses données sont copiées dans l'historique.",
        ["§6.4.3 étape 3", "§12.3 règle 4", "§6.3"],
        etat([annotation_objet(1, partie=PA4, type_="texte", texte="tempo primo")], tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "modifier", uuid=A(1), donnees={"page": 0, "donnees": {"x": 0.5, "y": 0.5, "texte": "tempo primo !",
                                                                         "taille": 0.03, "couleur": "#000000"}}),
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O3, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            t("A", "synchroniser", attendu={"resultats": [{"uuid": A(1), "statut": "refuse", "erreur": "objet_efface"}]}),
            t("A", "verifier", en_attente=1, rejets=0, objets=[{"uuid": A(1), "en_attente": True}]),
            t("A", "synchroniser", attendu={"resultats": [{"uuid": A(1), "statut": "refuse", "erreur": "parent_efface"}]}),
            t("A", "verifier", en_attente=0, rejets=1),
        ],
        {"historique": [{"action": "rejet", "objet_uuid": A(1), "details_contient": "tempo primo !"}],
         "absents": [{"type": "annotation", "uuid": A(1)}]},
    ),
    scenario(
        "garde_fou_de_la_reinitialisation",
        "Après une réinitialisation, la tablette retirerait plus de la moitié de ses parties : elle ne "
        "retire rien, l'écrit dans son journal et lève l'indicateur du garde-fou, qui reste levé aux synchros "
        "suivantes. Quand la personne confirme (bouton des réglages), la tablette refait un tirage complet et "
        "retire alors ce qui n'existe plus sur le NAS ; l'indicateur retombe.",
        ["§6.3 étape 5"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "verifier", garde_fou=False),
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O1, "compte": "sacha"},
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O2, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            t("A", "synchroniser"),
            t("A", "verifier", objets=[{"uuid": PA1}, {"uuid": PA2}, {"uuid": PA3}, {"uuid": PA4}],
              journal_contient="garde-fou", garde_fou=True),
            t("A", "synchroniser"),
            t("A", "verifier", objets=[{"uuid": PA1}, {"uuid": PA2}, {"uuid": PA3}, {"uuid": PA4}], garde_fou=True),
            t("A", "confirmer_retrait"),
            t("A", "verifier", absents=[PA1, PA2, PA3, O1, O2], objets=[{"uuid": PA4}, {"uuid": S1}], garde_fou=False,
              curseur="serveur"),
            t("B", "synchroniser"),
            t("B", "verifier", absents=[PA1, PA2, PA3], objets=[{"uuid": PA4}], garde_fou=False),
        ],
    ),
    scenario(
        "reinitialisation_garde_les_lignes_en_attente",
        "Une setlist modifiée hors ligne a été supprimée puis purgée sur le NAS : la réinitialisation la "
        "garde (changement en attente) et la renvoie comme création : rien n'est perdu.",
        ["§6.3 étape 3", "§6.4.3 étape 3"],
        etat([{"type": "setlist", "uuid": S2, "donnees": {"titre": "Bal du 14 juillet", "type": "concert"}}],
             tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"),
            t("A", "modifier", uuid=S2, donnees={"lieu": "Place de la mairie"}),
            {"action": "mettre_a_la_corbeille", "type": "setlist", "uuid": S2, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            t("A", "synchroniser"),
            t("A", "synchroniser"),
            t("A", "verifier", en_attente=0, rejets=0, objets=[{"uuid": S2, "donnees": {"lieu": "Place de la mairie"}}]),
        ],
        {"objets": [{"type": "setlist", "uuid": S2, "supprime": False,
                     "donnees": {"titre": "Bal du 14 juillet", "lieu": "Place de la mairie"}}]},
    ),
    *[scenario(
        "restauration_de_la_sauvegarde_du_matin" + suffixe,
        "La base du NAS est restaurée depuis la sauvegarde du matin (nouvelle époque) : la tablette se "
        "réconcilie et renvoie ses annotations et sa setlist acquittées entre-temps ; l'autre appareil les "
        "retrouve. Aucune annotation présente sur une tablette n'est perdue" + explication + ".",
        ["§6.5", "§12.3 règle 8", "recette n° 11"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            {"action": "sauvegarder"},
            {"action": "avancer", "secondes": 3600},
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(type_="texte", texte="tenir")),
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque"}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 2}}),
            t("A", "creer", type="annotation", uuid=A(2), donnees=ann_donnees(x=0.6)),
            {"action": "restaurer_sauvegarde", **ancien},
            {"action": "avancer", "secondes": 600},
            t("A", "synchroniser"),
            t("A", "verifier", en_attente=0, objets=[{"uuid": A(1)}, {"uuid": A(2)}, {"uuid": S1, "donnees": {"lieu": "Kiosque"}}]),
            t("B", "synchroniser"),
            t("B", "verifier", objets=[{"uuid": A(1)}, {"uuid": A(2)}, {"uuid": S1, "donnees": {"lieu": "Kiosque"}}]),
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": False}, {"type": "annotation", "uuid": A(2), "supprime": False},
                    {"type": "setlist", "uuid": S1, "donnees": {"lieu": "Kiosque"}}]},
    ) for suffixe, ancien, explication in (
        ("", {}, " (le NAS publie le compteur de la sauvegarde, revision_restauration)"),
        ("_ancien_nas", {"ancien_nas": True}, " (NAS d'avant revision_restauration : compteur recopié tel quel)"),
    )],
    *[scenario(
        "restauration_puis_retouche_sur_le_site" + suffixe + suffixe_nas,
        "La tablette renomme la setlist après la sauvegarde du matin (c'est acquitté) ; la base du NAS est "
        "restaurée, puis quelqu'un corrige le lieu sur le site avant que la tablette ne se synchronise"
        + explication + explication_nas + ". Après une restauration, la tablette ne compare jamais sa révision "
        "à celle reçue : la version qu'elle avait fait acquitter (b > M) et que le site a retouchée depuis "
        "(r > M) est renvoyée en « création rejouée » (tous ses champs, base_revision = REVISION_INCONNUE (0), "
        "sans base, datée de sa modification), le NAS tranche champ par champ par la date (la retouche du site, "
        "plus récente, gagne), trace le conflit et garde la version de la tablette dans « (version de …) ». La "
        "liseuse, qui n'avait que la version d'avant, prend celle du NAS sans rien renvoyer. Rien n'est perdu, "
        "rien n'est défait en silence.",
        ["§6.5", "§12.3 règle 8 b", "§6.4.3 étape 6", "règle d'or n° 5"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            {"action": "sauvegarder"},
            {"action": "avancer", "secondes": 3600},
            *[{"action": "creer", "type": "oeuvre", "uuid": f"0e000000-0000-4000-8000-0000000001{n:02d}",
               "donnees": {"titre": f"Import n° {n}"}} for n in range(imports)],
            t("A", "modifier", uuid=S1, donnees={"titre": "Concert de Noël"}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "restaurer_sauvegarde", **ancien},
            {"action": "avancer", "secondes": 600},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "compte": "camille", "donnees": {"lieu": "Salle B"}},
            {"action": "avancer", "secondes": 600},
            t("A", "synchroniser", attendu={"statuts": {"conflit": 1},
                                            "resultats": [{"uuid": S1, "statut": "conflit", "message_contient": "version de Tablette de Camille"}]}),
            t("A", "verifier", en_attente=0, rejets=0, nombre={"setlist": 2},
              objets=[{"uuid": S1, "donnees": {"titre": "Concert de printemps", "lieu": "Salle B"}}]),
            t("B", "synchroniser", attendu={"statuts": {}}),
            t("B", "verifier", en_attente=0, nombre={"setlist": 2},
              objets=[{"uuid": S1, "donnees": {"titre": "Concert de printemps", "lieu": "Salle B"}}]),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "supprime": False,
                     "donnees": {"titre": "Concert de printemps", "lieu": "Salle B"}}],
         "compter": [{"type": "setlist", "nombre": 2},
                     {"type": "setlist", "titre_contient": "Concert de Noël (version de Tablette de Camille)", "nombre": 1}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1, "details_contient": "Concert de Noël"}]},
    ) for suffixe, imports, explication in (
        ("", 0, ""),
        ("_apres_des_imports", 3, " ; trois imports avaient eu lieu avant le renommage, perdus eux aussi"),
    ) for suffixe_nas, ancien, explication_nas in (
        ("", {}, " (le NAS publie M = revision_restauration et son compteur ne recule pas : la retouche reçoit "
                 "une révision neuve)"),
        ("_ancien_nas", {"ancien_nas": True}, " (NAS d'avant revision_restauration : il redonne à la retouche un "
                                              "numéro de révision que la tablette avait déjà vu)"),
    )],
    scenario(
        "restauration_et_reglages_de_pages",
        "La tablette tourne une page d'une partie après la sauvegarde (c'est acquitté), puis la base du NAS est "
        "restaurée ; le NAS publie M = revision_restauration. La partie n'a pas été retouchée depuis (b > M et "
        "r ≤ M) : la tablette renvoie sa version acquittée avec pour base la version reçue, que le NAS applique "
        "sans conflit (aucun faux conflit tracé) ; la liseuse la reçoit.",
        ["§6.5", "§12.3 règle 8 b", "§6.4.2"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            {"action": "sauvegarder"},
            {"action": "avancer", "secondes": 3600},
            t("A", "modifier", uuid=PA1, donnees={"pages": {"1": {"rotation": 90}}}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "restaurer_sauvegarde"},
            {"action": "avancer", "secondes": 600},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0, objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}}]),
            t("B", "synchroniser", attendu={"statuts": {}}),
            t("B", "verifier", objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}}]),
        ],
        {"objets": [{"type": "partie", "uuid": PA1,
                     "donnees": {"pages": [{"rotation": 0, "rognage": None}, {"rotation": 90}, {"rotation": 0}]}}],
         "historique": [{"action": "conflit", "objet_uuid": PA1, "nombre": 0}]},
    ),
    scenario(
        "restauration_et_reglages_de_pages_ancien_nas",
        "La tablette tourne une page d'une partie après la sauvegarde (c'est acquitté), puis la base du NAS est "
        "restaurée par un NAS d'avant revision_restauration (M inconnu) : la tablette renvoie les réglages de "
        "ses pages en « création rejouée », page par page ; sa modification, plus récente, revient sur le NAS "
        "(le remplacement est tracé) et la liseuse la reçoit.",
        ["§6.5", "§12.3 règle 8 b", "§6.4.2"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            {"action": "sauvegarder"},
            {"action": "avancer", "secondes": 3600},
            t("A", "modifier", uuid=PA1, donnees={"pages": {"1": {"rotation": 90}}}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "restaurer_sauvegarde", "ancien_nas": True},
            {"action": "avancer", "secondes": 600},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0, objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}}]),
            t("B", "synchroniser", attendu={"statuts": {}}),
            t("B", "verifier", objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}}]),
        ],
        {"objets": [{"type": "partie", "uuid": PA1,
                     "donnees": {"pages": [{"rotation": 0, "rognage": None}, {"rotation": 90}, {"rotation": 0}]}}],
         "historique": [{"action": "conflit", "objet_uuid": PA1, "nombre": 1}]},
    ),
    scenario(
        "reglage_d_une_partie_mise_seule_a_la_corbeille_sur_le_site",
        "Sacha met une partie à la corbeille sur le site pendant que la tablette, hors ligne, tourne une de "
        "ses pages. La modification ne sort jamais la partie de la corbeille (sinon ses annotations, restées "
        "dans le lot, deviendraient introuvables) : elle est gardée avec elle, la tablette retire la partie, "
        "et tout revient, rotation comprise, quand Sacha la restaure.",
        ["§6.4.3", "§4.0.5", "§9 corbeille"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(type_="texte", texte="doux")),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "avancer", "secondes": 60},
            {"action": "mettre_a_la_corbeille", "type": "partie", "uuid": PA1, "compte": "sacha"},
            {"action": "avancer", "secondes": 60},
            t("A", "modifier", uuid=PA1, donnees={"pages": {"1": {"rotation": 90}}}),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1},
                                            "resultats": [{"uuid": PA1, "statut": "applique", "message_contient": "corbeille"}]}),
            {"action": "verifier", "objets": [{"type": "partie", "uuid": PA1, "supprime": True, "suppression_directe": True,
                                               "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}},
                                              {"type": "annotation", "uuid": A(1), "supprime": True}]},
            t("A", "verifier", en_attente=0, rejets=0, absents=[PA1, A(1)]),
            {"action": "restaurer", "type": "partie", "uuid": PA1, "compte": "sacha"},
            t("A", "synchroniser"),
            t("A", "verifier", en_attente=0, objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}},
                                                      {"uuid": A(1)}]),
            t("B", "synchroniser"),
            t("B", "verifier", objets=[{"uuid": PA1, "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}},
                                       {"uuid": A(1)}]),
        ],
        {"objets": [{"type": "partie", "uuid": PA1, "supprime": False,
                     "donnees": {"pages": [{"rotation": 0}, {"rotation": 90}, {"rotation": 0}]}},
                    {"type": "annotation", "uuid": A(1), "supprime": False}]},
    ),
    scenario(
        "erreur_du_serveur_le_changement_est_renvoye",
        "Le NAS a une panne passagère sur un changement (« refuse » « erreur_serveur ») : la tablette le garde "
        "en attente, sans le mettre dans ses rejets, et le renvoie à la synchro suivante avec le même "
        "id_changement. Une réinitialisation (corbeille vidée entre-temps) ne l'efface pas.",
        ["§6.4.3", "§12.3 règle 4", "contrats/erreurs.json « erreur_serveur »"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "creer", type="annotation", uuid=A(1), donnees=ann_donnees(type_="texte", texte="respirer")),
            {"action": "panne", "nombre": 1},
            t("A", "synchroniser", attendu={"statuts": {"refuse": 1},
                                            "resultats": [{"uuid": A(1), "statut": "refuse", "erreur": "erreur_serveur"}]}),
            t("A", "verifier", en_attente=1, rejets=0, objets=[{"uuid": A(1), "en_attente": True}]),
            {"action": "mettre_a_la_corbeille", "type": "oeuvre", "uuid": O3, "compte": "sacha"},
            {"action": "vider_corbeille", "compte": "sacha"},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0, rejets=0, absents=[PA4], objets=[{"uuid": A(1), "en_attente": False}],
              curseur="serveur"),
            t("B", "synchroniser"),
            t("B", "verifier", objets=[{"uuid": A(1), "donnees": {"donnees": {"texte": "respirer"}}}]),
        ],
        {"objets": [{"type": "annotation", "uuid": A(1), "supprime": False}],
         "historique": [{"action": "rejet", "nombre": 0}]},
    ),
    scenario(
        "reglage_de_page_pendant_l_envoi_et_page_d_une_autre_tablette",
        "La liseuse rogne la page 2 d'une partie et se synchronise. La tablette, qui n'a pas encore tiré, "
        "tourne la page 1 ; pendant l'aller-retour de l'envoi, la personne déplace la coupure de la page 3. "
        "Le rebasage se fait page par page et réglage par réglage : le rognage de la liseuse est gardé, et "
        "seule la coupure repart au NAS. Rien n'est défait.",
        ["§12.3 règle 4", "§6.4.2", "§6.4.3 étape 6"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("B", "modifier", uuid=PA1, donnees={"pages": {"1": {"rognage": [0.1, 0.1, 0.9, 0.9]}}}),
            t("B", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "modifier", uuid=PA1, donnees={"pages": {"0": {"rotation": 90}}}),
            t("A", "envoyer", pendant=[t("A", "modifier", uuid=PA1, donnees={"pages": {"2": {"coupure": 0.4}}})],
              attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=1, objets=[{"uuid": PA1, "en_attente": True, "donnees": {"pages": [
                {"rotation": 90, "rognage": None, "coupure": None},
                {"rotation": 0, "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": None},
                {"rotation": 0, "rognage": None, "coupure": 0.4}]}}]),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("B", "synchroniser"),
            t("B", "verifier", objets=[{"uuid": PA1, "donnees": {"pages": [
                {"rotation": 90}, {"rognage": [0.1, 0.1, 0.9, 0.9]}, {"coupure": 0.4}]}}]),
        ],
        {"objets": [{"type": "partie", "uuid": PA1, "donnees": {"pages": [
            {"rotation": 90, "rognage": None, "coupure": None},
            {"rotation": 0, "rognage": [0.1, 0.1, 0.9, 0.9], "coupure": None},
            {"rotation": 0, "rognage": None, "coupure": 0.4}]}}],
         "historique": [{"action": "conflit", "nombre": 0}]},
    ),
    scenario(
        "modification_pendant_un_envoi_qui_perd_un_conflit",
        "La tablette change le lieu ; la liseuse le change aussi, plus tard, et se synchronise la première. "
        "Pendant l'envoi de la tablette (qui perd le conflit sur le lieu), la personne écrit une note. Au "
        "rebasage, seule la note (modifiée depuis l'envoi) est gardée en attente : le lieu de la liseuse, "
        "gagnant, n'est pas défait au renvoi ; la version perdante de la tablette est dans la copie.",
        ["§12.3 règle 4", "§6.4.3 étape 6"],
        etat(tablettes=TABLETTES_DEUX),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque"}),
            {"action": "avancer", "secondes": 300},
            t("B", "modifier", uuid=S1, donnees={"lieu": "Préau"}),
            t("B", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "avancer", "secondes": 300},
            t("A", "envoyer", pendant=[t("A", "modifier", uuid=S1, donnees={"notes": "Tenue noire"})],
              attendu={"statuts": {"conflit": 1}}),
            t("A", "verifier", en_attente=1,
              objets=[{"uuid": S1, "en_attente": True, "donnees": {"lieu": "Préau", "notes": "Tenue noire"}}]),
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}}),
            t("A", "verifier", en_attente=0, objets=[{"uuid": S1, "donnees": {"lieu": "Préau", "notes": "Tenue noire"}}]),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "donnees": {"lieu": "Préau", "notes": "Tenue noire"}}],
         "compter": [{"type": "setlist", "titre_contient": "(version de Tablette de Camille)", "nombre": 1}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1}]},
    ),
    scenario(
        "horloges_decalees_entre_deux_tablettes",
        "La tablette avance de 2 h, la liseuse retarde d'1 h, et toutes deux ont redémarré (pas d'age_ms). "
        "La tablette change le lieu à 20 h 00, la liseuse à 20 h 10 (heure réelle) ; la liseuse se synchronise "
        "en premier : sa valeur, la plus récente, reste ; la tablette reçoit un conflit et sa version devient une copie.",
        ["§6.4.4", "§6.4.3 étape 6"],
        etat(tablettes=[{"nom": "A", "appareil": TAB, "compte": "camille", "decalage_s": 7200, "age_ms": False},
                        {"nom": "B", "appareil": LIS, "compte": "camille", "decalage_s": -3600, "age_ms": False}]),
        [
            t("A", "synchroniser"), t("B", "synchroniser"),
            {"action": "avancer", "secondes": 3600},
            t("A", "modifier", uuid=S1, donnees={"lieu": "Salle de la tablette"}),
            {"action": "avancer", "secondes": 600},
            t("B", "modifier", uuid=S1, donnees={"lieu": "Salle de la liseuse"}),
            {"action": "avancer", "secondes": 600},
            t("B", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "avancer", "secondes": 600},
            t("A", "synchroniser", attendu={"statuts": {"conflit": 1}}),
            t("A", "verifier", objets=[{"uuid": S1, "donnees": {"lieu": "Salle de la liseuse"}}], nombre={"setlist": 2}),
        ],
        {"compter": [{"type": "setlist", "titre_contient": "(version de Tablette de Camille)", "nombre": 1}]},
        maintenant="2026-12-22T18:00:00Z",
    ),
    scenario(
        "la_version_du_nas_perd_sa_copie_porte_le_nom_de_son_auteur",
        "La liseuse de Camille change le lieu et se synchronise. La tablette de Sacha, partie de la version "
        "d'avant, change le lieu plus tard : sa version, plus récente, gagne. La version du NAS qui perd est "
        "gardée sous le nom de SON auteur, « (version de Liseuse de Camille) », jamais sous celui de la "
        "tablette qui vient d'écrire (l'auteur est lu avant toute trace du changement en cours).",
        ["§6.4.3 étape 6", "setlists.auteur_version"],
        etat(tablettes=[{"nom": "B", "appareil": LIS, "compte": "camille"},
                        {"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        [
            t("B", "synchroniser"), t("S", "synchroniser"),
            t("B", "modifier", uuid=S1, donnees={"lieu": "Salle A"}),
            {"action": "avancer", "secondes": 60},
            t("B", "synchroniser", attendu={"statuts": {"applique": 1}}),
            {"action": "avancer", "secondes": 300},
            t("S", "modifier", uuid=S1, donnees={"lieu": "Salle de Sacha"}),
            {"action": "avancer", "secondes": 60},
            t("S", "synchroniser", attendu={"statuts": {"applique": 1}, "resultats": [
                {"uuid": S1, "statut": "applique", "message_contient": "(version de Liseuse de Camille)"}]}),
            t("S", "verifier", en_attente=0, nombre={"setlist": 2}, objets=[{"uuid": S1, "donnees": {"lieu": "Salle de Sacha"}}]),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "donnees": {"lieu": "Salle de Sacha"}}],
         "compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Liseuse de Camille)", "nombre": 1},
                     {"type": "setlist", "titre_contient": "(version de Tablette de Sacha)", "nombre": 0}],
         "historique": [{"action": "conflit", "objet_uuid": S1, "nombre": 1, "details_contient": "Salle A"}]},
    ),
    scenario(
        "copies_venues_du_site_au_nom_du_compte",
        "Sacha corrige le lieu sur le site ; la tablette de Camille, partie de la version d'avant, le change "
        "plus tard et gagne : la version du site est gardée dans « (version de Sacha, site web) ». Puis le "
        "lecteur web de Camille envoie un lieu plus ancien, qui perd : sa version est gardée dans « (version "
        "de Camille, site web) ». Jamais « (version de web) » : la copie dit quel compte l'a écrite.",
        ["§6.4.3 étape 6", "setlists.nom_source", "§8.4"],
        etat(tablettes=[{"nom": "A", "appareil": TAB, "compte": "camille"}]),
        [
            t("A", "synchroniser"),
            {"action": "marquer", "nom": "base"},
            {"action": "ecrire", "type": "setlist", "uuid": S1, "compte": "sacha", "donnees": {"lieu": "Salle B"}},
            {"action": "avancer", "secondes": 600},
            t("A", "modifier", uuid=S1, donnees={"lieu": "Kiosque"}),
            {"action": "avancer", "secondes": 60},
            t("A", "synchroniser", attendu={"statuts": {"applique": 1}, "resultats": [
                {"uuid": S1, "statut": "applique", "message_contient": "« Concert de printemps (version de Sacha, site web) »"}]}),
            envoyer([changement("setlist", S1, ID(1), {"lieu": "Préau"}, base={"lieu": "Salle des fêtes"},
                                base_revision="marque:base", age_ms=3600000)],
                    appareil=None, horloge=None,
                    attendu={"resultats": [res(S1, "conflit", objet={"donnees": {"lieu": "Kiosque"}},
                                               message_contient="« Concert de printemps (version de Camille, site web) »")]}),
            t("A", "synchroniser"),
            t("A", "verifier", en_attente=0, nombre={"setlist": 3}, objets=[{"uuid": S1, "donnees": {"lieu": "Kiosque"}}]),
        ],
        {"objets": [{"type": "setlist", "uuid": S1, "donnees": {"lieu": "Kiosque"}}],
         "compter": [{"type": "setlist", "titre_contient": "Concert de printemps (version de Sacha, site web)", "nombre": 1},
                     {"type": "setlist", "titre_contient": "Concert de printemps (version de Camille, site web)", "nombre": 1},
                     {"type": "setlist", "titre_contient": "(version de web)", "nombre": 0}]},
    ),
    scenario(
        "annotations_de_l_autre_compte",
        "La tablette de Sacha reçoit les annotations de Camille (affichées en lecture seule) mais ne les "
        "renvoie jamais ; une tentative directe est refusée (« proprietaire »).",
        ["§6.4.1", "A3"],
        etat([annotation_objet(1)], tablettes=[{"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        [
            t("S", "synchroniser"),
            t("S", "verifier", objets=[{"uuid": A(1), "en_attente": False}], en_attente=0),
            envoyer([changement("annotation", A(1), ID(1), {"page": 2}, base={"page": 0}, base_revision="actuelle:" + A(1))],
                    compte="sacha", appareil=TAB_S,
                    attendu={"resultats": [res(A(1), "refuse", erreur="proprietaire", objet={"donnees": {"page": 0}})]}),
        ],
    ),
    restauration_annotation_web_de_l_autre_compte(),
    restauration_annotation_web_de_l_autre_compte(tiree_par_son_auteur=True),
    # Le même sans aucune vérification écrite à la main : seul le contrôle final des bancs (« aucune
    # annotation perdue », règle d'or n° 5) doit suffire à voir une perte.
    restauration_annotation_web_de_l_autre_compte(verifier_explicite=False),
    scenario(
        "restitution_apres_une_panne_passagere_du_nas",
        "Après la restauration, le NAS a une panne passagère (« erreur_serveur ») sur la restitution de "
        "l'annotation de Camille par la tablette de Sacha : la tablette la garde, sans rejet, et garde son "
        "ancienne époque ; la synchro suivante refait la réconciliation et la rend.",
        ["§12.3 règle 8 c", "§6.5", "contrats/erreurs.json erreur_serveur"],
        etat(tablettes=[{"nom": "S", "appareil": TAB_S, "compte": "sacha"}]),
        [
            t("S", "synchroniser"),
            {"action": "sauvegarder"},
            {"action": "avancer", "secondes": 3600},
            envoyer([changement("annotation", A(31), ID(31), ann_donnees(type_="texte", texte="a tempo"), age_ms=None)],
                    compte="camille", appareil=None, horloge=None, attendu={"resultats": [res(A(31), "applique")]}),
            t("S", "synchroniser"),
            {"action": "restaurer_sauvegarde"},
            {"action": "panne", "nombre": 1},
            t("S", "synchroniser", attendu={"resultats": [res(A(31), "refuse", erreur="erreur_serveur")]}),
            t("S", "verifier", objets=[{"uuid": A(31), "donnees": {"utilisateur": P_CAMILLE}}], en_attente=0, rejets=0),
            {"action": "verifier", "absents": [{"type": "annotation", "uuid": A(31)}]},
            {"action": "avancer", "secondes": 60},
            t("S", "synchroniser", attendu={"resultats": [res(A(31), "applique")]}),
            t("S", "verifier", objets=[{"uuid": A(31), "en_attente": False}], en_attente=0, rejets=0),
        ],
        {"objets": [{"type": "annotation", "uuid": A(31), "supprime": False,
                     "donnees": {"utilisateur": P_CAMILLE, "donnees": {"texte": "a tempo"}}}],
         "historique": [{"action": "creer", "objet_uuid": A(31), "nombre": 1, "details_contient": "restitution"}]},
    ),
    *COPIES_PERIMEES,
    mauvaise_sauvegarde_puis_la_bonne(),
]


def ecrire(dossier, nom, description, scenarios):
    noms = [s["nom"] for s in scenarios]
    assert len(noms) == len(set(noms)), noms
    contenu = {"version": 1, "description": description, "scenarios": scenarios}
    (dossier / nom).write_text(json.dumps(contenu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    dossier = Path(sys.argv[1])
    dossier.mkdir(parents=True, exist_ok=True)
    ecrire(dossier, "tirage.json", "Tirage (GET /api/v1/synchro) : plafond, tri global, pages, 2 Mo, pierres tombales, "
           "mode complet et réinitialisation (architecture §6.2, §6.3).", TIRAGE)
    ecrire(dossier, "envoi.json", "Envoi (POST /api/v1/synchro) : validation, idempotence, création, fusion par champ, "
           "conflits déterministes, dates des changements (architecture §6.4).", ENVOI)
    ecrire(dossier, "corbeille.json", "Corbeille par lot : mise à la corbeille, restauration avec les annotations faites hors "
           "ligne, vidage et seuil des révisions (architecture §4.0.5, §6.3).", CORBEILLE)
    ecrire(dossier, "tablettes.json", "Moteur de synchro des tablettes contre le serveur : appareils hors ligne, coupures, "
           "rebasage, réinitialisation et garde-fou, restauration de la base (architecture §12.3, §6.3, §6.5).", TABLETTES)
    print("ok", sum(len(x) for x in (TIRAGE, ENVOI, CORBEILLE, TABLETTES)), "scénarios")
