"""Le point /mcp (JSON-RPC « Streamable HTTP » sans session) : protocole, sécurité, outils annoncés."""
import json

from django.test import TestCase, override_settings

from bibliotheque.tests.outils import creer_compte

from .. import mcp, mcp_outils
from .aides import EN_HTTPS, ConnexionClaude

OUTILS_DE_L_ARCHITECTURE = {
    "etat_bibliotheque", "chercher_oeuvres", "voir_oeuvre", "modifier_oeuvre", "modifier_partie",
    "lister_ensembles", "voir_ensemble", "enregistrer_ensemble", "enregistrer_pupitre", "modifier_repertoire",
    "lister_imports", "voir_import", "voir_entetes",
    "voir_page", "lire_texte_page", "corriger_import", "valider_imports", "ecarter_import", "lister_setlists",
    "voir_setlist", "enregistrer_setlist", "manquants", "historique",
    "lister_instruments", "enregistrer_instrument",
    "importer_liens", "lister_liens", "preparer_envoi", "couper_pages_doubles",
}  # fmt: skip
OUTILS_D_ECRITURE = {
    "enregistrer_instrument", "importer_liens", "preparer_envoi",
    "modifier_oeuvre", "modifier_partie", "modifier_repertoire", "corriger_import", "valider_imports",
    "ecarter_import", "enregistrer_setlist", "enregistrer_ensemble", "enregistrer_pupitre",
    "couper_pages_doubles",
}  # fmt: skip


class ProtocoleTests(ConnexionClaude, TestCase):
    def setUp(self):
        jetons, self.compte = self.connecter_claude(creer_compte("camille"))
        self.jeton = jetons["access_token"]

    def test_initialize(self):
        reponse = self.rpc(
            self.jeton,
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "essai", "version": "1"}},
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Cache-Control"], "no-store")
        resultat = reponse.json()["result"]
        self.assertEqual(resultat["protocolVersion"], "2025-06-18")
        self.assertEqual(resultat["serverInfo"]["name"], "partitions")
        self.assertIn("tools", resultat["capabilities"])
        self.assertIn("etat_bibliotheque", resultat["instructions"])
        self.assertIn("confirmer=true", resultat["instructions"])
        # Version inconnue : le serveur propose la sienne.
        resultat = self.rpc(self.jeton, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]
        self.assertEqual(resultat["protocolVersion"], mcp.VERSIONS[0])

    def test_tous_les_outils_de_l_architecture_sont_annonces(self):
        outils = self.rpc(self.jeton, "tools/list").json()["result"]["tools"]
        noms = {outil["name"] for outil in outils}
        self.assertEqual(noms, OUTILS_DE_L_ARCHITECTURE)
        for outil in outils:
            with self.subTest(outil=outil["name"]):
                self.assertTrue(outil["description"])
                self.assertEqual(outil["inputSchema"]["type"], "object")
                self.assertFalse(outil["inputSchema"]["additionalProperties"])
                self.assertEqual(outil["annotations"]["readOnlyHint"], outil["name"] not in OUTILS_D_ECRITURE)
                # Aucun outil ne prend de chemin de fichier.
                self.assertFalse({"chemin", "fichier", "dossier"} & set(outil["inputSchema"]["properties"]))

    def test_appel_d_outil(self):
        reponse = self.rpc(self.jeton, "tools/call", {"name": "etat_bibliotheque", "arguments": {}})
        resultat = reponse.json()["result"]
        self.assertFalse(resultat["isError"])
        donnees = json.loads(resultat["content"][0]["text"])
        self.assertEqual(donnees["connecte"], "camille")

    def test_outil_inconnu_et_arguments_invalides(self):
        reponse = self.rpc(self.jeton, "tools/call", {"name": "effacer_tout", "arguments": {}}).json()
        self.assertEqual(reponse["error"]["code"], -32602)
        resultat = self.rpc(self.jeton, "tools/call", {"name": "voir_oeuvre", "arguments": {}}).json()["result"]
        self.assertTrue(resultat["isError"])
        self.assertIn("uuid", resultat["content"][0]["text"])
        resultat = self.rpc(
            self.jeton, "tools/call", {"name": "chercher_oeuvres", "arguments": {"chemin": "/volume1"}}
        ).json()["result"]
        self.assertTrue(resultat["isError"])
        self.assertIn("inconnu", resultat["content"][0]["text"])
        resultat = self.rpc(
            self.jeton, "tools/call", {"name": "chercher_oeuvres", "arguments": {"limite": "dix"}}
        ).json()["result"]
        self.assertTrue(resultat["isError"])

    def test_methodes_et_messages_invalides(self):
        self.assertEqual(self.rpc(self.jeton, "resources/list").json()["error"]["code"], -32601)
        self.assertEqual(self.rpc(self.jeton, "ping", params=[1]).json()["error"]["code"], -32602)
        reponse = self.client.post(
            "/mcp", "{pas du json", content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {self.jeton}"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["error"]["code"], -32700)
        reponse = self.client.post(
            "/mcp", json.dumps({"id": 1, "method": "ping"}), content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.jeton}",
        )
        self.assertEqual(reponse.json()["error"]["code"], -32600)

    def test_notification_et_lot(self):
        reponse = self.client.post(
            "/mcp",
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.jeton}",
        )
        self.assertEqual(reponse.status_code, 202)
        lot = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        reponse = self.client.post(
            "/mcp", json.dumps(lot), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {self.jeton}"
        )
        self.assertEqual([r["id"] for r in reponse.json()], [1, 2])
        trop = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(mcp.NOMBRE_MAX_MESSAGES + 1)]
        reponse = self.client.post(
            "/mcp", json.dumps(trop), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {self.jeton}"
        )
        self.assertEqual(reponse.status_code, 400)

    def test_get_refuse_et_corps_trop_gros(self):
        reponse = self.client.get("/mcp", HTTP_AUTHORIZATION=f"Bearer {self.jeton}")
        self.assertEqual(reponse.status_code, 405)
        self.assertEqual(reponse["Allow"], "POST")
        gros = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": "a" * mcp.TAILLE_MAX_REQUETE}})
        reponse = self.client.post(
            "/mcp", gros, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {self.jeton}"
        )
        self.assertEqual(reponse.status_code, 413)

    def test_adresse_avec_barre_finale(self):
        reponse = self.client.post(
            "/mcp/",
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.jeton}",
        )
        self.assertEqual(reponse.json(), {"jsonrpc": "2.0", "id": 1, "result": {}})

    def test_sans_jeton_aucun_outil(self):
        reponse = self.client.post(
            "/mcp",
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "etat_bibliotheque"}}),
            content_type="application/json",
        )
        self.assertEqual(reponse.status_code, 401)
        # Une session web (cookie) ne remplace pas le jeton.
        self.client.force_login(self.compte)
        reponse = self.client.post(
            "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), content_type="application/json"
        )
        self.assertEqual(reponse.status_code, 401)


