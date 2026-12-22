"""
Découpage d'un import en œuvres et en parties (architecture §5.2 et §5.6.5).

Les analyses sont écrites à la main au format §5.1 : ces tests ne lisent aucun PDF.
"""
from django.test import TestCase

from importation import decoupage
from importation.decoupage import choisir_etiquette, proposer
from importation.titres import titre_du_fichier, titres_pareils

from bibliotheque.tests.outils import creer_oeuvre, creer_partie


def etiquette(nom, transposition="", pupitre="", confiance=1.0, cle="sol"):
    return {"nom": nom, "transposition": transposition, "pupitre": pupitre, "cle": cle,
            "texte": f"{nom} {pupitre}".strip(), "confiance": confiance}


def page(type_="partie", portees=6, par_systeme=1, instrument=None, titre=None, numero=None, debut=0.0,
         source="pdf", empreinte=None, compositeur=None, arrangeur=None):
    """Une page d'analyse §5.1 (les champs utiles au découpage)."""
    return {
        "source_texte": source, "type": type_, "titre": titre, "numero_page": numero,
        "debut_probable": debut, "instrument": instrument, "compositeur": compositeur, "arrangeur": arrangeur,
        "empreinte": empreinte,
        "portees": {"nb": portees, "portees_par_systeme": par_systeme, "lignes_par_portee": [5] * portees}
        if portees else None,
    }


def analyse(*pages, signets=None):
    numerotees = []
    for index, une_page in enumerate(pages):
        numerotees.append(dict(une_page, index=index))
    return {"version": 1, "duree_ms": 0, "signets": signets or [], "pages": numerotees}


def resume(proposition):
    return [(s["debut"], s["fin"], s["type"], s["instrument"], s["transposition"], s["pupitre"], s["oeuvre"])
            for s in proposition["segments"]]


CLARINETTE_1 = etiquette("Clarinette", "sib", "1")
TROMPETTE_2 = etiquette("Trompette", "sib", "2")


class FormatTests(TestCase):
    def test_deux_parties_d_un_fichier_vectoriel(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, titre="Marche des Volontaires", compositeur="Louis Ganne", debut=0.95),
            page(instrument=CLARINETTE_1, numero=2),
            page(instrument=TROMPETTE_2, titre="Marche des Volontaires", compositeur="Louis Ganne", debut=0.95),
            page(instrument=TROMPETTE_2, numero=2),
        ), "marche.pdf")
        self.assertEqual(set(resultat), {"oeuvres", "segments", "ensembles"})
        self.assertEqual(resume(resultat), [
            (0, 1, "partie", "Clarinette", "sib", "1", "o1"),
            (2, 3, "partie", "Trompette", "sib", "2", "o1"),
        ])
        oeuvre = resultat["oeuvres"][0]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"]), ("Marche des Volontaires", "Louis Ganne"))
        self.assertEqual(oeuvre["confiance"]["titre"], 0.95)
        self.assertEqual(set(oeuvre), {"cle", "existante", "titre", "sous_titre", "compositeur", "arrangeur",
                                       "parolier", "genre", "tonalite", "annee", "editeur", "confiance", "candidats"})
        for segment in resultat["segments"]:
            self.assertEqual(set(segment), {"debut", "fin", "oeuvre", "type", "instrument", "transposition", "cle",
                                            "pupitre", "tonalite", "libelle", "copie_de", "ecarte", "remplace",
                                            "confiance"})
            self.assertGreaterEqual(segment["confiance"], 0.9)
            self.assertEqual(segment["cle"], "sol")
            self.assertFalse(segment["ecarte"])

    def test_sans_page_de_musique(self):
        resultat = proposer(analyse(page("garde", portees=0, titre=None), page("vide", portees=0)), "Retraite.pdf")
        self.assertEqual(resultat["segments"], [])
        self.assertEqual(len(resultat["oeuvres"]), 1)
        self.assertEqual(resultat["oeuvres"][0]["titre"], "Retraite")
        self.assertEqual(resultat["oeuvres"][0]["confiance"]["titre"], 0.4)

    def test_analyse_vide(self):
        resultat = proposer({"pages": []}, "rien.pdf")
        self.assertEqual(resultat["segments"], [])


