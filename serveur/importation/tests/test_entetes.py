"""
En-têtes de vraies partitions, refaits avec des titres et des noms inventés (architecture §5.6.2 à
§5.6.5) : crédits autour du titre, étiquette sur deux lignes, texte de licence imprimé par-dessus,
en-tête courant, deux parties sur une même page.

Les premiers tests lisent des blocs écrits à la main ; les suivants fabriquent de vrais PDF (reportlab).
"""
import hashlib
import io
import tempfile
from pathlib import Path

import pikepdf

from django.test import SimpleTestCase, TestCase

from bibliotheque.tests.outils import creer_ensemble
from importation import analyse
from importation.analyse import analyser
from importation.decoupage import proposer

from .outils_recette import exiger_tesseract
from .test_analyse import bloc, ecrire

CONTENU = [0.05, 0.03, 0.95, 0.95]


def lire(*blocs, **options):
    return analyse.lire_entete(list(blocs), CONTENU, **options)


class TitreEtCreditsTests(TestCase):
    """Le titre est la ligne la plus grosse qui n'est ni un crédit, ni un instrument, ni une mention légale."""

    def test_credits_au_dessus_et_au_dessous(self):
        lu = lire(
            bloc("Words & Music by Ada Fontaine and Paul Rivière", 0.3, 0.035, 0.7),
            bloc("PAPER BOATS", 0.38, 0.055, 0.62, hauteur=0.022),
            bloc("Performed by The Harbour Lights", 0.38, 0.08, 0.62, hauteur=0.0125),
            bloc("Eb Baritone Saxophone", 0.06, 0.108, 0.24, hauteur=0.014),
            bloc("Arranged by Jean Duroc", 0.7, 0.108, 0.95, hauteur=0.014),
        )
        self.assertEqual(lu["titre"], "PAPER BOATS")
        self.assertEqual(lu["compositeur"], "Ada Fontaine, Paul Rivière")
        self.assertEqual(lu["parolier"], "Ada Fontaine, Paul Rivière")
        self.assertEqual(lu["arrangeur"], "Jean Duroc")

    def test_un_credit_n_est_jamais_le_titre(self):
        # Titre illisible (dessin, scan abîmé) : aucun titre, plutôt que le nom de l'interprète.
        for credit in ("Performed by The Harbour Lights", "Arranged by Jean Duroc", "Music composed by Otto Brandt",
                       "Words & Music by Ada Fontaine", "Main theme from the motion picture"):
            lu = lire(bloc(credit, 0.35, 0.045, 0.65, hauteur=0.022), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
            self.assertIsNone(lu["titre"], credit)

    def test_titre_plus_large_que_le_reste(self):
        # Un titre qui prend presque toute la largeur est centré, même s'il commence près de la marge.
        lu = lire(
            bloc("Music composed by Otto Brandt (1871-1932)", 0.33, 0.035, 0.66, hauteur=0.0115),
            bloc("THE LONG WINTER OF THE LIGHTHOUSE - Suite", 0.08, 0.05, 0.91, hauteur=0.0214),
            bloc("Introduction from the winter suite", 0.18, 0.077, 0.81, hauteur=0.0103),
            bloc("Eb Baritone Saxophone", 0.06, 0.099, 0.23, hauteur=0.0146),
        )
        self.assertEqual(lu["titre"], "THE LONG WINTER OF THE LIGHTHOUSE - Suite")
        self.assertEqual(lu["compositeur"], "Otto Brandt")

    def test_titre_qui_ressemble_a_un_credit(self):
        lu = lire(bloc("MUSIQUE DE NUIT", 0.35, 0.045, 0.65, hauteur=0.022),
                  bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24), bloc("Louis Ganne", 0.8, 0.1, 0.95))
        self.assertEqual((lu["titre"], lu["compositeur"]), ("MUSIQUE DE NUIT", "Louis Ganne"))

    def test_origine_ecrite_en_gros(self):
        # « Selections from… » est le titre quand rien d'autre au centre n'est écrit aussi gros ; sous un
        # titre, c'est un sous-titre.
        etiquette, nom = bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24), bloc("Ada Fontaine", 0.8, 0.1, 0.95)
        for titre in ("Selections from Harbour Story", "Extraits de Marinella", "Musique du film Le Phare",
                      "Main Theme from Harbour Story", "Bande originale du Phare", "Music by Moonlight"):
            lu = lire(bloc(titre, 0.32, 0.045, 0.68, hauteur=0.022),
                      bloc("for Concert Band", 0.4, 0.07, 0.6, hauteur=0.0135), etiquette, nom)
            self.assertEqual((lu["titre"], lu["compositeur"]), (titre, "Ada Fontaine"), titre)
            lu = lire(bloc(titre, 0.32, 0.045, 0.68, hauteur=0.022), etiquette, nom)
            self.assertEqual((lu["titre"], lu["compositeur"]), (titre, "Ada Fontaine"), titre)
        lu = lire(bloc("Paper Boats", 0.35, 0.03, 0.65, hauteur=0.022),
                  bloc("Selections from Harbour Story", 0.35, 0.06, 0.65, hauteur=0.0135), etiquette, nom)
        self.assertEqual((lu["titre"], lu["compositeur"]), ("Paper Boats", "Ada Fontaine"))

    def test_annotation_dans_le_titre(self):
        lu = lire(bloc("Le voyageur (Plan : AABA)", 0.35, 0.045, 0.65, hauteur=0.022),
                  bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
        self.assertEqual(lu["titre"], "Le voyageur")
        lu = lire(bloc("Le voyageur (version longue)", 0.35, 0.045, 0.65, hauteur=0.022),
                  bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
        self.assertEqual(lu["titre"], "Le voyageur (version longue)")

    def test_sous_titre_entre_parentheses(self):
        # Seul un plan de grille est retiré : « (Acte I : Le bal) » distingue deux extraits.
        for titre, attendu in (("Suite du phare (Acte I : Le bal)", None), ("Le phare (2e partie : la mer)", None),
                               ("Le voyageur (Structure : intro A B A)", "Le voyageur"),
                               ("Le voyageur [Forme: A-B-A-C]", "Le voyageur"), ("Le voyageur (AABA)", None)):
            lu = lire(bloc(titre, 0.3, 0.045, 0.7, hauteur=0.022), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
            self.assertEqual(lu["titre"], attendu or titre)

    def test_musique_a_gauche_arrangement_a_droite(self):
        lu = lire(
            bloc("LE PHARE", 0.44, 0.03, 0.56, hauteur=0.0217),
            bloc("Voix 5", 0.88, 0.05, 0.95, hauteur=0.0108),
            bloc("MUSIQUE : Léo MARCHAL", 0.06, 0.07, 0.27, hauteur=0.0108),
            bloc("SAX BARYTON Eb", 0.44, 0.07, 0.56, hauteur=0.0108),
            bloc("ARRANGEMENT : O. D'ARVOR", 0.73, 0.07, 0.95, hauteur=0.0108),
        )
        self.assertEqual((lu["titre"], lu["compositeur"], lu["arrangeur"]), ("LE PHARE", "Léo MARCHAL", "O. D'ARVOR"))
        self.assertEqual(lu["instrument"]["instrument"], "Saxophone baryton")

    def test_nom_a_la_ligne_suivante(self):
        lu = lire(
            bloc("Le cerf-volant", 0.42, 0.024, 0.6, hauteur=0.018),
            bloc("Paroles & Musique :", 0.82, 0.019, 0.95),
            bloc("Léo MARCHAL / Jean DUROC", 0.76, 0.034, 0.95),
            bloc("Arrgt : Paul RIVIÈRE", 0.81, 0.048, 0.95),
        )
        self.assertEqual(lu["compositeur"], "Léo MARCHAL, Jean DUROC")
        self.assertEqual(lu["arrangeur"], "Paul RIVIÈRE")

    def test_compositeur_et_arrangeur_sur_deux_lignes(self):
        lu = lire(
            bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022),
            bloc("Music by Vanel,", 0.75, 0.1, 0.9), bloc("arranged by Jean Duroc", 0.7, 0.115, 0.95),
        )
        self.assertEqual((lu["compositeur"], lu["arrangeur"]), ("Vanel", "Jean Duroc"))
        lu = lire(
            bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022),
            bloc("Ada Fontaine / Arrgt Jean Duroc", 0.6, 0.1, 0.95),
        )
        self.assertEqual((lu["compositeur"], lu["arrangeur"]), ("Ada Fontaine", "Jean Duroc"))
        lu = lire(
            bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022),
            bloc("Ada Fontaine,", 0.72, 0.1, 0.85), bloc("arranged by Jean Duroc", 0.67, 0.115, 0.95),
        )
        self.assertEqual((lu["compositeur"], lu["arrangeur"]), ("Ada Fontaine", "Jean Duroc"))
        lu = lire(
            bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("arrt Duroc/Lin", 0.8, 0.1, 0.95),
        )
        self.assertEqual((lu["compositeur"], lu["arrangeur"]), (None, "Duroc/Lin"))

    def test_paroles_et_musique_separees(self):
        lu = lire(
            bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022),
            bloc("Music by Ada Fontaine", 0.75, 0.08, 0.95), bloc("Lyrics by Paul Rivière", 0.75, 0.095, 0.95),
        )
        self.assertEqual((lu["compositeur"], lu["parolier"]), ("Ada Fontaine", "Paul Rivière"))

    def test_mention_legale_jamais_un_compositeur(self):
        for mention in ("Licensed to the Village Band - licence key 0000000", "© 2031 Moulin Music",
                        "Photocopies interdites", "Commissionata dalla banda del paese"):
            lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc(mention, 0.5, 0.08, 0.95),
                      bloc("Louis Ganne", 0.8, 0.1, 0.95))
            self.assertEqual((lu["titre"], lu["compositeur"]), ("Harbour Song", "Louis Ganne"), mention)

    def test_nom_de_groupe_sans_role(self):
        # « Les Rameurs », seul à droite : un groupe (qui joue ou qui arrange), pas forcément l'auteur.
        lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("Les Rameurs", 0.8, 0.05, 0.95))
        self.assertIsNone(lu["compositeur"])
        lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("Music by The Rowers", 0.8, 0.05, 0.95))
        self.assertEqual(lu["compositeur"], "The Rowers")

    def test_nom_a_droite(self):
        # Dates, initiales et particules : c'est un nom, et la ligne d'en dessous n'est pas l'auteur.
        for ecrit, attendu in (("Georges Marchal (1838-1875)", "Georges Marchal"), ("P. Marchal", "P. Marchal"),
                               ("J. S. Marchal (1685-1750)", "J. S. Marchal"), ("N. Rivière", "N. Rivière"),
                               ("van der Linden", "van der Linden"), ("d'Arvor", "d'Arvor"),
                               ("Page / Lamarre", "Page / Lamarre"), ("traditionnel", "traditionnel")):
            lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc(ecrit, 0.75, 0.08, 0.95),
                      bloc("Harmonie de Valbrune", 0.75, 0.1, 0.95))
            self.assertEqual(lu["compositeur"], attendu)
        lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("Musique :", 0.85, 0.08, 0.95),
                  bloc("P. Marchal", 0.83, 0.095, 0.95))
        self.assertEqual(lu["compositeur"], "P. Marchal")

    def test_une_ligne_de_role_n_est_jamais_un_nom(self):
        # Un rôle reconnu sans son nom, ou dans une tournure inconnue : champ vide, jamais la ligne entière.
        for ligne, arrangeur in (("Arr. van der Linden", "van der Linden"), ("Arr. d'Arvor", "d'Arvor"),
                                 ("Arr. pour harmonie: Jean Duroc", "Jean Duroc"), ("Arr. pour harmonie", None),
                                 ("Arrangement facile", None), ("Trascrizione di Pietro Galli", "Pietro Galli")):
            lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc(ligne, 0.75, 0.08, 0.95))
            self.assertEqual((lu["compositeur"], lu["arrangeur"]), (None, arrangeur), ligne)

    def test_etiquette_et_arrangeur_dans_le_meme_bloc(self):
        for texte, instrument, pupitre in (("Clarinette en Sib 1 (arr. J. Duroc)", "Clarinette", "1"),
                                           ("Sax alto 2 / Arr. : J. Duroc", "Saxophone alto", "2")):
            for x0, x1 in ((0.06, 0.35), (0.66, 0.95)):
                lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc(texte, x0, 0.1, x1))
                self.assertEqual((lu["instrument"]["instrument"], lu["instrument"]["pupitre"]), (instrument, pupitre))
                self.assertEqual((lu["compositeur"], lu["arrangeur"]), (None, "J. Duroc"), texte)

    def test_logo_lu_comme_un_signe_de_copyright(self):
        # Un logo rond devant l'étiquette est lu « [©] » par l'OCR : l'étiquette n'est pas une mention légale.
        lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("[©] Eb Baritone Sax", 0.03, 0.05, 0.25))
        self.assertEqual(lu["instrument"]["instrument"], "Saxophone baryton")

    def test_numero_de_voix_jamais_un_compositeur(self):
        lu = lire(bloc("Harbour Song", 0.38, 0.05, 0.62, hauteur=0.022), bloc("Voix 5", 0.88, 0.08, 0.95))
        self.assertIsNone(lu["compositeur"])


