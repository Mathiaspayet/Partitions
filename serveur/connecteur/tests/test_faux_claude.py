"""
Essai de bout en bout : le « faux Claude » (faux_claude.py) contre un vrai serveur HTTP lancé par
Django, avec une bibliothèque d'essai (une œuvre, une partie, deux imports à vérifier).
"""
from django.test import LiveServerTestCase

from bibliotheque.models import Historique, Oeuvre
from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte, creer_ensemble, creer_oeuvre, creer_pupitre
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie

from ..models import JetonOAuth
from . import faux_claude


class FauxClaudeTests(ImportsDEssai, LiveServerTestCase):
    # Les instruments viennent d'une migration : les remettre après chaque test (base vidée).
    serialized_rollback = True

    def test_parcours_complet(self):
        camille = creer_compte("camille")
        harmonie = creer_ensemble("Harmonie")
        creer_pupitre(harmonie, camille, "Clarinette")
        creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        self.import_a_verifier()
        self.import_a_verifier(pdf_partie(2, graine=5), nom="Autre.pdf")
        titres = list(Oeuvre.objects.values_list("titre", "revision"))
        lignes = []
        essayes = faux_claude.parcours(self.live_server_url, "camille", MOT_DE_PASSE, journal=lignes.append)
        self.assertGreaterEqual(essayes, 10)
        self.assertIn("  Faux Claude : tout est bon.", lignes)
        self.assertEqual(JetonOAuth.objects.get().utilisateur, camille)
        # Rien n'a changé dans la bibliothèque : seules la connexion et l'autorisation sont tracées.
        self.assertEqual(list(Oeuvre.objects.values_list("titre", "revision")), titres)
        self.assertEqual(list(Historique.objects.values_list("action", flat=True)), ["autoriser_claude"])

    def test_mauvais_mot_de_passe(self):
        creer_compte("camille")
        with self.assertRaises(faux_claude.Echec):
            faux_claude.parcours(self.live_server_url, "camille", "mauvais", journal=lambda _ligne: None)
        self.assertFalse(JetonOAuth.objects.exists())
