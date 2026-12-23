"""
Contrats contrats/modes_de_page.json et contrats/setlist.json (architecture §12.6) : le côté Python
rejoue TOUS les cas avec bibliotheque/navigation.py. Le noyau Kotlin et le lecteur web rejouent les
mêmes cas.
"""
import itertools
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from bibliotheque import navigation
from bibliotheque.tests.test_geometrie import OutilsDeComparaison, charger


def retour_compare(retour):
    """Le retour tel que le contrat l'écrit : {position, demi, decalage}."""
    if retour is None:
        return None
    return {"position": retour["position"], "demi": retour["demi"], "decalage": retour["decalage"]}


def ecran_compare(entrees):
    """[{position, page, place, y}] -> [[position, page, place(, y)]] comme dans le contrat."""
    resultat = []
    for entree in entrees:
        ligne = [entree["position"], entree["page"], entree["place"]]
        if entree["place"] == "defilement":
            ligne.append(entree["y"])
        resultat.append(ligne)
    return resultat


def etape_partie(contexte, etat, bord):
    etape = {"position": etat["position"], "demi": etat["demi"]}
    if contexte["mode"]["type"] == "defilement":
        etape["decalage"] = etat["decalage"]
    etape.update(retour=retour_compare(etat["retour"]), bord=bord, ecran=ecran_compare(navigation.ecran(contexte, etat)))
    return etape


def jouer_partie(entree):
    """Rejoue un cas de modes_de_page.json ; renvoie la liste des étapes au format du contrat."""
    contexte = navigation.contexte_partie(entree["positions"], entree["mode"], entree.get("defilement"))
    depart = entree["depart"]
    etat = navigation.aller_a(contexte, depart["position"], depart.get("y"))
    etapes = [etape_partie(contexte, etat, None)]
    for commande in entree["commandes"]:
        if commande["type"] == "changer_mode":
            contexte, etat = navigation.changer_mode(contexte, etat, commande["mode"], commande.get("defilement"))
            bord = None
        else:
            etat, bord = navigation.appliquer(contexte, etat, commande)
        etapes.append(etape_partie(contexte, etat, bord))
    return etapes


def etape_setlist(setlist, etat, bord):
    affichage = setlist.affichage(etat)
    if etat is None:
        etape = {"element": None, "position": None, "demi": False, "retour": None}
    else:
        etape = {"element": etat["element"], "position": etat["position"], "demi": etat["demi"]}
        if setlist.mode["type"] == "defilement" and etat["position"] is not None:
            etape["decalage"] = etat["decalage"]
        etape["retour"] = retour_compare(etat["retour"])
    etape.update(
        bord=bord,
        ecran=ecran_compare(affichage["ecran"]),
        special=affichage["special"],
        repere=affichage["repere"],
        bandeau=affichage["bandeau"],
    )
    return etape


def preparer(preparation):
    return navigation.preparer_setlist(
        preparation["elements"],
        oeuvres=preparation["oeuvres"],
        ma_partie=preparation["ma_partie"],
        parties=preparation["parties"],
        recues=preparation["recues"],
    )


def jouer_setlist(entree):
    setlist = navigation.Setlist(
        preparer(entree["preparation"]), entree["mode"], entree.get("hauteur_ecran"), entree.get("pages_defilement")
    )
    depart = entree["depart"]
    etat = setlist.ouvrir(depart.get("element"), depart.get("position"))
    etapes = [etape_setlist(setlist, etat, None)]
    for commande in entree["commandes"]:
        etat, bord = setlist.appliquer(etat, commande)
        etapes.append(etape_setlist(setlist, etat, bord))
    return etapes