class TamponsEtTemposTests(TestCase):
    """Tampon de la formation, tempo écrit gros, débris d'OCR : ni titre, ni compositeur."""

    def test_un_accord_n_est_pas_un_titre(self):
        lu = lire(bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.02), bloc("Gmaj7", 0.46, 0.12, 0.54, hauteur=0.026))
        self.assertEqual(lu["titre"], "PAPER BOATS")

    def test_formation_connue(self):
        creer_ensemble("Harmonie L'Écho du Vallon")
        lu = lire(
            bloc("L'ECHO DU VALION", 0.3, 0.03, 0.7, hauteur=0.026, source="ocr"),
            bloc("PAPER BOATS", 0.35, 0.065, 0.65, hauteur=0.022, source="ocr"),
            bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24, source="ocr"),
            bloc("Echo du Vallon", 0.78, 0.09, 0.95, source="ocr"), bloc("Ada Fontaine", 0.78, 0.11, 0.95, source="ocr"),
        )
        self.assertEqual((lu["titre"], lu["compositeur"]), ("PAPER BOATS", "Ada Fontaine"))

    def test_edition_exclusive(self):
        lu = lire(
            bloc("PAPER BOATS", 0.35, 0.065, 0.65, hauteur=0.022), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24),
            bloc("Edición exclusiva para el Orfeón del Pinar", 0.6, 0.09, 0.95), bloc("Ada Fontaine", 0.78, 0.11, 0.95),
        )
        self.assertEqual((lu["titre"], lu["compositeur"]), ("PAPER BOATS", "Ada Fontaine"))

    def test_nom_mal_lu(self):
        # Sans mot de rôle, un nom lu sans netteté n'est pas repris ; net ou à moitié, sa sûreté est gardée.
        for confiance, compositeur, surete in ((0.62, None, None), (0.8, "Ada Fontaine", 0.8), (0.96, "Ada Fontaine", 0.96)):
            lu = lire(bloc("PAPER BOATS", 0.35, 0.065, 0.65, hauteur=0.022, source="ocr"),
                      bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24, source="ocr"),
                      bloc("Ada Fontaine", 0.78, 0.11, 0.95, source="ocr", confiance=confiance))
            self.assertEqual((lu["compositeur"], lu["surete_compositeur"]), (compositeur, surete), confiance)
        lu = lire(bloc("PAPER BOATS", 0.35, 0.065, 0.65, hauteur=0.022), bloc("Ada Fontaine", 0.78, 0.11, 0.95))
        self.assertEqual((lu["compositeur"], lu["surete_compositeur"]), ("Ada Fontaine", None))

    def test_tempo_ecrit_aussi_gros_que_le_titre(self):
        etiquette = bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24)
        for tempo in ("Andante (♩ = 88)", "Faster", "Poco meno mosso", "rit."):
            lu = lire(bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.02), etiquette, bloc(tempo, 0.35, 0.13, 0.65, hauteur=0.024))
            self.assertEqual(lu["titre"], "PAPER BOATS", tempo)
            self.assertIsNone(lire(etiquette, bloc(tempo, 0.35, 0.13, 0.65, hauteur=0.024))["titre"], tempo)

    def test_tempo_qui_est_le_titre(self):
        # Tout en haut, plus gros que le reste, sans métronome : une pièce qui s'appelle « Adagio ».
        for titre in ("Adagio", "Allegro barbaro", "Valse"):
            lu = lire(bloc(titre, 0.4, 0.035, 0.6, hauteur=0.024), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24),
                      bloc("Ada Fontaine", 0.78, 0.1, 0.95))
            self.assertEqual(lu["titre"], titre)

    def test_grand_titre_qui_est_un_mot_de_tempo(self):
        # L'étiquette est écrite plus haut, dans le coin ; le sous-titre, dessous et plus petit, n'est pas le titre.
        for titre in ("Brillante", "Crescendo", "Tranquillo", "Misterioso", "Slow", "Adagio", "Cadenza", "Dolce"):
            blocs = [bloc("Clarinette en Sib 1", 0.05, 0.025, 0.24, hauteur=0.0146), bloc(titre, 0.44, 0.052, 0.56, hauteur=0.0164),
                     bloc("Ada Fontaine", 0.84, 0.09, 0.95, hauteur=0.013)]
            self.assertEqual(lire(*blocs)["titre"], titre)
            for sous_titre in ("Pièce brève", "pour quatuor de clarinettes", "Extrait de la suite en ré"):
                lu = lire(*blocs, bloc(sous_titre, 0.4, 0.072, 0.6, hauteur=0.013))
                self.assertEqual(lu["titre"], titre, sous_titre)

    def test_tempo_au_dessus_de_la_musique(self):
        # Sous l'étiquette et le nom, ou pas plus gros que le titre : un tempo.
        blocs = [bloc("Clarinette en Sib 1", 0.05, 0.025, 0.24, hauteur=0.0146), bloc("Ada Fontaine", 0.84, 0.04, 0.95, hauteur=0.013)]
        self.assertIsNone(lire(*blocs, bloc("Tranquillo", 0.44, 0.062, 0.56, hauteur=0.0164))["titre"])
        lu = lire(bloc("Tranquillo", 0.44, 0.045, 0.56, hauteur=0.0164), bloc("PAPER BOATS", 0.35, 0.03, 0.65, hauteur=0.016), *blocs)
        self.assertEqual(lu["titre"], "PAPER BOATS")

    def test_trait_de_cadre_devant_le_titre(self):
        for ecrit in ("——— PAPER BOATS", "{=== PAPER BOATS", "| PAPER BOATS"):
            lu = lire(bloc(ecrit, 0.3, 0.05, 0.7, hauteur=0.022, source="ocr"), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
            self.assertEqual(lu["titre"], "PAPER BOATS", ecrit)


class EtiquettesACoteTests(TestCase):
    """L'étiquette, le pupitre écrit à part, le second instrument entre parenthèses."""

    def test_pupitres_ecrits_a_part(self):
        titre = bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.022)
        lu = lire(titre, bloc("Trombone", 0.06, 0.1, 0.16), bloc("3 & 4", 0.18, 0.1, 0.22))
        self.assertEqual(lu["instrument"]["pupitre"], "3 & 4")
        lu = lire(titre, bloc("Trombone 1", 0.06, 0.1, 0.16), bloc("3 & 4", 0.18, 0.1, 0.22))
        self.assertEqual(lu["instrument"]["pupitre"], "1")
        for autre in (bloc("3/4", 0.18, 0.1, 0.22), bloc("3 & 4", 0.9, 0.1, 0.95), bloc("3 & 4", 0.06, 0.3, 0.1)):
            # Une mesure à trois temps, ou un texte loin de l'étiquette.
            self.assertEqual(lire(titre, bloc("Trombone", 0.06, 0.1, 0.16), autre)["instrument"]["pupitre"], "")

    def test_second_instrument(self):
        titre = bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.022)
        for second in ("(Triangle)", "or Bugle", "ou Contrebasse"):
            lu = lire(titre, bloc(second, 0.06, 0.09, 0.2), bloc("Bass Clarinet", 0.06, 0.11, 0.2))
            self.assertEqual(lu["instrument"]["instrument"], "Clarinette basse", second)
        self.assertEqual(lire(titre, bloc("(Triangle)", 0.06, 0.09, 0.2))["instrument"]["instrument"], "Triangle")

    def test_le_nom_de_la_partie_porte_le_numero(self):
        titre = bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.022)
        lu = lire(titre, bloc("PERCUSSION 1", 0.06, 0.09, 0.2, source="ocr", confiance=0.9),
                  bloc("Batterie", 0.06, 0.11, 0.14, source="ocr", confiance=0.95))
        self.assertEqual((lu["instrument"]["instrument"], lu["instrument"]["pupitre"]), ("Percussions", "1"))

    def test_sigle_lu_dans_un_tampon(self):
        titre = bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.022, source="ocr")
        lu = lire(titre, bloc("As", 0.06, 0.08, 0.08, source="ocr"), bloc("Bass Clarinet", 0.06, 0.11, 0.2, source="ocr"))
        self.assertEqual(lu["instrument"]["instrument"], "Clarinette basse")

    def test_partie_pour_tout_instrument(self):
        titre = bloc("PAPER BOATS", 0.35, 0.05, 0.65, hauteur=0.022)
        lu = lire(titre, bloc("Solo Part in B♭", 0.06, 0.1, 0.24))
        self.assertEqual((lu["instrument"], lu["tonalite"]), (None, "sib"))
        # Tout l'en-tête sur une ligne : « C A » n'est pas un cor anglais.
        lu = lire(bloc("Solo Part in C | A K, ~B.| PAPER BOATS", 0.06, 0.1, 0.7, source="ocr"))
        self.assertEqual(lu["tonalite"] if lu["instrument"] is None else analyse._a_confirmer(lu["instrument"], bloc("", 0, 0, 1, source="ocr")), "sigle")
        self.assertIsNone(lire(titre, bloc("Clarinet in B♭", 0.06, 0.1, 0.24))["tonalite"])


