"""Page de réglages « Connexions de Claude » (connecteur:connexions) et retrait d'un accès."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque.models import Historique
from bibliotheque.tests.outils import creer_compte

from ..models import ClientOAuth, JetonOAuth
from .aides import ConnexionClaude


class ConnexionsTests(ConnexionClaude, TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)

    def test_page_protegee(self):
        self.client.logout()
        for methode, adresse in (("get", reverse("connecteur:connexions")), ("post", reverse("connecteur:retirer", args=[1]))):
            with self.subTest(adresse=adresse):
                reponse = getattr(self.client, methode)(adresse)
                self.assertEqual(reponse.status_code, 302)
                self.assertTrue(reponse["Location"].startswith(reverse("comptes:connexion") + "?next="))

    def test_liste_vide_puis_une_connexion(self):
        with override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr"]):  # sans https : test_adresse_a_donner_a_claude
            reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "Aucune appli Claude connectée")
        self.connecter_claude(self.camille)
        reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertNotContains(reponse, "Aucune appli Claude connectée")
        self.assertContains(reponse, '<span class="titre">Claude</span>')
        self.assertContains(reponse, "camille · jamais utilisée")
        self.assertNotContains(reponse, "Expirée")  # une connexion en ordre ne se dit pas

    def test_connexion_expiree(self):
        self.connecter_claude(self.camille)
        JetonOAuth.objects.update(rafraichissement_expire_le=timezone.now() - timedelta(days=1))
        self.assertContains(self.client.get(reverse("connecteur:connexions")), "Expirée")

    def test_adresse_a_donner_a_claude(self):
        reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "pas encore d'adresse https")
        with override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr"]):
            reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "<code>https://partitions.exemple.fr/mcp</code>", html=False)

    def test_retirer_un_acces(self):
        jetons, _ = self.connecter_claude(self.camille)
        jeton = JetonOAuth.objects.get()
        self.assertEqual(self.client.get(reverse("connecteur:retirer", args=[jeton.pk])).status_code, 405)
        reponse = self.client.post(reverse("connecteur:retirer", args=[jeton.pk]), follow=True)
        self.assertRedirects(reponse, reverse("connecteur:connexions"))
        self.assertContains(reponse, "est retiré")
        self.assertFalse(JetonOAuth.objects.exists())
        self.assertFalse(ClientOAuth.objects.exists())  # plus aucun jeton : l'enregistrement part aussi
        self.assertTrue(Historique.objects.filter(action="retirer_claude", utilisateur=self.camille).exists())
        # Claude n'a plus accès, ni par son jeton d'accès, ni par son jeton de renouvellement.
        self.assertEqual(self.rpc(jetons["access_token"], "ping").status_code, 401)
        reponse = self.client.post(
            "/oauth/jeton/", {"grant_type": "refresh_token", "refresh_token": jetons["refresh_token"]}
        )
        self.assertEqual(reponse.json()["error"], "invalid_grant")
        self.assertEqual(self.client.post(reverse("connecteur:retirer", args=[jeton.pk])).status_code, 404)

    def test_retirer_un_acces_garde_les_autres(self):
        self.connecter_claude(self.camille)
        sacha = creer_compte("sacha")
        self.connecter_claude(sacha)
        jeton = JetonOAuth.objects.get(utilisateur=sacha)
        self.client.post(reverse("connecteur:retirer", args=[jeton.pk]))
        self.assertEqual(list(JetonOAuth.objects.values_list("utilisateur__username", flat=True)), ["camille"])
        self.assertEqual(ClientOAuth.objects.count(), 1)


class EnregistrementsJamaisUtilisesTests(ConnexionClaude, TestCase):
    """
    Les enregistrements anonymes qui n'ont jamais abouti (aucune personne n'a autorisé l'accès) ne sont
    pas effacés d'office (§3.6) : la page les compte et une personne peut les effacer (§4.5).
    """

    def setUp(self):
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)

    def vieux_client(self, n, **champs):
        client = ClientOAuth.objects.create(client_id=f"robot-{n}", nom=f"Robot {n}", redirect_uris=["https://claude.ai/api/mcp/auth_callback"], **champs)
        ClientOAuth.objects.filter(pk=client.pk).update(cree_le=timezone.now() - timedelta(days=2))
        return client

    def test_compter_puis_effacer(self):
        self.connecter_claude(self.camille)
        utilise = ClientOAuth.objects.get()
        ClientOAuth.objects.filter(pk=utilise.pk).update(cree_le=timezone.now() - timedelta(days=30))
        for n in range(3):
            self.vieux_client(n)
        en_cours = ClientOAuth.objects.create(client_id="en-cours", nom="Claude", redirect_uris=["https://claude.ai/api/mcp/auth_callback"])
        reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "3 enregistrements de Claude n'ont jamais servi")
        adresse = reverse("connecteur:effacer_inutilises")
        self.assertEqual(self.client.get(adresse).status_code, 405)
        reponse = self.client.post(adresse, follow=True)
        self.assertRedirects(reponse, reverse("connecteur:connexions"))
        self.assertContains(reponse, "3 enregistrements inutilisés effacés")
        # Restent : celui qui a un jeton, et celui de moins d'une heure (une connexion peut être en cours).
        self.assertEqual(set(ClientOAuth.objects.values_list("pk", flat=True)), {utilise.pk, en_cours.pk})
        self.assertTrue(Historique.objects.filter(action="effacer_enregistrements_claude", utilisateur=self.camille).exists())
        self.assertNotContains(self.client.get(reverse("connecteur:connexions")), "n'ont jamais servi")

    def test_page_protegee(self):
        self.client.logout()
        reponse = self.client.post(reverse("connecteur:effacer_inutilises"))
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(ClientOAuth.objects.count(), 0)
