"""Titres et noms de fichiers (importation/titres.py, architecture §5.6.5). Titres inventés."""
from django.test import TestCase

from importation.titres import (
    comparer_titres,
    lire_nom_de_fichier,
    reparer_titre,
    titre_dans_l_entete,
    titre_du_fichier,
    titres_identiques,
    titres_pareils,
)


def lire(nom):
    lu = lire_nom_de_fichier(nom)
    etiquette = lu["etiquette"]
    return lu["titre"], etiquette and etiquette["instrument"], etiquette and etiquette["pupitre"]


class NomDeFichierTests(TestCase):
    def test_titre_et_instrument(self):
        for nom, attendu in {
            "Danse du phare - Saxophone Baryton.pdf": ("Danse du phare", "Saxophone baryton", ""),
            "DANSE DU PHARE SAX BARITON.pdf": ("DANSE DU PHARE", "Saxophone baryton", ""),
            "Danse du phare-Saxophone_Baryton.pdf": ("Danse du phare", "Saxophone baryton", ""),
            "L'air du phare_Baritone Sax.pdf": ("L'air du phare", "Saxophone baryton", ""),
            "SAX BARITON LA DANSE DU PHARE.pdf": ("LA DANSE DU PHARE", "Saxophone baryton", ""),
            "Danse-Sax Bar.pdf": ("Danse", "Saxophone baryton", ""),
            "Marche_Clarinette_Sib_2.pdf": ("Marche", "Clarinette", "2"),
            "Marche - Clarinette en la.pdf": ("Marche", "Clarinette", ""),
            "Sax bariton.pdf": ("", "Saxophone baryton", ""),
            "Danse du phare.pdf": ("Danse du phare", None, None),
            "": ("", None, None),
        }.items():
            self.assertEqual(lire(nom), attendu, nom)

    def test_numeros_qui_ne_sont_pas_des_pupitres(self):
        for nom, attendu in {
            "Danse du phare Sax baryton (2).pdf": ("Danse du phare", "Saxophone baryton", ""),
            "Danse du phare Sax baryton - Copie.pdf": ("Danse du phare", "Saxophone baryton", ""),
            "Danse du phare Sax baryton - Copie (3).pdf": ("Danse du phare", "Saxophone baryton", ""),
            "02 - Danse du phare Sax baryton.pdf": ("Danse du phare", "Saxophone baryton", ""),
            "03_Saxophone alto.pdf": ("", "Saxophone alto", ""),
            "Valse 2 saxophone alto.pdf": ("Valse 2", "Saxophone alto", ""),
            "99 marches.pdf": ("99 marches", None, None),
        }.items():
            self.assertEqual(lire(nom), attendu, nom)

    def test_instrument_dans_le_titre(self):
        # Un instrument lié au reste de la phrase fait partie du titre : rien n'est inventé.
        for nom in ("Concerto pour trompette.pdf", "Danse du tambour.pdf", "Chant des marins.pdf", "Piano bar.pdf"):
            self.assertEqual(lire(nom), (nom[:-4], None, None), nom)
        self.assertEqual(lire("Danse du tambour - Clarinette 1.pdf"), ("Danse du tambour", "Clarinette", "1"))

    def test_titre_qui_finit_par_un_instrument(self):
        # Un seul mot d'instrument, sans séparation : il est peut-être au titre. Le titre proposé garde le nom
        # entier, et l'étiquette n'est qu'une indication (« sure » faux).
        for nom, instrument in {
            "Jingle Bells.pdf": "Glockenspiel", "Les trois cloches.pdf": "Cloches tubulaires",
            "Ma vieille guitare.pdf": "Guitare", "All About That Bass.pdf": "Guitare basse",
            "76 Trombones.pdf": "Trombone", "Palo Alto.pdf": "Saxophone alto", "Jingle_Bells.pdf": "Glockenspiel",
            "Les-trois-cloches.pdf": "Cloches tubulaires", "Jingle Bells 2.pdf": "Glockenspiel",
        }.items():
            lu = lire_nom_de_fichier(nom)
            attendu = nom[:-4].replace("_", " ").replace("-", " ")
            self.assertEqual((lu["titre"], lu["etiquette"]["instrument"], lu["sure"]), (attendu, instrument, False), nom)
            self.assertEqual(titre_du_fichier(nom), attendu, nom)

    def test_etiquette_sure(self):
        for nom in ("Danse du phare - Clarinette.pdf", "Danse du phare_Clarinette.pdf", "Danse du phare Sax baryton.pdf",
                    "Danse Clarinette Sib 2.pdf", "Trompette 1.pdf", "marche_des-volontaires-clarinette.pdf"):
            self.assertTrue(lire_nom_de_fichier(nom)["sure"], nom)
        # Entre parenthèses, l'instrument est à part ; et une étiquette nette passe avant un mot du titre.
        for nom, attendu in (("Danse du phare (Trombone).pdf", ("Danse du phare", "Trombone")),
                             ("Clarinette - Jingle Bells.pdf", ("Jingle Bells", "Clarinette"))):
            lu = lire_nom_de_fichier(nom)
            self.assertEqual((lu["titre"], lu["etiquette"]["instrument"], lu["sure"]), (*attendu, True), nom)

    def test_titre_du_fichier(self):
        self.assertEqual(titre_du_fichier("marche_des-volontaires-clarinette.pdf"), "Marche des volontaires")
        self.assertEqual(titre_du_fichier("sax_bariton.pdf"), "Sax bariton")


