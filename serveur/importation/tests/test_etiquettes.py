"""Lecture des étiquettes d'instrument (architecture §5.6.4) : cas de donnees/etiquettes.json."""
import json
from pathlib import Path

from django.test import TestCase

from bibliotheque.models import Instrument
from importation import etiquettes
from importation.etiquettes import corriger_alterations, jetons_etiquette, lire_etiquette, normaliser_pupitre

CAS = Path(__file__).resolve().parent / "donnees" / "etiquettes.json"


class CasEtiquettesTests(TestCase):
    """Tous les cas du fichier passent, sans Tesseract (liste initiale des instruments)."""

    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def test_au_moins_200_cas(self):
        cas = json.loads(CAS.read_text(encoding="utf-8"))["cas"]
        self.assertGreaterEqual(len(cas), 200)

    def test_tous_les_cas(self):
        cas = json.loads(CAS.read_text(encoding="utf-8"))["cas"]
        erreurs = []
        for un_cas in cas:
            resultat = lire_etiquette(un_cas["texte"])
            attendu = un_cas["attendu"]
            if attendu is None:
                if resultat is not None:
                    erreurs.append(f"{un_cas['texte']!r} : attendu rien, lu {resultat}")
                continue
            if resultat is None:
                erreurs.append(f"{un_cas['texte']!r} : rien lu, attendu {attendu}")
                continue
            lu = {cle: resultat[cle] for cle in ("instrument", "transposition", "pupitre", "cle")}
            if lu != attendu:
                erreurs.append(f"{un_cas['texte']!r} : lu {lu}, attendu {attendu}")
            if not 0 <= resultat["confiance"] <= 1:
                erreurs.append(f"{un_cas['texte']!r} : confiance {resultat['confiance']}")
        self.assertEqual(erreurs, [], "\n" + "\n".join(erreurs))


class ConfianceTests(TestCase):
    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def test_etiquette_complete_sure(self):
        self.assertEqual(lire_etiquette("Clarinette en Si♭ 1")["confiance"], 1.0)

    def test_transposition_supposee_moins_sure(self):
        sure = lire_etiquette("Clarinette en Si♭ 1")["confiance"]
        supposee = lire_etiquette("Clarinette 1")["confiance"]
        self.assertLess(supposee, 0.9)
        self.assertLess(supposee, sure)

    def test_mot_mal_lu_moins_sur(self):
        self.assertLess(lire_etiquette("Clarinctte en Sib 1")["confiance"], 0.9)

    def test_bemol_perdu_moins_sur(self):
        self.assertLess(lire_etiquette("Clarinette en Si 1")["confiance"], 0.75)

    def test_mots_inexpliques_baissent_la_confiance(self):
        nette = lire_etiquette("Trompette en Si♭ 2")
        bruitee = lire_etiquette("Trompette en Si♭ 2 xqzt wvbn plok")
        self.assertLess(bruitee["confiance"], nette["confiance"])
        self.assertEqual(bruitee["reste"], "xqzt wvbn plok")

    def test_deux_instruments_moins_sur(self):
        self.assertLess(lire_etiquette("Glockenspiel / Xylophone")["confiance"], 0.9)

    def test_un_mot_du_nom_n_est_pas_un_second_instrument(self):
        # « baryton » et « basse » sont aussi des instruments à eux seuls.
        for texte in ("Saxophone baryton Mi♭", "E♭ Baritone Sax", "Clarinette basse en Si♭"):
            self.assertEqual(lire_etiquette(texte)["confiance"], 1.0, texte)

    def test_tonalite_fixe_des_saxophones(self):
        # Un saxophone baryton est toujours en Mi♭ : ne pas l'écrire ne laisse pas de doute. Une
        # clarinette sans tonalité peut être en Si♭, en La ou en Mi♭.
        self.assertGreaterEqual(lire_etiquette("Saxophone baryton")["confiance"], 0.9)
        self.assertGreaterEqual(lire_etiquette("Sax ténor 1")["confiance"], 0.9)
        self.assertLess(lire_etiquette("Clarinette 1")["confiance"], 0.9)
        self.assertFalse(lire_etiquette("Saxophone baryton")["tonalite_ecrite"])
        self.assertTrue(lire_etiquette("Clarinette en La")["tonalite_ecrite"])

    def test_tessiture_seule_reste_une_supposition(self):
        # « Alto » ou « Ténor » seuls peuvent être une voix, un cuivre ou l'alto des cordes : rien n'écrit
        # « saxophone », la partie se vérifie.
        for texte in ("Alto", "Ténor", "Tenor 2", "Bs.", "As", "TS"):
            lu = lire_etiquette(texte)
            self.assertTrue(lu["instrument"].startswith("Saxophone"), texte)
            self.assertEqual(lu["confiance"], 0.8, texte)
        for texte in ("Alto sax 2", "Sax. T. 2", "Altsaxophon", "Bari Sax", "Saxophcne alto"):
            self.assertGreaterEqual(lire_etiquette(texte)["confiance"], 0.8, texte)
        self.assertGreaterEqual(lire_etiquette("Altsaxophon 1")["confiance"], 0.9)

    def test_nom_reconnu_a_une_lettre_pres(self):
        self.assertTrue(lire_etiquette("Clarinctte 1")["approche"])
        self.assertFalse(lire_etiquette("Clarinette 1")["approche"])

    def test_reste_vide_quand_tout_est_explique(self):
        self.assertEqual(lire_etiquette("1st B♭ Clarinet")["reste"], "")


