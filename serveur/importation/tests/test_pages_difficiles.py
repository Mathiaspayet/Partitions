"""
Pages que la mesure des portées lisait de travers (architecture §5.6.1, §5.6.6 et §5.6.8) : deux pages sur
une feuille, silences de plusieurs mesures, conducteurs très serrés, percussions sur une seule ligne, clés.
Les images sont dessinées ici ; aucune ne vient d'une vraie partition.
"""
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
import pypdfium2 as pdfium
from django.test import SimpleTestCase, TestCase
from PIL import Image, ImageDraw

from importation import analyse, ocr
from importation.analyse import analyser
from importation.decoupage import proposer

from .test_analyse import HAUTEUR, LARGEUR, ecrire, page_portees, pdf_d_image


def feuille(largeur=LARGEUR, hauteur=HAUTEUR):
    image = Image.new("L", (largeur, hauteur), 255)
    return image, ImageDraw.Draw(image)


def portee(dessin, y, x0=60, x1=1180, lignes=5, interligne=10, trait=1):
    for rang in range(lignes):
        dessin.line([(x0, y + rang * interligne), (x1, y + rang * interligne)], fill=0, width=trait)


def lignes_de(image):
    return [len(p.lignes) for p in analyse.detecter_portees(analyse.binariser(image)).portees]


class PorteesDifficilesTests(SimpleTestCase):
    def test_deux_pages_aux_portees_decalees(self):
        # Les lignes de la page de droite tombent entre celles de la page de gauche.
        image, dessin = feuille(1754, 1240)
        for rang in range(6):
            portee(dessin, 200 + rang * 150, 60, 820)
            portee(dessin, 145 + rang * 150, 940, 1700)
        mesure = analyse.detecter_portees(analyse.binariser(image))
        self.assertEqual([len(p.lignes) for p in mesure.portees], [5] * 12)
        self.assertAlmostEqual(mesure.milieu, 880 / 1754, delta=0.01)
        # La page de gauche d'abord, puis celle de droite, qui commence plus haut.
        self.assertEqual([p.x_debut < 880 for p in mesure.portees], [True] * 6 + [False] * 6)
        self.assertEqual(mesure.systemes, [[i] for i in range(12)])

    def test_un_texte_dans_la_pliure_ne_cache_pas_la_page_double(self):
        image, dessin = feuille(1754, 1240)
        for rang in range(6):
            portee(dessin, 200 + rang * 150, 60, 820)
            portee(dessin, 145 + rang * 150, 940, 1700)
        for y in range(560, 640, 8):  # « Copyright… » écrit de bas en haut : il croise une portée
            dessin.rectangle([850, y, 905, y + 4], fill=0)
        self.assertEqual(lignes_de(image), [5] * 12)

    def test_une_page_en_paysage_reste_une_page(self):
        image, dessin = feuille(1754, 1240)
        for rang in range(6):
            portee(dessin, 200 + rang * 150, 60, 1700)
        mesure = analyse.detecter_portees(analyse.binariser(image))
        self.assertIsNone(mesure.milieu)
        self.assertEqual([len(p.lignes) for p in mesure.portees], [5] * 6)

    def test_une_page_a_gauche_et_rien_a_droite(self):
        image, dessin = feuille(1754, 1240)
        for rang in range(6):
            portee(dessin, 200 + rang * 150, 60, 820)
        mesure = analyse.detecter_portees(analyse.binariser(image))
        self.assertIsNone(mesure.milieu)
        self.assertEqual([len(p.lignes) for p in mesure.portees], [5] * 6)

    def test_silences_de_plusieurs_mesures(self):
        # La grosse barre des silences remplit l'espace entre deux lignes, sur une bonne part de la portée.
        image, dessin = feuille()
        for rang in range(4):
            portee(dessin, 260 + rang * 160, trait=2)
            if rang % 2:
                for x in range(90, 1150, 260):
                    dessin.rectangle([x, 260 + rang * 160 + 11, x + 100, 260 + rang * 160 + 19], fill=0)
        self.assertEqual(lignes_de(image), [5, 5, 5, 5])

    def test_lignes_d_un_texte_en_bas_de_page(self):
        # Trois lignes de texte serrées et courtes ne sont pas une portée.
        image = page_portees(nb_portees=8)
        dessin = ImageDraw.Draw(image)
        for rang in range(3):
            dessin.rectangle([400, 1500 + rang * 18, 800, 1502 + rang * 18], fill=0)
        self.assertEqual(lignes_de(image), [5] * 8)

    def test_tablatures(self):
        image, dessin = feuille()
        for rang in range(6):
            portee(dessin, 260 + rang * 160, lignes=6, interligne=15)
        self.assertEqual(lignes_de(image), [6] * 6)
        image, dessin = feuille()
        for rang in range(6):
            portee(dessin, 260 + rang * 160, lignes=4, interligne=15)
        self.assertEqual(lignes_de(image), [4] * 6)

    def test_conducteur_tres_serre_relu_a_300_ppp(self):
        # Interligne de 9 pixels à 300 ppp : à 150 ppp, les lignes grises se touchent presque.
        fine, dessin = feuille(2 * LARGEUR, 2 * HAUTEUR)
        for rang in range(30):
            y = 200 + rang * 100
            for ligne in range(5):
                dessin.line([(200, y + 9 * ligne), (2350, y + 9 * ligne)], fill=60, width=2)
            for x in range(260, 2300, 45):
                dessin.ellipse([x, y + 6, x + 12, y + 16], fill=0)
                dessin.rectangle([x, y + 18, x + 36, y + 26], fill=0)
        dessin.line([(200, 200), (200, 200 + 29 * 100 + 36)], fill=0, width=4)
        grossiere = fine.reduce(4).resize((LARGEUR, HAUTEUR), Image.Resampling.BILINEAR)
        lues = []

        def image_fine():
            lues.append(1)
            return fine

        _binaire, portees, _rapport = analyse._orientation_par_portees(grossiere, image_fine)
        self.assertEqual(lues, [1])
        self.assertEqual([len(p.lignes) for p in portees.portees], [5] * 30)
        self.assertEqual(len(portees.systemes), 1)
        self.assertAlmostEqual(portees.portees[0].haut, 100, delta=1.5)  # en pixels de l'image à 150 ppp
        # Une page ordinaire n'est pas relue.
        analyse._orientation_par_portees(page_portees(), image_fine)
        self.assertEqual(lues, [1])


