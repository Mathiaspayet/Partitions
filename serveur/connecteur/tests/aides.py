"""Aides communes aux tests du connecteur : faire ce que fait Claude (aucun test ici)."""
import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlsplit

from django.test import Client

from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte

from .. import mcp_outils

RETOUR = "https://claude.ai/api/mcp/auth_callback"
EN_HTTPS = {"HTTP_X_FORWARDED_PROTO": "https"}


def defi_pkce(verificateur):
    return base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest()).rstrip(b"=").decode()


class ConnexionClaude:
    """Mixin : le parcours de connexion de Claude, étape par étape (comme triphotos)."""

    def enregistrer(self, uris=(RETOUR,), nom="Claude"):
        reponse = self.client.post(
            "/oauth/enregistrer/",
            data=json.dumps({"client_name": nom, "redirect_uris": list(uris)}),
            content_type="application/json",
            **EN_HTTPS,
        )
        self.assertEqual(reponse.status_code, 201, reponse.content)
        return reponse.json()["client_id"]

    def parametres(self, client_id, verificateur, retour=RETOUR, etat="etat-123"):
        return {
            "client_id": client_id,
            "redirect_uri": retour,
            "response_type": "code",
            "state": etat,
            "code_challenge": defi_pkce(verificateur),
            "code_challenge_method": "S256",
            "scope": "partitions",
        }

    def obtenir_code(self, navigateur, client_id, verificateur, retour=RETOUR):
        """La personne (déjà connectée dans « navigateur ») autorise Claude : renvoie le code."""
        reponse = navigateur.post(
            "/oauth/autoriser/", {**self.parametres(client_id, verificateur, retour), "decision": "autoriser"}, **EN_HTTPS
        )
        self.assertEqual(reponse.status_code, 302, reponse.content)
        valeurs = parse_qs(urlsplit(reponse["Location"]).query)
        self.assertEqual(valeurs["state"], ["etat-123"])
        return valeurs["code"][0]

    def echanger(self, client_id, code, verificateur, retour=RETOUR):
        return self.client.post(
            "/oauth/jeton/",
            {
                "grant_type": "authorization_code",
                "client_id": client_id,
                "code": code,
                "redirect_uri": retour,
                "code_verifier": verificateur,
            },
            **EN_HTTPS,
        )

    def connecter_claude(self, utilisateur=None):
        """Tout le parcours ; renvoie (jetons, utilisateur)."""
        utilisateur = utilisateur or creer_compte()
        navigateur = Client()
        navigateur.force_login(utilisateur)
        client_id = self.enregistrer()
        verificateur = secrets.token_urlsafe(48)
        code = self.obtenir_code(navigateur, client_id, verificateur)
        reponse = self.echanger(client_id, code, verificateur)
        self.assertEqual(reponse.status_code, 200, reponse.content)
        return reponse.json(), utilisateur

    def rpc(self, jeton, methode, params=None, id_=1, **entetes):
        message = {"jsonrpc": "2.0", "id": id_, "method": methode}
        if params is not None:
            message["params"] = params
        return self.client.post(
            "/mcp",
            data=json.dumps(message),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {jeton}",
            **EN_HTTPS,
            **entetes,
        )


class AppelOutils:
    """Mixin : appeler un outil directement (sans passer par HTTP) au nom de self.compte."""

    def appel(self, nom_outil, /, **arguments):
        """Résultat MCP brut (content, isError)."""
        return mcp_outils.appeler(nom_outil, arguments, self.compte)

    def outil(self, nom_outil, /, **arguments):
        """Résultat décodé d'un outil qui doit réussir."""
        resultat = self.appel(nom_outil, **arguments)
        self.assertFalse(resultat["isError"], resultat["content"][0]["text"])
        return json.loads(resultat["content"][0]["text"])

    def erreur(self, nom_outil, /, **arguments):
        """Message d'un outil qui doit refuser."""
        resultat = self.appel(nom_outil, **arguments)
        self.assertTrue(resultat["isError"], resultat["content"][0]["text"][:500])
        return resultat["content"][0]["text"]

    def images(self, resultat):
        """Les images (octets JPEG) d'un résultat brut."""
        return [base64.b64decode(c["data"]) for c in resultat["content"] if c["type"] == "image"]


__all__ = ["AppelOutils", "ConnexionClaude", "EN_HTTPS", "MOT_DE_PASSE", "RETOUR", "defi_pkce"]
