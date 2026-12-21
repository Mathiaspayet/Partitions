"""
Tests JavaScript du lecteur web, lancés par « node --test » (Node 18 ou plus) :

- contrats.test.mjs : le lecteur passe EXACTEMENT les mêmes cas que le serveur et l'appli
  (contrats/geometrie_page.json, modes_de_page.json, setlist.json, ordre_lecture.json) ;
- themes.test.mjs, annotations.test.mjs, file_envoi.test.mjs : fonctions pures du lecteur.

Sans Node (l'image Docker n'en a pas), ces tests sautent ; en CI hors de l'image, ils échouent
(un test sauté en silence ne prouverait rien).
"""
import os
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

NODE = shutil.which("node")
DOSSIER_JS = Path(__file__).resolve().parent / "js"
STATIQUES = Path(__file__).resolve().parents[1] / "static" / "lecteur"


class JavaScriptLecteurTests(SimpleTestCase):
    def setUp(self):
        if not NODE:
            if os.environ.get("CI") and not Path("/app/manage.py").exists():
                self.fail("Node est introuvable : les tests JavaScript du lecteur doivent tourner en CI.")
            self.skipTest("Node n'est pas installé")

    def node(self, *arguments):
        environnement = {**os.environ, "PARTITIONS_CONTRATS": str(settings.PARTITIONS_CONTRATS)}
        return subprocess.run(
            [NODE, *arguments], capture_output=True, text=True, timeout=120, check=False, env=environnement
        )

    def test_node_test(self):
        fichiers = sorted(str(chemin) for chemin in DOSSIER_JS.glob("*.test.mjs"))
        self.assertGreaterEqual(len(fichiers), 4)
        sortie = self.node("--test", "--test-reporter=tap", *fichiers)
        self.assertEqual(sortie.returncode, 0, sortie.stdout[-6000:] + sortie.stderr[-2000:])
        self.assertIn("# fail 0", sortie.stdout)

    def test_syntaxe_des_modules(self):
        for chemin in sorted(STATIQUES.glob("*.mjs")):
            with self.subTest(module=chemin.name):
                sortie = self.node("--check", str(chemin))
                self.assertEqual(sortie.returncode, 0, sortie.stderr)
