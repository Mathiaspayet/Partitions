"""
Tests de l'analyse des pages (architecture §5.1 et §5.6).

Les images de test sont dessinées ici (portées, clés, en-têtes) : ces tests ne dépendent ni de
Tesseract ni du jeu d'essai, sauf ceux qui le disent (ils sautent hors CI s'il manque, et échouent
en CI).
"""
import hashlib
import io
import math
import subprocess
from pathlib import Path
from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase
from PIL import Image, ImageDraw

from importation import analyse, ocr
from importation.analyse import AnalyseImpossible, analyser
from importation.credits import lire_credit

from .outils_recette import exiger_jeu_essai, exiger_tesseract

LARGEUR, HAUTEUR = 1240, 1754  # A4 à 150 ppp


def page_portees(nb_portees=6, interligne=10, haut=260, ecart=120, x0=60, x1=1180, cle=True, retrait=0):
    """Image « L » d'une page de partition : portées de 5 lignes, avec une « clé » (tache) à gauche."""
    image = Image.new("L", (LARGEUR, HAUTEUR), 255)
    dessin = ImageDraw.Draw(image)
    for rang in range(nb_portees):
        y = haut + rang * ecart
        debut = x0 + (retrait if rang == 0 else 0)
        for ligne in range(5):
            dessin.line([(debut, y + ligne * interligne), (x1, y + ligne * interligne)], fill=0, width=1)
        if cle:
            # Clé et armure : beaucoup d'encre au début de la portée, qui déborde en haut et en bas.
            dessin.ellipse([debut + 4, y - 12, debut + 26, y + 4 * interligne + 14], outline=0, width=4)
            dessin.rectangle([debut + 30, y + 5, debut + 38, y + 25], fill=0)
        # Barre de fin.
        dessin.line([(x1, y), (x1, y + 4 * interligne)], fill=0, width=2)
        # Quelques notes.
        for k in range(8):
            x = debut + 120 + k * 120
            dessin.ellipse([x, y + 12, x + 12, y + 20], fill=0)
    return image


def pdf_d_image(image, ppp=150):
    """PDF d'une page faite de cette image (comme un scan)."""
    import img2pdf

    tampon = io.BytesIO()
    image.convert("L").save(tampon, "PNG", dpi=(ppp, ppp))
    return img2pdf.convert(tampon.getvalue(), layout_fun=img2pdf.get_fixed_dpi_layout_fun((ppp, ppp)))


