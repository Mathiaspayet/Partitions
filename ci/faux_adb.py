#!/usr/bin/env python3
"""
Un faux `adb`, pour éprouver ci/essai_appli_publiee.py sans émulateur (l'émulateur n'existe que dans la CI,
où un aller-retour prend une demi-heure).

Il joue le rôle d'un émulateur et d'une appli simplifiée : les écrans que le parcours traverse, avec les
vrais textes de l'appli (res/values), leurs boutons, une liste qui défile, une pédale à apprendre, un
lecteur dont l'image change avec la page. La tablette simulée parle au VRAI serveur par la vraie API :
liaison avec le code du lien, tirage des œuvres et des setlists, envoi de l'annotation et du journal. Le
parcours est donc vérifié contre ce que le NAS de démonstration donne vraiment.

Il est lancé par serveur/exploitation/tests/test_essai_appli_publiee.py. Son état (écran, page, liaison…)
est dans le dossier $FAUX_ADB ; « pannes », dans cet état, fait échouer ce qu'on veut :
  dump_illisible: N      un `uiautomator dump` sur N échoue (« could not get idle state »)
  toucher_perdu: [...]   le premier toucher sur chacun de ces textes est perdu
  decalage: écran        un bandeau pousse cet écran vers le bas juste après la lecture qui précède le toucher
  chargement: N          la bibliothèque affiche « Chargement… » pendant N lectures quand on y revient
  fenetre_erreur: écran  « System UI isn't responding » couvre cet écran, jusqu'à « Wait »
  plantage: écran        l'appli plante en ouvrant cet écran (« visages » : le lecteur, geste de la tête activé)
  exception_avalee: écran                 une exception écrite dans logcat, sans plantage
  message_liaison: texte                  la liaison au NAS échoue avec ce message
  wifi_muet: vrai                         le NAS est injoignable tant que le Wi-Fi n'a pas été relancé
  page_vide, camera_muette, frontale_muette, qr_muet: vrai   la page reste blanche, une caméra ou le
                                          lecteur de QR codes ne part pas
  cameras: N                              nombre d'appareils photo d'Android (deux par défaut)
  pidof_muet: N                           un « pidof » sur N ne rend rien (adb trop lent)
  tablette: vrai                          ce n'est pas un émulateur
Une commande qu'il ne connaît pas échoue et est notée dans l'état : le test le voit.
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import quoteattr

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from essai_appli_publiee import PAQUET, Textes  # noqa: E402

LARGEUR, HAUTEUR = 320, 640  # l'écran d'un émulateur créé sans modèle d'appareil
LIGNE = 90  # hauteur d'un élément à l'écran
VISIBLES = 12  # éléments visibles à la fois : le reste demande de défiler
HAUT_BARRE = 20 + (VISIBLES - 1) * LIGNE  # la barre du bas, posée sur le dernier


def t(nom: str, *valeurs: object) -> str:
    global _TEXTES
    try:
        return _TEXTES(nom, *valeurs)
    except NameError:
        _TEXTES = Textes()
        return _TEXTES(nom, *valeurs)


class Tablette:
    def __init__(self, dossier: Path):
        self.dossier = dossier
        self.fichier = dossier / "etat.json"
        self.logcat = dossier / "logcat.txt"
        self.e = {
            "pile": [], "au_premier_plan": False, "pid": None, "installee": False, "lancee": 0, "echelle": 1,
            "nas": None, "jeton": None, "termine": False, "pedale": {}, "oeuvres": [], "setlists": {}, "defilement": 0,
            "rubrique": "accueil", "camera": False, "traits": 0, "dumps": 0, "inconnues": [], "pannes": {}, "perdus": [],
            "lecture": None, "camera_permise": False, "retour_lecteur": {}, "tete": False, "lectures": {},
            "chargement": 0, "fenetre": False, "pidof": 0, "bibliotheques": [], "wifi_relance": False, "donnees_mobiles": True,
        }
        if self.fichier.is_file():
            self.e.update(json.loads(self.fichier.read_text("utf-8")))

    def garder(self) -> None:
        self.fichier.write_text(json.dumps(self.e, ensure_ascii=False), encoding="utf-8")

    def panne(self, nom: str):
        return self.e["pannes"].get(nom)

    def noter(self, texte: str, tag: str = "AndroidRuntime", niveau: str = "E", pid: int | None = None) -> None:
        pid = pid or self.e["pid"] or 700
        heure = datetime.now().strftime("%m-%d %H:%M:%S.%f")[:-3]
        with self.logcat.open("a", encoding="utf-8") as f:
            for ligne in texte.split("\n"):
                f.write(f"{heure} {pid:5d} {pid:5d} {niveau} {tag}: {ligne}\n")

    # --- Le NAS, par la vraie API ---

    def api(self, methode: str, chemin: str, corps: dict | None = None) -> dict:
        entetes = {"Content-Type": "application/json", "X-Version-App": "1"}
        if self.e["jeton"]:
            entetes["Authorization"] = f"Bearer {self.e['jeton']}"
        # 10.0.2.2, vu de l'émulateur, est l'ordinateur qui le porte.
        adresse = self.e["nas"].replace("10.0.2.2", "127.0.0.1")
        donnees = None if corps is None else json.dumps(corps).encode()
        requete = urllib.request.Request(adresse + chemin, donnees, entetes, method=methode)
        ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with ouvreur.open(requete, timeout=20) as r:
            return json.loads(r.read())

    def relier(self, lien: dict) -> bool:
        if self.panne("message_liaison"):
            self.e["message"] = self.panne("message_liaison")
            return False
        if self.panne("wifi_muet") and not self.e["wifi_relance"]:
            self.e["message"] = "Le NAS ne répond pas à cette adresse."
            return False
        self.e["nas"] = lien["adresse"]
        reponse = self.api(
            "POST", "/api/v1/appairage", {"code": lien["code"], "nom": "Faux émulateur", "modele": "faux adb", "version_app": "1"}
        )
        self.e.update(jeton=reponse["jeton"], moi=reponse["utilisateur"]["uuid"], nom=reponse["utilisateur"]["nom_affiche"])
        return True

    def tirer(self) -> None:
        """Le tirage complet, puis ce que ce compte joue dans chaque œuvre (son instrument, son pupitre)."""
        objets, depuis = [], 0
        while True:
            r = self.api("GET", f"/api/v1/synchro?depuis={depuis}&limite=1000")
            objets += [o for o in r["objets"] if not o["supprime"]]
            depuis = r["revision"]
            if not r["encore"]:
                break
        par_type = lambda type_: {o["uuid"]: o["donnees"] for o in objets if o["type"] == type_}  # noqa: E731
        miens = {(p["instrument"], p["pupitre"]) for p in par_type("pupitre").values() if p["utilisateur"] == self.e["moi"]}
        parties = {}
        for cle, p in par_type("partie").items():
            if (p["instrument"], p["pupitre"]) in miens:
                parties.setdefault(p["oeuvre"], {"uuid": cle, "pages": p["fichier"]["nb_pages"]})
        oeuvres = par_type("oeuvre")
        self.e["oeuvres"] = sorted(
            ({"titre": o["titre"], **parties[cle]} for cle, o in oeuvres.items() if cle in parties), key=lambda o: o["titre"]
        )
        self.e["setlists"] = {
            s["titre"]: [
                {"titre": oeuvres[x["oeuvre"]]["titre"], **parties[x["oeuvre"]]} if x["type"] == "oeuvre" else {"titre": x["type"], "pages": 1}
                for x in s["elements"]
                if x["type"] != "oeuvre" or x["oeuvre"] in parties
            ]
            for s in par_type("setlist").values()
        }

    def envoyer(self) -> None:
        """Les traits en attente : une annotation chacun."""
        if not self.e["traits"]:
            return
        maintenant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        partie = self.e["lecture"]["morceaux"][0]["uuid"]
        points = [[0.3, 0.6, 1.0], [0.7, 0.7, 1.0]]
        changements = [
            {
                "type": "annotation", "uuid": str(uuid.uuid4()), "id_changement": str(uuid.uuid4()), "supprime": False,
                "base_revision": None, "modifie_le": maintenant, "age_ms": 0,
                "donnees": {
                    "utilisateur": self.e["moi"], "partie": partie, "page": 0, "type": "trait", "cree_le_client": maintenant,
                    "donnees": {"points": points, "couleur": "#000000", "epaisseur": 0.003, "opacite": 1.0},
                },
            }
            for _ in range(self.e["traits"])
        ]
        self.api("POST", "/api/v1/synchro", {"horloge_envoi": maintenant, "changements": changements})
        self.e["traits"] = 0

    def synchroniser(self) -> None:
        """Une synchro de la vraie appli : les traits, puis le journal, puis « une version plus récente ? »."""
        try:
            self.envoyer()
            maintenant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.api("POST", "/api/v1/journal", {"evenements": [{"quand": maintenant, "niveau": "info", "message": "Synchro terminée"}]})
            self.api("GET", "/api/v1/application")
        except urllib.error.HTTPError as e:
            if e.code != 404:  # pas d'APK à proposer sur ce serveur
                raise
        except OSError:
            pass  # NAS éteint : tout reste en attente

    def nas_repond(self) -> bool:
        try:
            self.api("GET", "/api/v1/moi")
            return True
        except OSError:
            return False

    # --- Les écrans : une liste de (texte, action, options) ---

    def elements(self) -> list[tuple]:
        ecran = self.e["pile"][-1]
        elements = getattr(self, "ecran_" + ecran.partition(":")[0])(ecran.partition(":")[2])
        # Lu une fois pour savoir qu'il est là, une fois pour y trouver le bouton ; puis le bandeau arrive.
        decale = self.panne("decalage") == ecran and self.e["lectures"].get(ecran, 0) >= 2
        return [("Estimation de la taille…",), *elements] if decale else elements

    def ecran_bienvenue(self, _):
        return [(t("premierlancement_bienvenue_relier"),), (t("premierlancement_commencer"), "aller:liaison")]

    def ecran_liaison(self, _):
        if self.e["jeton"]:
            return [(t("premierlancement_deja_relie"),), (t("premierlancement_continuer"), "aller:liseuse")]
        return self.ecran_appairage(None)

    def ecran_appairage(self, _):
        lien = self.e.get("lien") or {"adresse": "http://", "code": ""}
        elements = [(t("appairage_adresse"),), (lien["adresse"],), (t("appairage_code"),), (lien["code"],)]
        if self.e.get("message"):
            elements.append((self.e["message"],))
        elements.append((t("appairage_relier"), "relier"))
        elements.append((t("appairage_scanner_fermer" if self.e["camera"] else "appairage_scanner"), "camera"))
        return elements

    def etape(self, question: str, suite: str, passer: bool = False):
        boutons = [(t("premierlancement_continuer"), suite)] + ([(t("premierlancement_plus_tard"), suite)] if passer else [])
        return [(t(question),), *boutons]

    def ecran_liseuse(self, _):
        choix = [(t("premierlancement_liseuse_oui"), "rien"), (t("premierlancement_liseuse_non"), "rien")]
        return choix + self.etape("premierlancement_etape_ecran", "aller:perimetre")

    def ecran_perimetre(self, _):
        return self.etape("premierlancement_etape_perimetre", "aller:npd")

    def ecran_npd(self, _):
        return self.etape("premierlancement_npd_question", "aller:batterie", passer=True)

    def ecran_batterie(self, _):
        return self.etape("premierlancement_batterie_question", "aller:premiere_pedale", passer=True)

    def ecran_premiere_pedale(self, _):
        return [
            (t("premierlancement_pedale_question"),),
            (t("premierlancement_pedale_apprendre"), "ouvrir:pedale"),
            (t("premierlancement_vers_synchro"), "premiere_synchro"),
        ]

    def ecran_pedale(self, _):
        return [("Tourne-page",), (t("tournepage_pedale_pas_a_pas"), "aller:assistant:1"), (t("tournepage_pedale_touches"),)]

    def ecran_assistant(self, numero):
        if numero == "3":
            return [("Tourne-page",), (t("tournepage_assistant_pret"),), (t("tournepage_assistant_terminer"), "aller:pedale")]
        return [("Tourne-page",), (t("tournepage_assistant_etape", numero),), (t("tournepage_assistant_attente"),)]

    def ecran_synchro_finie(self, _):
        if self.e["donnees_mobiles"]:  # les partitions attendent le Wi-Fi (architecture §12.4)
            return [(t("synchro_attente_wifi_titre"),), (t("synchro_ouvrir_bibliotheque"), "bibliotheque")]
        return [(t("synchro_terminee_titre"),), (t("synchro_ouvrir_bibliotheque"), "bibliotheque")]

    def ecran_bibliotheque(self, _):
        # La barre du bas est là dès la première image, avant que la base ait répondu.
        onglets = {"accueil": "accueil", "formations": "", "setlists": "setlists", "morceaux": "toutes", "plus": "plus"}
        barre = [(t(f"accueil_onglet_{nom}"), f"choisir:{cle}" if cle else "rien", {"barre": True}) for nom, cle in onglets.items()]
        if self.e["chargement"]:
            return [("Chargement…",), *barre]
        rubrique = self.e["rubrique"]
        if rubrique == "setlists":
            return [(t("setlists_nouvelle"), "rien"), *((s, f"ouvrir:setlist:{s}") for s in self.e["setlists"]), *barre]
        if rubrique == "toutes":
            return barre + [(o["titre"], f"lire:{i}", {"defile": True}) for i, o in enumerate(self.e["oeuvres"])]
        if rubrique == "plus":
            # « Aide » se lit d'abord à moitié sous la barre : la toucher là ouvrirait un onglet.
            ouvrent = {"Synchronisation": "ouvrir:synchronisation", "Tourne-page": "ouvrir:rubrique:Tourne-page", "Aide": "ouvrir:aide", "À propos": "ouvrir:rubrique:À propos"}
            rubriques = ("Lecture", "Tourne-page", "Annotations", "Mode scène", "Apparence", "Partitions gardées", "Tablette", "Aide", "À propos")
            etat = t("accueil_synchro_nas") if self.e.get("nas_absent") else t("accueil_synchro_a_jour", "18 h 30")
            page = [("Synchronisation", ouvrent["Synchronisation"]), (etat, "rien"), *((r, ouvrent.get(r, "rien")) for r in rubriques)]
            return [(t("accueil_onglet_plus"),), (self.e["nom"],), *((*x, {"defile": True}) for x in page), *barre]
        return [("Jeudi 24 décembre",), *([(t("bibliotheque_nas_injoignable"),)] if self.e.get("nas_absent") else []), *barre]

    def ecran_lecteur(self, _):
        lecture = self.e["lecture"]
        morceau = lecture["morceaux"][lecture["morceau"]]
        repere = t("lecture_page_sur", lecture["page"], morceau["pages"])
        if lecture["setlist"]:
            repere = f"{lecture['morceau'] + 1}/{len(lecture['morceaux'])} · {repere}"
        if lecture["annote"]:
            return [
                (t("annotations_outil_stylo"), "rien"),
                (t("annotations_annuler"), "rien", {"actif": self.e["traits"] > 0}),
                (t("annotations_terminer"), "fin_annotation"),
                (t("annotations_aide_stylo"),),
            ]
        # Comme la vraie appli : la barre couvre le repère, qu'Android ne donne alors plus.
        pastille = [(t("tournepage_camera_active"),)] if self.visages() and not self.panne("frontale_muette") else []
        if lecture["barre"]:
            barre = [(t("lecture_fermer"), "fermer_lecteur", {"description": True}), (morceau["titre"],), (t("lecture_annoter"), "annoter")]
            return barre + pastille
        return [(repere,), *pastille]

    def ecran_setlist(self, titre):
        morceaux = [(m["titre"], "rien") for m in self.e["setlists"][titre]]
        return [(titre,), (t("setlists_prete"),), (t("setlists_jouer"), f"jouer:{titre}"), *morceaux]

    def ecran_synchronisation(self, _):
        return [("Synchronisation",), (t("etat_synchroniser"), "rien"), (t("etat_relier"), "ouvrir:appairage")]

    def ecran_rubrique(self, nom):
        if nom == "À propos":
            return [(nom,), ("Partitions",), ("Version essai (7)",)]
        if nom == "Tourne-page":
            # Le geste de la tête est tout en bas de la rubrique.
            autres = [(f"Autre réglage {i}", "rien", {"defile": True}) for i in range(14)]
            tete = (t("tournepage_tete_reglage"), "tete", {"defile": True, "coche": self.e["tete"]})
            return [(nom,), (t("tournepage_pedale_pas_a_pas"), "rien"), *autres, tete]
        raise KeyError(nom)

    def ecran_aide(self, _):
        return [(t("aide_titre"),), ("Bien démarrer", "rien"), ("Utiliser une pédale tourne-page", "ouvrir:sujet")]

    def ecran_sujet(self, _):
        return [("Utiliser une pédale tourne-page",), ("Une pédale Bluetooth (AirTurn, PageFlip, Donner…) tourne les pages",), ("Pendant la lecture",)]

    # --- L'image et l'arbre ---

    def places(self):
        """
        Chaque élément visible, avec sa place à l'écran. Les éléments « defile » glissent sous les autres. Ceux de
        la « barre » du bas sont côte à côte et flottent par-dessus la dernière ligne, qui défile jusqu'à en sortir.
        """
        elements = self.elements()
        barre = [x for x in elements if len(x) > 2 and x[2].get("barre")]
        liste = [x for x in elements if len(x) > 2 and x[2].get("defile")]
        fixes = [x for x in elements if x not in barre and x not in liste]
        for i, x in enumerate(barre):
            large = (self.largeur - 40) // len(barre)
            yield x, (20 + i * large, HAUT_BARRE, 20 + (i + 1) * large, HAUT_BARRE + LIGNE)
        place = VISIBLES - len(fixes)
        depart = min(self.e["defilement"], max(0, len(liste) - place + bool(barre)))
        for i, x in enumerate(fixes + liste[depart : depart + place]):
            yield x, (20, 20 + i * LIGNE, self.largeur - 20, 20 + i * LIGNE + LIGNE - 10)

    @property
    def largeur(self) -> int:
        return LARGEUR * self.e["echelle"]

    @property
    def hauteur(self) -> int:
        return HAUTEUR * self.e["echelle"]

    def bouton_d_erreur(self) -> tuple[int, int, int, int]:
        return self.largeur // 4, self.hauteur // 2, self.largeur * 3 // 4, self.hauteur // 2 + LIGNE

    def xml(self) -> str:
        ecran = f"[0,0][{self.largeur},{self.hauteur}]"
        if self.e["fenetre"]:
            x0, y0, x1, y1 = self.bouton_d_erreur()
            noeuds = (
                f'<node text="System UI isn\'t responding" resource-id="android:id/alertTitle" package="android" bounds="{ecran}"/>'
                f'<node text="Wait" resource-id="android:id/aerr_wait" package="android" enabled="true" bounds="[{x0},{y0}][{x1},{y1}]"/>'
            )
        elif not self.e["au_premier_plan"]:
            noeuds = f'<node text="Phone" content-desc="Phone" package="com.android.launcher3" enabled="true" bounds="{ecran}"/>'
        else:
            noeuds = f'<node text="" content-desc="" package="{PAQUET}" enabled="true" scrollable="true" bounds="{ecran}">'
            for (texte, *reste), (x0, y0, x1, y1) in self.places():
                options = reste[1] if len(reste) > 1 else {}
                bornes = f"[{x0},{y0}][{x1},{y1}]"
                champ = "content-desc" if options.get("description") else "text"
                # Le nom d'un onglet est sous son icône : il n'occupe que le bas de son bouton.
                nom = f"[{x0},{y1 - 26}][{x1},{y1 - 4}]" if options.get("barre") else bornes
                contenu = f'<node {champ}={quoteattr(texte)} package="{PAQUET}" enabled="true" bounds="{nom}"/>'
                if reste:
                    # Comme Compose : le bouton est un élément sans texte, grisé ou non, qui contient son texte.
                    actif, coche = (str(options.get(nom, defaut)).lower() for nom, defaut in (("actif", True), ("coche", False)))
                    contenu = (
                        f'<node text="" package="{PAQUET}" clickable="true" enabled="{actif}" checked="{coche}" bounds="{bornes}">'
                        f"{contenu}</node>"
                    )
                noeuds += contenu
            noeuds += "</node>"
        return f"<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\">{noeuds}</hierarchy>"

    def image(self) -> bytes:
        largeur, hauteur = self.largeur, self.hauteur
        clair, sombre = b"\xff\xff\xff\xff", b"\x00\x00\x00\xff"
        lignes = [clair * largeur] * hauteur
        lecture = self.e["lecture"]
        if self.e["au_premier_plan"] and self.e["pile"][-1] == "lecteur" and lecture and not self.panne("page_vide"):
            marge = largeur // 10
            portee = clair * marge + sombre * (largeur - 2 * marge) + clair * marge
            for y in range(hauteur // 5 + 7 * lecture["page"] + 11 * lecture["morceau"], hauteur * 9 // 10, 24):
                lignes[y] = portee
        return struct.pack("<IIII", largeur, hauteur, 1, 1) + b"".join(lignes)

    # --- Ce que fait la personne ---

    def toucher(self, x: int, y: int) -> None:
        if self.e["fenetre"]:
            x0, y0, x1, y1 = self.bouton_d_erreur()
            self.e["fenetre"] = not (x0 <= x < x1 and y0 <= y < y1)
            return
        if not self.e["au_premier_plan"]:
            return
        for (texte, *reste), (x0, y0, x1, y1) in self.places():
            if reste and x0 <= x < x1 and y0 <= y < y1:
                if (reste[1] if len(reste) > 1 else {}).get("actif", True):
                    if texte in (self.panne("toucher_perdu") or []) and texte not in self.e["perdus"]:
                        self.e["perdus"].append(texte)
                        return
                    self.agir(reste[0])
                return
        if self.e["pile"][-1] == "lecteur" and not self.e["lecture"]["annote"]:
            if x > self.largeur * 0.7:
                self.tourner(1)
            elif x < self.largeur * 0.3:
                self.tourner(-1)
            else:
                self.e["lecture"]["barre"] = not self.e["lecture"]["barre"]

    def glisser(self, y0: int, y1: int) -> None:
        if self.e["pile"][-1] == "lecteur":
            self.e["traits"] += int(self.e["lecture"]["annote"])
        else:
            self.e["defilement"] = max(0, min(20, self.e["defilement"] + (3 if y0 > y1 else -3)))

    def touche(self, code: int) -> None:
        if code == 3:
            self.e["au_premier_plan"] = False
        if not self.e["au_premier_plan"]:
            return
        ecran = self.e["pile"][-1]
        if ecran.startswith("assistant:") and ecran != "assistant:3" and code in (92, 93):
            self.e["pedale"][str(code)] = 1 if ecran == "assistant:1" else -1
            self.agir(f"aller:assistant:{int(ecran[-1]) + 1}")
        elif code == 4 and ecran == "lecteur":
            self.agir("fermer_lecteur")
        elif code == 4 and len(self.e["pile"]) > 1:
            self.revenir()
        elif code == 4 and ecran == "bibliotheque" and self.e["rubrique"] != "accueil":
            self.e["rubrique"] = "accueil"
        elif code == 4:
            self.e["au_premier_plan"] = False  # « retour » depuis la bibliothèque : on sort de l'appli
        elif ecran == "lecteur" and str(code) in self.e["pedale"]:
            self.tourner(self.e["pedale"][str(code)])

    def tourner(self, sens: int) -> None:
        lecture = self.e["lecture"]
        lecture["barre"] = False
        page = lecture["page"] + sens
        if page < 1 or page > lecture["morceaux"][lecture["morceau"]]["pages"]:
            if not 0 <= lecture["morceau"] + sens < len(lecture["morceaux"]):
                return
            lecture["morceau"] += sens
            page = 1
        lecture["page"] = page

    def lire(self, morceaux: list, setlist: bool) -> None:
        page = 1 if setlist else self.e["retour_lecteur"].get(morceaux[0]["titre"], 1)
        self.e["lecture"] = {"morceaux": morceaux, "morceau": 0, "page": page, "barre": True, "annote": False, "setlist": setlist}
        self.montrer("lecteur")

    def revenir(self) -> None:
        self.e["pile"].pop()
        if self.e["pile"][-1] == "bibliotheque":
            self.e["chargement"] = self.panne("chargement") or 0

    def visages(self) -> bool:
        """La caméra frontale regarde le visage : dans le lecteur, si le réglage est activé."""
        return self.e["tete"] and self.e["camera_permise"]

    def charger(self, nom: str) -> None:
        """Une bibliothèque native de l'appli : elle se voit dans sa mémoire (Android 14 ne la note pas dans logcat)."""
        self.e["bibliotheques"].append(nom)

    def memoire(self) -> str:
        dossier = f"/data/app/~~x==/{PAQUET}-y=="
        fichiers = ["/system/lib64/libc.so", f"{dossier}/base.apk", *(f"{dossier}/lib/x86_64/{nom}" for nom in self.e["bibliotheques"])]
        return "".join(f"7f00{i:04x}0000-7f00{i:04x}4000 r-xp 00000000 fe:20 {i + 1}    {f}\n" for i, f in enumerate(fichiers))

    def montrer(self, ecran: str, remplacer: bool = False) -> None:
        if remplacer:
            self.e["pile"].pop()
        self.e["pile"].append(ecran)
        self.e["defilement"] = 0
        if self.panne("exception_avalee") == ecran:
            self.noter("Écran incomplet\nv25: Serializer for class 'RouteSetlist' is not found.\n\tat h55.a(SourceFile:12)", "System.err", "W")
        self.e["fenetre"] = self.panne("fenetre_erreur") == ecran
        visages = ecran == "lecteur" and self.visages()
        if visages:
            self.charger("libface_detector_v2_jni.so")
        if self.panne("plantage") == ecran or (visages and self.panne("plantage") == "visages"):
            self.noter(
                f"FATAL EXCEPTION: main\nProcess: {PAQUET}, PID: {self.e['pid']}\n"
                "java.lang.NoSuchMethodError: No virtual method a()V in class Lh55;\n\tat h55.a(SourceFile:12)"
            )
            self.e.update(pid=None, au_premier_plan=False)

    def agir(self, action: str) -> None:
        verbe, _, reste = action.partition(":")
        if verbe in ("aller", "ouvrir"):
            self.montrer(reste, remplacer=verbe == "aller")
        elif verbe == "relier":
            if self.relier(self.e["lien"]) and self.e["pile"][-1] == "appairage":
                self.revenir()
        elif verbe == "premiere_synchro":
            self.tirer()
            self.montrer("synchro_finie", remplacer=True)
        elif verbe == "bibliotheque":
            self.e.update(termine=True, pile=["bibliotheque"])
        elif verbe == "choisir":
            self.e.update(rubrique=reste, defilement=0)
        elif verbe == "lire":
            self.lire([self.e["oeuvres"][int(reste)]], setlist=False)
        elif verbe == "jouer":
            self.lire(self.e["setlists"][reste], setlist=True)
        elif verbe == "annoter":
            self.e["lecture"].update(annote=True, barre=False)
            self.charger("libink.so")
        elif verbe == "fin_annotation":
            self.e["lecture"]["annote"] = False
        elif verbe == "fermer_lecteur":
            lecture = self.e["lecture"]
            self.e["retour_lecteur"][lecture["morceaux"][0]["titre"]] = lecture["page"]
            if self.e["traits"]:
                self.synchroniser()
            self.revenir()
        elif verbe == "camera":
            self.e["camera"] = not self.e["camera"]
            if self.e["camera"] and self.e["camera_permise"]:
                self.charger("libsurface_util_jni.so")
                if not self.panne("qr_muet"):
                    self.charger("libbarhopper_v3.so")
        elif verbe == "tete":
            self.e["tete"] = not self.e["tete"]

    def lancer(self) -> None:
        if self.e["pid"] is None:
            self.e["lancee"] += 1
            self.e.update(pid=4000 + self.e["lancee"], bibliotheques=[])
            self.noter(f"Start proc {self.e['pid']}:{PAQUET}/u0a123 for top-activity", "ActivityManager", "I", 700)
            self.noter("java.lang.ClassNotFoundException: android.os.ServiceAbsent", "System.err", "W")
            self.e["pile"] = ["bibliotheque" if self.e["termine"] else "bienvenue"]
            self.e["rubrique"] = "accueil"
            self.e["fenetre"] = self.panne("fenetre_erreur") == self.e["pile"][0]
            self.e["nas_absent"] = self.e["termine"] and not self.nas_repond()
        if not self.e["au_premier_plan"] and self.e["termine"]:
            self.synchroniser()
        self.e["au_premier_plan"] = True

    # --- Les commandes ---

    def coquille(self, commande: str) -> str:
        """Une commande `adb shell` ; chaîne vide si elle n'affiche rien, KeyError si elle est inconnue."""
        reponses = {
            "getprop ro.boot.qemu; getprop ro.kernel.qemu; getprop ro.hardware": "\n\nqcom\n" if self.panne("tablette") else "1\n\nranchu\n",
            "getprop dalvik.vm.heapgrowthlimit; getprop dalvik.vm.heapsize; grep MemTotal /proc/meminfo": "192m\n512m\nMemTotal: 2030856 kB\n",
            "wm size": f"Physical size: {LARGEUR}x{HAUTEUR}\n",
            f"pm list packages {PAQUET}": f"package:{PAQUET}\n" if self.e["installee"] else "",
            f"dumpsys package {PAQUET}": "  primaryCpuAbi=x86_64\n  versionCode=7 minSdk=28 targetSdk=36\n  versionName=essai\n"
            "  pkgFlags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]\n",
            f"pidof {PAQUET}; echo fin": f"{self.e['pid'] or ''}\nfin\n",
            "pm has-feature android.hardware.camera.any": "true\n",
            "pm has-feature android.hardware.camera.front": "true\n",
            "dumpsys media.camera": self.etat_camera(),
            f"dumpsys activity exit-info {PAQUET}": "  reason=4 (APP CRASH(EXCEPTION))\n",
            "ping -c 2 -W 2 10.0.2.2": "2 packets transmitted, 0 received, 100% packet loss\n",
        }
        if commande in reponses:
            if commande.startswith("pidof "):
                self.e["pidof"] += 1
                if (n := self.panne("pidof_muet")) and self.e["pidof"] % n == 0:
                    return ""
            return reponses[commande]
        if commande == "svc wifi disable; sleep 3; svc wifi enable":
            self.e["wifi_relance"] = True
        elif commande == "svc data disable":
            self.e["donnees_mobiles"] = False
        elif m := re.fullmatch(r"input tap (\d+) (\d+)", commande):
            self.toucher(int(m.group(1)), int(m.group(2)))
        elif m := re.fullmatch(r"input swipe \d+ (\d+) \d+ (\d+) \d+", commande):
            self.glisser(int(m.group(1)), int(m.group(2)))
        elif commande == f"su 0 cat /proc/{self.e['pid']}/maps":
            return self.memoire()
        elif m := re.fullmatch(r"input keyevent (\d+)", commande):
            self.touche(int(m.group(1)))
        elif re.match(r"rm -f \S+; uiautomator dump ", commande):
            self.e["dumps"] += 1
            if (n := self.panne("dump_illisible")) and self.e["dumps"] % n == 0:
                return "ERROR: could not get idle state.\n"
            xml = self.xml()
            if self.e["pile"]:
                self.e["lectures"][self.e["pile"][-1]] = self.e["lectures"].get(self.e["pile"][-1], 0) + 1
            self.e["chargement"] = max(0, self.e["chargement"] - 1)
            return "UI hierchary dumped to: /data/local/tmp/ecran-essai.xml\n" + xml
        elif m := re.fullmatch(r"wm size (\d+)x\d+; wm density \d+", commande):
            self.e["echelle"] = int(m.group(1)) // LARGEUR
        elif commande.startswith("am start -a android.intent.action.MAIN "):
            self.lancer()
        elif m := re.fullmatch(r"am start -a android.intent.action.VIEW -d '(partitions://appairer\?[^']+)' " + re.escape(PAQUET), commande):
            champs = parse_qs(urlsplit(m.group(1)).query)
            if champs["v"] != ["1"]:
                raise KeyError(commande)
            self.e["lien"] = {"adresse": champs["adresse"][0], "code": champs["code"][0]}
            self.montrer("appairage")
        elif commande == f"am force-stop {PAQUET}":
            self.e.update(pid=None, au_premier_plan=False)
        elif commande == f"pm grant {PAQUET} android.permission.CAMERA":
            self.e["camera_permise"] = True
        elif not commande.startswith(("settings put ", "input keyevent 224; wm dismiss-keyguard", "dumpsys window | grep")):
            raise KeyError(commande)
        return ""

    def etat_camera(self) -> str:
        cameras = 2 if self.panne("cameras") is None else self.panne("cameras")
        debut = f"\n== Service global info: ==\n\nNumber of camera devices: {cameras}\n"
        if not (self.e["camera"] and self.e["camera_permise"]) or self.panne("camera_muette") or not cameras:
            return debut + "\n== Camera service events log (most recent at top): ==\n"
        return debut + f"  12-22 10:00:00 : CONNECT device 0 client for package {PAQUET} (PID {self.e['pid']})\n"


def main(arguments: list[str]) -> int:
    tablette = Tablette(Path(os.environ["FAUX_ADB"]))
    commande, *reste = arguments
    if commande == "wait-for-device":
        return 0
    if commande == "logcat":
        if "-c" in reste:
            tablette.logcat.write_text("", encoding="utf-8")
            return 0
        # Le vrai logcat affiche ce qui est gardé, puis suit : il s'arrête quand on le tue.
        with tablette.logcat.open("rb") as f:
            while True:
                if octets := f.read():
                    os.write(1, octets)
                time.sleep(0.05)
    if commande == "exec-out" and reste == ["screencap"]:
        sys.stdout.buffer.write(tablette.image())
        return 0
    try:
        if commande == "shell":
            sys.stdout.write(tablette.coquille(" ".join(reste)))
        elif commande in ("install", "uninstall"):
            tablette.e["installee"] = commande == "install"
        else:
            raise KeyError(" ".join(arguments))
    except KeyError as e:
        tablette.e["inconnues"].append(str(e.args[0]))
        print(f"faux adb : commande inconnue : {e}", file=sys.stderr)
        return 1
    finally:
        tablette.garder()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