@override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr", "http://192.168.1.10:8050"])
class OrigineTests(ConnexionClaude, TestCase):
    """Protection contre le « DNS rebinding » : seules les pages de Partitions et de Claude passent."""

    def setUp(self):
        jetons, _ = self.connecter_claude()
        self.jeton = jetons["access_token"]

    def test_origines(self):
        for origine, statut in (
            (None, 200),  # les serveurs de Claude n'envoient pas d'en-tête Origin
            ("https://claude.ai", 200),
            ("https://partitions.exemple.fr", 200),
            ("http://192.168.1.10:8050", 200),
            ("https://pirate.example", 403),
            ("null", 403),
        ):
            with self.subTest(origine=origine):
                entetes = {"HTTP_ORIGIN": origine} if origine else {}
                self.assertEqual(self.rpc(self.jeton, "ping", **entetes).status_code, statut)

    def test_l_en_tete_host_ne_sert_pas_d_origine(self):
        reponse = self.rpc(self.jeton, "ping", HTTP_ORIGIN="https://pirate.example", HTTP_HOST="pirate.example")
        self.assertEqual(reponse.status_code, 403)


class ErreurInterneTests(ConnexionClaude, TestCase):
    def test_une_erreur_imprevue_ne_montre_rien_d_interne(self):
        jetons, _ = self.connecter_claude()

        def casse(utilisateur):
            raise RuntimeError("/volume1/secret")

        definition, fonction = mcp_outils.OUTILS["etat_bibliotheque"]
        mcp_outils.OUTILS["etat_bibliotheque"] = (definition, casse)
        self.addCleanup(mcp_outils.OUTILS.__setitem__, "etat_bibliotheque", (definition, fonction))
        with self.assertLogs("connecteur.mcp_outils", "ERROR"):
            reponse = self.rpc(jetons["access_token"], "tools/call", {"name": "etat_bibliotheque", "arguments": {}})
        resultat = reponse.json()["result"]
        self.assertTrue(resultat["isError"])
        self.assertNotIn("volume1", resultat["content"][0]["text"])

    def test_en_https(self):
        # Sans adresse déclarée (poste de développement), l'adresse de la requête sert aux essais.
        reponse = self.client.get("/.well-known/oauth-protected-resource/mcp", **EN_HTTPS)
        self.assertTrue(reponse.json()["resource"].startswith("https://"))
