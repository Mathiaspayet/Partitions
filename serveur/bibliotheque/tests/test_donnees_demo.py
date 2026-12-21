"""Commande « manage.py donnees_demo » : une bibliothèque d'essai complète, dans des dossiers temporaires."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from bibliotheque import correspondance, fichiers
from bibliotheque.models import Ensemble, Fichier, Oeuvre, Partie, Setlist

from .outils import DossiersTemporaires, creer_compte


class DonneesDemoTests(DossiersTemporaires, TestCase):
    def test_cree_une_bibliotheque_coherente_et_ne_le_fait_qu_une_fois(self):
        call_command("donnees_demo", stdout=StringIO())
        self.assertEqual(Ensemble.objets_actifs.count(), 3)
        self.assertGreaterEqual(Oeuvre.objets_actifs.count(), 10)
        self.assertGreaterEqual(Partie.objets_actifs.count(), 50)
        self.assertEqual(Setlist.objets_actifs.count(), 3)
        for fichier in Fichier.objects.all():
            chemin = self.bibliotheque / fichier.chemin
            self.assertTrue(chemin.is_file(), fichier.chemin)
            self.assertEqual(fichiers.sha256_fichier(chemin), fichier.sha256)
        from django.contrib.auth import get_user_model

        for compte in get_user_model().objects.all():
            trouvees = [correspondance.ma_partie(compte, oeuvre) for oeuvre in Oeuvre.objets_actifs.all()]
            self.assertTrue(any(partie not in (None, correspondance.TACET) for partie in trouvees))
        nombre = Fichier.objects.count()
        sortie = StringIO()
        call_command("donnees_demo", stdout=sortie)
        self.assertIn("déjà là", sortie.getvalue())
        self.assertEqual(Fichier.objects.count(), nombre)

    def test_refuse_si_des_comptes_existent(self):
        creer_compte("quelquun")
        with self.assertRaises(CommandError):
            call_command("donnees_demo", stdout=StringIO())
        self.assertFalse(Oeuvre.objects.exists())

    def test_refuse_hors_developpement_sans_forcer(self):
        with override_settings(MODE_DEVELOPPEMENT=False), self.assertRaises(CommandError):
            call_command("donnees_demo", stdout=StringIO())
        self.assertFalse(Oeuvre.objects.exists())