def pdf_partition_vectorielle(etiquette="Trompette 1 en Sib", titre="Marche des Volontaires",
                              compositeur="Louis Ganne", nb_pages=1):
    """PDF vectoriel (reportlab) : en-tête texte et portées tracées."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    toile = canvas.Canvas(tampon, pagesize=A4)
    largeur, hauteur = A4
    for numero in range(nb_pages):
        if numero == 0:
            toile.setFont("Times-Roman", 11)
            toile.drawString(40, hauteur - 40, etiquette)
            toile.setFont("Times-Bold", 20)
            toile.drawCentredString(largeur / 2, hauteur - 60, titre)
            toile.setFont("Times-Roman", 11)
            toile.drawRightString(largeur - 40, hauteur - 80, compositeur)
            haut = hauteur - 130
        else:
            toile.setFont("Times-Roman", 10)
            toile.drawString(40, hauteur - 30, etiquette)
            toile.drawRightString(largeur - 40, hauteur - 30, str(numero + 1))
            haut = hauteur - 70
        for rang in range(8):
            y = haut - rang * 85
            debut = 70 if (rang == 0 and numero == 0) else 30
            for ligne in range(5):
                toile.line(debut, y - ligne * 5, largeur - 30, y - ligne * 5)
            toile.ellipse(debut + 2, y - 26, debut + 14, y + 6, fill=1)
            toile.rect(debut + 16, y - 15, 4, 10, fill=1)
            toile.line(largeur - 30, y, largeur - 30, y - 20)
        toile.showPage()
    toile.save()
    return tampon.getvalue()


def ecrire(dossier, nom, octets):
    chemin = Path(dossier) / nom
    chemin.write_bytes(octets)
    return chemin


class OutilsImageTests(SimpleTestCase):
    def test_otsu_et_binarisation(self):
        image = Image.new("L", (100, 100), 230)
        ImageDraw.Draw(image).rectangle([10, 10, 40, 40], fill=20)
        binaire = analyse.binariser(image)
        self.assertEqual(binaire.sum(), 31 * 31)
        self.assertIsNone(analyse.seuil_otsu(np.full((50, 50), 200, dtype=np.uint8)))
        self.assertFalse(analyse.binariser(Image.new("L", (50, 50), 255)).any())

    def test_binarisation_garde_les_traits_pales(self):
        # Une ligne grise (scan flou) reste de l'encre ; le grain du papier non.
        rng = np.random.default_rng(1)
        tableau = np.clip(rng.normal(230, 7, (200, 400)), 0, 255).astype(np.uint8)
        tableau[50:52, 20:380] = 140
        tableau[120:160, 100:130] = 20
        binaire = analyse.binariser(Image.fromarray(tableau))
        self.assertTrue(binaire[50, 20:380].mean() > 0.95)
        self.assertLess(binaire[0:40].mean(), 0.001)

    def test_detection_des_portees(self):
        portees = analyse.detecter_portees(analyse.binariser(page_portees()))
        self.assertEqual(len(portees.portees), 6)
        self.assertTrue(all(len(p.lignes) == 5 for p in portees.portees))
        self.assertAlmostEqual(portees.interligne, 10, delta=0.6)
        self.assertEqual(len(portees.systemes), 6)
        self.assertAlmostEqual(portees.portees[0].x_debut, 60, delta=3)
        self.assertAlmostEqual(portees.portees[0].x_fin, 1181, delta=3)

    def test_une_ligure_collee_a_la_portee_ne_la_fait_pas_perdre(self):
        image = page_portees(nb_portees=2)
        ImageDraw.Draw(image).rectangle([300, 260 + 4 * 10 + 8, 700, 260 + 4 * 10 + 10], fill=0)
        portees = analyse.detecter_portees(analyse.binariser(image))
        self.assertEqual(len(portees.portees), 2)
        self.assertEqual([len(p.lignes) for p in portees.portees], [5, 5])

    def test_systemes_relies_par_une_accolade(self):
        image = page_portees(nb_portees=4, ecart=70)
        dessin = ImageDraw.Draw(image)
        # Deux systèmes de deux portées : trait vertical à gauche de chaque paire.
        for haut in (260, 400):
            dessin.line([(60, haut), (60, haut + 70 + 40)], fill=0, width=2)
        portees = analyse.detecter_portees(analyse.binariser(image))
        self.assertEqual([len(s) for s in portees.systemes], [2, 2])

    def test_inclinaison(self):
        image = page_portees()
        penchee = image.rotate(1.5, resample=Image.Resampling.BILINEAR, fillcolor=255)
        angle = analyse.inclinaison(analyse.binariser(penchee))
        self.assertAlmostEqual(angle, 1.5, delta=0.1)
        self.assertAlmostEqual(analyse.inclinaison(analyse.binariser(image)), 0.0, delta=0.06)

    def test_sens_de_la_page_par_les_cles(self):
        image = page_portees()
        binaire = analyse.binariser(image)
        self.assertGreater(analyse.rapport_cles(binaire, analyse.detecter_portees(binaire)), 1.25)
        retournee = analyse.binariser(image.rotate(180))
        self.assertLess(analyse.rapport_cles(retournee, analyse.detecter_portees(retournee)), 0.8)

    def test_page_de_cote(self):
        image = page_portees()
        self.assertFalse(analyse.page_de_cote(analyse.binariser(image)))
        self.assertTrue(analyse.page_de_cote(analyse.binariser(image.rotate(90, expand=True))))

    def test_bords_noirs_du_scanner(self):
        image = page_portees()
        ImageDraw.Draw(image).rectangle([0, 0, 25, HAUTEUR], fill=15)
        binaire = analyse.binariser(image)
        gauche, droite, haut, bas = analyse.bords_noirs(binaire)
        self.assertGreater(gauche, 0.02)
        self.assertEqual((droite, haut, bas), (0.0, 0.0, 0.0))
        self.assertFalse(analyse.retirer_bords(binaire)[:, :20].any())
        blanchie = analyse.blanchir_bords(image, (gauche, droite, haut, bas))
        self.assertEqual(blanchie.getpixel((5, 500)), 255)
        self.assertEqual(image.getpixel((5, 500)), 15)  # l'image d'origine n'est pas modifiée

    def test_rognage_automatique(self):
        image = page_portees()
        dessin = ImageDraw.Draw(image)
        dessin.rectangle([0, 0, 15, HAUTEUR], fill=0)  # bord noir collé au bord : ignoré
        for y in (300, 900, 1500):  # perforations de classeur (6 mm) près du bord gauche
            dessin.ellipse([30, y, 30 + 35, y + 35], fill=0)
        rognage = analyse.rognage_auto(analyse.binariser(image))
        self.assertIsNotNone(rognage)
        x0, y0, x1, y1 = rognage
        self.assertAlmostEqual(x0, 60 / LARGEUR - 0.02, delta=0.01)
        self.assertAlmostEqual(y0, (260 - 12) / HAUTEUR - 0.02, delta=0.01)
        self.assertAlmostEqual(x1, min(1.0, 1182 / LARGEUR + 0.02), delta=0.01)
        # Page presque pleine : pas de rognage ; page presque vide : pas de rognage non plus.
        pleine = Image.new("L", (400, 600), 255)
        ImageDraw.Draw(pleine).rectangle([3, 3, 396, 596], outline=0, width=2)
        self.assertIsNone(analyse.rognage_auto(analyse.binariser(pleine)))
        petite = Image.new("L", (400, 600), 255)
        ImageDraw.Draw(petite).rectangle([100, 100, 150, 130], fill=0)
        self.assertIsNone(analyse.rognage_auto(analyse.binariser(petite)))

    def test_coupure_entre_deux_systemes(self):
        image = page_portees(nb_portees=6, ecart=200, haut=200)
        binaire = analyse.binariser(image)
        coupure = analyse.coupure(binaire, analyse.detecter_portees(binaire))
        # Portées à 200, 400… 1200 px (40 px de haut) : la bande blanche la plus proche du milieu de la
        # page est celle entre la 4e portée (840 px) et la 5e (1000 px).
        self.assertAlmostEqual(coupure, ((200 + 3 * 200 + 40) + (200 + 4 * 200)) / 2 / HAUTEUR, delta=0.01)

    def test_page_double(self):
        image = Image.new("L", (1754, 1240), 255)
        dessin = ImageDraw.Draw(image)
        for rang in range(5):
            y = 200 + rang * 150
            for ligne in range(5):
                dessin.line([(60, y + 10 * ligne), (820, y + 10 * ligne)], fill=0)
                dessin.line([(940, y + 10 * ligne), (1700, y + 10 * ligne)], fill=0)
        binaire = analyse.binariser(image)
        self.assertAlmostEqual(analyse.detecter_portees(binaire).milieu, 880 / 1754, delta=0.01)
        self.assertIsNone(analyse.detecter_portees(analyse.binariser(page_portees())).milieu)

    def test_hachage_perceptuel(self):
        image = page_portees()
        meme = analyse.hachage_perceptuel(image)
        self.assertEqual(len(meme), 16)
        self.assertEqual(analyse.distance_hachages(meme, analyse.hachage_perceptuel(image.copy())), 0)
        autre = analyse.hachage_perceptuel(page_portees(nb_portees=2, haut=900))
        self.assertGreater(analyse.distance_hachages(meme, autre), 5)
        self.assertEqual(analyse.distance_hachages(None, meme), 64)

    def test_reperes_aller_retour(self):
        for rotation in (0, 90, 180, 270):
            u, v = analyse.vers_lecture(0.2, 0.7, rotation)
            self.assertEqual(tuple(round(c, 6) for c in analyse.depuis_lecture(u, v, rotation)), (0.2, 0.7))
        self.assertEqual(analyse.vers_lecture(0.1, 0.2, 180), (0.9, 0.8))
        self.assertEqual(analyse.boite_depuis_lecture([0.0, 0.0, 0.5, 0.1], 180), [0.5, 0.9, 1.0, 1.0])

    def test_effacer_cadres(self):
        bande = Image.new("L", (600, 120), 255)
        dessin = ImageDraw.Draw(bande)
        dessin.rectangle([10, 10, 300, 100], outline=0, width=3)  # cadre autour d'une étiquette
        dessin.rectangle([40, 40, 60, 70], fill=0)  # une « lettre »
        nettoyee = np.asarray(analyse.effacer_cadres(bande))
        self.assertEqual(nettoyee[10, 150], 255)  # le cadre a disparu
        self.assertEqual(nettoyee[50, 50], 0)  # la lettre est restée

    def test_cadre_colle_aux_lettres(self):
        # Scan flou : les lettres touchent le cadre, qui n'est plus une composante à part.
        bande = Image.new("L", (600, 160), 255)
        dessin = ImageDraw.Draw(bande)
        dessin.rectangle([20, 20, 420, 120], outline=0, width=4)
        for x in range(40, 380, 40):
            dessin.rectangle([x, 22, x + 20, 90], fill=0)  # « lettres » collées au bord haut
        nettoyee = np.asarray(analyse.effacer_cadres(bande))
        self.assertEqual(nettoyee[21, 30], 255)  # bord haut effacé
        self.assertEqual(nettoyee[118, 200], 255)  # bord bas effacé
        self.assertEqual(nettoyee[70, 21], 255)  # côté gauche effacé
        self.assertEqual(nettoyee[70, 419], 255)  # côté droit effacé
        self.assertEqual(nettoyee[60, 50], 0)  # les lettres restent
        # Rien à effacer : la même image revient.
        vide = Image.new("L", (300, 80), 255)
        ImageDraw.Draw(vide).rectangle([10, 10, 40, 60], fill=0)
        self.assertFalse(analyse.traits_de_cadres(np.asarray(vide) < 128).any())

    def test_double_barre_de_fin_ne_decide_pas_du_sens(self):
        # Portée seule (dernière page d'une partie) : petite clé de fa à gauche, grosse double barre
        # de fin à droite. La barre ne compte pas : la page reste dans le bon sens.
        image = page_portees(nb_portees=1, cle=False)
        dessin = ImageDraw.Draw(image)
        y = 260
        dessin.ellipse([66, y + 2, 80, y + 16], fill=0)  # clé de fa (petite)
        dessin.ellipse([84, y + 4, 88, y + 8], fill=0)
        dessin.ellipse([84, y + 12, 88, y + 16], fill=0)
        dessin.rectangle([1166, y, 1168, y + 40], fill=0)  # double barre : trait fin…
        dessin.rectangle([1172, y, 1181, y + 40], fill=0)  # … et trait épais
        binaire = analyse.binariser(image)
        portees = analyse.detecter_portees(binaire)
        barres = analyse.colonnes_barres(binaire, portees.portees[0])
        self.assertTrue(barres[1175])
        self.assertFalse(barres[75])  # la clé dépasse de la portée : pas une barre
        self.assertGreater(analyse.rapport_cles(binaire, portees), 1.25)

    def test_page_de_cote_meme_penchee(self):
        # Peu de portées et une inclinaison de scan : le critère tient compte de l'inclinaison.
        image = page_portees(nb_portees=2)
        for angle in (2.5, -2.5):
            penchee = image.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=255)
            self.assertFalse(analyse.page_de_cote(analyse.binariser(penchee)), angle)
            de_cote = penchee.rotate(90, expand=True)
            self.assertTrue(analyse.page_de_cote(analyse.binariser(de_cote)), angle)
        self.assertFalse(analyse.page_de_cote(np.zeros((100, 80), dtype=bool)))


class TexteTests(SimpleTestCase):
    def test_accords(self):
        for jeton in ("Am7", "F#m7b5", "Sol/Si", "C", "Bbmaj7", "Dsus4", "E7(b9)", "Rém"):
            self.assertTrue(analyse.est_accord(jeton), jeton)
        for jeton in ("Allegro", "la", "Clarinette", "A1x"):
            self.assertFalse(analyse.est_accord(jeton), jeton)
        self.assertTrue(analyse.est_ligne_accords("Am F C G"))
        self.assertTrue(analyse.est_ligne_accords("| Am | F | C | G |"))
        self.assertFalse(analyse.est_ligne_accords("La nuit tombe sur la ville"))
        self.assertFalse(analyse.est_ligne_accords("A"))

    def test_numeros_tempos_arrangeurs(self):
        self.assertEqual(analyse.est_numero("12"), 12)
        self.assertEqual(analyse.est_numero("- 3 -"), 3)
        self.assertIsNone(analyse.est_numero("Clarinette 2"))
        self.assertTrue(analyse.est_un_tempo("Tempo di marcia"))
        self.assertFalse(analyse.est_un_tempo("Marche des Volontaires"))
        self.assertEqual(lire_credit("arr. Jean Martin")["roles"], [("arrangeur", "Jean Martin")])
        self.assertEqual(lire_credit("Bearb.: Hans Weber")["roles"], [("arrangeur", "Hans Weber")])
        self.assertEqual(lire_credit("arrangement : Marie Dubois")["roles"], [("arrangeur", "Marie Dubois")])
        self.assertIsNone(lire_credit("Arrivée"))

    def test_bemol_musical_colle_a_la_note(self):
        # pdfium coupe la ligne au changement de police : « Clarinette Mi », saut, glyphe Emmentaler.
        caracteres = [(c, False, [0.05 + 0.01 * i, 0.02, 0.059 + 0.01 * i, 0.03], 11.0, False)
                      for i, c in enumerate("Clarinette Mi")]
        caracteres.append(("\n", False, None, 0.0, True))
        caracteres.append(("\x00", True, [0.181, 0.017, 0.188, 0.029], 15.8, False))
        caracteres.append(("1", False, [0.93, 0.02, 0.94, 0.03], 11.0, False))
        lignes = analyse.lignes_pdf(caracteres, 0, 842)
        # Une seule ligne (même hauteur sur la page) : ce sont les blocs qui séparent l'étiquette du
        # numéro de page, au grand blanc.
        self.assertEqual([l.texte for l in lignes], ["Clarinette Mib 1"])
        self.assertEqual([b.texte for b in analyse.blocs_de_ligne(lignes[0])], ["Clarinette Mib", "1"])
        self.assertAlmostEqual(lignes[0].hauteur, 11 / 842, places=4)

    def test_glyphe_musical_loin_du_texte_ignore(self):
        caracteres = [(c, False, [0.05 + 0.01 * i, 0.02, 0.059 + 0.01 * i, 0.03], 11.0, False)
                      for i, c in enumerate("9 A")]
        caracteres.append(("\x00", True, [0.08, 0.045, 0.09, 0.055], 19.9, False))  # plus bas : pas un bémol
        self.assertEqual(analyse.lignes_pdf(caracteres, 0, 842)[0].texte, "9 A")

    def test_qualite_du_texte(self):
        bons = [(c, False, [0, 0, 0, 0], 10, False) for c in "Trompette en Sib 1"]
        mauvais = [(c, False, [0, 0, 0, 0], 10, False) for c in "\u2593\u2592\u00b6\u00a7\u2020\u2021ab"]
        musique = [("\x05", True, [0, 0, 0, 0], 10, False)] * 50
        self.assertEqual(analyse.qualite_texte(bons + musique), 1.0)
        self.assertLess(analyse.qualite_texte(mauvais), 0.7)
        self.assertEqual(analyse.qualite_texte([]), 0.0)

    def test_mot_plausible(self):
        self.assertTrue(analyse._mot_plausible("Retraite"))
        self.assertFalse(analyse._mot_plausible("iii"))
        self.assertFalse(analyse._mot_plausible("SSS"))
        self.assertFalse(analyse._mot_plausible("a1b"))


def bloc(texte, x0, y0, x1, hauteur=0.012, confiance=1.0, source="pdf"):
    """Une ligne d'en-tête (repère de lecture) pour lire_entete."""
    return analyse.Ligne(texte=texte, boite=[x0, y0, x1, y0 + hauteur], hauteur=hauteur, confiance=confiance,
                         source=source, mots=[(texte, [x0, y0, x1, y0 + hauteur])])