class CoupuresTests(TestCase):
    def test_page_de_garde_et_liste_non_couvertes(self):
        resultat = proposer(analyse(
            page("garde", portees=0, titre="Retraite aux flambeaux", compositeur="Jean Martin"),
            page("garde", portees=0),  # liste d'instrumentation
            page(instrument=CLARINETTE_1, debut=0.9),
            page(instrument=TROMPETTE_2, debut=0.9),
        ), "lot.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(2, 2), (3, 3)])
        # Le titre vient de la page de garde (§5.6.5, point 1).
        self.assertEqual(resultat["oeuvres"][0]["titre"], "Retraite aux flambeaux")
        self.assertEqual(resultat["oeuvres"][0]["compositeur"], "Jean Martin")

    def test_conducteur_un_seul_segment(self):
        conducteur = dict(par_systeme=5, portees=10)
        resultat = proposer(analyse(
            page(titre="Marche", debut=0.9, **conducteur),
            # Un nom d'instrument mal lu en titre sur une page numérotée ne coupe pas.
            page(titre="ORIO NE", numero=2, debut=0.6, **conducteur),
            page(numero=3, **conducteur),
            page(instrument=CLARINETTE_1, titre="Marche", debut=0.9),
        ), "marche.pdf")
        self.assertEqual(resume(resultat), [
            (0, 2, "conducteur", None, "", "", "o1"),
            (3, 3, "partie", "Clarinette", "sib", "1", "o1"),
        ])
        self.assertEqual(len(resultat["oeuvres"]), 1)
        # La page 2 ressemblait à un début (score 0,6) : le conducteur est à vérifier.
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.7)
        sans_doute = proposer(analyse(
            page(titre="Marche", debut=0.9, **conducteur),
            page(titre="ORIO NE", numero=2, debut=0.2, **conducteur),
        ), "marche.pdf")
        self.assertEqual(len(sans_doute["segments"]), 1)
        self.assertGreaterEqual(sans_doute["segments"][0]["confiance"], 0.9)

    def test_conducteur_d_une_autre_oeuvre(self):
        conducteur = dict(par_systeme=5, portees=10)
        resultat = proposer(analyse(
            page(titre="Marche", debut=0.9, **conducteur),
            page(titre="Valse", debut=0.9, **conducteur),
        ), "conducteurs.pdf")
        self.assertEqual([(s["debut"], s["fin"], s["oeuvre"]) for s in resultat["segments"]], [(0, 0, "o1"), (1, 1, "o2")])
        self.assertEqual([o["titre"] for o in resultat["oeuvres"]], ["Marche", "Valse"])

    def test_signets(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1),
            page(instrument=CLARINETTE_1),
            page(instrument=TROMPETTE_2),
            signets=[{"titre": "Clarinette", "page": 0}, {"titre": "Trompette", "page": 2}],
        ), "Marche.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 1), (2, 2)])
        # Coupure due au signet : 0,95.
        self.assertEqual(resultat["segments"][0]["confiance"], 0.95)

    def test_signets_titres_d_oeuvres(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1),
            page(instrument=CLARINETTE_1),
            signets=[{"titre": "Marche", "page": 0}, {"titre": "Valse", "page": 1}],
        ), "lot.pdf")
        self.assertEqual([o["titre"] for o in resultat["oeuvres"]], ["Marche", "Valse"])
        self.assertEqual(resultat["oeuvres"][0]["confiance"]["titre"], 0.85)

    def test_etiquette_d_un_autre_instrument(self):
        # Pas de score de début, mais une étiquette nette d'un autre instrument sur une page non numérotée.
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, debut=0.9),
            page(instrument=TROMPETTE_2, debut=0.2),
        ), "lot.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 0), (1, 1)])
        self.assertLessEqual(resultat["segments"][1]["confiance"], 0.75)
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.75)  # sa fin est aussi incertaine

    def test_page_numerotee_garde_son_segment(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, debut=0.9),
            page(instrument=TROMPETTE_2, numero=2, debut=0.1),  # en-tête courant mal lu
        ), "lot.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 1)])
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.6)

    def test_page_interieure_qui_ressemble_a_un_debut(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, debut=0.9),
            page(debut=0.4),
        ), "lot.pdf")
        self.assertEqual(len(resultat["segments"]), 1)
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.7)

    def test_copie_en_double(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, debut=0.9, empreinte="f0f0f0f0f0f0f0f0"),
            page(instrument=CLARINETTE_1, empreinte="0f0f0f0f0f0f0f0f"),
            page(instrument=CLARINETTE_1, debut=0.2, empreinte="f0f0f0f0f0f0f0f1"),  # même première page
            page(instrument=CLARINETTE_1, empreinte="0f0f0f0f0f0f0f0f"),
        ), "lot.pdf")
        segments = resultat["segments"]
        self.assertEqual([(s["debut"], s["fin"]) for s in segments], [(0, 1), (2, 3)])
        self.assertIsNone(segments[0]["copie_de"])
        self.assertEqual(segments[1]["copie_de"], 0)
        self.assertTrue(segments[1]["ecarte"])
        self.assertGreaterEqual(segments[1]["confiance"], 0.9)

    def test_deux_pupitres_differents_ne_sont_pas_des_copies(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, debut=0.9, empreinte="f0f0f0f0f0f0f0f0"),
            page(instrument=etiquette("Clarinette", "sib", "2"), debut=0.9, empreinte="f0f0f0f0f0f0f0f0"),
        ), "lot.pdf")
        self.assertEqual([s["copie_de"] for s in resultat["segments"]], [None, None])


