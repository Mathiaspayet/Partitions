"""
Découpage d'un import en œuvres et en parties (architecture §5.2 et §5.6.5).

Les analyses sont écrites à la main au format §5.1 : ces tests ne lisent aucun PDF.
"""
from django.test import TestCase
from PIL import Image

from importation import decoupage
from importation.analyse import hachage_perceptuel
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
        # Rien n'a été reconnu : tout le fichier est proposé, à vérifier, plutôt que passé sous silence.
        resultat = proposer(analyse(page("garde", portees=0, titre=None), page("vide", portees=0)), "Retraite.pdf")
        self.assertEqual(resume(resultat), [(0, 1, "partie", None, "", "", "o1")])
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.3)
        self.assertEqual(len(resultat["oeuvres"]), 1)
        self.assertEqual(resultat["oeuvres"][0]["titre"], "Retraite")
        self.assertEqual(resultat["oeuvres"][0]["confiance"]["titre"], 0.4)

    def test_pages_blanches(self):
        resultat = proposer(analyse(page("vide", portees=0), page("vide", portees=0)), "Retraite.pdf")
        self.assertEqual(resultat["segments"], [])
        # Rien n'a été lu, mais la page n'est pas blanche : elle est proposée, à vérifier.
        resultat = proposer(analyse(page("vide", portees=0, empreinte="b363cc9c26637998")), "Retraite.pdf")
        self.assertEqual(resume(resultat), [(0, 0, "partie", None, "", "", "o1")])
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.3)
        blanche = page("vide", portees=0, empreinte=hachage_perceptuel(Image.new("L", (80, 113), 255)))
        self.assertEqual(proposer(analyse(blanche), "Retraite.pdf")["segments"], [])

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