def ligne_ocr(*mots):
    """Une ligne lue par OCR : (mot, x0, x1, hauteur des capitales) de gauche à droite, posés sur la même ligne de base."""
    morceaux = [(texte, [x0, 0.1 - corps, x1, 0.1]) for texte, x0, x1, corps in mots]
    return analyse.Ligne(texte=" ".join(m[0] for m in morceaux), boite=[mots[0][1], 0.07, mots[-1][2], 0.1], hauteur=0.02,
                         confiance=0.9, source="ocr", mots=morceaux, surete=[0.9] * len(morceaux))


class CorpsDifferentsTests(TestCase):
    """Une étiquette, un tampon et un titre que l'OCR a lus sur une même ligne."""

    def test_etiquette_puis_titre(self):
        blocs = analyse.blocs_de_ligne(ligne_ocr(
            ("Bass", 0.06, 0.1, 0.009), ("in", 0.11, 0.12, 0.009), ("E♭", 0.13, 0.15, 0.009),
            ("PAPER", 0.17, 0.3, 0.02), ("BOATS", 0.32, 0.45, 0.02)))
        self.assertEqual([b.texte for b in blocs], ["Bass in E♭", "PAPER BOATS"])
        self.assertGreater(blocs[1].hauteur, 1.8 * blocs[0].hauteur)

    def test_un_seul_corps(self):
        # Petites capitales, lettrine, mot sans lettre haute, signe isolé : une seule écriture.
        for mots in (
            (("Paper", 0.1, 0.2, 0.0155), ("Boats", 0.21, 0.3, 0.012), ("Song", 0.31, 0.4, 0.0155)),
            (("Le", 0.1, 0.14, 0.012), ("son", 0.15, 0.2, 0.0088), ("creux", 0.21, 0.28, 0.0088), ("Bleu", 0.29, 0.35, 0.012)),
            (("PAPER", 0.1, 0.2, 0.02), ("—", 0.21, 0.23, 0.002), ("BOATS", 0.24, 0.35, 0.02)),
            # Deux tailles, mais aucune étiquette : un titre écrit ainsi, un nom dont une boîte est trop haute.
            (("Music", 0.1, 0.15, 0.01), ("from", 0.16, 0.2, 0.01), ("THE", 0.21, 0.28, 0.02), ("HARBOUR", 0.29, 0.4, 0.02)),
            (("Ada", 0.1, 0.15, 0.01), ("Fontaine", 0.16, 0.24, 0.018)),
        ):
            self.assertEqual(len(analyse.blocs_de_ligne(ligne_ocr(*mots))), 1, mots)