class EnteteTests(TestCase):
    CONTENU = [0.05, 0.03, 0.95, 0.95]

    def test_titre_compositeur_etiquette(self):
        lu = analyse.lire_entete([
            bloc("Clarinette en Sib 1", 0.06, 0.03, 0.3),
            bloc("Marche des Volontaires", 0.3, 0.05, 0.7, hauteur=0.022),
            bloc("Louis Ganne", 0.8, 0.08, 0.95),
            bloc("arr. Jean Martin", 0.8, 0.1, 0.95),
        ], self.CONTENU)
        self.assertEqual(lu["titre"], "Marche des Volontaires")
        self.assertEqual(lu["compositeur"], "Louis Ganne")
        self.assertEqual(lu["arrangeur"], "Jean Martin")
        self.assertEqual((lu["instrument"]["instrument"], lu["instrument"]["pupitre"]), ("Clarinette", "1"))

    def test_titre_lu_par_ocr_doit_etre_net(self):
        # Au-dessus d'un conducteur, des nuances mal lues (« ORIO NE ») ne font pas un titre.
        blocs = [bloc("Fl. 1", 0.06, 0.03, 0.12, source="ocr"),
                 bloc("ORIO NE", 0.4, 0.05, 0.6, hauteur=0.022, confiance=0.5, source="ocr")]
        self.assertIsNone(analyse.lire_entete(blocs, self.CONTENU)["titre"])
        blocs[1] = bloc("Liberty Parade", 0.4, 0.05, 0.6, hauteur=0.022, confiance=0.9, source="ocr")
        self.assertEqual(analyse.lire_entete(blocs, self.CONTENU)["titre"], "Liberty Parade")

    def test_page_double_lit_chaque_moitie(self):
        blocs = [
            bloc("Cor en Fa 1", 0.03, 0.03, 0.15),
            bloc("Marche", 0.2, 0.05, 0.3, hauteur=0.022),
            bloc("Cor en Fa 1", 0.53, 0.03, 0.65),  # en-tête courant de la moitié droite
            bloc("2", 0.93, 0.03, 0.95),
        ]
        lu = analyse._lire_entete_page_double(blocs, [0.02, 0.02, 0.98, 0.98], 0.5)
        self.assertEqual(lu["titre"], "Marche")
        self.assertEqual(lu["instrument"]["instrument"], "Cor")
        self.assertIs(lu["instrument_bloc"], blocs[0])  # la moitié gauche gagne
        self.assertEqual(lu["numero"], 2)  # pris à droite, absent à gauche


