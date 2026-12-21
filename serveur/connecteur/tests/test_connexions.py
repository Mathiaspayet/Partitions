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
        reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "Aucune appli Claude connectée")
        self.connecter_claude(self.camille)
        reponse = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(reponse, "<td>Claude</td>", html=False)
        self.assertContains(reponse, "camille")
        self.assertContains(reponse, "Active")
        self.assertContains(reponse, "jamais")  # pas encore utilisée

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
