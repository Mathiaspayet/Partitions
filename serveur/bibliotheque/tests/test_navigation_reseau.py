"""
Contrats contrats/adresses.json et contrats/appairage.json (architecture §6.6) : le côté Python
rejoue TOUS les cas avec bibliotheque/appairage.py. Le noyau Kotlin rejoue les mêmes cas.
"""
import base64
import secrets

from django.test import SimpleTestCase

from bibliotheque import appairage
from bibliotheque.tests.test_geometrie import charger


class AdressesContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("adresses.json")

    def test_contrat_bien_rempli(self):
        for section, minimum in (("politique", 40), ("normalisation", 8)):
            with self.subTest(section=section):
                cas = self.contrat[section]
                self.assertGreaterEqual(len(cas), minimum)
                noms = [element["nom"] for element in cas]
                self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        resultats = {cas["attendu"] for cas in self.contrat["politique"]}
        self.assertEqual(resultats, {True, False})

    def test_politique(self):
        for cas in self.contrat["politique"]:
            with self.subTest(cas=cas["nom"], adresse=cas["entree"]):
                self.assertIs(appairage.adresse_autorisee(cas["entree"]), cas["attendu"])

    def test_normalisation(self):
        for cas in self.contrat["normalisation"]:
            with self.subTest(cas=cas["nom"]):
                normalisee = appairage.normaliser_adresse(cas["entree"])
                self.assertEqual(normalisee, cas["attendu"])
                if normalisee is not None:
                    self.assertEqual(appairage.normaliser_adresse(normalisee), normalisee, "normaliser deux fois ne change rien")

    def test_adresse_autorisee_reste_autorisee_une_fois_normalisee(self):
        for cas in self.contrat["politique"]:
            if cas["attendu"]:
                with self.subTest(adresse=cas["entree"]):
                    self.assertTrue(appairage.adresse_autorisee(appairage.normaliser_adresse(cas["entree"])))

    def test_entree_qui_n_est_pas_du_texte(self):
        self.assertFalse(appairage.adresse_autorisee(None))
        self.assertIsNone(appairage.normaliser_adresse(42))


class AppairageContratTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrat = charger("appairage.json")

    def test_contrat_bien_rempli(self):
        for section in ("codes", "empreintes_code", "qr", "liens", "preuves", "defis_invalides"):
            with self.subTest(section=section):
                cas = self.contrat[section]
                self.assertGreaterEqual(len(cas), 4)
                noms = [element["nom"] for element in cas]
                self.assertEqual(len(noms), len(set(noms)), "chaque cas a un nom unique")
        erreurs = {cas["attendu"].get("erreur") for cas in self.contrat["liens"]} - {None}
        self.assertEqual(erreurs, {"lien_invalide", "version_inconnue", "code_invalide"})

    def test_codes(self):
        for cas in self.contrat["codes"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(appairage.normaliser_code(cas["entree"]), cas["attendu"])

    def test_empreintes_code(self):
        for cas in self.contrat["empreintes_code"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(appairage.afficher_code(cas["entree"]), cas["attendu"]["affiche"])
                self.assertEqual(appairage.empreinte(cas["entree"]), cas["attendu"]["empreinte"])
                self.assertEqual(appairage.normaliser_code(cas["attendu"]["affiche"]), cas["entree"])

    def test_qr(self):
        for cas in self.contrat["qr"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(appairage.lien_qr(cas["entree"]["code"], cas["entree"]["adresses"]), cas["attendu"])

    def test_liens(self):
        for cas in self.contrat["liens"]:
            with self.subTest(cas=cas["nom"]):
                self.assertEqual(appairage.lire_lien_qr(cas["entree"]), cas["attendu"])

    def test_aller_retour_qr(self):
        """Un lien produit par le serveur se relit à l'identique, quel que soit le code tiré."""
        adresses = ["http://192.168.1.20:8050", "http://nas.local:8050", "https://partitions.exemple.org/lecteur"]
        for _ in range(50):
            code = "".join(secrets.choice(appairage.ALPHABET) for _ in range(appairage.LONGUEUR_CODE))
            lu = appairage.lire_lien_qr(appairage.lien_qr(code, adresses))
            self.assertEqual(lu, {"code": code, "adresses": adresses, "refusees": []})

    def test_preuves(self):
        for cas in self.contrat["preuves"]:
            with self.subTest(cas=cas["nom"]):
                entree, attendu = cas["entree"], cas["attendu"]
                empreinte = appairage.empreinte(entree["jeton"])
                self.assertEqual(empreinte, attendu["empreinte_jeton"])
                self.assertEqual(appairage.preuve_identite(empreinte, entree["defi"]), attendu["preuve"])
                self.assertTrue(appairage.preuve_concorde(attendu["preuve"], empreinte, entree["defi"]))
                fausse = attendu["preuve"][:-1] + ("1" if attendu["preuve"].endswith("0") else "0")
                self.assertFalse(appairage.preuve_concorde(fausse, empreinte, entree["defi"]))
                self.assertFalse(appairage.preuve_concorde(attendu["preuve"], appairage.empreinte("autre"), entree["defi"]))

    def test_defis_invalides(self):
        empreinte = appairage.empreinte("jeton")
        for cas in self.contrat["defis_invalides"]:
            with self.subTest(cas=cas["nom"]):
                self.assertIsNone(appairage.decoder_defi(cas["entree"]))
                with self.assertRaises(ValueError):
                    appairage.preuve_identite(empreinte, cas["entree"])
                self.assertFalse(appairage.preuve_concorde("0" * 64, empreinte, cas["entree"]))

    def test_defi_aleatoire_accepte(self):
        for _ in range(20):
            defi = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
            self.assertEqual(len(defi), 44)
            self.assertIsNotNone(appairage.decoder_defi(defi))