class BlocsTests(TestCase):
    def ligne(self, *mots, hauteur=0.019):
        return analyse.Ligne(texte=" ".join(m[0] for m in mots), boite=[mots[0][1], 0.1, mots[-1][2], 0.12],
                             hauteur=hauteur, confiance=0.9, source="ocr",
                             mots=[(texte, [x0, 0.1, x1, 0.12]) for texte, x0, x1 in mots])

    def test_trois_textes_serres_sur_une_ligne(self):
        ligne = self.ligne(("Eb", 0.06, 0.08), ("Baritone", 0.085, 0.16), ("Sax", 0.165, 0.21),
                           ("Commissionata", 0.245, 0.33), ("dalla", 0.333, 0.36), ("banda", 0.363, 0.42),
                           ("del", 0.423, 0.45), ("paese", 0.453, 0.74), ("Lina", 0.775, 0.83), ("Roche", 0.835, 0.93))
        self.assertEqual([b.texte for b in analyse.blocs_de_ligne(ligne, 0.71)],
                         ["Eb Baritone Sax", "Commissionata dalla banda del paese", "Lina Roche"])

    def test_page_en_paysage(self):
        # Même blanc, en millimètres, sur une page debout et sur une page couchée.
        mots = [("PHARE", 0.36, 0.64), ("Lina", 0.7, 0.75), ("Roche", 0.76, 0.84)]
        self.assertEqual(len(analyse.blocs_de_ligne(self.ligne(*mots, hauteur=0.032), 0.71)), 2)
        self.assertEqual(len(analyse.blocs_de_ligne(self.ligne(*mots, hauteur=0.032), 1.41)), 1)

    def test_titre_espace(self):
        ligne = self.ligne(("LE", 0.3, 0.34), ("GRAND", 0.36, 0.45), ("PHARE", 0.47, 0.56), ("DE", 0.58, 0.62),
                           ("LA", 0.64, 0.68), ("BAIE", 0.7, 0.78))
        self.assertEqual(len(analyse.blocs_de_ligne(ligne, 1.41)), 1)


class RelectureOcrTests(SimpleTestCase):
    """Un en-tête mal lu par Tesseract (ligne sautée, lignes mêlées) est repéré, relu, et complété."""

    def ligne(self, *mots, confiance=0.9):
        mots = [{"texte": texte, "boite": boite, "confiance": confiance} for texte, boite in mots]
        boites = [m["boite"] for m in mots]
        return {"mots": mots, "confiance": confiance,
                "boite": [min(b[0] for b in boites), min(b[1] for b in boites),
                          max(b[2] for b in boites), max(b[3] for b in boites)]}

    def image(self, *lignes):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("L", (1200, 300), 255)
        dessin = ImageDraw.Draw(image)
        for x, y, texte in lignes:
            dessin.text((x, y), texte, font=ImageFont.load_default(size=60), fill=0)
        return image

    def test_ligne_sautee(self):
        image = self.image((200, 20, "PAPER BOATS"), (200, 150, "Clarinette"))
        titre = self.ligne(("PAPER", [195, 25, 420, 85]), ("BOATS", [430, 25, 680, 85]))
        etiquette = self.ligne(("Clarinette", [195, 150, 520, 225]))
        self.assertTrue(analyse.ligne_sautee(image, [etiquette]))
        self.assertFalse(analyse.ligne_sautee(image, [titre, etiquette]))

    def test_notes_et_portee_ne_sont_pas_une_ligne_de_texte(self):
        from PIL import ImageDraw

        image = self.image()
        dessin = ImageDraw.Draw(image)
        for rang, x in enumerate(range(100, 1100, 90)):  # notes à des hauteurs différentes, sur une portée
            y = 60 + (rang * 37) % 120
            dessin.ellipse((x, y, x + 28, y + 22), fill=0)
            dessin.line((x + 27, y + 10, x + 27, y - 60), fill=0, width=3)
        for y in range(80, 200, 25):
            dessin.line((50, y, 1150, y), fill=0, width=2)
        self.assertFalse(analyse.ligne_sautee(image, []))

    def test_lignes_melees(self):
        nette = [self.ligne(("Traditionnel", [800, 100, 960, 130])), self.ligne(("Arrangement", [800, 145, 960, 175]))]
        self.assertFalse(analyse.lignes_melees(nette))
        melee = [self.ligne(("Traditionnel", [800, 100, 960, 130])), self.ligne(("Arrangement", [800, 105, 960, 175]))]
        self.assertTrue(analyse.lignes_melees(melee))

    def test_mots_a_cheval_sur_deux_lignes(self):
        mots = [("arr", [100, 100, 150, 130]), ("tor", [160, 100, 240, 175]), ("band", [250, 100, 320, 130]),
                ("de", [330, 100, 370, 180]), ("Lina", [380, 100, 440, 130]), ("Roche", [450, 100, 540, 130])]
        self.assertTrue(analyse.lignes_melees([self.ligne(*mots, confiance=0.68)]))
        self.assertFalse(analyse.lignes_melees([self.ligne(*mots, confiance=0.9)]))  # une étiquette et un gros titre
        self.assertFalse(analyse.lignes_melees([self.ligne(*mots[:3], *mots[4:], confiance=0.68)]))
        # L'autre lecture a vu une vraie ligne au même endroit ; le reste de la première est gardé.
        genre = ("Pasodoble", [10, 100, 60, 130])
        froissee = self.ligne(genre, *mots, confiance=0.68)
        for ecart in range(1, len(froissee["mots"])):
            froissee["mots"][ecart]["boite"][0] += 100
            froissee["mots"][ecart]["boite"][2] += 100
        nette = self.ligne(("arr.", [205, 135, 250, 165]), ("for", [260, 135, 330, 165]), ("band", [350, 135, 420, 165]),
                           ("Lina", [480, 125, 540, 160]), ("Roche", [550, 125, 640, 160]), confiance=0.9)
        reunies = analyse.reunir_lectures([froissee], [nette])
        self.assertIn(["arr.", "for", "band", "Lina", "Roche"], [[m["texte"] for m in ligne["mots"]] for ligne in reunies])

    def test_deux_lectures_reunies(self):
        titre = self.ligne(("PAPER", [195, 25, 420, 85]), ("BOATS", [430, 25, 680, 85]))
        etiquette = self.ligne(("Clarinette", [195, 150, 520, 225]))
        abimee = self.ligne(("Clar1ne", [195, 150, 520, 225]), confiance=0.6)
        nom = self.ligne(("Lina", [900, 150, 1000, 190]), ("Roche", [1010, 150, 1150, 190]))
        reunies = analyse.reunir_lectures([abimee, nom], [titre, etiquette])
        self.assertEqual([[m["texte"] for m in ligne["mots"]] for ligne in reunies],
                         [["PAPER", "BOATS"], ["Clarinette"], ["Lina", "Roche"]])


class EtiquetteSurDeuxLignesTests(TestCase):
    TITRE = ("Danse du phare", 0.32, 0.03, 0.68)

    def lire_gauche(self, haut, bas):
        lu = lire(bloc(*self.TITRE, hauteur=0.026), bloc(haut, 0.05, 0.03, 0.18, hauteur=0.024),
                  bloc(bas, 0.05, 0.06, 0.14, hauteur=0.02), bloc("Louis Ganne", 0.8, 0.09, 0.95))
        self.assertEqual((lu["titre"], lu["compositeur"]), ("Danse du phare", "Louis Ganne"))
        return lu["instrument"] and (lu["instrument"]["instrument"], lu["instrument"]["transposition"],
                                     lu["instrument"]["pupitre"])

    def test_reunie(self):
        self.assertEqual(self.lire_gauche("Saxophone", "baryton"), ("Saxophone baryton", "mib", ""))
        self.assertEqual(self.lire_gauche("Saxophone", "alto 2"), ("Saxophone alto", "mib", "2"))
        self.assertEqual(self.lire_gauche("Clarinette", "basse"), ("Clarinette basse", "sib", ""))
        self.assertEqual(self.lire_gauche("Trompette", "en Ut"), ("Trompette", "ut", ""))

    def test_texte_etranger_non_reuni(self):
        self.assertEqual(self.lire_gauche("Trompette 1", "Allegro"), ("Trompette", "sib", "1"))
        self.assertEqual(self.lire_gauche("Trompette 1", "Solo"), ("Trompette", "sib", "1"))
        self.assertEqual(self.lire_gauche("Part 7", "Sax Baryton Eb"), ("Saxophone baryton", "mib", ""))


