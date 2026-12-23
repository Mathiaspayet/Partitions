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


class EtiquettesDifficilesTests(TestCase):
    """Bémols perdus, basses, noms composés, mots collés, percussions : chaque règle avec ses contre-exemples."""

    def setUp(self):
        etiquettes.oublier_dictionnaire()

    def verifier(self, cas):
        for texte, attendu in cas.items():
            lu = lire_etiquette(texte)
            self.assertEqual(lu and (lu["instrument"], lu["transposition"], lu["pupitre"]), attendu, texte)

    def test_bemol_mal_lu(self):
        self.verifier({
            "E> Cornet 2": ("Cornet", "mib", "2"), "B» Bugle 1": ("Bugle", "sib", "1"),
            "Bugle en Si B": ("Bugle", "sib", ""), "Clarinette Si bémol 2": ("Clarinette", "sib", "2"),
            "B flat Trumpet 1": ("Trompette", "sib", "1"), "Cornet 4 in Bs": ("Cornet", "sib", "4"),
            "Tuba si,": ("Tuba", "sib", ""), "Cornet in C4": ("Cornet", "ut", "4"), "Bugle 2 inB": ("Bugle", "sib", "2"),
        })
        for texte in ("Tuba si,", "Cornet 4 in Bs", "Tuba in B"):
            self.assertLess(lire_etiquette(texte)["confiance"], 0.9, texte)
        for texte in ("Bugle in B", "Cornet in B"):  # il n'y a pas de Mi♭ avec quoi le confondre
            self.assertEqual(lire_etiquette(texte)["confiance"], 1.0, texte)

    def test_notes_qui_restent_ce_qu_elles_sont(self):
        self.verifier({
            "Trompette en La": ("Trompette", "la", ""), "Corno in E": ("Cor", "mi", ""), "Cor en Mi 4": ("Cor", "mi", "4"),
            "Cor en Ré": ("Cor", "re", ""), "La Trompette": ("Trompette", "sib", ""),
        })
        self.assertLess(lire_etiquette("Corno in E")["confiance"], 0.9)  # un bémol perdu, peut-être
        self.assertEqual(lire_etiquette("Trompette en La")["confiance"], 1.0)

    def test_saxophone_a_la_tonalite_impossible(self):
        for texte, attendu in {"Baritone Sax in B 2": ("Saxophone baryton", "mib", "2"),
                               "Tenor Sax in Eb": ("Saxophone ténor", "sib", "")}.items():
            self.verifier({texte: attendu})
            self.assertLess(lire_etiquette(texte)["confiance"], 0.9, texte)
        self.verifier({"Soprano Sax in C": ("Saxophone soprano", "ut", "")})  # celui-là existe

    def test_basses_d_harmonie(self):
        self.verifier({
            "Bass in E♭": ("Tuba", "mib", ""), "E» Basse": ("Tuba", "mib", ""), "Bass in F": ("Tuba", "fa", ""),
            "Bass": ("Guitare basse", "ut", ""), "Bass Guitar": ("Guitare basse", "ut", ""),
            "La Basse": ("Guitare basse", "ut", ""),
            "Ut Bass (Contrabass)": ("Contrebasse", "ut", ""), "Double Bass": ("Contrebasse", "ut", ""),
        })

    def test_basse_si_bemol_est_ambigue(self):
        for texte, instrument in {"Basse Si♭": "Euphonium", "Basse Si♭ clé de fa": "Tuba"}.items():
            lu = lire_etiquette(texte)
            self.assertEqual((lu["instrument"], lu["transposition"]), (instrument, "sib"), texte)
            self.assertLessEqual(lu["confiance"], 0.6, texte)
        self.assertEqual(lire_etiquette("Basse Si♭")["en_cle_de_fa"], "Tuba")
        self.assertIsNone(lire_etiquette("Euphonium Si♭")["en_cle_de_fa"])

    def test_basse_fait_partie_du_nom(self):
        self.verifier({
            "Clarinetto basso in La": ("Clarinette basse", "la", ""), "Trombone basso": ("Trombone basse", "ut", ""),
            "Trombón bajo": ("Trombone basse", "ut", ""), "Saxofon baix": ("Saxophone basse", "sib", ""),
            "Fliscorno bajo": ("Euphonium", "ut", ""), "Bombardino": ("Euphonium", "ut", ""),
            "Trombone Bass clef": ("Trombone", "ut", ""), "Trombone 3 & Bass": ("Trombone", "ut", "3"),
        })

    def test_basse_apres_une_virgule(self):
        # L'index à l'anglaise (« Clarinet, Bass »), ou deux instruments : à vérifier.
        for texte, attendu in {"Trombone, Bass": "Trombone basse", "Clarinet, Bass": "Clarinette basse"}.items():
            lu = lire_etiquette(texte)
            self.assertEqual(lu["instrument"], attendu)
            self.assertLess(lu["confiance"], 0.8, texte)
        self.assertGreaterEqual(lire_etiquette("Bass Trombone, 3")["confiance"], 0.9)

    def test_fa_ou_sol_dit_la_cle_d_un_instrument_grave(self):
        # Un trombone, un basson, un violoncelle ne sont jamais en fa ni en sol.
        for texte in ("Trombone Fa", "Trombone 1 Fa", "Trombone Sol", "Basson Sol", "Fa Trombone 2", "Violoncelle Fa"):
            lu = lire_etiquette(texte)
            self.assertEqual((lu["transposition"], lu["tonalite_ecrite"], lu["reste"]), ("ut", False, ""), texte)
        self.assertEqual(lire_etiquette("Trombone Fa")["cle"], "fa")
        self.assertLess(lire_etiquette("Basson Sol")["confiance"], 0.8)
        self.verifier({"Cor Fa": ("Cor", "fa", ""), "Flûte Sol": ("Flûte", "sol", ""), "Tuba en Fa": ("Tuba", "fa", ""),
                       "F Tuba": ("Tuba", "fa", ""), "Trompette Fa": ("Trompette", "fa", "")})

    def test_mots_colles_a_cote_d_un_autre_instrument(self):
        self.verifier({
            "Soprano SaxophoneinC": ("Saxophone soprano", "ut", ""), "Alto Flutein G": ("Flûte alto", "sol", ""),
            "EUPHONIUMT.C.": ("Euphonium", "sib", ""), "Bassin d'Arcachon": None,
        })
        self.assertEqual(lire_etiquette("EUPHONIUMT.C.")["cle"], "sol")

    def test_i_catalan(self):
        self.verifier({"Gran cassa i Plats": ("Grosse caisse", "", ""), "Caixa i Triangle": ("Percussions", "", ""), "Clarinette i": ("Clarinette", "sib", "1"),
                       "Trombone I": ("Trombone", "ut", "1")})

    def test_plusieurs_percussions(self):
        self.verifier({
            "Triangle, Tambourine": ("Percussions", "", ""), "Snare Drum & Cymbals": ("Percussions", "", ""),
            "Triangle, Claves, Cowbell.": ("Percussions", "", ""), "Big Concert Drum": ("Grosse caisse", "", ""),
            "Bongos y Congas": ("Percussions latines", "", ""), "Triangle": ("Triangle", "", ""),
            "Gran cassa e Piatti": ("Grosse caisse", "", ""), "Claves": None, "Plats": None,
        })
        self.assertLess(lire_etiquette("Triangle, Tambourine")["confiance"], 0.9)

    def test_seconde_percussion_entre_parentheses(self):
        # La partie de glockenspiel, où le musicien prend aussi le triangle : à vérifier.
        lu = lire_etiquette("Glockenspiel (Triangle)")
        self.assertEqual((lu["instrument"], lu["cle"]), ("Glockenspiel", "sol"))
        self.assertLess(lu["confiance"], 0.9)
        self.assertEqual(lire_etiquette("Percussion (Triangle, Tambourine)")["instrument"], "Percussions")

    def test_sigles(self):
        for texte in ("ss", "As", "Cl. 1", "C.A."):
            self.assertTrue(lire_etiquette(texte)["sigle"], texte)
        self.assertFalse(lire_etiquette("Bar.")["sigle"])

    def test_sigle_qui_est_aussi_une_note(self):
        """« Bs » et « As » : l'instrument quand ils sont seuls, la tonalité seulement après « in »."""
        for texte, attendu in {
            "BS": ("Saxophone baryton", "mib", ""), "Bs 1": ("Saxophone baryton", "mib", "1"),
            "AS": ("Saxophone alto", "mib", ""), "Trompete in As": ("Trompette", "lab", ""),
        }.items():
            lu = lire_etiquette(texte)
            self.assertEqual((lu["instrument"], lu["transposition"], lu["pupitre"]), attendu, texte)

    def test_tonalite_sans_instrument(self):
        for texte, attendu in {"Solo Part in B♭": "sib", "Instrumant Ut": "ut", "C Instruments": "ut", "Partie en Ut": "ut", "Part 2": None,
                               "Part I": None, "Solo Instrument": None, "Cornet in C": None}.items():
            self.assertEqual(etiquettes.lire_tonalite_seule(texte), attendu, texte)
