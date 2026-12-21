"""Connexion de Claude (OAuth 2.1 avec PKCE) : découverte, enregistrement, autorisation, jetons."""
import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque.models import Historique
from bibliotheque.tests.outils import creer_compte

from .. import oauth
from ..models import ClientOAuth, CodeOAuth, JetonOAuth
from .aides import EN_HTTPS, RETOUR, ConnexionClaude

PRODUCTION = {"MODE_DEVELOPPEMENT": False, "DEBUG": False}


class DecouverteTests(TestCase):
    def test_metadonnees(self):
        ressource = self.client.get("/.well-known/oauth-protected-resource/mcp", **EN_HTTPS).json()
        self.assertTrue(ressource["resource"].endswith("/mcp"))
        self.assertEqual(ressource["scopes_supported"], ["partitions"])
        self.assertEqual(ressource["authorization_servers"], [ressource["resource"][: -len("/mcp")]])
        self.assertEqual(self.client.get("/.well-known/oauth-protected-resource", **EN_HTTPS).json(), ressource)
        serveur = self.client.get("/.well-known/oauth-authorization-server", **EN_HTTPS).json()
        self.assertEqual(serveur["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(serveur["token_endpoint_auth_methods_supported"], ["none"])
        self.assertTrue(serveur["authorization_endpoint"].endswith("/oauth/autoriser/"))
        self.assertTrue(serveur["token_endpoint"].endswith("/oauth/jeton/"))
        self.assertTrue(serveur["registration_endpoint"].endswith("/oauth/enregistrer/"))

    @override_settings(**PRODUCTION, PARTITIONS_ADRESSES=["http://192.168.1.10:8050", "https://partitions.exemple.fr/"])
    def test_en_production_l_adresse_vient_du_reglage_et_jamais_de_la_requete(self):
        # Un en-tête Host choisi par un tiers ne change pas les adresses annoncées à Claude.
        serveur = self.client.get("/.well-known/oauth-authorization-server", HTTP_HOST="pirate.example").json()
        self.assertEqual(serveur["issuer"], "https://partitions.exemple.fr")
        self.assertEqual(serveur["token_endpoint"], "https://partitions.exemple.fr/oauth/jeton/")
        ressource = self.client.get("/.well-known/oauth-protected-resource/mcp", HTTP_HOST="pirate.example").json()
        self.assertEqual(ressource["resource"], "https://partitions.exemple.fr/mcp")
        reponse = self.client.post("/mcp", "{}", content_type="application/json", HTTP_HOST="pirate.example")
        self.assertIn('resource_metadata="https://partitions.exemple.fr/.well-known/', reponse["WWW-Authenticate"])

    @override_settings(**PRODUCTION, PARTITIONS_ADRESSES=["http://192.168.1.10:8050"])
    def test_sans_adresse_https_le_connecteur_est_indisponible(self):
        with self.assertLogs("django.request", "ERROR"):  # les 503 sont notés dans le journal
            self._verifier_indisponible()

    def _verifier_indisponible(self):
        for adresse in ("/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource/mcp"):
            with self.subTest(adresse=adresse):
                reponse = self.client.get(adresse)
                self.assertEqual(reponse.status_code, 503)
                self.assertEqual(reponse.json()["error"], "temporarily_unavailable")
        reponse = self.client.post(
            "/oauth/enregistrer/", json.dumps({"redirect_uris": [RETOUR]}), content_type="application/json"
        )
        self.assertEqual(reponse.status_code, 503)
        self.client.force_login(creer_compte())
        reponse = self.client.get("/oauth/autoriser/", {"client_id": "x"})
        self.assertEqual(reponse.status_code, 503)
        self.assertContains(reponse, "adresse https", status_code=503)

    def test_mcp_sans_jeton_indique_ou_se_connecter(self):
        reponse = self.client.post("/mcp", "{}", content_type="application/json", **EN_HTTPS)
        self.assertEqual(reponse.status_code, 401)
        self.assertIn("/.well-known/oauth-protected-resource/mcp", reponse["WWW-Authenticate"])
        self.assertIn('scope="partitions"', reponse["WWW-Authenticate"])
        self.assertNotIn("invalid_token", reponse["WWW-Authenticate"])
        self.assertEqual(reponse["Cache-Control"], "no-store")
        reponse = self.client.post("/mcp", "{}", content_type="application/json", HTTP_AUTHORIZATION="Bearer faux")
        self.assertEqual(reponse.status_code, 401)
        self.assertIn('error="invalid_token"', reponse["WWW-Authenticate"])


class EnregistrementTests(ConnexionClaude, TestCase):
    def test_claude_s_enregistre(self):
        reponse = self.client.post(
            "/oauth/enregistrer/",
            json.dumps({"client_name": "Claude", "redirect_uris": [RETOUR]}),
            content_type="application/json",
        )
        self.assertEqual(reponse.status_code, 201)
        self.assertEqual(reponse.json()["redirect_uris"], [RETOUR])
        self.assertEqual(reponse.json()["token_endpoint_auth_method"], "none")
        self.assertEqual(ClientOAuth.objects.get().nom, "Claude")

    def test_adresses_de_retour_refusees(self):
        for uris in (
            ["https://pirate.example/api/mcp/auth_callback"],
            ["https://claude.ai/autre"],
            ["http://claude.ai/api/mcp/auth_callback"],
            [],
            "https://claude.ai/api/mcp/auth_callback",
            ["https://claude.ai/api/mcp/auth_callback#x"],
            [RETOUR] * 11,
        ):
            with self.subTest(uris=uris):
                reponse = self.client.post(
                    "/oauth/enregistrer/", json.dumps({"redirect_uris": uris}), content_type="application/json"
                )
                self.assertEqual(reponse.status_code, 400)
        reponse = self.client.post("/oauth/enregistrer/", "pas du json", content_type="application/json")
        self.assertEqual(reponse.status_code, 400)
        self.assertFalse(ClientOAuth.objects.exists())

    def test_claude_code_en_local_accepte(self):
        self.enregistrer(["http://localhost:53682/callback"])

    def test_les_anciens_enregistrements_ne_sont_jamais_effaces_automatiquement(self):
        vieux = ClientOAuth.objects.create(client_id="vieux", redirect_uris=[RETOUR])
        self.enregistrer()
        self.assertTrue(ClientOAuth.objects.filter(pk=vieux.pk).exists())


class AutorisationTests(ConnexionClaude, TestCase):
    def setUp(self):
        self.compte = creer_compte("camille")
        self.client_id = self.enregistrer()
        self.verificateur = secrets.token_urlsafe(48)

    def test_il_faut_etre_connecte_a_partitions(self):
        reponse = self.client.get("/oauth/autoriser/", self.parametres(self.client_id, self.verificateur))
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(reponse["Location"].startswith(reverse("comptes:connexion") + "?next=/oauth/autoriser/"))

    def test_page_d_autorisation(self):
        self.client.force_login(self.compte)
        reponse = self.client.get("/oauth/autoriser/", self.parametres(self.client_id, self.verificateur))
        self.assertContains(reponse, "Autoriser Claude ?")
        self.assertContains(reponse, "claude.ai")
        self.assertContains(reponse, "camille")
        self.assertContains(reponse, 'name="code_challenge"')
        self.assertEqual(reponse["Cache-Control"].count("no-cache") + reponse["Cache-Control"].count("no-store"), 2)

    def test_accord_trace_dans_l_historique(self):
        navigateur = Client()
        navigateur.force_login(self.compte)
        self.obtenir_code(navigateur, self.client_id, self.verificateur)
        ligne = Historique.objects.get(action="autoriser_claude")
        self.assertEqual(ligne.utilisateur, self.compte)
        self.assertIn("claude.ai", ligne.resume)
        # Le code n'est gardé que sous forme d'empreinte.
        self.assertEqual(len(CodeOAuth.objects.get().code_hash), 64)

    def test_refus(self):
        self.client.force_login(self.compte)
        reponse = self.client.post(
            "/oauth/autoriser/", {**self.parametres(self.client_id, self.verificateur), "decision": "refuser"}
        )
        self.assertEqual(reponse.status_code, 302)
        valeurs = parse_qs(urlsplit(reponse["Location"]).query)
        self.assertEqual(valeurs["error"], ["access_denied"])
        self.assertEqual(valeurs["state"], ["etat-123"])
        self.assertFalse(CodeOAuth.objects.exists())

    def test_client_inconnu_ou_retour_different(self):
        self.client.force_login(self.compte)
        reponse = self.client.get("/oauth/autoriser/", self.parametres("inconnu", self.verificateur))
        self.assertEqual(reponse.status_code, 400)
        self.assertContains(reponse, "retirez le connecteur", status_code=400)
        reponse = self.client.get(
            "/oauth/autoriser/",
            {**self.parametres(self.client_id, self.verificateur), "redirect_uri": "https://claude.com/api/mcp/auth_callback"},
        )
        self.assertEqual(reponse.status_code, 400)

    def test_pkce_obligatoire(self):
        self.client.force_login(self.compte)
        for changement in ({"code_challenge_method": "plain"}, {"code_challenge": "court"}):
            with self.subTest(changement=changement):
                reponse = self.client.get(
                    "/oauth/autoriser/", {**self.parametres(self.client_id, self.verificateur), **changement}
                )
                self.assertIn("error=invalid_request", reponse["Location"])
        reponse = self.client.get(
            "/oauth/autoriser/", {**self.parametres(self.client_id, self.verificateur), "response_type": "token"}
        )
        self.assertIn("error=unsupported_response_type", reponse["Location"])

    def test_claude_code_port_local_variable(self):
        client_id = self.enregistrer(["http://localhost:1234/callback"])
        navigateur = Client()
        navigateur.force_login(self.compte)
        retour = "http://localhost:53682/callback"
        code = self.obtenir_code(navigateur, client_id, self.verificateur, retour=retour)
        self.assertEqual(self.echanger(client_id, code, self.verificateur, retour=retour).status_code, 200)


class JetonTests(ConnexionClaude, TestCase):
    def setUp(self):
        self.compte = creer_compte()
        self.navigateur = Client()
        self.navigateur.force_login(self.compte)

    def ping(self, jeton):
        return self.rpc(jeton, "ping")

    def test_connexion_complete_puis_appel_mcp(self):
        jetons, _ = self.connecter_claude(self.compte)
        self.assertEqual(jetons["token_type"], "Bearer")
        self.assertEqual(jetons["scope"], "partitions")
        self.assertEqual(jetons["expires_in"], 3600)
        jeton = JetonOAuth.objects.get()
        # Seules des empreintes sont gardées dans la base, jamais les jetons eux-mêmes.
        self.assertEqual(jeton.acces_hash, oauth.empreinte(jetons["access_token"]))
        self.assertEqual(jeton.rafraichissement_hash, oauth.empreinte(jetons["refresh_token"]))
        self.assertEqual(jeton.utilisateur, self.compte)
        reponse = self.ping(jetons["access_token"])
        self.assertEqual(reponse.json(), {"jsonrpc": "2.0", "id": 1, "result": {}})
        jeton.refresh_from_db()
        self.assertIsNotNone(jeton.utilise_le)

    def test_code_a_usage_unique_rendu_expire_et_non_efface(self):
        client_id = self.enregistrer()
        verificateur = secrets.token_urlsafe(48)
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        self.assertEqual(self.echanger(client_id, code, verificateur).status_code, 200)
        reponse = self.echanger(client_id, code, verificateur)
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.json()["error"], "invalid_grant")
        # Le code utilisé reste en base, expiré : la tâche de nettoyage l'effacera (§3.6 e).
        self.assertLess(CodeOAuth.objects.get().expire_le, timezone.now())

    def test_mauvais_verificateur_ou_mauvaise_adresse(self):
        client_id = self.enregistrer()
        verificateur = secrets.token_urlsafe(48)
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        self.assertEqual(self.echanger(client_id, code, secrets.token_urlsafe(48)).json()["error"], "invalid_grant")
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        self.assertEqual(self.echanger(client_id, code, "trop-court").json()["error"], "invalid_grant")
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        reponse = self.echanger(client_id, code, verificateur, retour="https://claude.com/api/mcp/auth_callback")
        self.assertEqual(reponse.json()["error"], "invalid_grant")
        self.assertFalse(JetonOAuth.objects.exists())

    def test_code_d_un_autre_client(self):
        client_id = self.enregistrer()
        autre = self.enregistrer()
        verificateur = secrets.token_urlsafe(48)
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        self.assertEqual(self.echanger(autre, code, verificateur).json()["error"], "invalid_grant")
        reponse = self.echanger("inconnu", code, verificateur)
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.json()["error"], "invalid_client")

    def test_code_expire(self):
        client_id = self.enregistrer()
        verificateur = secrets.token_urlsafe(48)
        code = self.obtenir_code(self.navigateur, client_id, verificateur)
        CodeOAuth.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.echanger(client_id, code, verificateur).json()["error"], "invalid_grant")

    def test_renouvellement_avec_rotation(self):
        jetons, _ = self.connecter_claude(self.compte)
        reponse = self.client.post(
            "/oauth/jeton/", {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]}
        )
        nouveaux = reponse.json()
        self.assertNotEqual(nouveaux["access_token"], jetons["access_token"])
        self.assertNotEqual(nouveaux["refresh_token"], jetons["refresh_token"])
        self.assertEqual(JetonOAuth.objects.count(), 1)
        self.assertEqual(self.ping(nouveaux["access_token"]).status_code, 200)
        self.assertEqual(self.ping(jetons["access_token"]).status_code, 401)
        # L'ancien jeton de renouvellement ne sert plus.
        reponse = self.client.post(
            "/oauth/jeton/", {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]}
        )
        self.assertEqual(reponse.json()["error"], "invalid_grant")
        # Format JSON toléré.
        reponse = self.client.post(
            "/oauth/jeton/",
            json.dumps({"grant_type": "refresh_token", "refresh_token": nouveaux["refresh_token"]}),
            content_type="application/json",
        )
        self.assertEqual(reponse.status_code, 200)

    def test_renouvellement_expire(self):
        jetons, _ = self.connecter_claude(self.compte)
        JetonOAuth.objects.update(rafraichissement_expire_le=timezone.now() - timedelta(seconds=1))
        reponse = self.client.post(
            "/oauth/jeton/", {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]}
        )
        self.assertEqual(reponse.json()["error"], "invalid_grant")

    def test_type_inconnu(self):
        reponse = self.client.post("/oauth/jeton/", {"grant_type": "password"})
        self.assertEqual(reponse.json()["error"], "unsupported_grant_type")
        self.assertEqual(self.client.get("/oauth/jeton/").status_code, 405)

    def test_jeton_d_acces_expire(self):
        jetons, _ = self.connecter_claude(self.compte)
        JetonOAuth.objects.update(acces_expire_le=timezone.now() - timedelta(seconds=1))
        reponse = self.ping(jetons["access_token"])
        self.assertEqual(reponse.status_code, 401)
        self.assertIn('error="invalid_token"', reponse["WWW-Authenticate"])

    def test_compte_desactive(self):
        jetons, _ = self.connecter_claude(self.compte)
        self.compte.is_active = False
        self.compte.save()
        self.assertEqual(self.ping(jetons["access_token"]).status_code, 401)
        reponse = self.client.post(
            "/oauth/jeton/", {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]}
        )
        self.assertEqual(reponse.json()["error"], "invalid_grant")

