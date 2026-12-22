"""
Contrats contrats/minutage.json (T5) et contrats/gestes_tete.json (T4), architecture §12.7 : le côté
Python rejoue TOUS les cas avec bibliotheque/navigation.py.
"""
from django.test import SimpleTestCase

from bibliotheque import navigation
from bibliotheque.tests.test_geometrie import OutilsDeComparaison, charger


def contexte_de(entree):
    return navigation.contexte_partie(entree["positions"], entree["mode"], entree.get("defilement"))


class MinutageContratTests(OutilsDeComparaison, SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("minutage.json")
        cls.tolerance = cls.contrat["tolerance"]

    def test_contrat_bien_rempli(self):
        for section in ("apprentissage", "validite", "delai", "barre", "simulation", "fraction_coupure"):
            with self.subTest(section=section):
                cas = self.contrat[section]
                self.assertGreaterEqual(len(cas), 5)
                noms = [element["nom"] for element in cas]
                self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        codes = {cas["attendu"].get("erreur") for cas in self.contrat["apprentissage"]} - {None}
        self.assertEqual(
            codes, {"sequence", "debut", "horloge", "retour_en_arriere", "saut", "incomplet", "interrompu"}, "chaque erreur a son cas"
        )

    def test_apprentissage(self):
        for cas in self.contrat["apprentissage"]:
            with self.subTest(cas=cas["nom"]):
                entree, attendu = cas["entree"], cas["attendu"]
                if "erreur" in attendu:
                    with self.assertRaises(navigation.ErreurMinutage) as erreur:
                        navigation.apprendre_minutage(entree["positions"], entree["evenements"])
                    self.assertEqual(erreur.exception.code, attendu["erreur"])
                    self.assertTrue(erreur.exception.message)
                else:
                    minutage = navigation.apprendre_minutage(entree["positions"], entree["evenements"])
                    self.assertEqual(minutage, {"positions": entree["positions"], "durees_ms": attendu["durees_ms"]})
                    # Rien ne se perd : la somme des durées est la durée du filage.
                    evenements = entree["evenements"]
                    self.assertEqual(sum(minutage["durees_ms"]), evenements[-1]["t"] - evenements[0]["t"])
                    self.assertTrue(navigation.minutage_valide(minutage, entree["positions"]))

    def test_validite(self):
        for cas in self.contrat["validite"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                self.assertIs(navigation.minutage_valide(entree["minutage"], entree["positions"]), cas["attendu"])

    def test_delai(self):
        for cas in self.contrat["delai"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                etat = {"position": entree["etat"]["position"], "demi": entree["etat"]["demi"], "decalage": 0.0, "retour": None}
                obtenu = navigation.delai_tourne(
                    entree["minutage"], contexte_de(entree), etat, entree["vitesse"], entree.get("fraction_coupure", 0.5)
                )
                self.assertProche(obtenu, cas["attendu"], cas["nom"])

    def test_fraction_coupure(self):
        for cas in self.contrat["fraction_coupure"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                self.assertProche(navigation.fraction_coupure(entree["boite_lecture"], entree["coupure"]), cas["attendu"], cas["nom"])

    def test_barre(self):
        for cas in self.contrat["barre"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                obtenu = navigation.barre_minutage(entree["ecoule"], entree["delai"], entree["profil"])
                self.assertProche(obtenu, cas["attendu"], cas["nom"])

    def test_simulation(self):
        for cas in self.contrat["simulation"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                contexte = contexte_de(entree)
                obtenu = navigation.simuler_minutage(
                    entree["minutage"],
                    contexte,
                    navigation.aller_a(contexte, entree["depart"]["position"]),
                    entree["evenements"],
                    entree["jusqu_a"],
                    entree["vitesse"],
                    entree.get("fractions_coupure"),
                )
                self.assertProche(obtenu, cas["attendu"], cas["nom"])


class GestesTeteContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("gestes_tete.json")

    @staticmethod
    def jouer(echantillons):
        detecteur = navigation.DetecteurGesteTete()
        gestes = []
        for t, angle in echantillons:
            geste = detecteur.echantillon(t, angle)
            if geste:
                gestes.append({"t": t, "geste": geste})
        return gestes

    def test_contrat_bien_rempli(self):
        cas = self.contrat["cas"]
        self.assertGreaterEqual(len(cas), 15)
        noms = [element["nom"] for element in cas]
        self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        gestes = {geste["geste"] for element in cas for geste in element["attendu"]}
        self.assertEqual(gestes, {"droite", "gauche"})

    def test_cas(self):
        for cas in self.contrat["cas"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(self.jouer(cas["entree"]), cas["attendu"])

    def test_seuils_du_contrat(self):
        """Les seuils écrits dans l'architecture (§12.7) sont ceux du détecteur."""
        detecteur = navigation.DetecteurGesteTete
        self.assertEqual(
            (detecteur.SEUIL_TOURNE, detecteur.SEUIL_RETOUR, detecteur.MAINTIEN_MIN_MS, detecteur.PAUSE_MS, detecteur.ABSENCE_MAX_MS),
            (25.0, 10.0, 150, 1000, 500),
        )
