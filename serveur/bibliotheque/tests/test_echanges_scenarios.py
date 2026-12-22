"""
Rejoue les scénarios de synchro de contrats/synchro/*.json (architecture §6, §4.0.5, §12.3).

Chaque scénario devient une méthode de test : test_<fichier>__<nom>. Les mêmes fichiers sont rejoués
par le noyau Kotlin de l'appli contre un serveur de test ; le format est décrit dans
contrats/synchro/LISEZMOI.md.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from bibliotheque.tests.test_echanges_banc import Banc, charger_fichier, lister_fichiers

CLES_SCENARIO = {"nom", "description", "regles", "maintenant", "etat_initial", "etapes", "attendu_final"}
CLES_OBLIGATOIRES = {"nom", "description", "regles", "maintenant", "etat_initial", "etapes"}


class StructureDesScenariosTests(TestCase):
    """Le contrat lui-même : des fichiers lisibles, des noms uniques, des clés connues."""

    def test_les_quatre_fichiers_existent(self):
        noms = {chemin.name for chemin in lister_fichiers()}
        self.assertTrue({"tirage.json", "envoi.json", "corbeille.json", "tablettes.json"} <= noms, noms)

    def test_chaque_scenario_est_complet(self):
        vus = set()
        for chemin in lister_fichiers():
            contenu = charger_fichier(chemin)
            self.assertEqual(contenu["version"], 1, chemin.name)
            self.assertTrue(contenu["description"], chemin.name)
            self.assertTrue(contenu["scenarios"], chemin.name)
            for scenario in contenu["scenarios"]:
                with self.subTest(fichier=chemin.name, scenario=scenario.get("nom")):
                    self.assertTrue(CLES_OBLIGATOIRES <= set(scenario), set(scenario))
                    self.assertTrue(set(scenario) <= CLES_SCENARIO, set(scenario) - CLES_SCENARIO)
                    self.assertRegex(scenario["nom"], r"^[a-z0-9_]+$")
                    self.assertNotIn(scenario["nom"], vus, "nom de scénario en double")
                    vus.add(scenario["nom"])
                    self.assertTrue(scenario["etapes"])
                    self.assertTrue(all("action" in etape for etape in scenario["etapes"]))

    def test_les_fichiers_sont_a_jour_avec_le_generateur(self):
        """On modifie contrats/outils/generer_scenarios_synchro.py, jamais les JSON à la main."""
        script = Path(settings.PARTITIONS_CONTRATS) / "outils" / "generer_scenarios_synchro.py"
        if not script.exists():  # l'image Docker peut ne pas contenir les outils
            self.skipTest("générateur absent")
        with tempfile.TemporaryDirectory() as dossier:
            subprocess.run([sys.executable, "-I", str(script), dossier], check=True, capture_output=True)
            for chemin in lister_fichiers():
                self.assertEqual(
                    (Path(dossier) / chemin.name).read_text(encoding="utf-8"),
                    chemin.read_text(encoding="utf-8"),
                    f"{chemin.name} n'est pas à jour : relancer le générateur",
                )

    def test_les_scenarios_couvrent_la_mission(self):
        """Concurrence, coupure, horloges décalées, corbeille avec annotations, réinitialisation."""
        noms = " ".join(
            scenario["nom"] for chemin in lister_fichiers() for scenario in charger_fichier(chemin)["scenarios"]
        )
        for mot in ("coupure", "horloges_decalees", "restauree_avec_ses_annotations", "reinitialisation", "deux_"):
            self.assertIn(mot, noms)


class ScenariosDeSynchroTests(TestCase):
    """Une méthode par scénario (créée ci-dessous à l'import du module)."""


def _nom_de_methode(chemin, scenario):
    return "test_" + re.sub(r"[^a-z0-9_]", "_", chemin.stem) + "__" + scenario["nom"]


def _fabriquer(scenario):
    def test(self):
        Banc(scenario, self).executer()

    test.__doc__ = scenario["description"]
    return test


for _chemin in lister_fichiers():
    for _scenario in charger_fichier(_chemin)["scenarios"]:
        setattr(ScenariosDeSynchroTests, _nom_de_methode(_chemin, _scenario), _fabriquer(_scenario))