class TypesTests(TestCase):
    def test_grille_et_paroles(self):
        resultat = proposer(analyse(
            page("grille", portees=0, titre="Summer Nights"),
            page("grille", portees=0, titre="Summer Nights (suite)"),
            page("paroles", portees=0, titre="Blue Moon"),
        ), "pop.pdf")
        self.assertEqual(resume(resultat), [
            (0, 1, "grille", None, "", "", "o1"),
            (2, 2, "paroles", None, "", "", "o2"),
        ])
        self.assertEqual([s["confiance"] for s in resultat["segments"]], [0.9, 0.9])
        # Lu par OCR (scan) : moins sûr.
        scan = proposer(analyse(page("grille", portees=0, titre="Summer Nights", source="ocr")), "pop.pdf")
        self.assertEqual(scan["segments"][0]["confiance"], 0.8)

    def test_type_majoritaire(self):
        resultat = proposer(analyse(
            page("lead_sheet", titre="Blue Moon", debut=0.9),
            page("partie"),
            page("lead_sheet"),
        ), "pop.pdf")
        self.assertEqual(resume(resultat), [(0, 2, "lead_sheet", None, "", "", "o1")])
        # Une lead sheet sans instrument écrit est normale.
        self.assertEqual(resultat["segments"][0]["confiance"], 0.85)

    def test_partie_sans_etiquette(self):
        resultat = proposer(analyse(page(debut=0.9, titre="Marche")), "marche.pdf")
        self.assertIsNone(resultat["segments"][0]["instrument"])
        self.assertEqual(resultat["segments"][0]["confiance"], 0.3)

    def test_etiquette_du_nom_de_fichier(self):
        resultat = proposer(analyse(page(debut=0.9, titre="Marche")), "Marche_Clarinette_Sib_2.pdf")
        segment = resultat["segments"][0]
        self.assertEqual((segment["instrument"], segment["transposition"], segment["pupitre"]), ("Clarinette", "sib", "2"))
        self.assertLess(segment["confiance"], 0.9)  # un nom de fichier se vérifie