class SensTests(SimpleTestCase):
    def etat(self, rotation=0, precedente=None):
        etat = analyse._Page(index=1, resultat={}, rotation=rotation, rotations_possibles=(0, 180))
        if precedente is not None:
            etat.precedente = analyse._Page(index=0, resultat={}, rotation=precedente)
        return etat

    def test_note_de_lecture(self):
        bonne = [bloc("Trompette en Sib", 0.1, 0.1, 0.4, confiance=0.9, source="ocr")]
        bonne[0].mots = [("Trompette", None), ("en", None), ("Sib", None)]
        debris = [bloc("~ :i ;1", 0.1, 0.1, 0.4, confiance=0.3, source="ocr")]
        debris[0].mots = [("~", None), (":i", None), (";1", None)]
        self.assertGreater(analyse.note_lecture(bonne), 6)
        self.assertEqual(analyse.note_lecture(debris), 0)

    def test_choisir_sens(self):
        lu = [bloc("Marche des Volontaires", 0.1, 0.1, 0.4, confiance=0.9, source="ocr")]
        lu[0].mots = [("Marche", None), ("des", None), ("Volontaires", None)]
        # Nettement mieux lu à 180° : 180°.
        self.assertEqual(analyse.choisir_sens({0: [], 180: lu}, self.etat()), (180, 0.7))
        # Rien de lisible : le sens de la page précédente, sinon celui de départ.
        self.assertEqual(analyse.choisir_sens({0: [], 180: []}, self.etat(precedente=180)), (180, 0.5))
        self.assertEqual(analyse.choisir_sens({0: [], 180: []}, self.etat()), (0, 0.4))
        # Aussi bien lu dans les deux sens : indécis.
        self.assertEqual(analyse.choisir_sens({0: lu, 180: lu}, self.etat(precedente=0)), (0, 0.5))

    def test_des_debris_ne_contredisent_pas_les_cles(self):
        def lecture(confiance, *mots):
            ligne = bloc(" ".join(mots), 0.1, 0.1, 0.4, confiance=confiance, source="ocr")
            ligne.mots = [(m, None) for m in mots]
            return [ligne]

        # Des notes et des nuances lues à l'envers : des mots, mais dont Tesseract n'est pas sûr.
        debris, titre = lecture(0.7, "RAMOL", "PENTE", "OSER", "MIROUL"), lecture(0.95, "Marche", "lente")
        etat = self.etat(precedente=180)
        self.assertEqual(analyse.choisir_sens({0: debris, 180: []}, etat), (180, 0.5))  # la page précédente
        etat = self.etat(precedente=0)
        etat.sens_mesure = 180
        self.assertEqual(analyse.choisir_sens({0: debris, 180: []}, etat), (180, 0.4))  # l'encre des clés
        self.assertEqual(analyse.choisir_sens({0: titre, 180: debris}, etat), (0, 0.7))  # un en-tête net

    def test_la_nettete_se_juge_mot_par_mot(self):
        # Une ligne de débris où un seul mot est net : sa confiance moyenne n'en dit rien.
        ligne = bloc("Bugle | TALVO MIREC", 0.1, 0.1, 0.4, confiance=0.6, source="ocr")
        ligne.mots, ligne.surete = [(m, None) for m in ("Bugle", "TALVO", "MIREC")], [0.96, 0.5, 0.4]
        self.assertAlmostEqual(analyse.note_lecture([ligne]), 0.96 * 5)


