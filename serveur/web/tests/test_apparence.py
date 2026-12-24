"""
Les couleurs du site (web/apparence.py, architecture §8.2) : claire, sombre ou comme l'appareil, retenu par un
cookie, appareil par appareil. La feuille de nuit est branchée d'après ce choix, partout, jamais sur le papier.
"""
import re

from django.test import TestCase
from django.urls import reverse

from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte, creer_oeuvre, creer_partie
from web.tests.test_adresses import variables

SELON_L_APPAREIL = "screen and (prefers-color-scheme: dark)"


class ApparenceTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha", administrateur=False)
        self.partie = creer_partie(creer_oeuvre("Marche d'essai"), "Clarinette", pupitre="1")
        self.client.force_login(self.camille)

    def choisir(self, valeur, depuis="compte"):
        return self.client.post(reverse("web:apparence"), {"apparence": valeur, "depuis": depuis})

    def nuit(self, adresse):
        """L'attribut « media » de la feuille de nuit d'une page ; None : la page n'a que les couleurs du jour."""
        page = self.client.get(adresse, follow=True)
        self.assertEqual(page.status_code, 200)
        medias = re.findall(r'<link rel="stylesheet" href="[^"]*/nuit\.css" media="([^"]*)">', page.content.decode())
        self.assertLessEqual(len(medias), 1)
        return medias[0] if medias else None

    def test_toutes_les_pages_suivent_le_choix(self):
        """Une page du site, le lecteur, et la page de connexion une fois déconnecté : le même cookie, donc d'emblée."""
        for choix, attendu in (("sombre", "screen"), ("claire", None), ("appareil", SELON_L_APPAREIL)):
            with self.subTest(choix=choix):
                self.client.force_login(self.camille)
                self.choisir(choix)
                self.assertEqual(self.nuit(reverse("web:accueil")), attendu)
                self.assertEqual(self.nuit(reverse("lecteur:partie", args=[self.partie.uuid])), attendu)
                self.client.post(reverse("comptes:deconnexion"))
                self.assertEqual(self.nuit(reverse("comptes:connexion")), attendu)

    def test_retenu_un_an_sur_cet_appareil(self):
        cookie = self.choisir("sombre").cookies["partitions_apparence"]
        self.assertEqual((cookie.value, cookie["httponly"], cookie["samesite"]), ("sombre", True, "Lax"))
        self.assertGreater(cookie["max-age"], 300 * 24 * 3600)
        # « Comme l'appareil » : rien à retenir, le cookie disparaît.
        self.assertEqual(self.choisir("appareil").cookies["partitions_apparence"]["max-age"], 0)
        # Un autre appareil n'en sait rien.
        self.choisir("sombre")
        self.client.cookies.clear()
        self.client.force_login(self.camille)
        self.assertEqual(self.nuit(reverse("web:accueil")), SELON_L_APPAREIL)

    def test_valeur_inconnue(self):
        reponse = self.choisir("fluo")
        self.assertEqual(reponse.status_code, 400)
        self.assertNotIn("partitions_apparence", reponse.cookies)
        self.client.cookies["partitions_apparence"] = "fluo"
        self.assertEqual(self.nuit(reverse("web:accueil")), SELON_L_APPAREIL)

    def test_barre_du_navigateur(self):
        jour, nuit = variables()["papier"], variables(nuit=True)["papier"]
        for choix, schema, attendues in (
            ("claire", "light", [f'content="{jour}">']),
            ("sombre", "dark", [f'content="{nuit}">']),
            ("appareil", "light dark", [f'content="{jour}" media="(prefers-color-scheme: light)">', f'content="{nuit}" media="(prefers-color-scheme: dark)">']),
        ):
            with self.subTest(choix=choix):
                self.choisir(choix)
                texte = self.client.get(reverse("web:accueil")).content.decode()
                self.assertIn(f'<meta name="color-scheme" content="{schema}">', texte)
                self.assertEqual(re.findall(r'<meta name="theme-color" (.*)$', texte, re.M), attendues)

    def test_la_rangee_dit_le_choix_et_ramene_ou_l_on_etait(self):
        """Dans Réglages (administrateur) et dans Mon compte (tout le monde), avec un seul choix coché."""
        for compte, nom, depuis in ((self.camille, "web:reglages", "reglages"), (self.camille, "web:mon_compte", "compte"), (self.sacha, "web:mon_compte", "compte")):
            with self.subTest(compte=compte.username, page=nom):
                self.client.force_login(compte)
                self.assertRedirects(self.choisir("sombre", depuis), reverse(nom) + "#apparence", fetch_redirect_response=False)
                page = self.client.get(reverse(nom))
                self.assertContains(page, '<span class="titre">Apparence</span><span class="valeur">Sombre</span>')
                self.assertEqual(re.findall(r'value="(\w+)" class="entree" aria-pressed="true"', page.content.decode()), ["sombre"])
                self.assertContains(page, f'<input type="hidden" name="depuis" value="{depuis}">', html=True)

    def test_choisi_apres_la_fin_de_la_session(self):
        """La connexion ramène à /apparence/ (GET) : « Mon compte », sans rien changer, au lieu d'une page d'erreur."""
        self.client.logout()
        adresse = reverse("web:apparence")
        self.assertRedirects(self.choisir("sombre"), f"{reverse('comptes:connexion')}?next={adresse}")
        connexion = {"username": "sacha", "password": MOT_DE_PASSE, "next": adresse}
        reponse = self.client.post(reverse("comptes:connexion"), connexion, follow=True)
        self.assertEqual((reponse.status_code, reponse.request["PATH_INFO"]), (200, reverse("web:mon_compte")))
        self.assertNotIn("partitions_apparence", self.client.cookies)