class ModesDePageContratTests(OutilsDeComparaison, SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("modes_de_page.json")
        cls.tolerance = cls.contrat["tolerance"]

    def test_contrat_bien_rempli(self):
        noms = [cas["nom"] for cas in self.contrat["cas"] + self.contrat["erreurs"]]
        self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        self.assertGreaterEqual(len(self.contrat["cas"]), 25)
        types = {cas["entree"]["mode"]["type"] for cas in self.contrat["cas"]}
        self.assertEqual(types, set(navigation.MODES), "chaque mode a ses cas")
        commandes = {commande["type"] for cas in self.contrat["cas"] for commande in cas["entree"]["commandes"]}
        self.assertEqual(commandes, {"suivante", "precedente", "retour", "aller_a", "lien", "changer_mode"})
        for cas in self.contrat["cas"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(set(cas) - {"explication"}, {"nom", "entree", "attendu"})
                self.assertEqual(len(cas["attendu"]), len(cas["entree"]["commandes"]) + 1)

    def test_cas(self):
        for cas in self.contrat["cas"]:
            with self.subTest(cas=cas["nom"]):
                self.assertProche(jouer_partie(cas["entree"]), cas["attendu"], cas["nom"])

    def test_erreurs(self):
        for cas in self.contrat["erreurs"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                with self.assertRaises(navigation.ErreurNavigation) as erreur:
                    navigation.contexte_partie(entree["positions"], entree["mode"], entree.get("defilement"))
                self.assertEqual(erreur.exception.code, cas["attendu"]["erreur"])


class SetlistContratTests(OutilsDeComparaison, SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("setlist.json")
        cls.tolerance = cls.contrat["tolerance"]

    def test_contrat_bien_rempli(self):
        for section, minimum in (("preparation", 5), ("navigation", 8)):
            with self.subTest(section=section):
                cas = self.contrat[section]
                self.assertGreaterEqual(len(cas), minimum)
                noms = [element["nom"] for element in cas]
                self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        etats = {morceau["etat"] for cas in self.contrat["preparation"] for morceau in cas["attendu"]}
        self.assertEqual(etats, set(navigation.MOTIFS), "chaque état d'élément a son cas")
        modes = {cas["entree"]["mode"]["type"] for cas in self.contrat["navigation"]}
        self.assertEqual(modes, set(navigation.MODES))
        for cas in self.contrat["navigation"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(len(cas["attendu"]), len(cas["entree"]["commandes"]) + 1)

    def test_preparation(self):
        for cas in self.contrat["preparation"]:
            with self.subTest(cas=cas["nom"]):
                self.assertProche(preparer(cas["entree"]), cas["attendu"], cas["nom"])

    def test_navigation(self):
        for cas in self.contrat["navigation"]:
            with self.subTest(cas=cas["nom"]):
                self.assertProche(jouer_setlist(cas["entree"]), cas["attendu"], cas["nom"])


class NavigationProprietesTests(SimpleTestCase):
    """Propriétés vérifiées sur beaucoup de parties, en plus des cas écrits à la main."""

    def parcourir(self, contexte):
        """Tous les états de « suivante » depuis le début, jusqu'au bout."""
        etat = navigation.etat_debut(contexte)
        etats = [etat]
        for _ in range(500):
            etat, bord = navigation.appliquer(contexte, etat, {"type": "suivante"})
            if bord == "fin":
                return etats
            etats.append(etat)
        self.fail("« suivante » n'arrive jamais au bout")

    def test_precedente_defait_suivante(self):
        modes = [
            {"type": "une_page"},
            {"type": "deux_pages", "avance": 1},
            {"type": "deux_pages", "avance": 2},
            {"type": "demi_page"},
        ]
        for n in range(1, 8):
            for mode in modes:
                with self.subTest(n=n, mode=mode):
                    contexte = navigation.contexte_partie(list(range(n)), mode)
                    etats = self.parcourir(contexte)
                    self.assertEqual(etats[-1], navigation.etat_fin(contexte), "etat_fin = là où « suivante » s'arrête")
                    # Chaque position est montrée au moins une fois en avançant.
                    vues = {entree["position"] for etat in etats for entree in navigation.ecran(contexte, etat)}
                    self.assertEqual(vues, set(range(n)))
                    if mode.get("avance") != 2:  # avancer de deux pages n'est pas réversible depuis la fin impaire
                        retour = list(reversed(etats))
                        etat = etats[-1]
                        for attendu in retour[1:]:
                            etat, bord = navigation.appliquer(contexte, etat, {"type": "precedente"})
                            self.assertIsNone(bord)
                            self.assertEqual(etat, attendu)
                        self.assertEqual(navigation.appliquer(contexte, etat, {"type": "precedente"})[1], "debut")

    def test_defilement_couvre_tout(self):
        pages = [{"hauteur": h, "y0": 0.0, "y1": 1.0} for h in (700, 1300, 250, 900)]
        contexte = navigation.contexte_partie([0, 1, 2, 3], {"type": "defilement"}, {"hauteur_ecran": 800, "pages": pages})
        etats = self.parcourir(contexte)
        decalages = [etat["decalage"] for etat in etats]
        self.assertEqual(decalages[-1], 3150 - 800)
        for avant, apres in itertools.pairwise(decalages):
            self.assertGreater(apres, avant)
            self.assertLessEqual(apres - avant, 720 + 1e-9, "jamais plus d'un pas : rien n'est sauté")

    def test_commande_inconnue(self):
        contexte = navigation.contexte_partie([0], {"type": "une_page"})
        with self.assertRaises(ValueError):
            navigation.appliquer(contexte, navigation.etat_debut(contexte), {"type": "danser"})

    def test_texte_ensuite(self):
        morceaux = navigation.preparer_setlist(
            [{"cle": "a", "type": "oeuvre", "oeuvre": "o"}, {"cle": "b", "type": "texte", "texte": "Salut"}],
            oeuvres={"o": {"titre": "Africa", "supprime": False}},
            ma_partie={"o": "p"},
            parties={"p": {"libelle": "", "nb_pages": 1, "ordre_lecture": None, "disponible": True}},
            recues={},
        )
        self.assertEqual(navigation.texte_ensuite(morceaux[0]), "Ensuite : 1/1 Africa")
        self.assertEqual(navigation.texte_ensuite(morceaux[1]), "Ensuite : Salut")

    def test_changer_mode_setlist(self):
        morceaux = navigation.preparer_setlist(
            [{"cle": "a", "type": "oeuvre", "oeuvre": "o"}, {"cle": "b", "type": "pause"}],
            oeuvres={"o": {"titre": "Africa", "supprime": False}},
            ma_partie={"o": "p"},
            parties={"p": {"libelle": "", "nb_pages": 4, "ordre_lecture": None, "disponible": True}},
            recues={},
        )
        setlist = navigation.Setlist(morceaux, {"type": "une_page"})
        etat = setlist.ouvrir("a", 3)
        etat = setlist.changer_mode(etat, {"type": "deux_pages", "avance": 1})
        self.assertEqual((etat["element"], etat["position"]), ("a", 2))
        etat = setlist.changer_mode(setlist.ouvrir("b"), {"type": "demi_page"})
        self.assertEqual((etat["element"], etat["position"]), ("b", None))
        self.assertIsNone(setlist.changer_mode(None, {"type": "une_page"}))


class ContratsReproductiblesTests(SimpleTestCase):
    """
    Les contrats du lecteur sont écrits par les scripts de contrats/outils/contrats_lecteur/ (valeurs
    attendues tapées à la main, ou calculées par des formules indépendantes de l'implémentation) :
    les fichiers versionnés doivent être exactement ce qu'ils produisent.
    """

    SCRIPTS = {
        "ecrire_geometrie_page.py": ["geometrie_page.json"],
        "ecrire_modes_de_page.py": ["modes_de_page.json"],
        "ecrire_setlist.py": ["setlist.json"],
        "ecrire_tourne_page.py": ["minutage.json", "gestes_tete.json"],
        "ecrire_reseau.py": ["adresses.json", "appairage.json"],
        "ecrire_familles.py": ["familles.json"],
    }

    def test_contrats_identiques_a_leurs_scripts(self):
        contrats = Path(settings.PARTITIONS_CONTRATS)
        dossier_scripts = contrats / "outils" / "contrats_lecteur"
        environnement = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        with tempfile.TemporaryDirectory() as dossier:
            for script, fichiers in self.SCRIPTS.items():
                with self.subTest(script=script):
                    sorties = [str(Path(dossier) / fichier) for fichier in fichiers]
                    subprocess.run(
                        [sys.executable, str(dossier_scripts / script), *sorties],
                        cwd=dossier_scripts, env=environnement, check=True, capture_output=True,
                    )
                    for fichier, sortie in zip(fichiers, sorties, strict=True):
                        self.assertEqual(
                            Path(sortie).read_bytes(), (contrats / fichier).read_bytes(),
                            f"{fichier} ne correspond plus à {script} : relancez le script ou corrigez-le",
                        )