class DebutsTests(SimpleTestCase):
    def pages(self, retraits_premier):
        pages = []
        for index, _retrait in enumerate(retraits_premier):
            pages.append({"index": index, "titre": None, "numero_page": index + 1, "instrument": None,
                          "portees": {"y_premiere": 0.1}})
        return pages

    def test_retrait_fixe_de_3_pourcents(self):
        # Presque toutes les pages commencent une partie (retrait de 8 %) : le seuil ne monte pas pour
        # autant ; une page sans retrait n'en a pas.
        pages = self.pages([0.13, 0.13, 0.13, 0.05])
        retraits = [(0.13, 0.05), (0.13, 0.05), (0.13, 0.05), (0.05, 0.05)]
        analyse.scores_de_debut(pages, retraits)
        scores = [p["debut_probable"] for p in pages]
        self.assertTrue(all(s >= 0.35 for s in scores[:3]), scores)
        self.assertLess(scores[3], 0.35)
        # Un retrait de 2 % ne compte pas.
        pages = self.pages([0.07, 0.05])
        analyse.scores_de_debut(pages, [(0.07, 0.05), (0.05, 0.05)])
        self.assertLess(pages[0]["debut_probable"], 0.35)

    def suite(self, retrait=0.05, y=0.1, entete="", **champs):
        """Score de la seconde page d'une « Clarinette 1 », où un texte a été pris pour un titre."""
        clarinette = {"nom": "Clarinette", "pupitre": "1", "transposition": "sib", "confiance": 1.0}
        vide = {"numero_page": None, "instrument": None, "compositeur": None, "arrangeur": None, "parolier": None,
                "entete": "", "portees": {"y_premiere": 0.1}}
        pages = [dict(vide, index=0, titre="Danse du phare", instrument=clarinette, compositeur="Ada Fontaine",
                      entete="Danse du phare | Suite de concert | Ada Fontaine"),
                 {**vide, "index": 1, "titre": "Suite de concert", "portees": {"y_premiere": y}, "entete": entete, **champs}]
        analyse.scores_de_debut(pages, [(0.05, 0.05), (retrait, 0.05)])
        return pages[1]["debut_probable"]

    def recueil(self, *pages):
        """Scores des pages d'un recueil : (titre, champs) ; toutes ont la mise en page d'une première page."""
        vide = {"numero_page": None, "instrument": None, "compositeur": None, "arrangeur": None, "parolier": None}
        resultat = []
        for index, (titre, champs) in enumerate(pages):
            champs = {"hauteur": 0.0164, "y": 0.155, **champs}
            hauteur, y = champs.pop("hauteur"), champs.pop("y")
            entete = " | ".join(t for t in (titre, champs.get("compositeur")) if t)
            blocs = [{"zone": "entete", "texte": titre, "hauteur": hauteur}] if titre else []
            resultat.append({**vide, "index": index, "titre": titre, "entete": entete, "blocs": blocs,
                             "portees": {"y_premiere": y}, **champs})
        analyse.scores_de_debut(resultat, [(0.05, 0.05)] * len(resultat))
        return [p["debut_probable"] for p in resultat]

    def test_un_autre_compositeur_commence_un_morceau(self):
        # Titres entre guillemets, qui commencent par « From » ou contenus dans celui d'avant : l'auteur change.
        clarinette = {"nom": "Clarinette", "pupitre": "1", "transposition": "sib", "confiance": 1.0}
        auteurs = ("Ada Fontaine", "Jean Duroc", "Rose Lenoir", "Paul Marchal", "Lise Garnier")
        for titres in (("Le Moulin gris", "From a Distant Shore", "Aus der Ferne", "Version originale", "Dal Mare"),
                       ("“Le Moulin gris”", "“Sur le quai”", "“Vent du large”", "“La Barque rouge”", "“Petit matin”"),
                       ("Old Blue Harbour", "Blue Harbour", "Old Stone Bridge", "Bridge", "Petit matin")):
            scores = self.recueil(*((t, {"compositeur": a, "instrument": clarinette, "hauteur": 0.0164 - 0.002 * r, "y": 0.155 - 0.03 * r})
                                    for r, (t, a) in enumerate(zip(titres, auteurs, strict=True))))
            self.assertTrue(all(s >= 0.5 for s in scores[1:]), (titres, scores))
        # Le même auteur, à une lettre près, ne prouve rien.
        scores = self.recueil(("Old Blue Harbour", {"compositeur": "Ada Fontaine", "instrument": clarinette}),
                              ("Blue Harbour", {"compositeur": "Ada Fontalne", "instrument": clarinette}))
        self.assertLess(scores[1], 0.5)

    def test_la_mise_en_page_d_une_premiere_page(self):
        # L'instrument n'est écrit qu'une fois : un titre aussi gros, au-dessus d'une musique aussi basse, suffit.
        clarinette = {"nom": "Clarinette", "pupitre": "1", "transposition": "sib", "confiance": 1.0}
        premiere = ("Le Moulin gris", {"instrument": clarinette})
        scores = self.recueil(premiere, ("Sur le quai", {"y": 0.143}), (None, {"y": 0.05}), ("Vent du large", {"y": 0.143}))
        self.assertGreaterEqual(min(scores[1], scores[3]), 0.5)
        # Un petit titre au-dessus d'une musique qui commence en haut de la page : un épisode, même deux pages après.
        for champs in ({"hauteur": 0.010, "y": 0.143}, {"y": 0.09}):
            for milieu in ([], [(None, {"y": 0.05})]):
                self.assertLess(self.recueil(premiere, *milieu, ("Sur le quai", champs))[-1], 0.5, (champs, len(milieu)))

    def test_un_titre_douteux_ne_suffit_pas(self):
        # Ni étiquette, ni crédit, ni retrait : la même partie continue.
        self.assertLess(self.suite(), 0.5)

    def test_titre_d_un_episode(self):
        # « “The Rowers” », sous la même étiquette et sans crédit : un épisode du même pot-pourri.
        clarinette = {"nom": "Clarinette", "pupitre": "1", "transposition": "sib", "confiance": 1.0}
        self.assertLess(self.suite(titre="“The Rowers”", instrument=clarinette), 0.5)
        self.assertGreaterEqual(self.suite(titre="The Rowers", instrument=clarinette), 0.5)
        self.assertGreaterEqual(self.suite(titre="“The Rowers”", instrument=dict(clarinette, nom="Cor")), 0.5)

    def test_un_titre_et_autre_chose(self):
        clarinette = {"nom": "Clarinette", "pupitre": "1", "transposition": "sib", "confiance": 1.0}
        self.assertGreaterEqual(self.suite(titre="Le vieux moulin", compositeur="Louis Marchal", instrument=clarinette), 0.5)
        self.assertGreaterEqual(self.suite(titre="Le vieux moulin", arrangeur="Jean Duroc"), 0.5)
        self.assertGreaterEqual(self.suite(titre="Le vieux moulin", retrait=0.13), 0.5)
        self.assertGreaterEqual(self.suite(titre="Le vieux moulin", y=0.2), 0.5)


