"""
Les fichiers qui prendraient trop de mémoire ou de temps au worker : refusés avec un message clair, ou, s'ils
le font tomber quand même à la réception, l'import le dit au lieu de rester « reçu » sans un mot (§10.1).
"""
import io
from unittest import mock

from django.test import TestCase
from pypdf import PdfWriter

from bibliotheque import fichiers
from bibliotheque.models import Tache
from exploitation import execution
from importation import services
from importation.models import Import

from .test_services_outils import ImportsDEssai, heic, jpeg, png_transparent


def pdf_de_pages_vides(nombre):
    ecrivain = PdfWriter()
    for _ in range(nombre):
        ecrivain.add_blank_page(width=595, height=842)
    tampon = io.BytesIO()
    ecrivain.write(tampon)
    return tampon.getvalue()


class ReceptionTests(ImportsDEssai, TestCase):
    def recevoir(self, contenu, nom):
        return services.recevoir(contenu, nom, source=Import.Source.CLAUDE, utilisateur=None)

    def executer_la_reception(self, imp):
        execution.executer(execution.prendre_prochaine())
        imp.refresh_from_db()
        return Tache.objects.get(type="recevoir_arrivee")

    def test_une_photo_a_decoder_trop_grande_est_refusee(self):
        """Transparence et HEIC demandent l'image entière en mémoire, plusieurs fois ; pas un JPEG, copié tel quel."""
        with mock.patch.object(services, "PIXELS_A_DECODER_MAX", 1000):
            for contenu, nom in ((png_transparent(40, 40), "scan.png"), (heic(), "photo.heic")):
                with self.subTest(nom=nom):
                    Tache.objects.all().delete()
                    imp = self.recevoir(contenu, nom)
                    tache = self.executer_la_reception(imp)
                    self.assertEqual((imp.etat, tache.etat), (Import.Etat.ERREUR, Tache.Etat.TERMINEE))
                    self.assertIn(nom, imp.message)
                    self.assertIn("mémoire du NAS", imp.message)
                    [original] = imp.originaux
                    self.assertEqual(fichiers.sha256_fichier(fichiers.chemin_absolu(original["chemin"])), original["sha256"])
            Tache.objects.all().delete()
            imp = self.recevoir(jpeg(100, 100), "photo.jpg")
            self.executer_la_reception(imp)
            self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertGreaterEqual(services.PIXELS_A_DECODER_MAX, 70_000_000)  # une page A3 à 600 ppp passe

    def test_un_pdf_de_trop_de_pages_est_refuse(self):
        with mock.patch.object(services, "PAGES_MAX", 5):
            imp = self.recevoir(pdf_de_pages_vides(6), "collection.pdf")
            self.executer_la_reception(imp)
            self.assertEqual(imp.etat, Import.Etat.ERREUR)
            self.assertIn("6 pages", imp.message)
            self.assertIn("5 au plus", imp.message)
            self.assertFalse(Tache.objects.filter(type="analyser_import").exists())
            autre = self.recevoir(pdf_de_pages_vides(5), "recueil.pdf")
        Tache.objects.filter(type="recevoir_arrivee", etat=Tache.Etat.TERMINEE).delete()
        self.executer_la_reception(autre)
        self.assertEqual(autre.etat, Import.Etat.ANALYSE)
        self.assertGreaterEqual(services.PAGES_MAX, 1000)

    def test_une_reception_qui_fait_tomber_le_worker_le_dit(self):
        imp = self.recevoir(png_transparent(), "piege.png")
        for essai in range(1, 5):
            Tache.objects.filter(type="recevoir_arrivee").update(etat=Tache.Etat.EN_COURS)
            execution.remettre_interrompues(plantage=True)
            imp.refresh_from_db()
            self.assertIn("fait s'arrêter le service d'import", imp.message)
            if essai < 4:
                self.assertEqual(imp.etat, Import.Etat.RECU)  # la réception sera bien réessayée
                self.assertIn("réessayée", imp.message)
        self.assertEqual(imp.etat, Import.Etat.ERREUR)
        self.assertIn("à chaque essai", imp.message)
        self.assertEqual(services.reprendre_receptions_interrompues(), 0)

    def test_une_reception_reussie_au_second_essai_efface_le_message(self):
        imp = self.recevoir(png_transparent(), "scan.png")
        Tache.objects.filter(type="recevoir_arrivee").update(etat=Tache.Etat.EN_COURS)
        execution.remettre_interrompues(plantage=True)
        Tache.objects.filter(type="recevoir_arrivee").update(pas_avant=None)
        self.executer_la_reception(imp)
        self.assertEqual((imp.etat, imp.message), (Import.Etat.ANALYSE, ""))
