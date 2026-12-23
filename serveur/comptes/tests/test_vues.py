"""Pages des comptes : premier compte, connexion et verrouillage, nouveau compte, mots de passe."""
import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte
from comptes import creation_compte, reseau, verrouillage
from comptes.forms import NOMBRE_MAX_COMPTES
from comptes.models import EchecConnexion, EtatCompte
from comptes.views import formulaire_refuse

AUTRE_MOT_DE_PASSE = "encore-un-mot-de-passe-2027"
DEHORS = {"REMOTE_ADDR": "203.0.113.7"}
MAISON = {"REMOTE_ADDR": "192.168.1.20"}


class PremiereConnexionTests(TestCase):
    url = reverse("comptes:premiere_connexion")

    def donnees(self, **en_plus):
        return {
            "username": "camille",
            "nom_affiche": "Camille",
            "password1": MOT_DE_PASSE,
            "password2": MOT_DE_PASSE,
            **en_plus,
        }

    def test_sans_compte_la_connexion_mene_a_la_creation(self):
        self.assertRedirects(self.client.get(reverse("comptes:connexion")), self.url)
        self.assertRedirects(
            self.client.get(reverse("web:accueil")),
            f"{reverse('comptes:connexion')}?next=/",
            target_status_code=302,
        )

    def test_depuis_la_maison_sans_code(self):
        page = self.client.get(self.url, **MAISON)
        self.assertNotContains(page, "Code de création")
        self.assertContains(page, "Vous pourrez en ajouter d'autres")
        reponse = self.client.post(self.url, self.donnees(), **MAISON)
        self.assertRedirects(reponse, reverse("web:accueil"))
        camille = get_user_model().objects.get(username="camille")
        self.assertEqual(camille.profil.nom_affiche, "Camille")
        self.assertTrue(EtatCompte.objects.get(utilisateur=camille).administrateur)  # le premier compte gère l'appli
        self.assertEqual(int(self.client.session["_auth_user_id"]), camille.pk)

    def test_depuis_l_exterieur_le_code_est_demande(self):
        with self.assertLogs("comptes.views", "WARNING") as journal:
            page = self.client.get(self.url, **DEHORS)
        self.assertContains(page, "Code de création")
        self.assertIn(creation_compte.code(), "\n".join(journal.output))
        with self.assertLogs("comptes.views", "WARNING"):
            refuse = self.client.post(self.url, self.donnees(code="0000-0000-0000-0000"), **DEHORS)
        self.assertEqual(refuse.status_code, 200)
        self.assertContains(refuse, "Ce code n&#x27;est pas le bon")
        self.assertFalse(get_user_model().objects.exists())
        code = creation_compte.code().lower().replace("-", " ")
        with self.assertLogs("comptes.views", "WARNING"):
            reponse = self.client.post(self.url, self.donnees(code=code), **DEHORS)
        self.assertRedirects(reponse, reverse("web:accueil"))

    def test_proxy_inverse_vaut_l_exterieur(self):
        with self.assertLogs("comptes.views", "WARNING"):
            page = self.client.get(self.url, HTTP_X_FORWARDED_FOR="203.0.113.7", **MAISON)
        self.assertContains(page, "Code de création")

    def test_mot_de_passe_trop_court(self):
        reponse = self.client.post(self.url, self.donnees(password1="court", password2="court"), **MAISON)
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(get_user_model().objects.exists())

    def test_fermee_des_qu_un_compte_existe(self):
        creer_compte("camille")
        self.assertRedirects(self.client.get(self.url), reverse("comptes:connexion"))
        self.client.post(self.url, self.donnees(username="intrus"), **MAISON)
        self.assertFalse(get_user_model().objects.filter(username="intrus").exists())