class BlancsDuMilieuTests(SimpleTestCase):
    """Où chercher l'en-tête d'une seconde partie (§5.6.5, point 9)."""

    def portees(self, hauts):
        return [(haut, haut + 0.03) for haut in hauts]

    def test_un_grand_blanc_au_milieu(self):
        blancs = analyse.blancs_du_milieu(self.portees([0.1, 0.18, 0.26, 0.34, 0.54, 0.62, 0.7]), 0.006)
        self.assertEqual(len(blancs), 1)
        self.assertAlmostEqual(blancs[0][0], 0.39, places=3)  # au plus 15 % de la page au-dessus de la portée
        self.assertAlmostEqual(blancs[0][1], 0.537, places=3)

    def test_portees_regulieres_ou_trop_peu_nombreuses(self):
        self.assertEqual(analyse.blancs_du_milieu(self.portees([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]), 0.006), [])
        self.assertEqual(analyse.blancs_du_milieu(self.portees([0.1, 0.2, 0.6]), 0.006), [])

    def test_un_blanc_en_haut_ou_en_bas_n_est_pas_un_milieu(self):
        self.assertEqual(analyse.blancs_du_milieu(self.portees([0.1, 0.3, 0.38, 0.46, 0.54, 0.62]), 0.006), [])
        self.assertEqual(analyse.blancs_du_milieu(self.portees([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.9]), 0.006), [])


class EnTeteCourantTests(TestCase):
    """« Titre - Instrument - Éditeur - référence » en haut des pages 2, 3…"""

    def test_lecture(self):
        for texte in ("Danse du phare - Saxophone baryton - Éditions du Moulin - 2031 - EM0099",
                      "Danse du phare - Saxophone baryton", "Danse du phare | Saxophone baryton | 2"):
            lu = lire(bloc(texte, 0.2, 0.012, 0.8, source="ocr", confiance=0.92),
                      bloc("2", 0.05, 0.037, 0.06, source="ocr", confiance=0.97))
            self.assertEqual(lu["titre"], "Danse du phare", texte)
            self.assertEqual(lu["instrument"]["instrument"], "Saxophone baryton", texte)
            self.assertEqual(lu["numero"], 2)

    ETIQUETTES_A_TIRET = {
        "Clarinette en Sib - 2ème": ("Clarinette", "sib", "2", "sol"),
        "Trumpet in Bb - Part 2": ("Trompette", "sib", "2", "sol"),
        "Cor en Fa - Partie 1": ("Cor", "fa", "1", "sol"),
        "Saxophone alto - 1ère partie": ("Saxophone alto", "mib", "1", "sol"),
        "Trompete in B - 2. Stimme": ("Trompette", "sib", "2", "sol"),
        "Euphonium - Treble clef": ("Euphonium", "sib", "", "sol"),
        "Trombone 1 - Bass clef": ("Trombone", "ut", "1", "fa"),
        "Trompette 1 - en Ut": ("Trompette", "ut", "1", "sol"),
        "Clarinette en Sib 1 - ad libitum": ("Clarinette", "sib", "1", "sol"),
        "Cor en Fa 1 - Partie principale": ("Cor", "fa", "1", "sol"),
    }

    def test_etiquette_avec_un_tiret(self):
        # Ce qui suit le tiret complète l'étiquette : ce n'est pas un titre. Avec le titre au centre, puis
        # seule en haut d'une page de suite.
        for texte, attendu in self.ETIQUETTES_A_TIRET.items():
            for blocs in ([bloc("Danse du phare", 0.35, 0.05, 0.65, hauteur=0.022), bloc(texte, 0.06, 0.1, 0.3)],
                          [bloc(texte, 0.38, 0.03, 0.62)]):
                lu = lire(*blocs, courant=len(blocs) == 1)
                etiquette = lu["instrument"]
                self.assertEqual((etiquette["instrument"], etiquette["transposition"], etiquette["pupitre"],
                                  etiquette["cle"]), attendu, texte)
                self.assertEqual(lu["titre"], "Danse du phare" if len(blocs) == 2 else None, texte)

    def test_deux_instruments_separes_par_un_tiret(self):
        for texte in ("Percussion 1 - Caisse claire", "Flûte 2 - Piccolo", "Timbales - Grosse caisse"):
            lu = lire(bloc(texte, 0.38, 0.03, 0.62), courant=True)
            self.assertFalse(lu["courant"], texte)

    def test_instrument_dans_un_titre_a_tiret(self):
        # Une autre étiquette est écrite sur la page : « Tambourin - Danse provençale » est le titre entier.
        for titre in ("Tambourin - Danse provençale", "Danse provençale - Tambourin"):
            lu = lire(bloc(titre, 0.3, 0.05, 0.7, hauteur=0.022), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
            self.assertEqual((lu["titre"], lu["instrument"]["instrument"]), (titre, "Clarinette"))
        # Sans autre étiquette, un simple nom d'instrument en tête reste au titre.
        self.assertEqual(lire(bloc("Tambourin - Danse provençale", 0.3, 0.05, 0.7, hauteur=0.022))["titre"],
                         "Tambourin - Danse provençale")

    def test_titre_au_nom_d_instrument(self):
        # Les petits mots d'un titre ne sont pas des compléments d'étiquette.
        for titre in ("Le Carillon de Vaucelles", "Les Trompettes de Valbrune"):
            lu = lire(bloc(titre, 0.3, 0.05, 0.7, hauteur=0.022), bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
            self.assertEqual((lu["titre"], lu["instrument"]["instrument"]), (titre, "Clarinette"))

    def test_instrument_en_tete_de_l_en_tete_courant(self):
        for texte, numero in (("Clarinette en Sib 1 - Danse du phare", None), ("Clarinette - Danse du phare", "2")):
            blocs = [bloc(texte, 0.3, 0.02, 0.7)] + ([bloc(numero, 0.93, 0.02, 0.95)] if numero else [])
            lu = lire(*blocs, courant=True)
            self.assertEqual((lu["titre"], lu["instrument"]["instrument"]), ("Danse du phare", "Clarinette"), texte)

    def test_pupitre_double_pas_un_numero_de_page(self):
        for texte, pupitre in (("Cor en Fa 1-2", "1 & 2"), ("Horn 3-4", "3 & 4"), ("1-2 Horn in F", "1 & 2")):
            lu = lire(bloc(texte, 0.06, 0.04, 0.2), bloc("2", 0.93, 0.04, 0.95), courant=True)
            self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), (pupitre, 2), texte)
            lu = lire(bloc(texte, 0.06, 0.04, 0.2), courant=True)
            self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), (pupitre, None), texte)
        # Le numéro de page est écrit ailleurs : « 1 - 2 » n'en est pas un second.
        lu = lire(bloc("Cor en Fa 1 - 2", 0.06, 0.04, 0.2), bloc("3", 0.93, 0.04, 0.95), courant=True)
        self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), ("1 & 2", 3))

    def test_titre_avec_un_tiret(self):
        lu = lire(bloc("Rhapsodie - Le retour", 0.3, 0.05, 0.7, hauteur=0.022),
                  bloc("Clarinette en Sib 1", 0.06, 0.1, 0.24))
        self.assertEqual(lu["titre"], "Rhapsodie - Le retour")

    def test_numero_de_page_pas_un_pupitre(self):
        # En pied de page, « Eb baritone sax. - 2 » : 2 est le numéro de la page.
        lu = lire(bloc("Eb baritone sax. - 2", 0.43, 0.94, 0.56), pied=True)
        self.assertEqual((lu["instrument"]["instrument"], lu["instrument"]["pupitre"]), ("Saxophone baryton", ""))
        self.assertEqual(lu["numero"], 2)
        lu = lire(bloc("Clarinette 2 - 3", 0.43, 0.94, 0.56), pied=True)
        self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), ("2", 3))
        lu = lire(bloc("Eb baritone sax. - 2", 0.43, 0.02, 0.56), courant=True)
        self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), ("", 2))
        # En tête de partie, avec le titre, « Clarinette - 2 » est bien le deuxième pupitre.
        lu = lire(bloc("Clarinette - 2", 0.06, 0.05, 0.2), bloc("Marche", 0.4, 0.05, 0.6, hauteur=0.022), courant=True)
        self.assertEqual((lu["instrument"]["pupitre"], lu["numero"]), ("2", None))

    def test_repere_de_mesure_pas_un_numero_de_page(self):
        lu = lire(bloc("Saxophone baryton", 0.05, 0.038, 0.23), bloc("Danse", 0.4, 0.03, 0.6, hauteur=0.022),
                  bloc("15", 0.47, 0.109, 0.5))
        self.assertIsNone(lu["numero"])
        # De même sur une page de suite.
        lu = lire(bloc("Danse du phare - Saxophone baryton", 0.27, 0.013, 0.73), bloc("185", 0.11, 0.082, 0.14),
                  courant=True)
        self.assertIsNone(lu["numero"])


