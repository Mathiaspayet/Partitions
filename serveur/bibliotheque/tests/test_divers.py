"""Historique, file de tâches, miniatures, fonctions encore à écrire et filtre du journal."""
import io
import logging
from unittest import mock

from django.test import SimpleTestCase, TestCase
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from bibliotheque import corbeille, echanges, fichiers, historique, miniatures, parties, setlists, taches
from bibliotheque.models import Fichier, Historique, Tache
from config import journal

from .outils import DossiersTemporaires, creer_compte, creer_oeuvre


class HistoriqueTests(TestCase):
    def test_tracer_une_action(self):
        camille = creer_compte("camille")
        oeuvre = creer_oeuvre("Africa")
        ligne = historique.tracer("modifier", oeuvre, par=camille, via="web", resume="Œuvre « Africa » modifiée.")
        ligne.refresh_from_db()
        self.assertEqual(ligne.utilisateur, camille)
        self.assertEqual(ligne.objet_type, "oeuvre")
        self.assertEqual(ligne.objet_uuid, oeuvre.uuid)
        self.assertEqual(ligne.via, Historique.Via.WEB)
        self.assertEqual(ligne.details, {})

    def test_systeme_sans_compte_ni_objet(self):
        ligne = historique.tracer("sauvegarde", None, par=None, via="systeme", resume="Sauvegarde faite.")
        self.assertIsNone(ligne.utilisateur)
        self.assertEqual(ligne.objet_type, "")
        self.assertIsNone(ligne.objet_uuid)

    def test_via_inconnu_ou_resume_vide_refuses(self):
        with self.assertRaises(ValueError):
            historique.tracer("modifier", None, par=None, via="fax", resume="x")
        with self.assertRaises(ValueError):
            historique.tracer("modifier", None, par=None, via="web", resume="")
        self.assertEqual(Historique.objects.count(), 0)


class TachesTests(TestCase):
    def setUp(self):
        sauvegarde = dict(taches._gestionnaires)
        self.addCleanup(lambda: (taches._gestionnaires.clear(), taches._gestionnaires.update(sauvegarde)))

    def test_planifier_un_type_prevu(self):
        tache = taches.planifier("miniatures", {"sha256": "ab"}, priorite=8)
        self.assertEqual(tache.etat, Tache.Etat.ATTENTE)
        self.assertEqual(tache.parametres, {"sha256": "ab"})
        basse = taches.planifier("nettoyage")
        self.assertEqual(basse.priorite, taches.PRIORITE_NORMALE)
        self.assertEqual(list(Tache.objects.all()), [tache, basse])  # la plus haute priorité d'abord

    def test_type_inconnu_refuse(self):
        with self.assertRaises(ValueError):
            taches.planifier("faire_le_cafe")

    def test_registre_des_gestionnaires(self):
        @taches.gestionnaire("essai_socle")
        def essai(tache):
            return {"ok": True}

        self.assertIs(taches.gestionnaire_de("essai_socle"), essai)
        self.assertIn("essai_socle", taches.gestionnaires())
        taches.planifier("essai_socle")  # un type déclaré peut être planifié
        taches.gestionnaire("essai_socle")(essai)  # la même fonction deux fois : permis
        with self.assertRaises(ValueError):
            taches.gestionnaire("essai_socle")(lambda tache: None)
        with self.assertRaises(taches.TacheInconnue):
            taches.gestionnaire_de("inconnue")


def pdf_essai(nb_pages=2):
    flux = io.BytesIO()
    dessin = canvas.Canvas(flux, pagesize=A4)
    for numero in range(nb_pages):
        dessin.setFont("Helvetica", 48)
        dessin.drawString(100, 700, f"Page {numero + 1}")
        dessin.showPage()
    dessin.save()
    return flux.getvalue()


