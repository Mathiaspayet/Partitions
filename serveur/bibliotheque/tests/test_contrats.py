"""
Contrats partagés (architecture §15) : le côté Python parcourt TOUS les cas de chaque fichier de
contrats/. Le noyau Kotlin et le lecteur web passent les mêmes fichiers.
"""
import json
import re
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from bibliotheque import correspondance, identifiants, libelles, normalisation, ordre_lecture
from bibliotheque.models import ChoixPartie, Repertoire

from .outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre


def charger(nom):
    with open(Path(settings.PARTITIONS_CONTRATS) / nom, encoding="utf-8") as flux:
        return json.load(flux)


class CorrespondanceContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("correspondance.json")
        cls.instruments = {element["uuid"]: element for element in cls.contrat["instruments"]}

    def test_contrat_bien_rempli(self):
        self.assertGreaterEqual(len(self.contrat["correspond"]), 30)
        self.assertGreaterEqual(len(self.contrat["ma_partie"]), 30)
        noms = [cas["nom"] for cas in self.contrat["correspond"]] + [cas["nom"] for cas in self.contrat["ma_partie"]]
        self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")

    def test_tous_les_cas_correspond(self):
        for cas in self.contrat["correspond"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(
                    correspondance.correspond_donnees(cas["partie"], cas["pupitre"], self.instruments), cas["attendu"]
                )

    def test_tous_les_scenarios_ma_partie(self):
        for scenario in self.contrat["ma_partie"]:
            donnees = dict(scenario["donnees"], instruments=self.contrat["instruments"])
            for numero, demande in enumerate(scenario["demandes"]):
                with self.subTest(scenario=scenario["nom"], demande=numero):
                    self.assertEqual(
                        correspondance.ma_partie_donnees(
                            donnees, demande["utilisateur"], demande["oeuvre"], demande.get("ensemble")
                        ),
                        demande["attendu"],
                    )

    def test_les_trois_issues_sont_couvertes(self):
        attendus = {demande["attendu"] for scenario in self.contrat["ma_partie"] for demande in scenario["demandes"]}
        self.assertIn(None, attendus)
        self.assertIn(correspondance.TACET, attendus)
        self.assertTrue(any(isinstance(valeur, str) and valeur != correspondance.TACET for valeur in attendus))


class CorrespondanceBaseTests(TestCase):
    """Les mêmes règles appliquées aux objets de la base (correspond() et ma_partie())."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.harmonie = creer_ensemble("Harmonie")
        self.bigband = creer_ensemble("Big band")
        self.oeuvre = creer_oeuvre("Africa")
        Repertoire(ensemble=self.harmonie, oeuvre=self.oeuvre).save()
        self.trompette_1 = creer_partie(self.oeuvre, "Trompette", pupitre="1", transposition="sib")
        self.trompette_2 = creer_partie(self.oeuvre, "Trompette", pupitre="2", transposition="sib")
        self.trompettes_12 = creer_partie(self.oeuvre, "Trompette", pupitre="1 & 2", transposition="sib")
        self.grille = creer_partie(self.oeuvre, None, type="grille")

    def test_correspond_exact_combine_et_transposition(self):
        pupitre = creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="2")
        self.assertTrue(correspondance.correspond(self.trompette_2, pupitre))
        self.assertTrue(correspondance.correspond(self.trompettes_12, pupitre))
        self.assertFalse(correspondance.correspond(self.trompette_1, pupitre))
        # Une grille sans instrument va à tout pupitre de même transposition (ou sans transposition).
        self.assertTrue(correspondance.correspond(self.grille, pupitre))
        grille_mib = creer_partie(self.oeuvre, None, type="grille", transposition="mib")
        self.assertFalse(correspondance.correspond(grille_mib, pupitre))
        ut = creer_partie(self.oeuvre, "Trompette", pupitre="2", transposition="ut")
        self.assertFalse(correspondance.correspond(ut, pupitre))

    def test_ma_partie_prefere_le_pupitre_exact(self):
        creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="2")
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre, self.harmonie), self.trompette_2)
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre), self.trompette_2)

    def test_ma_partie_sans_numero_ouvre_la_premiere_quel_que_soit_l_ordre_d_arrivee(self):
        creer_pupitre(self.harmonie, self.camille, "Saxophone alto")
        for arrivee in (["1", "2", "1 & 2"], ["2", "1 & 2", "1"]):
            with self.subTest(arrivee=arrivee):
                oeuvre = creer_oeuvre("Libertango")
                parties = {
                    pupitre: creer_partie(oeuvre, "Saxophone alto", pupitre=pupitre, transposition="mib", ordre=rang * 10)
                    for rang, pupitre in enumerate(arrivee)
                }
                self.assertEqual(correspondance.ma_partie(self.camille, oeuvre, self.harmonie), parties["1"])

    def test_ma_partie_grille_a_defaut_puis_rien(self):
        creer_pupitre(self.harmonie, self.camille, "Flûte")
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre, self.harmonie), self.grille)
        self.grille.supprime = True
        self.grille.save()
        self.assertIsNone(correspondance.ma_partie(self.camille, self.oeuvre, self.harmonie))
        autre = creer_compte()
        self.assertIsNone(correspondance.ma_partie(autre, self.oeuvre))

    def test_choix_memorise_tacet_et_contexte(self):
        creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="2")
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.bigband, partie=None).save()
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=None, partie=self.trompette_1).save()
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre, self.bigband), correspondance.TACET)
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre, self.harmonie), self.trompette_1)
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre), self.trompette_1)

    def test_choix_suit_la_partie_remplacee_et_ignore_la_corbeille(self):
        nouvelle = creer_partie(self.oeuvre, "Trompette", pupitre="1", transposition="sib")
        self.trompette_1.remplacee_par = nouvelle
        self.trompette_1.save()
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, partie=self.trompette_1)
        choix.save()
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre), nouvelle)
        nouvelle.supprime = True
        nouvelle.save()
        creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="2")
        self.assertEqual(correspondance.ma_partie(self.camille, self.oeuvre), self.trompette_2)


class NormalisationContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("normalisation.json")

    def test_constantes_identiques(self):
        self.assertEqual(self.contrat["remplacements"], normalisation.REMPLACEMENTS)
        self.assertEqual(tuple(self.contrat["titre_tri"]["articles"]), tuple(normalisation.ARTICLES))
        self.assertEqual(self.contrat["titre_tri"]["longueur_nombres"], normalisation.LONGUEUR_NOMBRES)

    def test_tous_les_cas_normaliser(self):
        for entree, attendu in self.contrat["normaliser"]:
            with self.subTest(entree=entree):
                self.assertEqual(normalisation.normaliser(entree), attendu)

    def test_tous_les_cas_titre_tri(self):
        for entree, attendu in self.contrat["titre_tri_cas"]:
            with self.subTest(entree=entree):
                self.assertEqual(normalisation.titre_tri(entree), attendu)


class UuidContratTests(SimpleTestCase):
    FONCTIONS = {
        "favori": identifiants.uuid_favori,
        "choix_partie": identifiants.uuid_choix_partie,
        "lecture": identifiants.uuid_lecture,
        "morceau_archive": identifiants.uuid_morceau_archive,
    }

    def test_espaces(self):
        contrat = charger("uuid.json")
        self.assertEqual(contrat["espaces"]["favori"], str(identifiants.ESPACE_FAVORI))
        self.assertEqual(contrat["espaces"]["choix_partie"], str(identifiants.ESPACE_CHOIX))
        self.assertEqual(contrat["espaces"]["lecture"], str(identifiants.ESPACE_LECTURE))
        self.assertEqual(contrat["espaces"]["morceau_archive"], str(identifiants.ESPACE_MORCEAU_ARCHIVE))
        for nom, valeur in contrat["espaces"].items():
            self.assertEqual(
                uuid.UUID(valeur), uuid.uuid5(uuid.NAMESPACE_URL, f"https://partitions.invalid/espaces/{nom}")
            )

    def test_tous_les_vecteurs(self):
        contrat = charger("uuid.json")
        self.assertEqual(set(self.FONCTIONS), {vecteur["espace"] for vecteur in contrat["vecteurs"]})
        for vecteur in contrat["vecteurs"]:
            with self.subTest(vecteur=vecteur):
                fonction = self.FONCTIONS[vecteur["espace"]]
                obtenu = fonction(*vecteur["entree"].values())
                self.assertEqual(str(obtenu), vecteur["uuid"])
                espace = uuid.UUID(contrat["espaces"][vecteur["espace"]])
                self.assertEqual(str(uuid.uuid5(espace, vecteur["texte"])), vecteur["uuid"])


class OrdreLectureContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("ordre_lecture.json")

    def test_limite(self):
        self.assertEqual(self.contrat["nombre_max_positions"], ordre_lecture.NOMBRE_MAX_POSITIONS)

    def test_tous_les_cas_lire(self):
        for cas in self.contrat["lire"]:
            with self.subTest(texte=cas["texte"]):
                self.assertEqual(ordre_lecture.lire(cas["texte"], cas["nb_pages"]), cas["attendu"])

    def test_toutes_les_erreurs(self):
        codes = set()
        for cas in self.contrat["erreurs"]:
            with self.subTest(texte=cas["texte"]):
                with self.assertRaises(ordre_lecture.ErreurOrdreLecture) as erreur:
                    ordre_lecture.lire(cas["texte"], cas["nb_pages"])
                self.assertEqual(erreur.exception.code, cas["code"])
                self.assertTrue(erreur.exception.message)
                codes.add(cas["code"])
        self.assertEqual(codes, {"syntaxe", "page_hors_limites", "plage_inversee", "trop_long"})

    def test_tous_les_cas_ecrire_et_aller_retour(self):
        for cas in self.contrat["ecrire"]:
            with self.subTest(positions=cas["positions"]):
                self.assertEqual(ordre_lecture.ecrire(cas["positions"]), cas["attendu"])
                if cas["positions"]:
                    nb_pages = max(cas["positions"]) + 1
                    self.assertEqual(ordre_lecture.lire(cas["attendu"], nb_pages), cas["positions"])

    def test_positions(self):
        self.assertEqual(ordre_lecture.positions(None, 3), [0, 1, 2])
        self.assertEqual(ordre_lecture.positions([0, 1, 0], 3), [0, 1, 0])


class LibellesContratTests(SimpleTestCase):
    def test_noms_et_cas(self):
        contrat = charger("libelles.json")
        self.assertEqual(contrat["transpositions"], libelles.NOMS_TRANSPOSITION)
        self.assertEqual(contrat["cles"], libelles.NOMS_CLE)
        self.assertEqual(contrat["types"], libelles.NOMS_TYPE)
        for cas in contrat["cas"]:
            with self.subTest(attendu=cas["attendu"]):
                self.assertEqual(libelles.libelle_auto(cas["partie"], cas["instrument"]), cas["attendu"])


class ErreursContratTests(SimpleTestCase):
    """Liste fermée des erreurs de l'API (§15), telle que l'architecture la donne."""

    ATTENDUES = {
        "jeton_invalide": 401,
        "session_expiree": 401,
        "csrf_invalide": 403,
        "code_invalide": 422,
        "code_expire": 422,
        "appairage_hors_maison": 403,
        "appairage_sans_https": 403,
        "trop_d_essais": 429,
        "fichier_introuvable": 404,
        "fichier_altere": 409,
        "fichier_trop_gros": 413,
        "requete_trop_grosse": 413,
        "fichier_indisponible": 503,
        "serveur_occupe": 503,
        "version_trop_ancienne": 426,
    }
    PAR_CHANGEMENT = {"changement_invalide", "proprietaire", "parent_efface", "objet_efface", "erreur_serveur"}

    def test_liste_fermee(self):
        contrat = charger("erreurs.json")
        self.assertEqual({e["code"]: e["statut_http"] for e in contrat["reponses"]}, self.ATTENDUES)
        self.assertEqual({e["code"] for e in contrat["par_changement"]}, self.PAR_CHANGEMENT)
        for erreur in contrat["reponses"] + contrat["par_changement"]:
            with self.subTest(code=erreur["code"]):
                # Ce qui s'est passé, puis ce que la personne peut faire : deux phrases en français.
                self.assertTrue(erreur["message"].endswith((".", "!")))
                self.assertTrue(erreur["action"].endswith((".", "!")))
                self.assertNotIn("Exception", erreur["message"] + erreur["action"])

    def test_appairage_le_message_dit_quel_code_va_avec_quelle_adresse(self):
        """§6.6 : code court à la maison, code long en https. Aucun message ne dit plus que le NAS refuse ailleurs."""
        contrat = {e["code"]: e for e in charger("erreurs.json")["reponses"]}
        for code in ("appairage_hors_maison", "appairage_sans_https"):
            with self.subTest(code=code):
                texte = contrat[code]["message"] + " " + contrat[code]["action"]
                self.assertIn("https://", texte)
                self.assertIn("adresse locale", texte)
                self.assertIn("page Tablettes", contrat[code]["action"])
                self.assertNotIn("seulement depuis la maison", texte)
        self.assertIn("déjà servi", contrat["code_expire"]["message"], "Réponse perdue après un appairage accepté.")
        self.assertIn("nouveau code", contrat["code_expire"]["action"])

    def test_elements_effaces_definitivement(self):
        """
        « parent_efface » et « objet_efface » visent un élément effacé définitivement (corbeille vidée) :
        aucun renvoi vers la corbeille, où il n'est plus.
        """
        contrat = {e["code"]: e for e in charger("erreurs.json")["par_changement"]}
        for code in ("parent_efface", "objet_efface"):
            with self.subTest(code=code):
                self.assertIn("définitivement", contrat[code]["message"])
                self.assertNotIn("corbeille", contrat[code]["message"] + contrat[code]["action"])
                self.assertIn("historique du site", contrat[code]["action"])
        self.assertIn("renvoyée à la prochaine synchronisation", contrat["erreur_serveur"]["action"])


class SymbolesEtPolicesTests(SimpleTestCase):
    NOMS = {
        "pp", "p", "mp", "mf", "f", "ff", "fff", "sfz", "crescendo", "decrescendo", "respiration",
        "point_orgue", "accent", "regard", "fleche_haut", "fleche_bas", "cercle",
        "doigte_1", "doigte_2", "doigte_3", "doigte_4", "doigte_5", "diese", "bemol", "becarre",
    }  # fmt: skip
    COMMANDES = re.compile(r"[A-Za-z]")

    def test_tous_les_symboles(self):
        dossier = Path(settings.PARTITIONS_CONTRATS) / "symboles"
        self.assertEqual({chemin.stem for chemin in dossier.glob("*.svg")}, self.NOMS)
        espace = "{http://www.w3.org/2000/svg}"
        for chemin in sorted(dossier.glob("*.svg")):
            with self.subTest(symbole=chemin.stem):
                racine = ET.parse(chemin).getroot()
                self.assertEqual(racine.tag, f"{espace}svg")
                self.assertEqual(racine.get("viewBox"), "0 0 100 100")
                enfants = [enfant.tag for enfant in racine]
                self.assertTrue(set(enfants) <= {f"{espace}path", f"{espace}title"}, enfants)
                chemins = racine.findall(f"{espace}path")
                self.assertTrue(chemins)
                for trace in chemins:
                    commandes = set(self.COMMANDES.findall(trace.get("d")))
                    self.assertTrue(commandes <= set("MLQCZ"), commandes)

    def test_police_et_licences(self):
        contrats = Path(settings.PARTITIONS_CONTRATS)
        police = contrats / "polices" / "NotoSans-Regular.ttf"
        self.assertGreater(police.stat().st_size, 100_000)
        self.assertEqual(police.read_bytes()[:4], b"\x00\x01\x00\x00")  # TrueType
        self.assertTrue((contrats / "polices" / "OFL.txt").exists())
        self.assertTrue((contrats / "symboles" / "LICENCE-Bravura-OFL.txt").exists())