class TexteDuPdfTests(SimpleTestCase):
    """Espaces et tailles du texte d'un PDF (§5.6.3)."""

    def caracteres(self, texte, largeur=0.02, hauteur=0.02, ecarts=()):
        x, resultat = 0.3, []
        for rang, c in enumerate(texte):
            if c == "\n":
                resultat.append(("\n", False, None, 0.0, True))
                continue
            x += dict(ecarts).get(rang, 0.001)
            haut = 0.05 if c != "-" else 0.05 + 0.5 * hauteur
            resultat.append((c, False, [x, haut, x + largeur, haut + (hauteur if c != "-" else 0.002)], 16.0, False))
            x += largeur
        return resultat

    def test_saut_de_ligne_au_milieu_d_un_mot(self):
        # pdfium coupe la ligne quand une capitale accentuée dépasse : sans écart, c'est le même mot.
        lignes = analyse.lignes_pdf(self.caracteres("BALC\nÓN"), 0, 842)
        self.assertEqual([l.texte for l in lignes], ["BALCÓN"])
        lignes = analyse.lignes_pdf(self.caracteres("LE\nPHARE", ecarts=((3, 0.012),)), 0, 842)
        self.assertEqual([l.texte for l in lignes], ["LE PHARE"])

    def test_trait_d_union_sans_espace(self):
        lignes = analyse.lignes_pdf(self.caracteres("REVENEZ-NOUS", ecarts=((7, 0.005),)), 0, 842)
        self.assertEqual([l.texte for l in lignes], ["REVENEZ-NOUS"])


def pdf_page(textes, *, nb_portees=8, haut=130, ecart=80, pages=1, filigrane="", paysage=False, avant_portees=None,
             cle="sol"):
    """
    PDF d'une partie : textes = [(alignement, x, y depuis le haut, taille, texte)] (points), portées
    tracées. filigrane : texte minuscule imprimé en travers de l'en-tête, par-dessus le reste.
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    largeur, hauteur = landscape(A4) if paysage else A4
    toile = canvas.Canvas(tampon, pagesize=(largeur, hauteur))
    for numero in range(pages):
        for alignement, x, y, taille, texte in (textes[numero] if pages > 1 else textes):
            toile.setFont("Helvetica", taille)
            {"g": toile.drawString, "c": toile.drawCentredString, "d": toile.drawRightString}[alignement](
                x, hauteur - y, texte)
        for y in avant_portees or [haut + rang * ecart for rang in range(nb_portees)]:
            y = hauteur - y
            for ligne in range(5):
                toile.line(40, y - ligne * 5, largeur - 40, y - ligne * 5)
            toile.ellipse(42, *((y - 26, 54, y + 6) if cle == "sol" else (y - 14, 54, y - 1)), fill=1)
            toile.rect(56, y - 15, 4, 10, fill=1)
            toile.line(largeur - 40, y, largeur - 40, y - 20)
        if filigrane:
            toile.setFont("Helvetica", 6)
            toile.setFillColorRGB(0.85, 0.2, 0.2)
            depart = (largeur - toile.stringWidth(filigrane, "Helvetica", 6)) / 2
            toile.drawString(depart, hauteur - 38, filigrane)
            toile.setFillColorRGB(0, 0, 0)
        toile.showPage()
    toile.save()
    return tampon.getvalue()


def scan_avec_filigrane(octets, filigrane, ppp=200):
    """La même page passée au scanner, puis tamponnée d'un texte de licence (le seul texte du PDF)."""
    import pypdfium2 as pdfium
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    document = pdfium.PdfDocument(octets)
    tampon = io.BytesIO()
    toile = canvas.Canvas(tampon)
    for page in document:
        largeur, hauteur = page.get_size()
        image = page.render(scale=ppp / 72, grayscale=True).to_pil().convert("L")
        toile.setPageSize((largeur, hauteur))
        toile.drawImage(ImageReader(image), 0, 0, largeur, hauteur)
        toile.setFont("Helvetica", 6)
        toile.setFillColorRGB(0.85, 0.2, 0.2)
        toile.drawString((largeur - toile.stringWidth(filigrane, "Helvetica", 6)) / 2, hauteur - 38, filigrane)
        toile.showPage()
    document.close()
    toile.save()
    return tampon.getvalue()


def assembler(*pages):
    """Un seul PDF avec les pages de plusieurs (mises en page différentes)."""
    from pypdf import PdfReader, PdfWriter

    ecrivain, tampon = PdfWriter(), io.BytesIO()
    for octets in pages:
        ecrivain.append(PdfReader(io.BytesIO(octets)))
    ecrivain.write(tampon)
    return tampon.getvalue()


LICENCE = ("Licensed to the Village Band and to nobody else, order date 2031-03-05, licence key 0000000. "
           "Playing this copy without a licence is illegal in every country of the world.")
ENTETE_CREDITS = [
    ("c", 297, 40, 11, "Words & Music by Ada Fontaine and Paul Rivers"),
    ("c", 297, 62, 20, "PAPER BOATS"),
    ("c", 297, 78, 11, "Performed by The Harbour Lights"),
    ("g", 40, 98, 13, "Eb Baritone Saxophone"),
    ("d", 555, 98, 13, "Arranged by John Millstone"),
]


