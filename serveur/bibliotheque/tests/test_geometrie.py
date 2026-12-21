"""
Contrat contrats/geometrie_page.json (architecture §5.3 et §5.5) : le côté Python parcourt TOUS les
cas avec bibliotheque/geometrie.py. Le noyau Kotlin et le lecteur web passent les mêmes cas.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from bibliotheque import geometrie


def charger(nom):
    with open(Path(settings.PARTITIONS_CONTRATS) / nom, encoding="utf-8") as flux:
        return json.load(flux)


class OutilsDeComparaison:
    """Comparaison à la tolérance du contrat, champ par champ, avec un message lisible."""

    tolerance = 1e-6

    def assertProche(self, obtenu, attendu, chemin="résultat"):
        if isinstance(attendu, dict):
            self.assertIsInstance(obtenu, dict, chemin)
            self.assertEqual(set(obtenu), set(attendu), f"{chemin} : clés différentes")
            for cle, valeur in attendu.items():
                self.assertProche(obtenu[cle], valeur, f"{chemin}.{cle}")
        elif isinstance(attendu, (list, tuple)):
            self.assertIsInstance(obtenu, (list, tuple), chemin)
            self.assertEqual(len(obtenu), len(attendu), f"{chemin} : longueurs différentes")
            for numero, (a, b) in enumerate(zip(obtenu, attendu, strict=True)):
                self.assertProche(a, b, f"{chemin}[{numero}]")
        elif isinstance(attendu, bool) or attendu is None or isinstance(attendu, str):
            self.assertEqual(obtenu, attendu, chemin)
        else:
            self.assertTrue(
                geometrie.egal(obtenu, attendu, self.tolerance), f"{chemin} : {obtenu!r} au lieu de {attendu!r}"
            )


class GeometrieContratTests(OutilsDeComparaison, SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("geometrie_page.json")
        cls.tolerance = cls.contrat["tolerance"]

    def test_contrat_bien_rempli(self):
        for section in ("boite_visible", "repere", "lecture", "reglages", "mise_en_page", "dessin", "point_touche", "tailles"):
            with self.subTest(section=section):
                cas = self.contrat[section]
                self.assertGreaterEqual(len(cas), 5)
                noms = [element["nom"] for element in cas]
                self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
                for element in cas:
                    self.assertEqual(set(element) - {"explication"}, {"nom", "entree", "attendu"})

    def test_rotation_pdf(self):
        for cas in self.contrat["rotation_pdf"]:
            with self.subTest(entree=cas["entree"]):
                self.assertEqual(geometrie.rotation_pdf(cas["entree"]), cas["attendu"])

    def test_boite_visible(self):
        for cas in self.contrat["boite_visible"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                self.assertProche(geometrie.boite_visible(entree["mediabox"], entree["cropbox"]), cas["attendu"])

    def test_repere_pdf_aller_et_retour(self):
        for cas in self.contrat["repere"]:
            with self.subTest(cas=cas["nom"]):
                entree, attendu = cas["entree"], cas["attendu"]
                self.assertProche(geometrie.taille_repere(entree["boite"], entree["rotate"]), attendu["taille"])
                point = geometrie.pdf_vers_repere(entree["point_pdf"], entree["boite"], entree["rotate"])
                self.assertProche(point, attendu["point"])
                retour = geometrie.repere_vers_pdf(attendu["point"], entree["boite"], entree["rotate"])
                self.assertProche(retour, entree["point_pdf"])

    def test_repere_de_lecture(self):
        for cas in self.contrat["lecture"]:
            with self.subTest(cas=cas["nom"]):
                entree, attendu = cas["entree"], cas["attendu"]
                if "erreur" in attendu:
                    with self.assertRaises(ValueError):
                        geometrie.vers_lecture(entree["point"], entree["rotation"])
                elif "point" in attendu:
                    self.assertProche(geometrie.vers_lecture(entree["point"], entree["rotation"]), attendu["point"])
                    self.assertProche(geometrie.depuis_lecture(attendu["point"], entree["rotation"]), entree["point"])
                else:
                    self.assertProche(geometrie.boite_vers_lecture(entree["boite"], entree["rotation"]), attendu["boite"])
                    self.assertProche(
                        geometrie.boite_depuis_lecture(attendu["boite"], entree["rotation"]), entree["boite"]
                    )

    def test_reglages_d_une_page(self):
        for cas in self.contrat["reglages"]:
            with self.subTest(cas=cas["nom"]):
                self.assertProche(geometrie.boite_page(cas["entree"]), cas["attendu"]["boite"])
                self.assertProche(geometrie.coupure_page(cas["entree"]), cas["attendu"]["coupure"])

    def test_mise_en_page(self):
        for cas in self.contrat["mise_en_page"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                obtenu = geometrie.mettre_en_page(
                    entree["pages"], entree["ecran"], entree["disposition"], entree["rognage_independant"]
                )
                self.assertProche(obtenu, cas["attendu"])

    def test_dessin(self):
        for cas in self.contrat["dessin"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                placements = geometrie.mettre_en_page(
                    entree["pages"], entree["ecran"], entree["disposition"], entree["rognage_independant"]
                )
                obtenu = geometrie.dessin(
                    entree["ecran_navigation"],
                    placements,
                    entree["ecran"],
                    entree["disposition"],
                    dict(enumerate(entree["coupures"])),
                )
                self.assertProche(obtenu, cas["attendu"])

    def test_point_touche(self):
        for cas in self.contrat["point_touche"]:
            with self.subTest(cas=cas["nom"]):
                entree, attendu = cas["entree"], cas["attendu"]
                pdf, reglages = entree["pdf"], entree["reglages"]
                boite = geometrie.boite_visible(pdf["mediabox"], pdf["cropbox"])
                taille = geometrie.taille_repere(boite, pdf["rotate"])
                page = dict(reglages, taille=list(taille))
                (placement,) = geometrie.mettre_en_page([page], entree["ecran"])
                point = geometrie.ecran_vers_repere(entree["toucher"], placement, reglages["rotation"])
                self.assertProche(point, attendu["repere"])
                self.assertEqual(geometrie.dans_boite(point, placement["boite"]), attendu["dans_boite"])
                self.assertProche(geometrie.repere_vers_pdf(point, boite, pdf["rotate"]), attendu["pdf"])
                # Et dans l'autre sens : le point du repère retombe sous le doigt.
                self.assertProche(
                    geometrie.repere_vers_ecran(attendu["repere"], placement, reglages["rotation"]), entree["toucher"]
                )

    def test_tailles_des_annotations(self):
        for cas in self.contrat["tailles"]:
            with self.subTest(cas=cas["nom"]):
                entree = cas["entree"]
                largeur = entree["taille_page"][0]
                if entree["type"] == "trait":
                    obtenu = geometrie.largeur_trait(entree["epaisseur"], entree["pression"], largeur, entree["echelle"])
                elif entree["type"] == "lien":
                    obtenu = geometrie.rectangle_lien(entree["donnees"], entree["taille_page"], entree["echelle"])
                else:
                    obtenu = geometrie.taille_annotation(entree["taille"], largeur, entree["echelle"])
                self.assertProche(obtenu, cas["attendu"])


class GeometrieProprietesTests(OutilsDeComparaison, SimpleTestCase):
    """Propriétés vraies pour toutes les rotations, au-delà des cas du contrat."""

    def test_matrice_et_page_placee_concordent(self):
        # La matrice envoie chaque coin du repère des annotations là où repere_vers_ecran le met.
        for rotation in geometrie.ROTATIONS:
            page = {"taille": [600, 800], "rotation": rotation, "rognage_auto": [0.1, 0.2, 0.7, 0.9]}
            (placement,) = geometrie.mettre_en_page([page], [1000, 700])
            a, b, c, d, e, f = placement["matrice"]
            for u, v in ((0, 0), (1, 0), (0, 1), (1, 1), (0.3, 0.6)):
                with self.subTest(rotation=rotation, point=(u, v)):
                    x, y = u * 600, v * 800
                    attendu = geometrie.repere_vers_ecran((u, v), placement, rotation)
                    self.assertProche((a * x + c * y + e, b * x + d * y + f), attendu)

    def test_la_boite_affichee_est_bien_le_rognage(self):
        for rotation in geometrie.ROTATIONS:
            page = {"taille": [600, 800], "rotation": rotation, "rognage": [0.2, 0.1, 0.6, 0.5]}
            (placement,) = geometrie.mettre_en_page([page], [900, 900])
            with self.subTest(rotation=rotation):
                coin = geometrie.ecran_vers_repere((placement["x"], placement["y"]), placement, rotation)
                oppose = geometrie.ecran_vers_repere(
                    (placement["x"] + placement["largeur"], placement["y"] + placement["hauteur"]), placement, rotation
                )
                boite = (min(coin[0], oppose[0]), min(coin[1], oppose[1]), max(coin[0], oppose[0]), max(coin[1], oppose[1]))
                self.assertProche(boite, (0.2, 0.1, 0.6, 0.5))
                # La boîte remplit la zone en largeur ou en hauteur, sans en sortir.
                self.assertLessEqual(placement["largeur"], 900 + 1e-9)
                self.assertLessEqual(placement["hauteur"], 900 + 1e-9)
                self.assertTrue(
                    geometrie.egal(placement["largeur"], 900) or geometrie.egal(placement["hauteur"], 900)
                )

    def test_rotations_inverses(self):
        for rotation in geometrie.ROTATIONS:
            for point in ((0.1, 0.7), (0, 1), (0.5, 0.5)):
                with self.subTest(rotation=rotation, point=point):
                    self.assertProche(geometrie.depuis_lecture(geometrie.vers_lecture(point, rotation), rotation), point)
        for rotate in (0, 90, 180, 270):
            for point in ((130, 455), (100, 50), (400, 500)):
                with self.subTest(rotate=rotate, point=point):
                    boite = (100, 50, 400, 500)
                    repere = geometrie.pdf_vers_repere(point, boite, rotate)
                    self.assertProche(geometrie.repere_vers_pdf(repere, boite, rotate), point)

    def test_zone_inconnue(self):
        with self.assertRaises(ValueError):
            geometrie.zone_affichage("trois_pages", (100, 100))

    def test_pages_defilement(self):
        placements = geometrie.mettre_en_page(
            [{"taille": [600, 800], "rognage_auto": [0.1, 0.05, 0.9, 0.95]}], [800, 1000], "defilement"
        )
        self.assertProche(geometrie.pages_defilement(placements), [{"hauteur": 1200, "y0": 0.05, "y1": 0.95}])