class NomDuFichierTests(TestCase):
    """Le nom du fichier : un appui quand la page se tait, un doute quand il la contredit (§5.6.5)."""

    BARYTON = etiquette("Saxophone baryton", "mib")

    def proposer_une_page(self, nom_fichier, entete="", **options):
        options = {"instrument": self.BARYTON, "titre": "Danse du phare", "debut": 0.95, **options}
        return proposer(analyse(dict(page(**options), entete=entete)), nom_fichier)

    def confiance(self, nom_fichier, **options):
        return self.proposer_une_page(nom_fichier, **options)["segments"][0]["confiance"]

    def test_nom_d_accord_ou_sans_rapport(self):
        for nom in ("Danse du phare - Sax baryton.pdf", "Danse du phare.pdf", "Sax bariton.pdf", "DANSE SAX BARITON.pdf",
                    "scan001.pdf", "IMG_20310112.pdf", "marche.pdf", "Repertoire 2031 Sax baryton.pdf",
                    "Danse du phare Sax baryton (2).pdf"):
            self.assertGreaterEqual(self.confiance(nom), 0.9, nom)

    def test_autre_instrument(self):
        for nom in ("Danse du phare - Clarinette.pdf", "Danse du phare Sax alto.pdf", "Trompette 1.pdf"):
            self.assertLess(self.confiance(nom), 0.7, nom)
        # « Baryton » lu sur la page (le cuivre), « Sax baryton » dans le nom : l'un des deux est faux.
        self.assertLess(self.confiance("Danse du phare - Sax baryton.pdf", instrument=etiquette("Baryton", "sib")), 0.7)

    def test_instrument_dit_moins_precisement(self):
        self.assertGreaterEqual(self.confiance("Danse du phare - Baryton.pdf"), 0.9)

    def test_instrument_dans_le_titre(self):
        self.assertGreaterEqual(self.confiance("Danse du tambour.pdf", titre="Danse du tambour"), 0.9)
        self.assertGreaterEqual(self.confiance("Tambour battant.pdf", titre="Tambour battant"), 0.9)

    def test_titre_qui_finit_par_un_instrument(self):
        # Le nom entier du fichier est le titre lu : rien ne se contredit.
        clarinette = etiquette("Clarinette", "sib", "1")
        for titre in ("Les trois cloches", "Ma vieille guitare", "Jingle Bells"):
            self.assertGreaterEqual(self.confiance(f"{titre}.pdf", titre=titre, instrument=clarinette), 0.9, titre)
            # Titre non lu : le nom entier est repris.
            proposition = self.proposer_une_page(f"{titre}.pdf", titre=None, instrument=clarinette)
            self.assertEqual(proposition["oeuvres"][0]["titre"], titre)
            self.assertGreaterEqual(proposition["segments"][0]["confiance"], 0.9)
        # Même avec une séparation, si la page dit que le mot est au titre.
        self.assertGreaterEqual(self.confiance("Les trois - cloches.pdf", titre="Les trois cloches",
                                               instrument=clarinette), 0.9)
        # « Danse du phare » est le titre lu : le mot qui reste désigne bien l'instrument du fichier.
        self.assertLess(self.confiance("Danse du phare clarinette.pdf"), 0.7)

    def test_autre_titre(self):
        proposition = self.proposer_une_page("Paper boats - Sax baryton.pdf", titre="The Harbour Lights")
        self.assertLess(proposition["segments"][0]["confiance"], 0.9)
        self.assertLess(proposition["oeuvres"][0]["confiance"]["titre"], 0.9)
        # Le titre du nom de fichier est écrit ailleurs dans l'en-tête : ce n'est pas la bonne ligne qui
        # a été prise pour le titre.
        self.assertLess(self.confiance("Paper boats.pdf", titre="The Harbour Lights",
                                       entete="The Harbour Lights | PAPER BOATS | Eb Baritone Sax"), 0.7)

    def test_titre_a_une_lettre_pres(self):
        proposition = self.proposer_une_page("Tarambouska Sax baryton.pdf", titre="Taramb ska", source="ocr")
        self.assertLess(proposition["segments"][0]["confiance"], 0.9)
        self.assertEqual(proposition["oeuvres"][0]["titre"], "Taramb ska")  # rien n'est deviné

    def test_autre_pupitre_ou_autre_tonalite(self):
        self.assertLess(self.confiance("Danse du phare Clarinette Sib 2.pdf", instrument=CLARINETTE_1), 0.9)
        self.assertLess(self.confiance("Danse du phare Clarinette Sib 2.pdf",
                                       instrument=etiquette("Clarinette", "sib")), 0.9)
        self.assertLess(self.confiance("Danse du phare Euphonium en Ut.pdf",
                                       instrument=etiquette("Euphonium", "sib")), 0.9)

    def test_classeur_non_concerne(self):
        # Plusieurs œuvres ou plusieurs parties : le nom du fichier ne parle pas de chacune.
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, titre="Marche", debut=0.95),
            page(instrument=TROMPETTE_2, titre="Marche", debut=0.95),
        ), "Marche - Clarinette et trompette.pdf")
        self.assertTrue(all(s["confiance"] >= 0.9 for s in resultat["segments"]))
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, titre="Marche", debut=0.95),
            page(instrument=CLARINETTE_1, titre="Valse", debut=0.95),
        ), "Paper boats - Clarinette 1.pdf")
        self.assertTrue(all(s["confiance"] >= 0.9 for s in resultat["segments"]))

    def test_titre_repris_du_nom(self):
        proposition = self.proposer_une_page("Danse_du_phare-Sax_baryton (2).pdf", titre=None)
        self.assertEqual(proposition["oeuvres"][0]["titre"], "Danse du phare")
        self.assertLess(proposition["oeuvres"][0]["confiance"]["titre"], 0.9)

    def test_pupitre_jamais_pris_a_un_numero_de_copie(self):
        for nom in ("Danse du phare Sax baryton (2).pdf", "02 - Danse du phare Sax baryton.pdf", "Valse 2 Sax baryton.pdf"):
            segment = self.proposer_une_page(nom, instrument=None)["segments"][0]
            self.assertEqual((segment["instrument"], segment["pupitre"]), ("Saxophone baryton", ""), nom)

    def test_espaces_du_titre_reparees(self):
        self.assertEqual(self.proposer_une_page("Phare Sax baryton.pdf", titre="Ph are")["oeuvres"][0]["titre"], "Phare")
        # Sans nom de fichier utile, l'en-tête courant des pages suivantes sert d'appui.
        resultat = proposer(analyse(
            page(instrument=self.BARYTON, titre="Ph are", debut=0.95, source="ocr"),
            page(instrument=self.BARYTON, titre="Phare", numero=2, source="ocr"),
            page(instrument=self.BARYTON, titre="Phare", numero=3, source="ocr"),
        ), "scan001.pdf")
        self.assertEqual(resultat["oeuvres"][0]["titre"], "Phare")
        self.assertEqual(len(resultat["segments"]), 1)

    def test_parolier(self):
        une_page = dict(page(instrument=self.BARYTON, titre="Danse", compositeur="Ada Fontaine", debut=0.95),
                        parolier="Paul Rivière")
        self.assertEqual(proposer(analyse(une_page), "lot.pdf")["oeuvres"][0]["parolier"], "Paul Rivière")