class PdfFabriquesTests(TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = dossier.name

    def page(self, octets, nom="essai.pdf"):
        return analyser(ecrire(self.dossier, nom, octets))["pages"][0]

    def verifier_credits(self, page):
        self.assertEqual(page["titre"], "PAPER BOATS")
        self.assertEqual(page["compositeur"], "Ada Fontaine, Paul Rivers")
        self.assertEqual(page["parolier"], "Ada Fontaine, Paul Rivers")
        self.assertEqual(page["arrangeur"], "John Millstone")
        self.assertEqual(page["instrument"]["nom"], "Saxophone baryton")

    def test_taille_de_police_dans_la_matrice(self):
        # Certains logiciels écrivent tout en taille 1 (ou 200) et agrandissent par la matrice : c'est la
        # taille imprimée qui compte pour trouver le titre.
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        tampon = io.BytesIO()
        toile = canvas.Canvas(tampon, pagesize=A4)
        largeur, hauteur = A4

        def ecrire_a(taille, echelle, x, y, texte):
            toile.saveState()
            toile.translate(x, hauteur - y)
            toile.scale(echelle, echelle)
            toile.setFont("Helvetica", taille)
            toile.drawCentredString(0, 0, texte)
            toile.restoreState()

        ecrire_a(200, 0.055, 297, 40, "Arranged by John Millstone")
        ecrire_a(10, 2, 297, 65, "Paper Boats")
        ecrire_a(200, 0.055, 100, 90, "Baritone Saxophone")
        for rang in range(6):
            for ligne in range(5):
                toile.line(40, hauteur - 130 - rang * 80 - ligne * 5, largeur - 40, hauteur - 130 - rang * 80 - ligne * 5)
        toile.save()
        page = self.page(tampon.getvalue())
        self.assertEqual((page["titre"], page["arrangeur"]), ("Paper Boats", "John Millstone"))
        hauteurs = {b["texte"]: b["hauteur"] for b in page["blocs"]}
        self.assertAlmostEqual(hauteurs["Paper Boats"], 20 / 842, places=3)
        self.assertAlmostEqual(hauteurs["Arranged by John Millstone"], 11 / 842, places=3)

    def test_credits_dans_le_texte_du_pdf(self):
        page = self.page(pdf_page(ENTETE_CREDITS))
        self.assertEqual(page["source_texte"], "pdf")
        self.verifier_credits(page)

    def test_licence_par_dessus_un_entete_vectoriel(self):
        page = self.page(pdf_page(ENTETE_CREDITS, filigrane=LICENCE))
        self.assertEqual(page["source_texte"], "pdf")
        self.verifier_credits(page)

    def test_licence_seul_texte_d_une_page_scannee(self):
        # Le seul texte du PDF est la licence : la page est quand même lue par OCR, et la licence, imprimée
        # par-dessus la première ligne de l'en-tête, est retirée de l'image avant la lecture.
        exiger_tesseract(self)
        octets = scan_avec_filigrane(pdf_page(ENTETE_CREDITS), LICENCE)
        page = self.page(octets)
        self.assertEqual(page["source_texte"], "ocr")
        self.verifier_credits(page)
        # Rien n'est retiré du fichier reçu.
        chemin = Path(self.dossier) / "essai.pdf"
        self.assertEqual(hashlib.sha256(chemin.read_bytes()).hexdigest(), hashlib.sha256(octets).hexdigest())

    def test_seule_la_licence_est_retiree(self):
        # Une ligne aussi petite et aussi longue qui n'est pas une mention légale reste sur la page.
        import pypdfium2 as pdfium

        illisible = "\u00b6\u00b7\u00b8\u00b9\u00ba\u00bb \u00bd\u00ba\u00b8 \u00cb\u00c8\u00cc\u00cd\u00ca " * 11
        for filigrane, attendu in ((LICENCE, 1), ("Danse du phare - Saxophone baryton - " * 4, 0), (illisible, 1)):
            document = pdfium.PdfDocument(pdf_page(ENTETE_CREDITS, filigrane=filigrane))
            self.addCleanup(document.close)
            page = document[0]
            self.assertEqual(analyse.retirer_filigranes(page), attendu, filigrane)
            self.assertEqual(analyse.retirer_filigranes(page), 0)

    def test_etiquette_sur_deux_lignes(self):
        page = self.page(pdf_page([
            ("g", 40, 40, 18, "Saxophone"), ("c", 297, 42, 20, "Danse du phare"), ("g", 40, 62, 18, "baryton"),
            ("d", 555, 80, 11, "Traditionnel breton"), ("d", 555, 95, 11, "Arr. : Jean Duroc"),
        ]))
        self.assertEqual(page["instrument"]["nom"], "Saxophone baryton")
        self.assertEqual((page["titre"], page["compositeur"], page["arrangeur"]),
                         ("Danse du phare", "Traditionnel breton", "Jean Duroc"))

    def test_en_tete_courant_de_la_deuxieme_page(self):
        octets = pdf_page([
            [("g", 40, 42, 14, "Saxophone baryton"), ("c", 297, 42, 18, "Danse du phare"),
             ("d", 555, 75, 11, "Lina Roche")],
            [("c", 297, 18, 10, "Danse du phare - Saxophone baryton - Éditions du Moulin - EM0099"),
             ("g", 40, 38, 10, "2")],
            [("c", 297, 18, 10, "Danse du phare - Saxophone baryton - Éditions du Moulin - EM0099"),
             ("d", 555, 38, 10, "3")],
        ], pages=3, haut=120)
        resultat = analyser(ecrire(self.dossier, "suite.pdf", octets))
        proposition = proposer(resultat, "suite.pdf")
        self.assertEqual([(s["debut"], s["fin"], s["instrument"]) for s in proposition["segments"]],
                         [(0, 2, "Saxophone baryton")])
        self.assertEqual([o["titre"] for o in proposition["oeuvres"]], ["Danse du phare"])

    def test_suite_d_une_premiere_page_illisible(self):
        # Rien de lu en page 1 ; l'en-tête courant de la page 2 donne le titre et l'instrument : c'est
        # quand même la suite de la même partie, pas un nouveau morceau.
        octets = pdf_page([
            [("g", 60, 60, 9, "Allegro")],
            [("c", 297, 18, 10, "Danse du phare - Saxophone baryton"), ("g", 40, 38, 10, "2")],
        ], pages=2, haut=120)
        proposition = proposer(analyser(ecrire(self.dossier, "scan001.pdf", octets)), "scan001.pdf")
        self.assertEqual([(s["debut"], s["fin"], s["instrument"]) for s in proposition["segments"]],
                         [(0, 1, "Saxophone baryton")])
        self.assertEqual(proposition["oeuvres"][0]["titre"], "Danse du phare")

    def proposer(self, octets, nom="scan001.pdf"):
        return proposer(analyser(ecrire(self.dossier, nom, octets)), nom)

    def segments(self, proposition):
        titres = {o["cle"]: o["titre"] for o in proposition["oeuvres"]}
        return [(s["debut"], s["fin"], s["instrument"], s["pupitre"], titres[s["oeuvre"]]) for s in proposition["segments"]]

    def entete(self, titre="Danse du phare", etiquette="Clarinette en Sib 1", nom="Lina Roche"):
        return [("c", 297, 42, 20, titre), ("g", 40, 80, 13, etiquette), ("d", 555, 80, 11, nom)]

    MISES_EN_PAGE = ({"nb_portees": 8, "ecart": 80}, {"nb_portees": 7, "ecart": 88}, {"nb_portees": 6, "ecart": 100},
                     {"nb_portees": 8, "ecart": 70})

    def test_parties_dont_l_etiquette_a_un_tiret(self):
        etiquettes = ("Clarinette en Sib - 1ère", "Clarinette en Sib - 2ème", "Cor en Fa - Partie 1",
                      "Cor en Fa - Partie 2", "Trumpet in Bb - Part 1", "Trumpet in Bb - Part 2")
        proposition = self.proposer(pdf_page([self.entete(etiquette=e) for e in etiquettes], pages=6))
        self.assertEqual([(s[2], s[3]) for s in self.segments(proposition)],
                         [("Clarinette", "1"), ("Clarinette", "2"), ("Cor", "1"), ("Cor", "2"), ("Trompette", "1"),
                          ("Trompette", "2")])

    def test_page_de_suite_a_l_etiquette_seule(self):
        for etiquette, cle in (("Trumpet in Bb - Part 2", "sol"), ("Trombone 1 - Bass clef", "fa")):
            octets = pdf_page([self.entete(etiquette=etiquette), [("c", 297, 30, 11, etiquette)]], pages=2, cle=cle)
            segments = self.segments(self.proposer(octets))
            self.assertEqual([(s[0], s[1], s[4]) for s in segments], [(0, 1, "Danse du phare")], etiquette)

    def test_partie_double_de_deux_pages(self):
        for etiquette, cle in (("Cor en Fa 1-2", "sol"), ("Trombone 3-4", "fa")):
            octets = pdf_page([self.entete(etiquette=etiquette), [("g", 40, 40, 13, etiquette), ("d", 555, 40, 11, "2")]],
                              pages=2, cle=cle)
            segment, = self.proposer(octets)["segments"]
            self.assertGreaterEqual(segment["confiance"], 0.9, etiquette)

    def test_morceaux_aux_titres_voisins(self):
        # Un morceau par page, sans retrait du premier système : un numéro ou une tonalité les distingue.
        for titres in (("Menuet I", "Menuet II"), ("Danse slave I", "Danse slave II", "Danse slave III"),
                       ("Sonate en la mineur", "Sonate en ré mineur", "Sonate en fa mineur"), ("Choral en Fa", "Choral en La")):
            octets = assembler(*(pdf_page(self.entete(titre), **self.MISES_EN_PAGE[rang])
                                 for rang, titre in enumerate(titres)))
            self.assertEqual([(s[0], s[1], s[4]) for s in self.segments(self.proposer(octets))],
                             [(rang, rang, titre) for rang, titre in enumerate(titres)])

    CARNET = ("Danse du phare", "Le vieux moulin", "Valse des mouettes", "Marche du port")

    def pages_du_carnet(self, premier_numero, etiquettes=None):
        return assembler(*(
            pdf_page([("c", 297, 40, 14, f"{titre} - {etiquettes[rang] if etiquettes else 'Clarinette en Sib 1'}"),
                      ("d", 555, 40, 10, str(premier_numero + rang))], **self.MISES_EN_PAGE[rang])
            for rang, titre in enumerate(self.CARNET)))

    def test_carnet_pagine(self):
        # « Titre - Instrument » et un numéro sur chaque page, mais un morceau par page : le numéro est
        # celui du carnet, pas celui d'une page de suite.
        attendu = [(rang, rang, "Clarinette", "1", titre) for rang, titre in enumerate(self.CARNET)]
        for premier_numero in (1, 12):
            proposition = self.proposer(self.pages_du_carnet(premier_numero), "Carnet.pdf")
            self.assertEqual(self.segments(proposition), attendu, premier_numero)

    def test_carnet_pagine_scanne(self):
        exiger_tesseract(self)
        proposition = self.proposer(scan_avec_filigrane(self.pages_du_carnet(12), LICENCE), "Carnet.pdf")
        self.assertEqual([s[4] for s in self.segments(proposition)], list(self.CARNET))

    def test_parties_du_meme_morceau_paginees_a_la_suite(self):
        etiquettes = ("Clarinette en Sib 1", "Clarinette en Sib 2", "Trompette en Sib 1")
        octets = assembler(*(
            pdf_page([("c", 297, 40, 14, f"Danse du phare - {etiquette}"), ("d", 555, 40, 10, str(rang + 4))],
                     **self.MISES_EN_PAGE[rang]) for rang, etiquette in enumerate(etiquettes)))
        self.assertEqual([s[:4] for s in self.segments(self.proposer(octets, "Danse du phare.pdf"))],
                         [(0, 0, "Clarinette", "1"), (1, 1, "Clarinette", "2"), (2, 2, "Trompette", "1")])

    def test_page_de_suite_sans_pupitre(self):
        # L'en-tête courant ne répète pas le pupitre : c'est quand même la même partie.
        octets = pdf_page([self.entete(), [("c", 297, 30, 10, "Danse du phare - Clarinette en Sib"),
                                           ("d", 555, 30, 10, "2")]], pages=2)
        self.assertEqual([s[:4] for s in self.segments(self.proposer(octets))], [(0, 1, "Clarinette", "1")])

    def test_en_tete_courant_minuscule(self):
        # Aussi petit et aussi long qu'une licence, mais il dit le titre et l'instrument : le texte du PDF suffit.
        courant = "Danse du phare - Clarinette en Sib 1 - Éditions du Moulin, collection des vents et des percussions - EM0099"
        page = self.page(pdf_page([("c", 297, 30, 7, courant)]))
        self.assertEqual((page["source_texte"], page["instrument"]["nom"]), ("pdf", "Clarinette"))

    def test_extraits_d_une_meme_oeuvre(self):
        octets = pdf_page([self.entete("Marinella (Acte I : Habanera)"), self.entete("Marinella (Acte II : Toréador)")],
                          pages=2)
        self.assertEqual([s[4] for s in self.segments(self.proposer(octets))],
                         ["Marinella (Acte I : Habanera)", "Marinella (Acte II : Toréador)"])

    def test_page_de_garde_dont_le_titre_nomme_l_origine(self):
        garde = pdf_page([("c", 297, 300, 26, "Selections from Harbour Story"), ("c", 297, 340, 12, "for Concert Band")],
                         nb_portees=0)
        partie = pdf_page([("g", 40, 80, 13, "Clarinette en Sib 1")])
        self.assertEqual(self.segments(self.proposer(assembler(garde, partie)))[0][4], "Selections from Harbour Story")

    def test_licence_aux_mots_inconnus(self):
        # Quel que soit le vendeur ou la langue, une ligne minuscule en travers d'un scan n'est pas la partition.
        exiger_tesseract(self)
        for licence in (
            "Exemplaire personnel de l'harmonie du village, commande numero 0000000. Toute diffusion est interdite.",
            "Lizenziert fur den Musikverein Dorf, Bestellung 0000000. Jede Vervielfaltigung ist verboten.",
            "Dit exemplaar hoort bij de harmonie van het dorp en bij niemand anders, met dank aan de winkel 0000000.",
        ):
            page = self.page(scan_avec_filigrane(pdf_page(ENTETE_CREDITS), licence))
            self.assertEqual(page["source_texte"], "ocr", licence)
            self.verifier_credits(page)

    # Deux parties, chacune avec son en-tête complet, l'une sous l'autre sur la même page.
    DEUX_PARTIES = [
        ("g", 40, 30, 13, "Eb Alto Sax"), ("c", 297, 30, 18, "Danse du phare"), ("d", 555, 30, 11, "Lina Roche"),
        ("g", 40, 440, 13, "Eb Baritone Sax"), ("c", 297, 440, 18, "Danse du phare"), ("d", 555, 440, 11, "Lina Roche"),
    ]
    PORTEES_EN_DEUX = [60, 115, 170, 225, 280, 335, 470, 525, 580, 635, 690, 745]

    def verifier_deux_parties(self, octets, source):
        resultat = analyser(ecrire(self.dossier, "deux.pdf", octets))
        page = resultat["pages"][0]
        self.assertEqual(page["source_texte"], source)
        self.assertEqual(page["instrument"]["nom"], "Saxophone alto")
        seconde = page["seconde_partie"]
        self.assertEqual((seconde["nom"], seconde["transposition"], seconde["titre"]),
                         ("Saxophone baryton", "mib", "Danse du phare"))
        for nom, attendu in (("SAX BARITON DANSE DU PHARE.pdf", "Saxophone baryton"), ("scan001.pdf", "Saxophone alto")):
            segment, = proposer(resultat, nom)["segments"]
            self.assertEqual((segment["debut"], segment["fin"], segment["instrument"]), (0, 0, attendu))
            self.assertLess(segment["confiance"], 0.6)

    def test_deux_parties_sur_une_page(self):
        self.verifier_deux_parties(pdf_page(self.DEUX_PARTIES, avant_portees=self.PORTEES_EN_DEUX), "pdf")

    def test_deux_parties_sur_une_page_scannee(self):
        exiger_tesseract(self)
        octets = pdf_page(self.DEUX_PARTIES, avant_portees=self.PORTEES_EN_DEUX)
        self.verifier_deux_parties(scan_avec_filigrane(octets, LICENCE), "ocr")

    def feuille_double(self, *droite):
        """Deux pages A4 côte à côte sur une feuille A3 : « Clarinette 1 » à gauche, « droite » en face."""
        gauche = [("g", 40, 30, 13, "Clarinette en Sib 1"), ("c", 297, 60, 18, "Danse du phare"), ("d", 555, 90, 11, "Lina Roche")]
        moities = [pdf_page(textes) for textes in (gauche, list(droite))]
        dessus, dessous = (pikepdf.open(io.BytesIO(octets)) for octets in moities)
        page = dessus.pages[0]
        x0, y0, x1, y1 = (float(v) for v in page.mediabox)
        page.mediabox = [x0, y0, x0 + 2 * (x1 - x0), y1]
        if "/CropBox" in page:
            page.cropbox = page.mediabox
        page.add_overlay(dessous.pages[0], pikepdf.Rectangle(x1, y0, 2 * x1 - x0, y1), expand=False)
        sortie = io.BytesIO()
        dessus.save(sortie)
        return sortie.getvalue()

    def test_deux_parties_cote_a_cote(self):
        titre = [("c", 297, 60, 18, "Danse du phare"), ("d", 555, 90, 11, "Lina Roche")]
        resultat = analyser(ecrire(self.dossier, "double.pdf", self.feuille_double(("g", 40, 30, 13, "Trompette en Sib 2"), *titre)))
        page = resultat["pages"][0]
        self.assertTrue(page["page_double"])
        self.assertEqual(page["instrument"]["nom"], "Clarinette")
        self.assertEqual((page["seconde_partie"]["nom"], page["seconde_partie"]["pupitre"]), ("Trompette", "2"))
        segment, = proposer(resultat, "scan001.pdf")["segments"]
        self.assertEqual(segment["instrument"], "Clarinette")
        self.assertLess(segment["confiance"], 0.9)

    def test_une_partie_sur_deux_pages_cote_a_cote(self):
        for droite in ([], [("g", 40, 30, 11, "Clarinette en Sib 1"), ("d", 555, 30, 11, "2")], [("g", 40, 30, 11, "Clarinette - 2")],
                       [("c", 297, 60, 18, "Trio")]):
            page = analyser(ecrire(self.dossier, "double.pdf", self.feuille_double(*droite)))["pages"][0]
            self.assertTrue(page["page_double"])
            self.assertIsNone(page["seconde_partie"], droite)

    def test_titre_de_section_au_milieu_de_la_page(self):
        # Un grand blanc suivi d'un titre de mouvement ou d'un nom d'instrument à prendre : une seule partie.
        for textes in ([("c", 297, 440, 18, "Trio")], [("g", 40, 440, 13, "To Flute")],
                       [("c", 297, 440, 18, "Andante"), ("g", 40, 455, 9, "Solo")],
                       [("c", 297, 440, 18, "TRIO"), ("g", 40, 455, 9, "Cornet solo")],
                       [("c", 297, 440, 18, "Trio II"), ("g", 40, 455, 13, "Cornet")],
                       [("c", 297, 440, 14, "Romance"), ("g", 40, 455, 9, "Cornet")],
                       [("c", 297, 440, 18, "Romance"), ("g", 40, 455, 13, "Cornet solo")], []):
            octets = pdf_page(self.DEUX_PARTIES[:3] + textes, avant_portees=self.PORTEES_EN_DEUX)
            page = self.page(octets)
            self.assertIsNone(page["seconde_partie"], textes)
            self.assertEqual(page["instrument"]["nom"], "Saxophone alto")

    def test_deux_exemplaires_sur_une_page(self):
        # La même partie imprimée deux fois : pas deux parties différentes.
        textes = self.DEUX_PARTIES[:3] + [(a, x, y + 410, t, texte) for a, x, y, t, texte in self.DEUX_PARTIES[:3]]
        self.assertIsNone(self.page(pdf_page(textes, avant_portees=self.PORTEES_EN_DEUX))["seconde_partie"])