class ComparaisonTests(TestCase):
    def test_pareil(self):
        for lu, fichier in (
            ("L'ÎLE DU PHARE", "Lile du phare"), ("Balcón del faro viejo", "BALCON DEL FARO"),
            ("Le grand phare", "Grand phare"), ("Danse du phare - 2031 : suite", "DANSE DU PHARE"),
            ("La complainte du vieux phare", "Complainte vieux phare 2024"),
        ):
            self.assertEqual(comparer_titres(lu, fichier), "pareil", lu)

    def test_voisin(self):
        # Une lettre perdue par l'OCR, ou une faute dans le nom du fichier : l'un des deux est faux.
        self.assertEqual(comparer_titres("Taramb ska", "Tarambouska"), "voisin")
        self.assertEqual(comparer_titres("Tarambuska", "Tarambouska"), "voisin")

    def test_autre(self):
        self.assertEqual(comparer_titres("The Harbour Lights", "Paper boats"), "autre")

    def test_nom_qui_ne_dit_rien(self):
        for nom in ("scan001", "IMG 20240112", "Partition finale", "Document", "Repertoire 2024", ""):
            self.assertIsNone(comparer_titres("Danse du phare", nom), nom)

    def test_titre_ailleurs_dans_l_entete(self):
        entete = "The Harbour Lights | PAPER BOATS | Eb Baritone Sax"
        self.assertTrue(titre_dans_l_entete("Paper boats", entete))
        self.assertFalse(titre_dans_l_entete("Danse du phare", entete))
        self.assertFalse(titre_dans_l_entete("", entete))

    def test_titres_pareils_aux_espaces_pres(self):
        self.assertTrue(titres_pareils("Ph are", "Phare"))
        self.assertFalse(titres_pareils("Danse hongroise n° 5", "Danse hongroise n° 6"))

    def test_numeros_romains_et_tonalites(self):
        # Une seule lettre d'écart, mais deux morceaux.
        for a, b in (("Menuet I", "Menuet II"), ("Danse slave II", "Danse slave III"), ("Choral en Fa", "Choral en La"),
                     ("Sonate en la mineur", "Sonate en ré mineur"), ("Sonate en ut majeur", "Sonate en ut mineur"),
                     ("Prelude in C", "Prelude in G"), ("Menuet 1", "Menuet II"), ("II. Romance", "III. Romance")):
            self.assertFalse(titres_pareils(a, b), (a, b))
        for a, b in (("Menuet II", "Menuet Il"), ("Menuet I", "Menuet 1"), ("Marche des Volontaires", "Marche des Vclontaires"),
                     ("Danse du phare", "DANSE DU PHARE (suite)"), ("Sonate en la mineur", "Sonate en la mineur")):
            self.assertTrue(titres_pareils(a, b), (a, b))

    def test_titres_identiques(self):
        # Plus strict : seules les espaces, la casse et les accents peuvent différer.
        self.assertTrue(titres_identiques("Danse du phare", "DANSE DUPHARE"))
        self.assertFalse(titres_identiques("Danse du phare", "Danse du phore"))
        self.assertFalse(titres_identiques("Menuet I", "Menuet II"))
        self.assertFalse(titres_identiques("", ""))


class ReparationTests(TestCase):
    def test_espaces(self):
        for titre, temoins, attendu in (
            ("Ph are", ["PHARE"], "Phare"),
            ("L ENC -LUME", ["L'enclume"], "L'ENCLUME"),
            ("Dansedu phare !", ["Danse du phare"], "Danse du phare !"),
            ("Ph are", ["scan001", "Phare"], "Phare"),
        ):
            self.assertEqual(reparer_titre(titre, temoins), attendu)

    def test_rien_a_reparer(self):
        # Mêmes mots, ou autres lettres : le titre de la page reste comme il est écrit.
        self.assertEqual(reparer_titre("Danse : le phare", ["danse le phare"]), "Danse : le phare")
        self.assertEqual(reparer_titre("Taramb ska", ["Tarambouska"]), "Taramb ska")
        self.assertEqual(reparer_titre("Le Phare", []), "Le Phare")