class PorteesDUneLigneTests(SimpleTestCase):
    def percussions(self, nb=6, barres=True):
        image, dessin = feuille()
        for rang in range(nb):
            y = 300 + rang * 180
            dessin.line([(80, y), (1180, y)], fill=0, width=2)
            for x in range(200, 1181, 245) if barres else ():
                dessin.line([(x, y - 10), (x, y + 10)], fill=0, width=2)
        return image

    def mesurer(self, image):
        binaire = analyse.binariser(image)
        self.assertEqual(analyse.detecter_portees(binaire).portees, [])
        return analyse.portees_d_une_ligne(binaire)

    def test_cymbales(self):
        portees = self.mesurer(self.percussions())
        self.assertEqual([len(p.lignes) for p in portees.portees], [1] * 6)
        self.assertEqual(portees.systemes, [[i] for i in range(6)])
        self.assertAlmostEqual(portees.interligne, 0.006 * HAUTEUR, delta=0.5)
        self.assertLess(portees.portees[0].haut, 300)
        self.assertGreater(portees.portees[0].bas, 300)

    def test_ce_qui_n_est_pas_de_la_musique(self):
        self.assertIsNone(self.mesurer(self.percussions(barres=False)))  # papier réglé
        self.assertIsNone(self.mesurer(self.percussions(nb=1)))
        tableau, dessin = feuille()
        for y in range(300, 1201, 180):
            dessin.line([(80, y), (1180, y)], fill=0, width=2)
        for x in range(80, 1181, 220):  # les montants relient les lignes
            dessin.line([(x, 300), (x, 1200)], fill=0, width=2)
        self.assertIsNone(self.mesurer(tableau))
        programme, dessin = feuille()
        for y in range(300, 1201, 60):  # « Marche des Volontaires ........ 3 »
            for x in range(100, 900, 14):
                dessin.ellipse([x, y, x + 3, y + 3], fill=0)
        self.assertIsNone(self.mesurer(programme))
        encadre, dessin = feuille()
        for y in (300, 700, 1100):  # une phrase dans un cadre large et bas
            dessin.rectangle([80, y, 1180, y + 34], outline=0, width=2)
        self.assertIsNone(self.mesurer(encadre))

    def test_une_ligne_de_texte_n_est_pas_une_portee(self):
        # Un crédit en gras dans un scan peu fin : ses lettres se touchent, seuls les blancs entre les mots le trahissent.
        image = self.percussions(nb=3)
        dessin = ImageDraw.Draw(image)
        for x in range(250, 1000, 76):
            dessin.rectangle([x, 60, x + 69, 63], fill=0)
            for hampe in range(x, x + 70, 23):
                dessin.line([(hampe, 51), (hampe, 72)], fill=0, width=3)
        self.assertEqual([round(p.lignes[0], -1) for p in self.mesurer(image).portees], [300, 480, 660])

    def test_croches_au_dessus_de_la_ligne(self):
        # Les ligatures de croches sont des traits longs, tout près de la ligne, mais coupés à chaque temps.
        image = self.percussions(nb=8)
        dessin = ImageDraw.Draw(image)
        for rang in range(8):
            for x in range(90, 1170, 80):
                dessin.rectangle([x, 270 + rang * 180, x + 60, 274 + rang * 180], fill=0)
                for hampe in range(x, x + 61, 20):
                    dessin.line([(hampe, 270 + rang * 180), (hampe, 300 + rang * 180)], fill=0, width=2)
        self.assertEqual([len(p.lignes) for p in self.mesurer(image).portees], [1] * 8)

    def test_bongos_sur_deux_lignes(self):
        for ecart in (10, 20):
            image, dessin = feuille()
            for rang in range(5):
                y = 300 + rang * 200
                for ligne in (y, y + ecart):
                    dessin.line([(80, ligne), (1180, ligne)], fill=0, width=2)
                for x in range(200, 1181, 245):
                    dessin.line([(x, y), (x, y + ecart)], fill=0, width=2)
                    dessin.ellipse([x + 60, y + ecart - 5, x + 72, y + ecart + 5], fill=0)
                    dessin.line([(x + 71, y + ecart), (x + 71, y - 30)], fill=0, width=2)
            portees = self.mesurer(image)
            self.assertEqual([len(p.lignes) for p in portees.portees], [2] * 5)
            self.assertAlmostEqual(portees.interligne, ecart, delta=1)

    def test_longs_silences(self):
        # Une seule ligne, couverte de barres de silence épaisses : trop peu pour une portée sûre, assez pour
        # que la page soit gardée et signalée.
        image, dessin = feuille()
        dessin.line([(80, 300), (1180, 300)], fill=0, width=2)
        for x in range(180, 1181, 200):
            dessin.line([(x, 290), (x, 310)], fill=0, width=2)
        for x in (220, 620):
            dessin.rectangle([x, 296, x + 120, 304], fill=0)
        self.assertIsNone(self.mesurer(image))
        self.assertTrue(analyse.traces_de_musique(analyse.binariser(image)))
        trait, dessin = feuille()
        dessin.line([(80, 300), (1180, 300)], fill=0, width=2)  # un simple filet sous un titre
        self.assertFalse(analyse.traces_de_musique(analyse.binariser(trait)))