class ZonesTests(SimpleTestCase):
    def test_zones_avec_et_sans_portees(self):
        zones = analyse.calculer_zones({"haut": 0.15, "bas": 0.6, "interligne": 0.006, "marge": None})
        self.assertEqual(zones["entete"], [0.0, 0.147])
        self.assertEqual(zones["pied"], [0.8, 1.0])
        self.assertEqual(analyse.calculer_zones(None)["entete"], [0.0, 0.2])
        # En-tête limité à 30 % de la page.
        self.assertEqual(analyse.calculer_zones({"haut": 0.5, "bas": 0.9, "interligne": 0.006})["entete"], [0.0, 0.3])
        # Page retournée : l'en-tête est au-dessus de ce qui était la dernière portée.
        retournee = analyse.calculer_zones({"haut": 0.15, "bas": 0.8, "interligne": 0.006}, retournee=True)
        self.assertAlmostEqual(retournee["entete"][1], 0.2 - 0.003, places=6)
        self.assertNotIn("marge", retournee)
        # Conducteur : marge gauche des systèmes.
        conducteur = analyse.calculer_zones({"haut": 0.1, "bas": 0.9, "interligne": 0.004, "marge": 0.12})
        self.assertEqual(conducteur["marge"], [0.1, 0.9, 0.0, 0.12])