class DeuxPartiesSurUnePageTests(TestCase):
    """Deux demi-pages, chacune avec son en-tête (§5.6.5, point 9) : une page n'est qu'à une partie."""

    def proposer_page(self, nom_fichier, **seconde):
        une_page = page(instrument=etiquette("Saxophone alto", "mib"), titre="Danse du phare", debut=0.95)
        une_page["seconde_partie"] = {**etiquette("Saxophone baryton", "mib"), "titre": "Danse du phare", **seconde}
        return proposer(analyse(une_page), nom_fichier)

    def test_celle_du_nom_de_fichier(self):
        segment = self.proposer_page("Danse du phare Sax baryton.pdf")["segments"][0]
        self.assertEqual((segment["instrument"], segment["debut"], segment["fin"]), ("Saxophone baryton", 0, 0))
        self.assertLess(segment["confiance"], 0.6)

    def test_celle_du_haut_sans_indication(self):
        for nom in ("scan001.pdf", "Danse du phare Sax alto.pdf", "Danse du phare Clarinette.pdf"):
            segment = self.proposer_page(nom)["segments"][0]
            self.assertEqual(segment["instrument"], "Saxophone alto", nom)
            self.assertLess(segment["confiance"], 0.6, nom)

    def test_titre_de_la_partie_choisie(self):
        proposition = self.proposer_page("Sax baryton.pdf", titre="Paper Boats")
        self.assertEqual(proposition["oeuvres"][0]["titre"], "Paper Boats")
        # Le même titre, moins bien lu en bas de page : celui du haut est gardé.
        proposition = self.proposer_page("Sax baryton.pdf", titre="Danse du phar")
        self.assertEqual(proposition["oeuvres"][0]["titre"], "Danse du phare")
        self.assertEqual(self.proposer_page("scan.pdf", titre="Valse")["oeuvres"][0]["titre"], "Danse du phare")


