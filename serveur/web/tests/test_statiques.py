"""Dans l'image Docker, les fichiers statiques viennent de « collectstatic », compressés (config/settings.py)."""
import gzip
import os
import runpy
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.http import HttpResponseNotFound
from django.test import RequestFactory, SimpleTestCase, override_settings
from whitenoise.middleware import WhiteNoiseMiddleware

PDFJS = "lecteur/vendor/pdfjs/"


class FichiersRassembles(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dossier = Path(tempfile.mkdtemp(prefix="partitions-statiques-"))
        cls.addClassCleanup(shutil.rmtree, cls.dossier, ignore_errors=True)
        with override_settings(STATIC_ROOT=cls.dossier):
            call_command("collectstatic", interactive=False, verbosity=0)
        cls.image = cls.serveur(STATIC_ROOT=cls.dossier, WHITENOISE_USE_FINDERS=False)

    @staticmethod
    def serveur(**reglages):
        with override_settings(WHITENOISE_AUTOREFRESH=False, **reglages):
            return WhiteNoiseMiddleware(lambda _requete: HttpResponseNotFound())

    def lire(self, nom, accepte="gzip, deflate, br"):
        reponse = self.image(RequestFactory().get("/static/" + nom, headers={"accept-encoding": accepte}))
        return reponse, b"".join(reponse.streaming_content) if reponse.streaming else reponse.content

    def test_rien_ne_manque(self):
        """Tout ce que le développement sert depuis les applications est dans le dossier rassemblé, octet pour octet."""
        with tempfile.TemporaryDirectory() as vide:
            sources = self.serveur(STATIC_ROOT=vide, WHITENOISE_USE_FINDERS=True)
        self.assertEqual(set(sources.files), set(self.image.files))
        for dossier in ("cmaps/", "standard_fonts/", "wasm/"):
            self.assertTrue([adresse for adresse in self.image.files if adresse.startswith(f"/static/{PDFJS}{dossier}")], dossier)
        for adresse in sources.files:
            nom = adresse.removeprefix("/static/")
            attendu = Path(finders.find(nom)).read_bytes()
            for accepte in ("identity", "gzip"):
                with self.subTest(nom, accepte=accepte):
                    reponse, contenu = self.lire(nom, accepte)
                    self.assertEqual(reponse.status_code, 200)
                    if "Content-Encoding" in reponse:
                        self.assertEqual((accepte, reponse["Content-Encoding"]), ("gzip", "gzip"))
                        contenu = gzip.decompress(contenu)
                    self.assertTrue(contenu == attendu)

    def test_feuilles_de_style_et_pdfjs_partent_compresses(self):
        types = {"web/partitions.css": "text/css", PDFJS + "pdf.min.mjs": "text/javascript", PDFJS + "pdf.worker.min.mjs": "text/javascript"}
        for nom, type_mime in types.items():
            with self.subTest(nom):
                reponse, contenu = self.lire(nom)
                self.assertEqual(reponse["Content-Encoding"], "gzip")
                self.assertEqual(reponse["Vary"], "Accept-Encoding")
                self.assertEqual(reponse["Content-Type"].split(";")[0], type_mime)
                self.assertLess(len(contenu), Path(finders.find(nom)).stat().st_size / 2)

    def test_la_police_reste_gardee_par_le_navigateur(self):
        reponse, _ = self.lire("web/polices/instrument-sans.woff2")
        self.assertIn("immutable", reponse["Cache-Control"])
        self.assertEqual(reponse["Content-Type"], "font/woff2")
        self.assertNotIn("Content-Encoding", reponse)


class ReglageDesFinders(SimpleTestCase):
    """Le réglage lui-même, relu dans un faux /app : les « finders » ne servent qu'à défaut du dossier rassemblé."""

    def lire(self, racine, **environnement):
        with mock.patch.dict(os.environ, {"DJANGO_SECRET_KEY": "essai", **environnement}):
            return runpy.run_path(str(racine / "config" / "settings.py"))["WHITENOISE_USE_FINDERS"]

    def test_finders_seulement_sans_dossier_rassemble(self):
        with tempfile.TemporaryDirectory() as dossier:
            racine = Path(dossier)
            (racine / "config").mkdir()
            shutil.copy(settings.BASE_DIR / "config" / "settings.py", racine / "config")
            installee = {"PARTITIONS_DONNEES": str(racine / "donnees")}
            self.assertTrue(self.lire(racine, **installee))  # e2e : pas de collectstatic
            (racine / "staticfiles").mkdir()
            self.assertFalse(self.lire(racine, **installee))  # l'image
            self.assertTrue(self.lire(racine, PARTITIONS_DONNEES=""))  # développement : un vieux dossier ne sert pas