class ConnexionTests(TestCase):
    url = reverse("comptes:connexion")

    def setUp(self):
        self.camille = creer_compte("camille")

    def test_page_de_connexion(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Identifiant")
        self.assertContains(page, "Mot de passe oublié ?")
        # Le guide donne la ligne entière : « python manage.py … » seule échouerait dans le Planificateur.
        self.assertContains(page, "guide d'installation, « Mot de passe oublié »", html=False)
        self.assertNotContains(page, "manage.py")

    def test_connexion_reussie(self):
        reponse = self.client.post(self.url, {"username": "camille", "password": MOT_DE_PASSE})
        self.assertRedirects(reponse, reverse("web:accueil"))

    def test_mauvais_mot_de_passe(self):
        reponse = self.client.post(self.url, {"username": "camille", "password": "faux"})
        self.assertContains(reponse, "Identifiant ou mot de passe incorrect")
        self.assertEqual(EchecConnexion.objects.count(), 1)

    def test_verrouillage_apres_cinq_essais(self):
        for _ in range(5):
            self.client.post(self.url, {"username": "camille", "password": "faux"}, **MAISON)
        reponse = self.client.post(self.url, {"username": "camille", "password": MOT_DE_PASSE}, **MAISON)
        self.assertContains(reponse, "Trop d&#x27;essais ratés")
        self.assertNotIn("_auth_user_id", self.client.session)
        # Changer d'identifiant depuis le même appareil ne permet pas de continuer.
        autre = creer_compte("sacha")
        reponse = self.client.post(self.url, {"username": autre.username, "password": MOT_DE_PASSE}, **MAISON)
        self.assertContains(reponse, "Trop d&#x27;essais ratés")

    def test_le_verrou_tombe_apres_quinze_minutes(self):
        il_y_a = timezone.now() - timedelta(minutes=16)
        for _ in range(5):
            EchecConnexion.objects.create(identifiant="camille", ip="192.168.1.20", quand=il_y_a)
        self.assertEqual(verrouillage.minutes_restantes("camille", "192.168.1.20"), 0)
        reponse = self.client.post(self.url, {"username": "camille", "password": MOT_DE_PASSE}, **MAISON)
        self.assertRedirects(reponse, reverse("web:accueil"))
        self.assertFalse(EchecConnexion.objects.filter(identifiant="camille").exists())

    def test_deja_connecte(self):
        self.client.force_login(self.camille)
        self.assertRedirects(self.client.get(self.url), reverse("web:accueil"))


class DeconnexionTests(TestCase):
    url = reverse("comptes:deconnexion")

    def setUp(self):
        self.client.force_login(creer_compte("camille"))

    def test_un_lien_demande_confirmation(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Se déconnecter ?")
        self.assertIn("_auth_user_id", self.client.session)

    def test_formulaire_deconnecte(self):
        reponse = self.client.post(self.url)
        self.assertRedirects(reponse, reverse("comptes:connexion"))
        self.assertNotIn("_auth_user_id", self.client.session)


class CsrfTests(TestCase):
    def test_page_claire_en_francais(self):
        creer_compte("camille")
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs("comptes.views", "WARNING"), self.assertLogs("django.security.csrf", "WARNING"):
            reponse = client.post(reverse("comptes:connexion"), {"username": "camille", "password": MOT_DE_PASSE})
        self.assertEqual(reponse.status_code, 403)
        self.assertContains(reponse, "Le formulaire a expiré", status_code=403)

    def test_json_sous_les_adresses_techniques(self):
        for chemin in ("/api/v1/synchro", "/lecteur/api/annotations", "/fichiers/abc.pdf"):
            with self.subTest(chemin=chemin):
                requete = RequestFactory().post(chemin)
                with self.assertLogs("comptes.views", "WARNING"):
                    reponse = formulaire_refuse(requete, reason="CSRF token missing.")
                self.assertEqual(reponse.status_code, 403)
                self.assertEqual(json.loads(reponse.content)["erreur"], "csrf_invalide")


class NomsDesCookiesTests(TestCase):
    """
    Les cookies ne sont pas séparés par port : à la maison, http://<IP du NAS>:8050 partage ses cookies
    avec chaque autre appli du NAS ouverte par la même adresse. Avec les noms par défaut de Django
    (sessionid, csrftoken), se connecter à une autre appli Django déconnecterait Partitions.
    """

    def test_noms_propres_a_partitions(self):
        from django.conf import settings

        self.assertEqual(settings.SESSION_COOKIE_NAME, "partitions_session")
        self.assertEqual(settings.CSRF_COOKIE_NAME, "partitions_csrftoken")

    def test_les_cookies_d_une_autre_appli_ne_deconnectent_pas(self):
        creer_compte("camille")
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("comptes:connexion"))
        self.assertIn("partitions_csrftoken", client.cookies)
        jeton = client.cookies["partitions_csrftoken"].value
        reponse = client.post(
            reverse("comptes:connexion"), {"username": "camille", "password": MOT_DE_PASSE, "csrfmiddlewaretoken": jeton}
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("partitions_session", client.cookies)
        self.assertNotIn("sessionid", client.cookies)
        # Une autre appli du NAS (même adresse, autre port) pose ses propres cookies aux noms par défaut.
        client.cookies["sessionid"] = "session-d-une-autre-appli"
        client.cookies["csrftoken"] = "jeton-d-une-autre-appli"
        self.assertEqual(client.get(reverse("web:accueil")).status_code, 200)


class NouveauCompteTests(TestCase):
    url = reverse("comptes:comptes")

    def setUp(self):
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)

    def donnees(self, **en_plus):
        return {
            "identifiant": "sacha",
            "nom_affiche": "Sacha",
            "couleur": "#2a6f97",
            "mot_de_passe": "provisoire-2026-ok",
            **en_plus,
        }

    def test_creation_avec_mot_de_passe_provisoire(self):
        reponse = self.client.post(self.url, self.donnees())
        sacha = get_user_model().objects.get(username="sacha")
        self.assertRedirects(reponse, f"{self.url}#compte-{sacha.pk}")
        self.assertEqual(sacha.profil.nom_affiche, "Sacha")
        self.assertEqual(sacha.profil.couleur, "#2A6F97")
        etat = EtatCompte.de(sacha)
        self.assertTrue(etat.mot_de_passe_a_changer)
        # Un nouveau venu : simple utilisateur, qui ne partage ses annotations avec personne.
        self.assertFalse(etat.administrateur)
        self.assertFalse(etat.partage_avec.exists())

    def test_douze_comptes_actifs_au_plus(self):
        """La limite était de 2 comptes avant les rôles ; elle est de 12 comptes actifs (§8.2)."""
        modele = get_user_model()
        for numero in range(NOMBRE_MAX_COMPTES - 1):
            modele.objects.create(username=f"compte{numero}")
        page = self.client.get(self.url)
        self.assertContains(page, "12 comptes actifs au plus")
        self.assertNotContains(page, "Créer le compte")
        reponse = self.client.post(self.url, self.donnees(), follow=True)
        self.assertContains(reponse, "désactivez d&#x27;abord un compte qui ne sert plus")
        self.assertFalse(modele.objects.filter(username="sacha").exists())
        # Un compte désactivé libère une place... et ne revient pas quand il n'y en a plus.
        ancien = modele.objects.get(username="compte0")
        self.client.post(self.url, {"action": "desactiver", "compte": ancien.pk})
        self.client.post(self.url, self.donnees())
        self.assertTrue(modele.objects.filter(username="sacha", is_active=True).exists())
        reponse = self.client.post(self.url, {"action": "reactiver", "compte": ancien.pk}, follow=True)
        self.assertContains(reponse, "12 comptes actifs au plus")
        self.assertFalse(modele.objects.get(username="compte0").is_active)

    def test_identifiant_deja_pris_et_couleur_invalide(self):
        reponse = self.client.post(self.url, self.donnees(identifiant="CAMILLE", couleur="rouge"))
        self.assertContains(reponse, "Cet identifiant est déjà pris")
        self.assertContains(reponse, "Choisissez une couleur au format #RRVVBB")
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_page_reservee_aux_comptes_connectes(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('comptes:connexion')}?next={self.url}")


class MotDePasseTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")

    def test_mot_de_passe_provisoire_oblige_a_choisir_le_sien(self):
        etat = EtatCompte.de(self.sacha)
        etat.mot_de_passe_a_changer = True
        etat.save()
        self.client.force_login(self.sacha)
        changer = reverse("comptes:changer_mot_de_passe")
        self.assertRedirects(self.client.get(reverse("web:accueil")), changer)
        self.assertRedirects(self.client.get(reverse("web:bibliotheque")), changer)
        self.assertEqual(self.client.get(reverse("exploitation:sante")).status_code, 200)
        self.assertEqual(self.client.get(reverse("comptes:deconnexion")).status_code, 200)
        page = self.client.get(changer)
        self.assertNotContains(page, "Mot de passe actuel")
        reponse = self.client.post(
            changer, {"new_password1": AUTRE_MOT_DE_PASSE, "new_password2": AUTRE_MOT_DE_PASSE}
        )
        self.assertRedirects(reponse, reverse("web:accueil"))
        self.assertFalse(EtatCompte.de(self.sacha).mot_de_passe_a_changer)
        self.assertEqual(self.client.get(reverse("web:accueil")).status_code, 200)  # session gardée

    def test_changement_volontaire_demande_l_ancien(self):
        self.client.force_login(self.camille)
        url = reverse("comptes:changer_mot_de_passe")
        refuse = self.client.post(
            url, {"ancien": "faux", "new_password1": AUTRE_MOT_DE_PASSE, "new_password2": AUTRE_MOT_DE_PASSE}
        )
        self.assertContains(refuse, "Ce n&#x27;est pas votre mot de passe actuel")
        self.client.post(
            url, {"ancien": MOT_DE_PASSE, "new_password1": AUTRE_MOT_DE_PASSE, "new_password2": AUTRE_MOT_DE_PASSE}
        )
        self.camille.refresh_from_db()
        self.assertTrue(self.camille.check_password(AUTRE_MOT_DE_PASSE))

    def test_reinitialiser_l_autre_compte(self):
        EchecConnexion.objects.create(identifiant="sacha", ip="192.168.1.30")
        self.client.force_login(self.camille)
        url = reverse("comptes:reinitialiser", args=[self.sacha.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        reponse = self.client.post(url, {"mot_de_passe": AUTRE_MOT_DE_PASSE})
        self.assertRedirects(reponse, f"{reverse('comptes:comptes')}#compte-{self.sacha.pk}", fetch_redirect_response=False)
        self.sacha.refresh_from_db()
        self.assertTrue(self.sacha.check_password(AUTRE_MOT_DE_PASSE))
        self.assertTrue(EtatCompte.de(self.sacha).mot_de_passe_a_changer)
        self.assertFalse(EchecConnexion.objects.filter(identifiant="sacha").exists())

    def test_reinitialiser_son_propre_compte_refuse(self):
        self.client.force_login(self.camille)
        url = reverse("comptes:reinitialiser", args=[self.camille.pk])
        reponse = self.client.post(url, {"mot_de_passe": AUTRE_MOT_DE_PASSE}, follow=True)
        self.assertContains(reponse, "Changer mon mot de passe")
        self.camille.refresh_from_db()
        self.assertTrue(self.camille.check_password(MOT_DE_PASSE))

    def test_reinitialiser_avec_un_mot_de_passe_faible(self):
        self.client.force_login(self.camille)
        url = reverse("comptes:reinitialiser", args=[self.sacha.pk])
        reponse = self.client.post(url, {"mot_de_passe": "123"}, follow=True)
        # Sur sa carte, avec son nom : on sait que c'est l'ancien mot de passe qui marche encore, et pourquoi.
        self.assertEqual(reponse.redirect_chain[-1][0], f"{reverse('comptes:comptes')}#compte-{self.sacha.pk}")
        self.assertContains(reponse, "Le mot de passe de « sacha » n&#x27;est pas changé.")
        self.assertContains(reponse, "trop court")
        self.sacha.refresh_from_db()
        self.assertTrue(self.sacha.check_password(MOT_DE_PASSE))


class CommandeReinitialiserTests(TestCase):
    def test_donne_un_mot_de_passe_provisoire(self):
        camille = creer_compte("camille")
        EchecConnexion.objects.create(identifiant="camille")
        sortie = StringIO()
        call_command("reinitialiser_mot_de_passe", "CAMILLE", stdout=sortie)
        provisoire = sortie.getvalue().split(" : ")[1].split()[0]
        self.assertRegex(provisoire, r"^[2-9A-Z]{4}(-[2-9A-Z]{4}){3}$")
        camille.refresh_from_db()
        self.assertTrue(camille.check_password(provisoire))
        self.assertTrue(EtatCompte.de(camille).mot_de_passe_a_changer)
        self.assertFalse(EchecConnexion.objects.exists())

    def test_compte_inconnu(self):
        creer_compte("camille")
        with self.assertRaisesMessage(CommandError, "Comptes existants : camille"):
            call_command("reinitialiser_mot_de_passe", "personne", stdout=StringIO())


class ReseauTests(TestCase):
    def requete(self, **meta):
        return RequestFactory().get("/", **meta)

    def test_est_reseau_local(self):
        self.assertTrue(reseau.est_reseau_local(self.requete(REMOTE_ADDR="192.168.1.2")))
        self.assertTrue(reseau.est_reseau_local(self.requete(REMOTE_ADDR="::ffff:10.0.0.5")))
        self.assertFalse(reseau.est_reseau_local(self.requete(REMOTE_ADDR="203.0.113.7")))
        self.assertFalse(reseau.est_reseau_local(self.requete(REMOTE_ADDR="192.168.1.2", HTTP_X_REAL_IP="1.2.3.4")))
        self.assertFalse(reseau.est_reseau_local(self.requete(REMOTE_ADDR="pas une adresse")))

    def test_adresse_ip_derriere_le_proxy(self):
        self.assertEqual(reseau.adresse_ip(self.requete(REMOTE_ADDR="172.17.0.1", HTTP_X_REAL_IP="198.51.100.4")), "198.51.100.4")
        self.assertEqual(
            reseau.adresse_ip(self.requete(REMOTE_ADDR="172.17.0.1", HTTP_X_FORWARDED_FOR="9.9.9.9, 198.51.100.4")),
            "198.51.100.4",
        )
        # Depuis Internet, un en-tête envoyé par l'appareil lui-même n'est pas cru.
        self.assertEqual(reseau.adresse_ip(self.requete(REMOTE_ADDR="203.0.113.7", HTTP_X_REAL_IP="10.0.0.1")), "203.0.113.7")

    def test_code_de_creation(self):
        code = creation_compte.code()
        self.assertRegex(code, r"^[0-9A-F]{4}(-[0-9A-F]{4}){3}$")
        self.assertTrue(creation_compte.est_bon(code))
        self.assertTrue(creation_compte.est_bon(code.lower().replace("-", " ").replace("0", "o")))
        self.assertFalse(creation_compte.est_bon(""))
        self.assertFalse(creation_compte.est_bon("0" * 16))