class EtiquettesTests(TestCase):
    def test_choisir_etiquette(self):
        self.assertIsNone(choisir_etiquette([None, None]))
        # La première page compte double.
        choisie = choisir_etiquette([etiquette("Cor", "fa", "1", 0.9), etiquette("Trompette", "sib", "1", 0.7), None])
        self.assertEqual(choisie["nom"], "Cor")
        # Plusieurs pages d'un même instrument l'emportent sur une première page douteuse.
        choisie = choisir_etiquette([etiquette("Cor", "fa", "", 0.5)] + [etiquette("Trompette", "sib", "1", 0.95)] * 3)
        self.assertEqual(choisie["nom"], "Trompette")

    def test_pupitre_repris_d_une_autre_page(self):
        # « 1re » mal lu en tête de partie, relu correctement sur l'en-tête courant de la page 2.
        choisie = choisir_etiquette([etiquette("Clarinette", "sib", "", 0.95), etiquette("Clarinette", "sib", "1", 0.9)])
        self.assertEqual(choisie["pupitre"], "1")
        # Pas repris d'une lecture peu sûre ou d'une autre transposition.
        choisie = choisir_etiquette([etiquette("Clarinette", "sib", "", 0.95), etiquette("Clarinette", "sib", "2", 0.6)])
        self.assertEqual(choisie["pupitre"], "")
        choisie = choisir_etiquette([etiquette("Clarinette", "sib", "", 0.95), etiquette("Clarinette", "mib", "2", 0.9)])
        self.assertEqual(choisie["pupitre"], "")

    def test_pupitre_lu_sur_une_page_seulement(self):
        resultat = proposer(analyse(
            page(instrument=etiquette("Clarinette", "sib", "", 0.95), debut=0.9),
            page(instrument=CLARINETTE_1, numero=2),
        ), "lot.pdf")
        segment = resultat["segments"][0]
        self.assertEqual(segment["pupitre"], "1")
        self.assertEqual(segment["confiance"], 0.85)  # à vérifier d'un coup d'œil, pas en masse


class OeuvresTests(TestCase):
    def test_titres_pareils(self):
        self.assertTrue(titres_pareils("Summer Nights", "SUMMER NIGHTS (suite)"))
        self.assertTrue(titres_pareils("Marche des Volontaires", "Marche des Volontalres"))  # erreur d'OCR
        self.assertFalse(titres_pareils("Marche", "Valse"))
        self.assertFalse(titres_pareils("", "Valse"))
        self.assertFalse(titres_pareils("Danse hongroise n° 5", "Danse hongroise n° 6"))
        self.assertTrue(titres_pareils("Danse hongroise n° 5", "Danse hongroise n° 5 (suite)"))

    def test_un_titre_deja_vu_rejoint_son_oeuvre(self):
        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, titre="Marche", debut=0.9),
            page(instrument=CLARINETTE_1, titre="Valse", debut=0.9),
            page(instrument=TROMPETTE_2, titre="Marche", debut=0.9, compositeur="Louis Ganne"),
        ), "lot.pdf")
        self.assertEqual([s["oeuvre"] for s in resultat["segments"]], ["o1", "o2", "o1"])
        self.assertEqual(len(resultat["oeuvres"]), 2)
        # Le compositeur lu plus loin complète l'œuvre.
        self.assertEqual(resultat["oeuvres"][0]["compositeur"], "Louis Ganne")

    def test_confiance_d_un_titre_lu_par_ocr(self):
        def confiance(nb_pages):
            pages = [page(instrument=CLARINETTE_1, titre="Liberty Parade", debut=0.9, source="ocr")]
            pages += [page(instrument=TROMPETTE_2, titre="Liberty Parade", debut=0.9, source="ocr")] * (nb_pages - 1)
            return proposer(analyse(*pages), "lot.pdf")["oeuvres"][0]["confiance"]["titre"]

        self.assertEqual(confiance(1), 0.8)
        self.assertEqual(confiance(2), 0.85)
        self.assertEqual(confiance(3), 0.9)

    def test_coupure_sur_titre_lu_par_ocr_moins_sure(self):
        resultat = proposer(analyse(
            page("grille", portees=0, titre="Summer Nights", source="ocr"),
            page("grille", portees=0, titre="Blue Moon", source="ocr"),
        ), "pop.pdf")
        self.assertEqual(len(resultat["segments"]), 2)
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.85)

    def test_classeur_une_oeuvre_par_partie(self):
        pages = []
        for numero in range(5):
            pages.append(page(instrument=TROMPETTE_2, titre=f"Morceau numéro {numero}", debut=0.9))
            pages.append(page(instrument=TROMPETTE_2, numero=2))
        resultat = proposer(analyse(*pages), "classeur.pdf")
        self.assertEqual(len(resultat["oeuvres"]), 5)
        self.assertEqual(len(resultat["segments"]), 5)
        self.assertEqual([s["oeuvre"] for s in resultat["segments"]], [f"o{n}" for n in range(1, 6)])