class MiniaturesTests(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        contenu = pdf_essai()
        chemin = fichiers.ecrire_nouveau("Bibliothèque/Essai/Essai - Trompette.pdf", contenu)
        self.fichier = Fichier.objects.create(
            sha256=fichiers.sha256_fichier(self.bibliotheque / chemin),
            chemin=chemin,
            taille=len(contenu),
            mtime=0.0,
            nb_pages=2,
        )

    def test_rendu_puis_cache(self):
        from PIL import Image

        chemin = miniatures.miniature(self.fichier.sha256, 1, 400)
        self.assertEqual(chemin, miniatures.chemin_cache(self.fichier.sha256, 1, 400))
        self.assertTrue(str(chemin).startswith(str(self.donnees / "cache" / "miniatures")))
        with Image.open(chemin) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.width, 400)
            self.assertGreater(image.height, 500)  # A4 en portrait
        with mock.patch.object(miniatures, "rendre_page") as rendre:
            self.assertEqual(miniatures.miniature(self.fichier.sha256, 1, 400), chemin)
        rendre.assert_not_called()

    def test_erreurs(self):
        with self.assertRaises(miniatures.PageIntrouvable):
            miniatures.miniature(self.fichier.sha256, 2, 200)
        with self.assertRaises(miniatures.PageIntrouvable):
            miniatures.miniature(self.fichier.sha256, -1, 200)
        with self.assertRaises(ValueError):
            miniatures.miniature(self.fichier.sha256, 0, 333)
        with self.assertRaises(Fichier.DoesNotExist):
            miniatures.miniature("0" * 64, 0, 200)

    def test_le_cache_est_effacable(self):
        chemin = miniatures.miniature(self.fichier.sha256, 0, 200)
        fichiers.supprimer_technique(miniatures.dossier_cache())
        self.assertFalse(chemin.exists())
        self.assertTrue(miniatures.miniature(self.fichier.sha256, 0, 200).exists())


class FonctionsAEcrireTests(SimpleTestCase):
    """Le socle déclare les signatures ; les modules suivants les écrivent (et retirent ce test)."""

    def test_chaque_bouchon_le_dit(self):
        appels = [
            lambda: corbeille.mettre_a_la_corbeille(None, par=None, via="web"),
            lambda: corbeille.restaurer(None, par=None, via="web"),
            lambda: corbeille.vider_corbeille(par=None),
            lambda: echanges.tirer(0, 100),
            lambda: echanges.appliquer_changements([], utilisateur=None, appareil=None, via="tablette", horloge_envoi=None),
            lambda: setlists.enregistrer_setlist({}, par=None, via="web"),
            lambda: parties.remplacer_partie(None, None, par=None, via="web"),
        ]
        for appel in appels:
            with self.assertRaises(NotImplementedError):
                appel()


class JournalTests(SimpleTestCase):
    def test_masquer(self):
        cas = {
            "Authorization: Bearer abc.DEF-123": "Authorization: Bearer [masqué]",
            "GET /oauth/rappel?code=s3cr3t&state=x": "GET /oauth/rappel?code=[masqué]&state=x",
            '{"jeton": "abc", "nom": "x"}': '{"jeton": "[masqué]", "nom": "x"}',
            "{'refresh_token': 'zzz'}": "{'refresh_token': '[masqué]'}",
            "password=hunter2": "password=[masqué]",
            "rien de secret": "rien de secret",
        }
        for entree, attendu in cas.items():
            with self.subTest(entree=entree):
                self.assertEqual(journal.masquer(entree), attendu)
        self.assertEqual(journal.masquer(42), 42)

    def test_le_filtre_reecrit_message_et_arguments(self):
        journal_essai = logging.getLogger("partitions.essai.journal")
        flux = io.StringIO()
        sortie = logging.StreamHandler(flux)
        sortie.addFilter(journal.FiltreSecrets())
        journal_essai.addHandler(sortie)
        journal_essai.propagate = False
        self.addCleanup(journal_essai.removeHandler, sortie)
        journal_essai.warning("Appairage %s", {"code_appairage": "123-456"})
        try:
            raise RuntimeError("jeton=abcdef")
        except RuntimeError:
            journal_essai.exception("Échec")
        texte = flux.getvalue()
        self.assertNotIn("123-456", texte)
        self.assertNotIn("abcdef", texte)
        self.assertIn("[masqué]", texte)

    def test_branche_dans_les_reglages(self):
        from django.conf import settings

        filtres = settings.LOGGING.get("filters", {})
        self.assertTrue(any("FiltreSecrets" in str(filtre.get("()", "")) for filtre in filtres.values()))