class DictionnaireEnBaseTests(TestCase):
    """Le dictionnaire vient de la base : un instrument ajouté est reconnu aussitôt."""

    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def test_instrument_ajoute(self):
        self.assertIsNone(lire_etiquette("Zorglub 2"))
        Instrument(nom="Zorglub", famille="autre", transposition_defaut="ut", cle_defaut="sol",
                   synonymes=["zorglub"]).save()
        lu = lire_etiquette("Zorglub 2")
        self.assertEqual(lu["instrument"], "Zorglub")
        self.assertEqual(lu["pupitre"], "2")

    def test_instrument_inactif_ignore(self):
        hautbois = Instrument.objets_actifs.get(nom="Hautbois")
        hautbois.actif = False
        hautbois.save()
        self.assertIsNone(lire_etiquette("Hautbois"))


class SaxophonesTests(TestCase):
    """Un mot de la famille sax à côté d'un mot de tessiture : toujours un saxophone, jamais un cuivre."""

    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def test_toutes_les_ecritures(self):
        for famille in ("Sax", "SAX.", "Saxo", "Saxophone", "Saxofono", "Saxophon", "Sassofono", "Saxofón"):
            for mot, tessiture in (("bariton", "baryton"), ("Baritono", "baryton"), ("bar.", "baryton"),
                                   ("alto", "alto"), ("ténor", "ténor"), ("soprano", "soprano")):
                for texte in (f"{famille} {mot}", f"{mot} {famille}"):
                    self.assertEqual(lire_etiquette(texte)["instrument"], f"Saxophone {tessiture}", texte)

    def test_les_cuivres_restent_des_cuivres(self):
        for texte in ("Bariton", "Baryton 1", "Saxhorn baryton"):
            self.assertEqual(lire_etiquette(texte)["instrument"], "Baryton", texte)

    def test_sassofono(self):
        lu = lire_etiquette("Sassofono contralto 1 in Mib")
        self.assertEqual((lu["instrument"], lu["transposition"], lu["pupitre"]), ("Saxophone alto", "mib", "1"))
        lu = lire_etiquette("Sassofono baritono in Mib")
        self.assertEqual((lu["instrument"], lu["transposition"]), ("Saxophone baryton", "mib"))

    def test_un_cuivre_a_cote_d_un_saxophone(self):
        # Le mot « sax » va avec la tessiture qui le touche, pas avec l'instrument d'avant.
        for texte in ("Baritone (Tenor Sax)", "Baryton, Sax ténor"):
            lu = lire_etiquette(texte)
            self.assertEqual((lu["instrument"], lu["transposition"]), ("Baryton", "sib"), texte)
            self.assertLess(lu["confiance"], 0.7, texte)
            self.assertIn("tenor", lu["reste"], texte)

    def test_saxophone_desactive(self):
        # L'instrument choisi par la personne passe avant la règle : rien n'est inventé.
        baryton = Instrument.objets_actifs.get(nom="Saxophone baryton")
        baryton.actif = False
        baryton.save()
        self.assertNotEqual(lire_etiquette("Sax bariton")["instrument"], "Saxophone baryton")


class OutilsTests(TestCase):
    def test_corriger_alterations(self):
        self.assertEqual(corriger_alterations("Clarinette en Si♭"), "Clarinette en Sib")
        self.assertEqual(corriger_alterations("E\ue260 Horn"), "Eb Horn")
        self.assertEqual(corriger_alterations("Sax Mi\uf062"), "Sax Mib")
        self.assertEqual(corriger_alterations("Fa\u266f"), "Fa#")
        self.assertEqual(corriger_alterations("Si}"), "Sib")
        # Un mot ordinaire n'est pas touché.
        self.assertEqual(corriger_alterations("Sibelius Ah Bah"), "Sibelius Ah Bah")

    def test_jetons_nom_de_fichier(self):
        self.assertEqual(jetons_etiquette("Clarinette_Sib_1.pdf"), ["clarinette", "sib", "1", "pdf"])

    def test_normaliser_pupitre(self):
        for texte in ("1+2", "1/2", "1 & 2", "1 et 2", "I & II", "2 and 1"):
            self.assertEqual(normaliser_pupitre(texte), "1 & 2", texte)
        self.assertEqual(normaliser_pupitre("Solo"), "solo")
        self.assertEqual(normaliser_pupitre(""), "")
        self.assertEqual(normaliser_pupitre("3"), "3")


class DecollageTests(TestCase):
    """Étiquette lue par l'OCR sans espaces : « HorninF1&2 »."""

    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def test_mots_colles(self):
        lu = lire_etiquette("HorninF1&2")
        self.assertEqual((lu["instrument"], lu["transposition"], lu["pupitre"]), ("Cor", "fa", "1 & 2"))
        # Un peu moins sûr qu'une étiquette bien espacée.
        self.assertLess(lu["confiance"], lire_etiquette("Horn in F 1 & 2")["confiance"])

    def test_decoupage(self):
        dictionnaire = etiquettes._charger_dictionnaire()
        self.assertEqual(etiquettes.decoller("horninf1", dictionnaire), ["horn", "in", "f", "1"])
        self.assertIsNone(etiquettes.decoller("allegro", dictionnaire))
        self.assertIsNone(etiquettes.decoller("horn", dictionnaire))  # trop court, rien à décoller
