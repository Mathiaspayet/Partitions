"""
Un texte que Claude (ou un navigateur) envoie abîmé : un emoji coupé en deux arrive en JSON sous la forme
« \\ud83c », qu'aucune page ne sait ensuite écrire. Il est retiré à l'entrée, partout.
"""
import json

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from bibliotheque import textes
from bibliotheque.models import Oeuvre
from bibliotheque.tests.outils import creer_compte, creer_oeuvre
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, oeuvre_proposee, proposition, segment_propose

from connecteur.models import LienDrive

from .aides import EN_HTTPS, ConnexionClaude

DEMI = "\ud83c"


class LireJsonTests(SimpleTestCase):
    def test_les_demi_caracteres_sont_retires_partout(self):
        lu = textes.lire_json('{"titre": "Africa \\ud83c", "\\udfb5cle": ["a\\ud800b", 1, null, true], "note": "\\ud83c\\udfb5 ♭ é"}')
        self.assertEqual(lu, {"titre": "Africa ", "cle": ["ab", 1, None, True], "note": "🎵 ♭ é"})
        self.assertEqual(textes.lire_json(b'{"a": 1}'), {"a": 1})

    def test_ce_qui_ne_se_lit_pas_est_une_valueerror(self):
        for texte in ("pas du json", "[" * 200_000, '{"a":' * 100_000, b"\xff\xfe\x00", ""):
            with self.subTest(texte=texte[:10]), self.assertRaises(ValueError):
                textes.lire_json(texte)


class ParClaudeEtParLeSiteTests(ImportsDEssai, ConnexionClaude, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("camille")
        self.jeton = self.connecter_claude(self.compte)[0]["access_token"]

    def outil(self, nom, **arguments):
        reponse = self.rpc(self.jeton, "tools/call", {"name": nom, "arguments": arguments})
        self.assertEqual(reponse.status_code, 200, reponse.content)
        resultat = reponse.json()["result"]
        self.assertFalse(resultat["isError"], resultat["content"][0]["text"])
        return json.loads(resultat["content"][0]["text"])

    def import_a_verifier(self):
        return Import.objects.create(
            utilisateur=self.compte, source=Import.Source.WEB, nom_origine="scan.pdf", nb_pages=1, chemin_pdf="Originaux/x.pdf",
            etat=Import.Etat.A_VERIFIER, proposition=proposition(segments=[segment_propose(0, 0)]),
        )  # fmt: skip

    def lisible(self, imp):
        self.client.force_login(self.compte)
        for nom, arguments in (("liste", []), ("verifier", [imp.uuid])):
            self.assertEqual(self.client.get(reverse(f"importation:{nom}", args=arguments)).status_code, 200)

    def test_un_lien_au_nom_coupe_n_arrete_pas_la_liste(self):
        lien = "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz01234{}/view"
        resultat = self.outil(
            "importer_liens", fichiers=[{"lien": lien.format(1), "nom": "A.pdf"}, {"lien": lien.format(2), "nom": f"B {DEMI}", "dossier": DEMI}]
        )
        self.assertEqual([f["etat"] for f in resultat["fichiers"]], ["en_attente", "en_attente"])
        self.assertEqual(sorted(LienDrive.objects.values_list("nom", "dossier")), [("A.pdf", ""), ("B", "")])

    def test_corriger_un_import(self):
        imp = self.import_a_verifier()
        self.outil(
            "corriger_import", uuid=str(imp.uuid),
            proposition=proposition(oeuvres=[oeuvre_proposee(titre=f"Africa {DEMI}")], segments=[segment_propose(0, 0)]),
        )  # fmt: skip
        imp.refresh_from_db()
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Africa")
        self.lisible(imp)

    def test_la_page_de_verification(self):
        imp = self.import_a_verifier()
        self.client.force_login(self.compte)
        corps = json.dumps({"proposition": proposition(oeuvres=[oeuvre_proposee(titre=f"Africa {DEMI}")], segments=[segment_propose(0, 0)])})
        reponse = self.client.post(
            reverse("importation:enregistrer", args=[imp.uuid]), corps, content_type="application/json", HTTP_ACCEPT="application/json"
        )
        self.assertEqual(reponse.status_code, 200)
        imp.refresh_from_db()
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Africa")
        self.lisible(imp)
        # Même porte pour tout le monde : services.verifier_proposition.
        propre = services.verifier_proposition(proposition(oeuvres=[oeuvre_proposee(titre=f"A{DEMI}")], segments=[segment_propose(0, 0)]), 1)
        self.assertEqual(propre["oeuvres"][0]["titre"], "A")

    def test_une_etiquette_d_oeuvre(self):
        oeuvre = creer_oeuvre("Africa")
        self.outil("modifier_oeuvre", uuid=str(oeuvre.uuid), champs={"etiquettes": [f"concert {DEMI}"]})
        self.assertEqual(Oeuvre.objects.get().etiquettes, ["concert"])
        self.outil("voir_oeuvre", uuid=str(oeuvre.uuid))

    def test_un_json_trop_imbrique_est_refuse(self):
        reponse = self.client.post(
            "/mcp", "[" * 200_000, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {self.jeton}", **EN_HTTPS
        )
        self.assertEqual((reponse.status_code, reponse.json()["error"]["code"]), (400, -32700))