class MusiqueDouteuseTests(TestCase):
    """Une page de musique que la mesure des portées a manquée n'est jamais passée sous silence (§5.6.5, point 1)."""

    def test_page_illisible_apres_la_musique(self):
        resultat = proposer(analyse(
            page(instrument=TROMPETTE_2, titre="Danse du phare", debut=0.9),
            page("garde", portees=0),
        ), "Danse du phare.pdf")
        self.assertEqual(resume(resultat), [(0, 1, "partie", "Trompette", "sib", "2", "o1")])
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.5)

    def test_garde_et_page_blanche_restent_dehors(self):
        resultat = proposer(analyse(
            page("garde", portees=0, titre="Danse du phare"),
            page(instrument=TROMPETTE_2, debut=0.9),
            page("vide", portees=0),
            page("garde", portees=0, titre="Le vieux moulin"),
            page(instrument=TROMPETTE_2, titre="Le vieux moulin", debut=0.9),
        ), "lot.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(1, 1), (4, 4)])
        self.assertGreaterEqual(resultat["segments"][0]["confiance"], 0.9)

    def test_liste_d_instruments_entre_deux_oeuvres(self):
        liste = page("garde", portees=0)
        liste["entete"] = "Instrumentation : 2 flûtes, 1 hautbois, 3 clarinettes, 2 trompettes, 1 tuba"
        resultat = proposer(analyse(page(instrument=TROMPETTE_2, titre="Danse du phare", debut=0.9), liste), "a.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 0)])

    def test_musique_possible(self):
        douteuse = dict(page("garde", portees=0), musique_possible=True)
        resultat = proposer(analyse(douteuse, page(instrument=TROMPETTE_2, titre="Danse du phare")),
                            "Danse du phare - Trompette Sib 2.pdf")
        self.assertEqual(resume(resultat), [(0, 1, "partie", "Trompette", "sib", "2", "o1")])
        self.assertLessEqual(resultat["segments"][0]["confiance"], 0.5)

    def test_percussion_sur_une_ligne(self):
        cymbales = page(instrument=etiquette("Cymbales", cle="percussion"), titre="Danse du phare", debut=0.9)
        cymbales["portees"]["lignes_par_portee"] = [1] * 6
        segment, = proposer(analyse(cymbales), "a.pdf")["segments"]
        self.assertEqual((segment["type"], segment["instrument"], segment["cle"]), ("partie", "Cymbales", "percussion"))
        self.assertLessEqual(segment["confiance"], 0.6)
        bongos = page(instrument=etiquette("Percussions", cle="percussion"), titre="Danse du phare", debut=0.9)
        bongos["portees"]["lignes_par_portee"] = [2] * 6
        self.assertLessEqual(proposer(analyse(bongos), "a.pdf")["segments"][0]["confiance"], 0.6)
        bongos["instrument"] = None
        self.assertEqual(proposer(analyse(bongos), "a.pdf")["segments"][0]["cle"], "percussion")
        cymbales["instrument"] = None  # étiquette illisible : la clé se voit quand même
        self.assertEqual(proposer(analyse(cymbales), "a.pdf")["segments"][0]["cle"], "percussion")


def lue(nom, transposition, cle, *, tonalite=False, cle_ecrite=False, part=None, confiance=1.0, pupitre="", par_systeme=1):
    """Une page dont l'étiquette dit ce qui est écrit, et l'image la part de clés de sol."""
    une_page = page(instrument=dict(etiquette(nom, transposition, pupitre, confiance, cle), tonalite_ecrite=tonalite,
                                    cle_ecrite=cle_ecrite), titre="Danse du phare", debut=0.9, par_systeme=par_systeme)
    une_page["portees"]["cle_de_sol"] = part
    return une_page


class TonaliteEtCleTests(TestCase):
    """Ce qui est déduit de l'instrument cède à ce qui se voit ou s'écrit (§5.6.4)."""

    def lire(self, une_page, nom="Danse du phare.pdf"):
        segment, = proposer(analyse(une_page), nom)["segments"]
        return (segment["transposition"], segment["cle"]), segment["confiance"]

    def test_la_cle_dessinee(self):
        valeurs, confiance = self.lire(lue("Tuba", "sib", "sol", tonalite=True, part=0.0))
        self.assertEqual(valeurs, ("sib", "fa"))
        self.assertGreaterEqual(confiance, 0.9)
        valeurs, confiance = self.lire(lue("Trombone", "sib", "sol", tonalite=True, part=1.0))
        self.assertEqual((valeurs, confiance >= 0.9), (("sib", "sol"), True))

    def test_cuivre_grave_sans_tonalite_ecrite(self):
        valeurs, confiance = self.lire(lue("Euphonium", "ut", "fa", part=1.0))
        self.assertEqual(valeurs, ("sib", "sol"))
        self.assertLess(confiance, 0.9)
        self.assertEqual(self.lire(lue("Baryton", "sib", "sol", part=0.0))[0], ("ut", "fa"))
        self.assertEqual(self.lire(lue("Trombone", "ut", "fa", part=0.0))[0], ("ut", "fa"))

    def test_l_image_dement_la_cle_ecrite(self):
        valeurs, confiance = self.lire(lue("Trombone", "ut", "fa", tonalite=True, cle_ecrite=True, part=1.0))
        self.assertEqual(valeurs, ("ut", "sol"))
        self.assertLess(confiance, 0.9)

    def test_deux_cles_dans_la_partie(self):
        # Clarinette ou trombone, la moitié des portées sans clé de sol : l'image ne décide pas.
        for nom, transposition, cle in (("Clarinette", "sib", "sol"), ("Trombone", "ut", "fa")):
            valeurs, confiance = self.lire(lue(nom, transposition, cle, part=0.5))
            self.assertEqual(valeurs, (transposition, cle))
            self.assertLess(confiance, 0.9, nom)

    def test_les_deux_cles_d_un_clavier_se_confirment(self):
        for nom, part, par_systeme in (("Piano", 0.5, 2), ("Harpe", 0.42, 2), ("Orgue", 0.33, 3), ("Chœurs", 0.75, 3)):
            valeurs, confiance = self.lire(lue(nom, "ut", "sol", part=part, par_systeme=par_systeme))
            self.assertEqual(valeurs, ("ut", "sol"))
            self.assertGreaterEqual(confiance, 0.9, nom)
        # Aucune clé de sol sur deux portées par système : ce n'est pas la partie de piano annoncée.
        self.assertLess(self.lire(lue("Piano", "ut", "sol", part=0.0, par_systeme=2))[1], 0.9)

    def test_un_instrument_qui_change_de_cle(self):
        # Un violoncelle monte en clé de sol pour quelques lignes ; un alto n'en a pas, ou peu.
        for nom, cle, part in (("Violoncelle", "fa", 0.4), ("Alto (cordes)", "ut3", 0.0), ("Alto (cordes)", "ut3", 0.3)):
            valeurs, confiance = self.lire(lue(nom, "ut", cle, part=part))
            self.assertEqual(valeurs, ("ut", cle))
            self.assertGreaterEqual(confiance, 0.9, (nom, part))

    def test_un_instrument_aigu_sans_cle_de_sol(self):
        # Mauvaise étiquette, ou mesure fausse : la clé habituelle est gardée, mais la personne vérifie.
        valeurs, confiance = self.lire(lue("Flûte", "ut", "sol", part=0.0))
        self.assertEqual(valeurs, ("ut", "sol"))
        self.assertLess(confiance, 0.9)

    def test_une_cle_inhabituelle_se_verifie(self):
        # Une contrebasse toute en clé de sol : la clé vue est gardée, mais la personne vérifie, sauf si elle est écrite.
        for nom, cle in (("Contrebasse", "fa"), ("Guitare basse", "fa"), ("Alto (cordes)", "ut3")):
            valeurs, confiance = self.lire(lue(nom, "ut", cle, part=1.0))
            self.assertEqual(valeurs, ("ut", "sol"))
            self.assertLess(confiance, 0.9, nom)
        self.assertGreaterEqual(self.lire(lue("Violoncelle", "ut", "sol", cle_ecrite=True, part=1.0))[1], 0.9)

    def test_les_percussions_gardent_leur_cle(self):
        valeurs, confiance = self.lire(lue("Batterie", "", "percussion", part=0.0))
        self.assertEqual((valeurs, confiance >= 0.9), (("", "percussion"), True))

    def test_le_nom_du_fichier_ecrit_la_tonalite(self):
        valeurs, confiance = self.lire(lue("Cor", "fa", "sol", part=1.0), "Danse du phare - Cor Mib 1.pdf")
        self.assertEqual(valeurs, ("mib", "sol"))
        self.assertLess(confiance, 0.9)
        # Écrite sur la page, la tonalité ne bouge pas.
        self.assertEqual(self.lire(lue("Cor", "fa", "sol", tonalite=True), "Danse du phare - Cor Mib 1.pdf")[0],
                         ("fa", "sol"))
        # L'instrument du fichier ne remplace jamais celui de la page.
        self.assertEqual(self.lire(lue("Cor", "fa", "sol"), "Danse du phare - Saxhorn alto Mib.pdf")[0], ("fa", "sol"))

    def test_le_nom_du_fichier_ecrit_la_cle(self):
        nom = "Danse du phare - Trombone Sib (clé de sol).pdf"
        self.assertEqual(self.lire(lue("Trombone", "ut", "fa"), nom)[0], ("sib", "sol"))
        # L'image passe avant le nom du fichier.
        valeurs, confiance = self.lire(lue("Trombone", "sib", "sol", tonalite=True, part=0.0), nom)
        self.assertEqual(valeurs, ("sib", "fa"))
        self.assertLess(confiance, 0.9)

    def test_une_cle_seulement_deduite_n_est_pas_sure(self):
        self.assertLess(self.lire(lue("Tuba", "sib", "sol", tonalite=True))[1], 0.9)
        self.assertGreaterEqual(self.lire(lue("Clarinette", "sib", "sol", tonalite=True))[1], 0.9)

    def test_analyse_d_une_version_d_avant(self):
        ancienne = page(instrument=etiquette("Trombone", "ut", cle="fa"), titre="Danse du phare", debut=0.9)
        valeurs, confiance = self.lire(ancienne, "Danse du phare - Trombone Sib.pdf")
        self.assertEqual(valeurs, ("ut", "fa"))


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


class LecturesDouteusesTests(TestCase):
    """Ce que l'OCR a pu inventer est confronté au nom du fichier, et proposé à vérifier."""

    def proposer(self, nom_fichier="scan001.pdf", **champs):
        une_page = {**page(source="ocr", debut=0.95), "entete": "", **champs}
        resultat = proposer(analyse(une_page), nom_fichier)
        return resultat["oeuvres"][0], resultat["segments"][0]

    def test_sigle_a_confirmer(self):
        clarinette = dict(etiquette("Clarinette", "sib"), a_confirmer="sigle", texte="Cl")
        self.assertEqual(self.proposer(instrument=clarinette)[1]["instrument"], None)
        self.assertEqual(self.proposer("Danse du phare - Trombone.pdf", instrument=clarinette)[1]["instrument"], "Trombone")
        self.assertEqual(self.proposer("Danse du phare - Clarinette.pdf", instrument=clarinette)[1]["instrument"], "Clarinette")
        self.assertEqual(self.proposer(instrument=dict(clarinette, a_confirmer=None))[1]["instrument"], "Clarinette")

    def test_trait_ou_pupitre_un(self):
        trombone = dict(etiquette("Trombone", "ut", cle="fa"), a_confirmer="trait", texte="Bugle |")
        segment = self.proposer("Danse du phare - Trombone 1.pdf", instrument=trombone)[1]
        self.assertEqual(segment["pupitre"], "1")
        self.assertLess(segment["confiance"], 0.9)
        for nom in ("Danse du phare - Trombone 2.pdf", "Danse du phare - Trompette 1.pdf", "scan001.pdf"):
            self.assertEqual(self.proposer(nom, instrument=trombone)[1]["pupitre"], "", nom)

    def test_basse_en_cle_de_fa(self):
        # « Basse Si♭ » : un euphonium en clé de sol, un tuba en clé de fa.
        basse = dict(etiquette("Euphonium", "sib", confiance=0.6), tonalite_ecrite=True, cle_ecrite=False, en_cle_de_fa="Tuba")
        for part, attendu in ((1.0, ("Euphonium", "sol")), (0.0, ("Tuba", "fa"))):
            portees = {"nb": 6, "portees_par_systeme": 1, "lignes_par_portee": [5] * 6, "cle_de_sol": part}
            segment = self.proposer(instrument=basse, portees=portees)[1]
            self.assertEqual((segment["instrument"], segment["cle"]), attendu)
            self.assertLess(segment["confiance"], 0.9)

    def test_partie_pour_tout_instrument(self):
        segment = self.proposer(tonalite_seule="sib")[1]
        self.assertEqual((segment["instrument"], segment["transposition"]), (None, "sib"))
        self.assertLess(segment["confiance"], 0.9)
        self.assertEqual(self.proposer()[1]["transposition"], "")

    def test_partie_pour_tout_instrument_du_nom_de_fichier(self):
        oeuvre, segment = self.proposer("Danse du phare - Instruments en Sib.pdf")
        self.assertEqual((oeuvre["titre"], segment["instrument"], segment["transposition"]), ("Danse du phare", None, "sib"))

    def test_etiquette_en_debris(self):
        # « cie 4 Hautbois ~e lu » : le nom du fichier est plus sûr ; une lecture nette garde raison.
        flute = etiquette("Flûte", "ut", "2", confiance=0.4)
        segment = self.proposer("Danse du phare - Flutes 1 & 2.pdf", instrument=flute)[1]
        self.assertEqual((segment["instrument"], segment["pupitre"]), ("Flûte", "1 & 2"))
        self.assertLess(segment["confiance"], 0.9)
        segment = self.proposer("Danse du phare - Flutes 1 & 2.pdf", instrument=dict(flute, confiance=0.95))[1]
        self.assertEqual(segment["pupitre"], "2")
        self.assertEqual(self.proposer(instrument=flute)[1]["pupitre"], "2")
        # « Corno in E » (0,7) à côté de « Cor 1 », où la tonalité n'est pas écrite : la page en dit plus.
        cor = dict(etiquette("Cor", "mi", "1", confiance=0.7), tonalite_ecrite=True, cle_ecrite=False)
        self.assertEqual(self.proposer("Danse du phare - Cor 1.pdf", instrument=cor)[1]["transposition"], "mi")

    def test_deux_instruments_au_choix(self):
        # Deux étiquettes sur la page, la première suivie d'un débris : le nom du fichier désigne l'une des deux.
        grave = etiquette("Contrebasse", "ut", confiance=0.9, cle="fa")
        for entete, attendu in (("Bass Guitar ;~ en e | ou Contrebasse", "Guitare basse"), ("ou Contrebasse", "Contrebasse")):
            segment = self.proposer("Danse du phare - Guitare basse.pdf", instrument=grave, entete=entete)[1]
            self.assertEqual(segment["instrument"], attendu)
            self.assertLess(segment["confiance"], 0.9)

    def test_compositeur_mal_lu(self):
        for surete, confiance in ((None, 0.8), (0.95, 0.8), (0.78, 0.5)):
            oeuvre = self.proposer(titre="Danse du phare", compositeur="Ada Fontaine", compositeur_confiance=surete)[0]
            self.assertEqual((oeuvre["compositeur"], oeuvre["confiance"]["compositeur"]), ("Ada Fontaine", confiance))

    def test_credits_sans_titre(self):
        oeuvre = self.proposer("Danse du phare.pdf", compositeur="Ada Fontaine", arrangeur="Jean Duroc")[0]
        self.assertEqual((oeuvre["titre"], oeuvre["compositeur"], oeuvre["arrangeur"]),
                         ("Danse du phare", "Ada Fontaine", "Jean Duroc"))

    def test_titre_fait_d_un_tempo(self):
        # « Misterioso » en grand : le titre, mais à confirmer, sauf si le nom du fichier le dit aussi.
        for nom, confiance in (("scan005.pdf", 0.85), ("Misterioso - Clarinette 1.pdf", 0.95)):
            resultat = proposer(analyse(page(instrument=CLARINETTE_1, titre="Misterioso", debut=0.9)), nom)
            self.assertEqual(resultat["oeuvres"][0]["titre"], "Misterioso")
            self.assertEqual(resultat["oeuvres"][0]["confiance"]["titre"], confiance, nom)

    def test_titre_du_pdf_garde_entier(self):
        resultat = proposer(analyse(page(instrument=CLARINETTE_1, titre="Xy Bright Harbour", debut=0.9)), "Bright Harbour.pdf")
        self.assertEqual(resultat["oeuvres"][0]["titre"], "Xy Bright Harbour")

    def test_titre_confirme_par_le_nom_du_fichier(self):
        for lu, attendu in ((None, "DANSE DU PHARE"), ("- Pasodoble -", "DANSE DU PHARE"),
                            ("R. V. DANSE DU PHARE", "DANSE DU PHARE"), ("Carnet de bal", "Carnet de bal")):
            oeuvre = self.proposer("Danse du phare - Trombone 1.pdf", titre=lu, entete=f"{lu} | DANSE DU PHARE")[0]
            self.assertEqual(oeuvre["titre"], attendu, lu)
            self.assertLess(oeuvre["confiance"]["titre"], 0.9, lu)


class TitresVoisinsTests(TestCase):
    def test_un_titre_contenu_dans_l_autre(self):
        # « Blue Harbour » après « Old Blue Harbour » : deux morceaux s'ils ne sont pas du même auteur.
        for auteur, titres in (("Jean Duroc", ["Old Blue Harbour", "Blue Harbour"]), ("Ada Fontalne", ["Old Blue Harbour"]),
                               (None, ["Old Blue Harbour"])):
            resultat = proposer(analyse(page(titre="Old Blue Harbour", compositeur="Ada Fontaine", instrument=CLARINETTE_1, debut=0.9),
                                        page(titre="Blue Harbour", compositeur=auteur, instrument=CLARINETTE_1, debut=0.6)), "lot.pdf")
            self.assertEqual([o["titre"] for o in resultat["oeuvres"]], titres, auteur)


class ConducteurDuNomDeFichierTests(TestCase):
    """« … - Conducteur.pdf » : un seul conducteur, sauf s'il en commence vraiment un autre."""

    def conducteur(self, titre=None, debut=0.0, compositeur=None, **champs):
        return page("conducteur", 16, 16, titre=titre, debut=debut, compositeur=compositeur, **champs)

    def test_un_texte_pris_pour_un_titre(self):
        pages = [self.conducteur("Danse du phare", 0.95, "Ada Fontaine"), self.conducteur(),
                 self.conducteur("Tutti, senza sordino", 0.7), self.conducteur()]
        resultat = proposer(analyse(*pages), "Danse du phare - Conducteur.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 3)])
        self.assertLess(resultat["segments"][0]["confiance"], 0.9)
        self.assertEqual(len(proposer(analyse(*pages), "Danse du phare.pdf")["segments"]), 2)

    def test_recueil_de_conducteurs_sans_compositeur(self):
        # Chaque titre est aussi gros, et la musique commence aussi bas que sur la première page : quatre morceaux.
        def premiere(titre, hauteur=0.0164, y=0.155):
            une_page = dict(self.conducteur(titre, 0.6), blocs=[{"zone": "entete", "texte": titre, "hauteur": hauteur}])
            une_page["portees"] = dict(une_page["portees"], y_premiere=y)
            return une_page

        titres = ("Le Moulin gris", "Sur le quai", "Vent du large", "La Barque rouge")
        resultat = proposer(analyse(*map(premiere, titres)), "Concert de printemps - Conducteur.pdf")
        self.assertEqual([o["titre"] for o in resultat["oeuvres"]], list(titres))
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 0), (1, 1), (2, 2), (3, 3)])
        self.assertTrue(all(s["confiance"] < 0.9 for s in resultat["segments"]))  # ou les mouvements d'une même œuvre
        # Une indication en petit, ou au-dessus d'une musique qui commence en haut de la page : le même conducteur.
        for champs in ({"hauteur": 0.011}, {"y": 0.08}):
            resultat = proposer(analyse(premiere("Le Moulin gris"), premiere("Tutti, senza sordino", **champs)), "Concert - Conducteur.pdf")
            self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 1)], champs)
            self.assertLess(resultat["segments"][0]["confiance"], 0.9)

    def test_page_ou_peu_d_instruments_jouent(self):
        pages = [self.conducteur("Danse du phare", 0.95, "Ada Fontaine"), page("partie", 4, 2), self.conducteur()]
        resultat = proposer(analyse(*pages), "Danse du phare - Conducteur.pdf")
        self.assertEqual([(s["debut"], s["fin"], s["type"]) for s in resultat["segments"]], [(0, 2, "conducteur")])

    def test_deux_conducteurs_ou_des_parties(self):
        premier, second = self.conducteur("Danse du phare", 0.95, "Ada Fontaine"), self.conducteur("Le vieux moulin", 0.95, "Louis Marchal")
        resultat = proposer(analyse(premier, self.conducteur(), second), "Concert - Conducteur.pdf")
        self.assertEqual([(s["debut"], s["fin"]) for s in resultat["segments"]], [(0, 1), (2, 2)])
        partie = page(titre="Danse du phare", instrument=CLARINETTE_1, debut=0.95)
        resultat = proposer(analyse(premier, self.conducteur(), partie), "Danse du phare - Conducteur.pdf")
        self.assertEqual([(s["debut"], s["fin"], s["type"]) for s in resultat["segments"]],
                         [(0, 1, "conducteur"), (2, 2, "partie")])
