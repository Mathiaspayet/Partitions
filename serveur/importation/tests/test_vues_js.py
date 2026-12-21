"""
Tests du JavaScript de l'import, lancés avec Node quand il est installé (poste de développement,
CI) ; sautés sinon (l'image Docker n'a pas Node).

- libelles.js passe les mêmes cas que bibliotheque/libelles.py (contrats/libelles.json) ;
- depot.js, verification.js et libelles.js n'ont pas d'erreur de syntaxe.
"""
import json
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

NODE = shutil.which("node")
STATIQUES = Path(__file__).resolve().parents[1] / "static" / "importation"

PROGRAMME_CONTRAT = """
const libelles = require(process.argv[1]);
const contrat = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const resultats = {
  transpositions: libelles.NOMS_TRANSPOSITION,
  cles: libelles.NOMS_CLE,
  types: libelles.NOMS_TYPE,
  cas: contrat.cas.map((cas) => libelles.libelleAuto(cas.partie, cas.instrument)),
};
process.stdout.write(JSON.stringify(resultats));
"""


@skipUnless(NODE, "Node n'est pas installé")
class JavaScriptTests(SimpleTestCase):
    def node(self, *arguments):
        return subprocess.run([NODE, *arguments], capture_output=True, text=True, timeout=60, check=False)

    def test_libelles_js_suit_le_contrat(self):
        chemin_contrat = Path(settings.PARTITIONS_CONTRATS) / "libelles.json"
        contrat = json.loads(chemin_contrat.read_text(encoding="utf-8"))
        sortie = self.node("-e", PROGRAMME_CONTRAT, str(STATIQUES / "libelles.js"), str(chemin_contrat))
        self.assertEqual(sortie.returncode, 0, sortie.stderr)
        resultats = json.loads(sortie.stdout)
        self.assertEqual(resultats["transpositions"], contrat["transpositions"])
        self.assertEqual(resultats["cles"], contrat["cles"])
        self.assertEqual(resultats["types"], contrat["types"])
        self.assertGreater(len(contrat["cas"]), 10)
        for cas, obtenu in zip(contrat["cas"], resultats["cas"], strict=True):
            with self.subTest(attendu=cas["attendu"]):
                self.assertEqual(obtenu, cas["attendu"])

    def test_syntaxe_des_scripts(self):
        for nom in ("depot.js", "verification.js", "libelles.js"):
            with self.subTest(script=nom):
                sortie = self.node("--check", str(STATIQUES / nom))
                self.assertEqual(sortie.returncode, 0, sortie.stderr)