class RapprochementTests(TestCase):
    def test_oeuvres_connues_en_dictionnaires(self):
        connues = [
            {"uuid": "11111111-1111-4111-8111-111111111111", "titre": "Marche des volontaires", "compositeur": "Ganne",
             "arrangeur": ""},
            {"uuid": "22222222-2222-4222-8222-222222222222", "titre": "Valse", "compositeur": "", "arrangeur": ""},
        ]
        resultat = proposer(analyse(page(instrument=CLARINETTE_1, titre="Marche des Volontaires",
                                         compositeur="Louis Ganne", debut=0.9)), "lot.pdf", oeuvres_connues=connues)
        oeuvre = resultat["oeuvres"][0]
        self.assertEqual([c["uuid"] for c in oeuvre["candidats"]], ["11111111-1111-4111-8111-111111111111"])
        self.assertEqual(oeuvre["existante"], "11111111-1111-4111-8111-111111111111")
        # Aucune partie existante à remplacer pour cette œuvre (pas dans la base).
        self.assertIsNone(resultat["segments"][0]["remplace"])

    def test_nouvelle_version_d_une_partie(self):
        oeuvre = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        ancienne = creer_partie(oeuvre, "Clarinette", transposition="sib", pupitre="1")
        creer_partie(oeuvre, "Clarinette", transposition="sib", pupitre="2")
        from bibliotheque.models import Oeuvre

        resultat = proposer(analyse(
            page(instrument=CLARINETTE_1, titre="Marche des Volontaires", compositeur="Louis Ganne", debut=0.9),
            page(instrument=TROMPETTE_2, titre="Marche des Volontaires", debut=0.9),
        ), "lot.pdf", oeuvres_connues=Oeuvre.objets_actifs.all())
        self.assertEqual(resultat["oeuvres"][0]["existante"], str(oeuvre.uuid))
        self.assertEqual(resultat["segments"][0]["remplace"], str(ancienne.uuid))
        self.assertIsNone(resultat["segments"][1]["remplace"])

    def test_sans_oeuvres_connues(self):
        resultat = proposer(analyse(page(instrument=CLARINETTE_1, titre="Marche", debut=0.9)), "lot.pdf")
        self.assertEqual(resultat["oeuvres"][0]["candidats"], [])
        self.assertIsNone(resultat["oeuvres"][0]["existante"])


class OutilsTests(TestCase):
    def test_distance_empreintes(self):
        self.assertEqual(decoupage.distance_empreintes("ff", "fe"), 1)
        self.assertEqual(decoupage.distance_empreintes(None, "fe"), 64)

    def test_titre_du_fichier(self):
        self.assertEqual(titre_du_fichier("marche_des-volontaires.pdf"), "Marche des volontaires")
        self.assertEqual(titre_du_fichier(""), "")