class RienNeDisparaitTests(TestCase):
    """D'un PDF à la proposition : une page de musique n'est jamais laissée de côté sans le dire."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def proposer(self, *pages):
        """pages : fonctions qui dessinent une page A4 (toile reportlab, largeur, hauteur)."""
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        chemin = Path(self.dossier.name) / "lot.pdf"
        toile = canvas.Canvas(str(chemin), pagesize=A4)
        for dessiner in pages:
            dessiner(toile, *A4)
            toile.showPage()
        toile.save()
        lu = analyser(chemin)
        return lu["pages"], proposer(lu, "lot.pdf")["segments"]

    @staticmethod
    def entete(toile, largeur, hauteur, instrument):
        toile.setFont("Helvetica-Bold", 20)
        toile.drawCentredString(largeur / 2, hauteur - 60, "Le Moulin gris")
        toile.setFont("Helvetica", 11)
        toile.drawString(40, hauteur - 60, instrument)

    def partie(self, instrument):
        def dessiner(toile, largeur, hauteur):
            self.entete(toile, largeur, hauteur, instrument)
            for rang in range(8):
                for ligne in range(5):
                    y = hauteur - 130 - rang * 75 - ligne * 5
                    toile.line(40, y, largeur - 40, y)
        return dessiner

    def test_percussion_en_croches_entre_deux_parties(self):
        def percussion(toile, largeur, hauteur):
            self.entete(toile, largeur, hauteur, "Tambourin")
            for rang in range(9):
                y = hauteur - 130 - rang * 70
                toile.line(40, y, largeur - 40, y)
                for mesure in range(1, 5):
                    toile.line(40 + mesure * 128.8, y - 5, 40 + mesure * 128.8, y + 5)
                for temps in range(12):  # quatre croches par temps, liées par une barre épaisse
                    x = 48 + temps * 43
                    toile.rect(x, y + 13, 30, 2, stroke=0, fill=1)
                    for note in range(4):
                        toile.line(x + note * 10, y, x + note * 10, y + 13)
                        toile.circle(x + note * 10 - 2, y, 2, stroke=0, fill=1)

        pages, segments = self.proposer(self.partie("Flûte 1"), percussion, self.partie("Tuba"))
        self.assertEqual([p["type"] for p in pages], ["partie"] * 3)
        self.assertEqual([(s["debut"], s["fin"], s["instrument"]) for s in segments], [(0, 0, "Flûte"), (1, 1, "Tambourin"), (2, 2, "Tuba")])
        self.assertLess(segments[1]["confiance"], 0.9)

    def test_une_grille_aux_mesures_tracees_reste_une_grille(self):
        def grille(toile, largeur, hauteur):
            self.entete(toile, largeur, hauteur, "")
            for rang, accords in enumerate(("Am7 D7 Gmaj7 C", "F#m7 B7 Em E7", "Am7 D7 G6 G6", "C Cm Bm7 E7") * 2):
                y = hauteur - 150 - rang * 60
                toile.line(60, y - 14, largeur - 60, y - 14)
                for case, accord in enumerate(accords.split()):
                    toile.setFont("Helvetica-Bold", 16)
                    toile.drawString(75 + case * 118, y, accord)
                    toile.line(60 + case * 118, y - 12, 60 + case * 118, y + 14)

        pages, segments = self.proposer(grille)
        self.assertEqual(pages[0]["type"], "grille")
        self.assertEqual([(s["debut"], s["fin"], s["type"]) for s in segments], [(0, 0, "grille")])


class ClesTests(SimpleTestCase):
    def page(self, cle):
        image, dessin = feuille()
        for rang in range(8):
            y = 260 + rang * 170
            portee(dessin, y)
            if cle == "sol":
                dessin.ellipse([66, y - 14, 88, y + 54], outline=0, width=4)
                dessin.ellipse([70, y + 42, 84, y + 56], fill=0)
            else:
                dessin.ellipse([66, y + 2, 82, y + 24], outline=0, width=3)
            for x in range(700, 1170, 24):  # beaucoup de notes au bout des lignes
                dessin.ellipse([x, y + 12, x + 13, y + 22], fill=0)
                if cle == "fa":
                    dessin.line([(x + 12, y + 16), (x + 12, y - 14)], fill=0, width=2)
        return image

    def parts(self, image):
        binaire = analyse.binariser(image)
        portees = analyse.detecter_portees(binaire)
        return analyse.part_cle_de_sol(binaire, portees), analyse.part_cle_de_sol(binaire, portees, retournee=True)

    def test_part_des_cles_de_sol(self):
        droite, envers = self.parts(self.page("sol"))
        self.assertEqual((droite, envers), (1.0, 0.0))
        droite, envers = self.parts(self.page("sol").rotate(180))
        self.assertEqual((droite, envers), (0.0, 1.0))
        # Clé de fa : rien ne descend sous la portée (à droite, des hampes montent au-dessus).
        self.assertEqual(self.parts(self.page("fa"))[0], 0.0)
        self.assertIsNone(self.parts(page_portees(nb_portees=2))[0])  # trop peu de portées pour conclure

    def test_un_8_sous_une_cle_de_fa(self):
        # Contrebasse, guitare basse : un petit « 8 » sous la clé de fa, et souvent la barre d'un système. L'encre
        # y pèse autant que le bas d'une clé de sol, mais rien ne la relie à la portée.
        image, dessin = feuille()
        for rang in range(8):
            y = 260 + rang * 170
            portee(dessin, y)
            dessin.ellipse([66, y + 2, 82, y + 24], outline=0, width=3)
            dessin.ellipse([68, y + 44, 80, y + 50], fill=0)
            dessin.ellipse([67, y + 49, 81, y + 57], fill=0)
        for rang in range(0, 8, 2):
            dessin.line([(61, 260 + rang * 170), (61, 470 + rang * 170)], fill=0, width=3)
        self.assertEqual(self.parts(image), (0.0, 0.0))
        self.assertEqual(self.parts(image.rotate(180)), (0.0, 0.0))


class SensDifficileTests(TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def lire(self, image, lettres_lisibles):
        """Analyse d'un scan dont l'en-tête se lit à l'endroit seulement, ou pas du tout."""

        def lire_images(images, colonne=False):
            # Chaque bande est reconnue à une marque : l'en-tête d'une page à l'endroit commence par des lettres.
            resultat = []
            for bande in images:
                debut = np.asarray(bande)[:, : bande.width // 4] < 128
                lisible = lettres_lisibles and bande.height > 200 and debut.sum() > 1500
                mots = [{"texte": m, "confiance": 0.95, "boite": [20 + 260 * r, 20, 240 + 260 * r, 60]}
                        for r, m in enumerate(("Trombone", "Marche", "nuptiale"))] if lisible else []
                resultat.append([{"boite": [20, 20, 760, 60], "confiance": 0.95, "mots": mots}] if mots else [])
            return resultat

        chemin = ecrire(self.dossier.name, "scan.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=True), \
                mock.patch.object(ocr, "orientation", return_value=None), \
                mock.patch.object(ocr, "lire_images", side_effect=lire_images):
            return analyser(chemin)["pages"][0]

    def page_en_cle_de_fa(self):
        image = ClesTests().page("fa")
        for x in range(80, 220, 24):
            ImageDraw.Draw(image).rectangle([x, 90, x + 14, 114], fill=0)
        return image

    def test_une_page_en_cle_de_fa_a_l_endroit_n_est_pas_retournee(self):
        image = self.page_en_cle_de_fa()
        binaire = analyse.binariser(image)
        self.assertLess(analyse.rapport_cles(binaire, analyse.detecter_portees(binaire)), 0.8)
        self.assertEqual(self.lire(image, True)["rotation"], 0)

    def test_sans_en_tete_lisible_l_encre_des_cles_decide(self):
        page = self.lire(self.page_en_cle_de_fa(), False)
        self.assertEqual(page["rotation"], 180)
        self.assertLess(page["rotation_confiance"], 0.5)

    def test_une_page_en_cle_de_sol_ne_se_lit_pas_dans_les_deux_sens(self):
        image = ClesTests().page("sol")
        for rang in range(8):  # autant d'encre à droite qu'à gauche
            ImageDraw.Draw(image).ellipse([1145, 262 + rang * 170, 1175, 298 + rang * 170], fill=0)
        binaire = analyse.binariser(image)
        self.assertLess(analyse.rapport_cles(binaire, analyse.detecter_portees(binaire)), 1.25)
        page = self.lire(image, False)
        self.assertEqual(page["rotation"], 0)
        self.assertGreater(page["rotation_confiance"], 0.9)

    def page_de_notes(self, cle="fa", nb=8):
        """Une page de suite, sans en-tête : une clé et une armure à gauche, des notes toujours différentes ensuite."""
        image, dessin = feuille()
        hasard = np.random.default_rng(5)
        for rang in range(nb):
            y = 160 + rang * 190
            portee(dessin, y)
            if cle:
                dessin.ellipse([66, y + 2, 82, y + 24], outline=0, width=3)
                dessin.line([(94, y + 6), (94, y + 26)], fill=0, width=2)
            for x in range(130, 1160, 26):
                h = y + int(hasard.integers(-10, 45))
                dessin.ellipse([x, h, x + 13, h + 10], fill=0)
                dessin.line([(x + 12, h + 5), (x + 12, h - 28)], fill=0, width=2)
        return image

    def debris(self, images, colonne=False):
        """Ce que l'OCR croit lire dans des notes : des mots plausibles, sans netteté, plus nombreux à l'envers."""
        return [[{"boite": [0, 0, 400, 40], "confiance": 0.6, "mots": [
            {"texte": m, "confiance": 0.6, "boite": [100 * r, 0, 100 * r + 90, 40]}
            for r, m in enumerate(("RAMOL", "PENTE", "OSER", "MIROUL"))]}] for _bande in images]

    def test_les_signes_repetes_au_debut_des_lignes_disent_le_sens(self):
        for rotation in (0, 180):
            image = self.page_de_notes().rotate(rotation)
            binaire = analyse.binariser(image)
            cote, ecart = analyse.sens_des_debuts(binaire, analyse.detecter_portees(binaire))
            self.assertEqual(cote, 1 if rotation == 0 else -1)
            self.assertGreater(ecart, analyse.ECART_SENS)
            page = self.lire(image, False)
            self.assertEqual(page["rotation"], rotation)
            self.assertGreaterEqual(page["rotation_confiance"], 0.7)

    def test_rien_ne_se_repete(self):
        for image in (self.page_de_notes(cle=None), self.page_de_notes(nb=2)):
            binaire = analyse.binariser(image)
            self.assertLess(analyse.sens_des_debuts(binaire, analyse.detecter_portees(binaire))[1], analyse.ECART_SENS)

    def test_page_de_percussion_a_l_envers(self):
        # Une seule ligne, sans clé : l'encre n'indique rien. L'en-tête dit le sens de la première page ; la suivante,
        # où ne se lisent que des débris, garde celui de la page d'avant.
        image = PorteesDUneLigneTests().percussions()
        dessin = ImageDraw.Draw(image)
        for rang in range(6):
            dessin.ellipse([1100, 292 + rang * 180, 1116, 308 + rang * 180], fill=0)
        chemin = ecrire(self.dossier.name, "scan.pdf", pdf_d_image(image.rotate(180)))
        precedente = analyse._Page(index=0, resultat={}, rotation=180)
        with mock.patch.object(ocr, "tesseract_disponible", return_value=True), \
                mock.patch.object(ocr, "lire_images", side_effect=self.debris):
            etat = analyse._premiere_passe(pdfium.PdfDocument(chemin), 0, 180)[0]
            self.assertTrue(etat.indecis)
            self.assertIsNone(etat.sens_mesure)
            etat.precedente = precedente
            analyse._lire_demandes([etat])
        self.assertEqual((etat.rotation, etat.resultat["rotation_confiance"]), (180, 0.5))

    def test_en_tete_blanc_dans_les_deux_sens(self):
        etat = analyse._Page(index=1, resultat={"portees": None, "rotation": 0}, rotations_possibles=(0, 180), indecis=True)
        etat.precedente = analyse._Page(index=0, resultat={}, rotation=180)
        analyse._lire_demandes([etat])
        self.assertEqual((etat.rotation, etat.resultat["rotation_confiance"]), (180, 0.5))

    def test_des_cles_de_sol_a_l_envers(self):
        self.assertEqual(self.lire(ClesTests().page("sol").rotate(180), False)["rotation"], 180)

    def test_le_retrait_du_premier_systeme_survit_au_retournement(self):
        image, dessin = feuille()
        for rang in range(6):  # à l'envers : le premier système, en retrait, est en bas et finit plus tôt à droite
            portee(dessin, 250 + rang * 170, 60, 1080 if rang == 5 else 1180)
        chemin = ecrire(self.dossier.name, "retrait.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=True), \
                mock.patch.object(ocr, "lire_images", return_value=None):
            etat = analyse._premiere_passe(pdfium.PdfDocument(chemin), 0, None)[0]
        self.assertAlmostEqual(etat.retraits[0], etat.retraits[1], delta=0.005)
        analyse._retourner(etat, 180)
        self.assertAlmostEqual(etat.retraits[0], 1 - 1080 / 1240, delta=0.005)
        self.assertAlmostEqual(etat.retraits[1], 1 - 1180 / 1240, delta=0.005)
        self.assertAlmostEqual(etat.resultat["portees"]["retrait_premier_systeme"], 1 - 1080 / 1240, delta=0.005)

    def test_sens_du_texte(self):
        def caracteres(texte, pas):
            return [(c, False, [0.5 + pas * r, 0.1, 0.505 + pas * r, 0.12], 12.0, False) for r, c in enumerate(texte)]

        phrase = "Marche des Volontaires pour trompette"
        self.assertEqual(analyse.sens_du_texte(caracteres(phrase, 0.01)), 0)
        self.assertEqual(analyse.sens_du_texte(caracteres(phrase, -0.01)), 180)
        self.assertIsNone(analyse.sens_du_texte(caracteres("abc", 0.01)))
        self.assertIsNone(analyse.sens_du_texte(caracteres("xqz wkjh vbnm zzrt pqsd fghj klmw xcvb", 0.01)))


class FeuilleDoubleTests(TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def test_les_zones_de_chaque_page(self):
        # À droite, la musique commence plus haut que l'étiquette de la page de gauche n'est écrite.
        mesures = {"haut": 0.25, "bas": 0.9, "interligne": 0.006, "marge": None,
                   "droite": {"haut": 0.08, "bas": 0.93, "interligne": 0.006}}
        etat = analyse._Page(index=0, resultat={"portees": {
            "y_premiere": 0.25, "y_derniere": 0.93, "cle_de_sol": None, "lignes_par_portee": [5, 5]}}, retraits_retournes=(0.1, 0.05),
                             mesures=mesures, moities=0.48)
        analyse._ranger_les_zones(etat)

        def bloc(x, y):
            return analyse.Ligne(texte="Trompette", boite=[x, y, x + 0.1, y + 0.02], hauteur=0.02,
                                 confiance=0.9, source="ocr")

        self.assertEqual(analyse._zone_de(etat, bloc(0.05, 0.12)), "entete")
        self.assertNotEqual(analyse._zone_de(etat, bloc(0.6, 0.12)), "entete")
        self.assertEqual(analyse._zone_de(etat, bloc(0.6, 0.03)), "entete")
        bandes = {(nom, x0, x1): (round(y0, 3), round(y1, 3))
                  for nom, (y0, y1, x0, x1) in analyse._zones_a_lire(etat, False)}
        self.assertEqual(bandes[("entete", 0.0, 0.48)], (0.0, 0.247))
        self.assertEqual(bandes[("entete", 0.48, 1.0)], (0.0, 0.077))
        # Retournée, la page de droite passe à gauche.
        analyse._retourner(etat, 180)
        self.assertAlmostEqual(etat.moities, 0.52)
        self.assertAlmostEqual(etat.mesures["haut"], 0.07)
        self.assertAlmostEqual(etat.mesures["droite"]["haut"], 0.1)

    def test_analyse_d_une_feuille_double(self):
        image, dessin = feuille(1754, 1240)
        for rang in range(6):
            portee(dessin, 250 + rang * 150, 60, 820)
            portee(dessin, 95 + rang * 150, 940, 1700)
        chemin = ecrire(self.dossier.name, "double.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            page = analyser(chemin)["pages"][0]
        self.assertTrue(page["page_double"])
        self.assertEqual(page["type"], "partie")
        self.assertEqual(page["portees"]["lignes_par_portee"], [5] * 12)
        self.assertAlmostEqual(page["portees"]["y_premiere"], 250 / 1240, delta=0.01)


class TypesDePageTests(TestCase):
    """§5.6.6 : une partie d'instrument n'est ni une tablature, ni une « lead sheet »."""

    def type_de(self, lignes, *, systemes=None, interlignes=None, textes=(), ocr=None):
        """lignes : nombre de lignes de chaque portée ; textes : [(texte, ordonnée du bas)], lus par OCR avec la confiance ocr."""
        portees = []
        for rang, nombre in enumerate(lignes):
            y, i = 300 + rang * 150, (interlignes or {}).get(nombre, 10)
            portees.append(analyse.Portee(lignes=[y + k * i for k in range(nombre)], x_debut=60, x_fin=1180))
        mesure = analyse.Portees(portees=portees, systemes=systemes or [[r] for r in range(len(lignes))],
                                 largeur=LARGEUR, hauteur=HAUTEUR)
        etat = analyse._Page(index=0, portees=mesure, resultat={"accords": 0.0, "source_texte": "pdf", "portees": {
            "lignes_par_portee": lignes, "portees_par_systeme": max(len(s) for s in mesure.systemes),
            "y_premiere": 300 / HAUTEUR}})
        etat.lignes = [analyse.Ligne(texte=texte, boite=[0.1, bas - 0.01, 0.9, bas], hauteur=0.01, confiance=ocr or 1.0,
                                     source="ocr" if ocr else "pdf") for texte, bas in textes]
        accords = [l for l in etat.lignes if analyse.est_ligne_accords(l.texte)]
        return analyse._type_de_page(etat, etat.lignes, accords)

    def test_tablatures(self):
        self.assertEqual(self.type_de([6] * 8, interlignes={6: 15}), "tablature")
        self.assertEqual(self.type_de([4] * 8, interlignes={4: 15}), "tablature")
        self.assertEqual(self.type_de([5, 6] * 4, systemes=[[0, 1], [2, 3], [4, 5], [6, 7]], interlignes={6: 15}), "tablature")
        self.assertEqual(self.type_de([5] * 4, textes=[("TAB", 0.3)]), "tablature")
        self.assertEqual(self.type_de([5] * 4, textes=[("Tabarin", 0.05)]), "partie")

    def test_lignes_mal_comptees(self):
        # Une ligne de trop (barre de silences, crochet) ou de moins, avec le même interligne que les autres portées.
        self.assertEqual(self.type_de([5, 5, 4, 4, 4, 4, 4, 5]), "partie")
        self.assertEqual(self.type_de([6, 6, 6, 5, 5]), "partie")
        self.assertEqual(self.type_de([5, 5, 6, 6], interlignes={6: 15}), "partie")  # la moitié n'est pas une majorité

    def test_reperes_de_repetition(self):
        for texte in ("A B C", "D E Presto", "A A", "B C D E", "C D E F G A B"):
            self.assertEqual(self.type_de([5] * 6, textes=[(texte, 0.165)]), "partie", texte)
        self.assertEqual(self.type_de([5] * 6, textes=[("A B", 0.165), ("C D", 0.25)]), "partie")

    def test_accords(self):
        for texte in ("C F G C", "Am F C G", "Sol Do Ré Sol", "G C/E D7"):
            self.assertEqual(self.type_de([5] * 6, textes=[(texte, 0.165)]), "lead_sheet", texte)
        self.assertEqual(self.type_de([5] * 6, textes=[("C F", 0.165), ("G C", 0.25)]), "lead_sheet")

    def test_des_accords_un_par_un_sur_des_filets(self):
        # Une grille scannée : chaque accord est lu seul, sur un rang coupé de petites barres.
        accords = [(a, 0.1 + 0.02 * i) for i, a in enumerate(("Am7", "D7", "Gmaj7", "C"))]
        self.assertEqual(self.type_de([1] * 6, textes=accords, ocr=0.9), "grille")
        self.assertEqual(self.type_de([1] * 6, textes=[("Triangle", 0.1), ("A", 0.2), ("B", 0.3), ("C", 0.4)], ocr=0.9), "partie")

    def test_un_seul_accord_repete(self):
        # Un repère de répétition ne sert qu'une fois ; le même accord, à chaque mesure ou presque.
        for texte in ("A A A A", "A A A D D E", "Sol Sol Sol"):
            self.assertEqual(self.type_de([5] * 6, textes=[(texte, 0.165)]), "lead_sheet", texte)

    def test_accords_lus_dans_des_notes(self):
        self.assertEqual(self.type_de([5] * 6, textes=[("B D B", 0.165)], ocr=0.9), "lead_sheet")
        self.assertEqual(self.type_de([5] * 6, textes=[("B D B", 0.165)], ocr=0.5), "partie")
