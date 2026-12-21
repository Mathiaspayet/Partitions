"""Fichiers du dépôt : dépendances épinglées, secrets jamais dans Git."""
import re
from importlib import metadata
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

DEPOT = Path(settings.BASE_DIR).parent
REQUIREMENTS = DEPOT / "requirements.txt"


@skipUnless(REQUIREMENTS.exists(), "requirements.txt absent (image Docker sans le dépôt)")
class DependancesTests(SimpleTestCase):
    def lignes(self):
        return [
            ligne.strip()
            for ligne in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
            if ligne.strip() and not ligne.lstrip().startswith("#")
        ]

    def test_toutes_les_versions_sont_epinglees(self):
        for ligne in self.lignes():
            with self.subTest(ligne=ligne):
                self.assertRegex(ligne, r"^[A-Za-z0-9_.\-\[\]]+==[0-9][A-Za-z0-9.]*$")

    def test_versions_installees_identiques(self):
        for ligne in self.lignes():
            nom, version = ligne.split("==")
            nom = re.sub(r"\[.*\]", "", nom)
            with self.subTest(paquet=nom):
                self.assertEqual(metadata.version(nom), version)


@skipUnless((DEPOT / ".gitignore").exists(), "dépôt absent")
class SecretsTests(SimpleTestCase):
    def test_gitignore_et_modele_env(self):
        ignores = (DEPOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for motif in (".env", "serveur/.local/", "*.jks", "*.sqlite3"):
            self.assertIn(motif, ignores)
        modele = (DEPOT / ".env.exemple").read_text(encoding="utf-8")
        for variable in ("DJANGO_SECRET_KEY", "PARTITIONS_DONNEES", "PARTITIONS_BIBLIOTHEQUE", "PARTITIONS_ADRESSES"):
            self.assertIn(f"{variable}=", modele)
        self.assertIn("DJANGO_SECRET_KEY=a-remplacer", modele)