class AnalyseVectorielleTests(TestCase):
    """PDF avec du texte : pas besoin de Tesseract."""

    def setUp(self):
        import tempfile

        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def test_partie_vectorielle(self):
        octets = pdf_partition_vectorielle(nb_pages=2)
        chemin = ecrire(self.dossier.name, "partie.pdf", octets)
        appels = []
        resultat = analyser(chemin, rappel_progression=lambda fait, total: appels.append((fait, total)))
        self.assertEqual(appels, [(1, 2), (2, 2)])
        self.assertEqual(resultat["version"], 1)
        self.assertEqual(resultat["signets"], [])
        self.assertGreaterEqual(resultat["duree_ms"], 0)
        premiere, seconde = resultat["pages"]
        self.assertEqual(premiere["source_texte"], "pdf")
        self.assertEqual(premiere["type"], "partie")
        self.assertEqual(premiere["rotation"], 0)
        self.assertEqual(premiere["portees"]["nb"], 8)
        self.assertEqual(premiere["portees"]["lignes_par_portee"], [5] * 8)
        self.assertEqual(premiere["titre"], "Marche des Volontaires")
        self.assertEqual(premiere["compositeur"], "Louis Ganne")
        self.assertEqual(premiere["instrument"]["nom"], "Trompette")
        self.assertEqual(premiere["instrument"]["transposition"], "sib")
        self.assertEqual(premiere["instrument"]["pupitre"], "1")
        self.assertGreaterEqual(premiere["debut_probable"], 0.5)
        self.assertIn("Trompette 1 en Sib", premiere["entete"])
        self.assertTrue(all(b["source"] == "pdf" for b in premiere["blocs"]))
        # Page de suite : numéro imprimé, pas de titre, pas un début.
        self.assertEqual(seconde["numero_page"], 2)
        self.assertIsNone(seconde["titre"])
        self.assertLess(seconde["debut_probable"], 0.5)
        # Le PDF d'origine n'a pas été modifié.
        self.assertEqual(hashlib.sha256(Path(chemin).read_bytes()).hexdigest(), hashlib.sha256(octets).hexdigest())

    def test_champs_du_format(self):
        chemin = ecrire(self.dossier.name, "partie.pdf", pdf_partition_vectorielle())
        page = analyser(chemin)["pages"][0]
        for champ in ("index", "source_texte", "qualite_texte_pdf", "blocs", "entete", "texte", "rotation",
                      "rotation_confiance", "inclinaison", "portees", "rognage", "coupure", "page_double",
                      "debut_probable", "instrument", "type", "titre", "numero_page", "accords"):
            self.assertIn(champ, page)
        for champ in ("nb", "lignes_par_portee", "portees_par_systeme", "interligne", "y_premiere",
                      "y_derniere", "retrait_premier_systeme"):
            self.assertIn(champ, page["portees"])
        for champ in ("nom", "transposition", "pupitre", "cle", "texte", "confiance"):
            self.assertIn(champ, page["instrument"])

    def test_page_blanche_et_signets(self):
        from pypdf import PdfWriter

        ecrivain = PdfWriter()
        ecrivain.add_blank_page(595, 842)
        ecrivain.add_blank_page(595, 842)
        ecrivain.add_outline_item("Marche 1", 1)
        tampon = io.BytesIO()
        ecrivain.write(tampon)
        resultat = analyser(ecrire(self.dossier.name, "blanc.pdf", tampon.getvalue()))
        self.assertEqual(resultat["signets"], [{"titre": "Marche 1", "page": 1}])
        self.assertEqual([p["type"] for p in resultat["pages"]], ["vide", "vide"])
        self.assertIsNone(resultat["pages"][0]["portees"])
        self.assertIsNone(resultat["pages"][0]["instrument"])

    def test_pdf_corrompu_ou_protege(self):
        from pypdf import PdfWriter

        chemin = ecrire(self.dossier.name, "corrompu.pdf", pdf_partition_vectorielle()[:400])
        with self.assertRaises(AnalyseImpossible) as erreur:
            analyser(chemin)
        self.assertIn("abîmé", str(erreur.exception))
        ecrivain = PdfWriter()
        ecrivain.add_blank_page(595, 842)
        ecrivain.encrypt("secret", algorithm="RC4-128")
        tampon = io.BytesIO()
        ecrivain.write(tampon)
        with self.assertRaises(AnalyseImpossible) as erreur:
            analyser(ecrire(self.dossier.name, "protege.pdf", tampon.getvalue()))
        self.assertIn("mot de passe", str(erreur.exception))

    def test_sans_tesseract_les_scans_n_ont_pas_de_texte(self):
        image = page_portees()
        chemin = ecrire(self.dossier.name, "scan.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            page = analyser(chemin)["pages"][0]
        self.assertEqual(page["source_texte"], "aucun")
        self.assertEqual(page["portees"]["nb"], 6)
        self.assertEqual(page["rotation"], 0)
        self.assertEqual(page["type"], "partie")

    def test_scan_a_l_envers_sans_tesseract(self):
        image = page_portees().rotate(180)
        chemin = ecrire(self.dossier.name, "envers.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            page = analyser(chemin)["pages"][0]
        self.assertEqual(page["rotation"], 180)
        self.assertGreater(page["rotation_confiance"], 0.5)

    def test_scan_de_cote_sans_tesseract(self):
        # Pillow tourne dans le sens inverse des aiguilles d'une montre : la clé se retrouve en bas,
        # il faut tourner de 90° dans le sens des aiguilles d'une montre pour lire.
        image = page_portees().rotate(90, expand=True)
        chemin = ecrire(self.dossier.name, "cote.pdf", pdf_d_image(image))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            page = analyser(chemin)["pages"][0]
        self.assertEqual(page["rotation"], 90)
        self.assertGreater(page["rotation_confiance"], 0.5)
        # Et dans l'autre sens : 270°.
        chemin = ecrire(self.dossier.name, "cote2.pdf", pdf_d_image(page_portees().rotate(-90, expand=True)))
        with mock.patch.object(ocr, "tesseract_disponible", return_value=False):
            self.assertEqual(analyser(chemin)["pages"][0]["rotation"], 270)
        self.assertEqual(page["portees"]["nb"], 6)


class OcrTests(SimpleTestCase):
    def test_lecture_tsv(self):
        tsv = "\n".join([
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
            "5\t1\t1\t1\t1\t1\t10\t20\t100\t30\t96.5\tTrompette",
            "5\t1\t1\t1\t1\t2\t120\t20\t40\t30\t91\t1",
            "5\t2\t1\t1\t1\t1\t5\t5\t50\t20\t-1\t ",
            "5\t2\t1\t1\t2\t1\t5\t40\t50\t20\t80\tTitre",
        ])
        lignes = ocr._lire_tsv(tsv, 2)
        self.assertEqual(len(lignes[0]), 1)
        self.assertEqual([m["texte"] for m in lignes[0][0]["mots"]], ["Trompette", "1"])
        self.assertEqual(lignes[0][0]["boite"], [10, 20, 160, 50])
        self.assertAlmostEqual(lignes[0][0]["mots"][0]["confiance"], 0.965)
        self.assertEqual([[m["texte"] for m in l["mots"]] for l in lignes[1]], [["Titre"]])

    def test_delai_depasse(self):
        with mock.patch.object(ocr, "langues_installees", return_value=("eng", "fra")), \
                mock.patch.object(ocr.subprocess, "run", side_effect=subprocess.TimeoutExpired("tesseract", 30)):
            self.assertIsNone(ocr.lire_images([Image.new("L", (50, 20), 255)]))

    def test_commande_et_environnement(self):
        with mock.patch.object(ocr, "langues_installees", return_value=("deu", "eng", "fra", "osd")), \
                mock.patch.object(ocr.subprocess, "run") as lancer:
            lancer.return_value = subprocess.CompletedProcess([], 0, b"level\n", b"")
            ocr.lire_images([Image.new("L", (50, 20), 255)])
        commande = lancer.call_args.args[0]
        self.assertIn("--psm", commande)
        self.assertEqual(commande[commande.index("--psm") + 1], "6")
        self.assertEqual(commande[commande.index("-l") + 1], "fra+eng+deu")
        self.assertEqual(lancer.call_args.kwargs["env"]["OMP_THREAD_LIMIT"], "1")
        self.assertEqual(lancer.call_args.kwargs["timeout"], 30)

    def test_appel_groupe_en_echec_relu_page_par_page(self):
        pages = []
        for index in range(3):
            etat = analyse._Page(index=index, resultat={"source_texte": "aucun", "rotation_confiance": 0.0})
            etat.demandes = [{"zone": "entete", "image": Image.new("L", (40, 20), 255), "origine": (0, 0),
                              "taille": (100, 100), "rotation": 0}]
            pages.append(etat)
        appels = []

        def lire(images):
            appels.append(len(images))
            return None if len(images) > 1 else [[]]

        with mock.patch.object(ocr, "lire_images", side_effect=lire):
            analyse._lire_demandes(pages)
        self.assertEqual(appels, [3, 1, 1, 1])
        self.assertEqual([p.resultat["source_texte"] for p in pages], ["ocr"] * 3)


class AnalyseOcrTests(TestCase):
    """Scans : il faut Tesseract (échec en CI s'il manque)."""

    def setUp(self):
        import tempfile

        exiger_tesseract(self)
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def scan(self, rotation=0, **champs):
        import pypdfium2 as pdfium

        document = pdfium.PdfDocument(pdf_partition_vectorielle(**champs))
        image = document[0].render(scale=300 / 72, grayscale=True).to_pil().convert("L")
        document.close()
        image = image.rotate(0.6, resample=Image.Resampling.BILINEAR, fillcolor=255)
        if rotation:
            image = image.rotate(rotation, expand=True)
        return ecrire(self.dossier.name, f"scan{rotation}.pdf", pdf_d_image(image, 300))

    def test_scan_droit(self):
        page = analyser(self.scan())["pages"][0]
        self.assertEqual(page["source_texte"], "ocr")
        self.assertEqual(page["rotation"], 0)
        self.assertAlmostEqual(page["inclinaison"], 0.6, delta=0.15)
        self.assertEqual((page["instrument"]["nom"], page["instrument"]["transposition"], page["instrument"]["pupitre"]),
                         ("Trompette", "sib", "1"))
        self.assertEqual(page["titre"], "Marche des Volontaires")
        self.assertTrue(all(b["source"] == "ocr" for b in page["blocs"]))

    def test_scan_a_l_envers(self):
        page = analyser(self.scan(rotation=180, etiquette="Clarinette 2 en Sib"))["pages"][0]
        self.assertEqual(page["rotation"], 180)
        self.assertEqual(page["instrument"]["nom"], "Clarinette")
        self.assertEqual(page["instrument"]["pupitre"], "2")
        # Les boîtes sont dans le repère du PDF (§5.5) : l'étiquette, en haut à gauche une fois la page
        # tournée, est en bas à droite de la page telle qu'elle est stockée.
        bloc = next(b for b in page["blocs"] if "Clarinette" in b["texte"])
        self.assertGreater(bloc["boite"][1], 0.9)
        self.assertGreater(bloc["boite"][0], 0.5)

    def test_osd_pour_une_page_sans_portee(self):
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        import pypdfium2 as pdfium

        tampon = io.BytesIO()
        toile = canvas.Canvas(tampon, pagesize=A4)
        toile.setFont("Helvetica", 14)
        for rang in range(30):
            toile.drawString(60, 780 - rang * 22, "La nuit tombe doucement sur la ville endormie, encore une fois.")
        toile.save()
        document = pdfium.PdfDocument(tampon.getvalue())
        image = document[0].render(scale=200 / 72, grayscale=True).to_pil().convert("L").rotate(180)
        document.close()
        page = analyser(ecrire(self.dossier.name, "texte.pdf", pdf_d_image(image, 200)))["pages"][0]
        self.assertEqual(page["rotation"], 180)
        self.assertIsNone(page["portees"])


class JeuEssaiAnalyseTests(TestCase):
    """Fichiers particuliers du jeu d'essai (§13) : PDF corrompu, protégé, photo HEIC."""

    def setUp(self):
        self.jeu = exiger_jeu_essai(self)

    def test_corrompu_et_protege(self):
        with self.assertRaises(AnalyseImpossible):
            analyser(self.jeu / "autres" / "corrompu.pdf")
        with self.assertRaises(AnalyseImpossible) as erreur:
            analyser(self.jeu / "autres" / "protege.pdf")
        self.assertIn("mot de passe", str(erreur.exception))

    def test_photo_heic(self):
        import json
        import tempfile

        import img2pdf
        import pillow_heif

        exiger_tesseract(self)
        pillow_heif.register_heif_opener()
        photo = Image.open(self.jeu / "autres" / "photo-partie.heic")
        jpeg = io.BytesIO()
        photo.convert("RGB").save(jpeg, "JPEG", quality=92)  # §3.5 : HEIC -> JPEG qualité 92
        with tempfile.TemporaryDirectory() as dossier:
            chemin = ecrire(dossier, "photo.pdf", img2pdf.convert(jpeg.getvalue()))
            page = analyser(chemin)["pages"][0]
        attendu = json.loads((self.jeu / "autres" / "photo-partie.json").read_text(encoding="utf-8"))
        segment = attendu["segments"][0]
        self.assertEqual(page["rotation"], 0)
        self.assertIsNotNone(page["instrument"])
        self.assertEqual((page["instrument"]["nom"], page["instrument"]["transposition"], page["instrument"]["pupitre"]),
                         (segment["instrument"], segment["transposition"], segment["pupitre"]))

    def test_bemol_musical_lilypond(self):
        # Les bémols de l'en-tête courant sont des glyphes Emmentaler (§5.6.3, point 3).
        resultat = analyser(self.jeu / "pdf" / "harmonie-40p.pdf")
        entetes = " ".join(p["entete"] for p in resultat["pages"])
        self.assertIn("Clarinette Mib", entetes)
        self.assertNotIn("Clarinette Mi |", entetes)
        self.assertTrue(all(math.isfinite(p["debut_probable"]) for p in resultat["pages"]))
