"""
Pages « Tablettes » (architecture §8.1, cahier des charges W6) : liste, ajout avec code et QR code,
suivi de l'appairage (htmx, 286), déconnexion, renommage, installation de l'appli.
"""
import hashlib
import html
import json
import re
import shutil
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import appairage as regles
from bibliotheque import historique
from bibliotheque.models import Historique, Reglage, Setlist
from synchro import installation, services
from synchro.models import Appareil, CodeAppairage
from synchro.templatetags.synchro_affichage import adresse_coupable
from synchro.views import CLE_SESSION_CODE, _texte_ecart

from .outils import AvecTablette, creer_compte

ADRESSES = ["http://192.168.1.10:8050", "https://partitions.exemple.org"]


def texte(reponse):
    """Le HTML de la page, entités décodées (les apostrophes sont échappées en &#x27;), sans les coupures permises des adresses."""
    return html.unescape(reponse.content.decode("utf-8")).replace("<wbr>", "")


@override_settings(PARTITIONS_ADRESSES=ADRESSES)
class PagesTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)

    def test_les_pages_exigent_une_session(self):
        self.client.logout()
        uuid = "8f0c2b1e-0000-4000-8000-000000000000"
        for nom, args in (
            ("tablettes", ()),
            ("ajouter_tablette", ()),
            ("etat_code", ()),
            ("installer_appli", ()),
            ("telecharger_appli", ()),
            ("revoquer", (uuid,)),
        ):
            with self.subTest(nom=nom):
                # Depuis Internet (à travers le proxy inversé de DSM) : la connexion est exigée partout.
                reponse = self.client.get(reverse(f"synchro:{nom}", args=args), HTTP_X_FORWARDED_FOR="203.0.113.7")
                self.assertEqual(reponse.status_code, 302)
                self.assertIn(reverse("comptes:connexion"), reponse["Location"])
        self.assertEqual(self.client.post(reverse("synchro:ajouter_tablette")).status_code, 302)
        self.assertFalse(CodeAppairage.objects.exists())

    def test_liste_vide(self):
        reponse = self.client.get(reverse("synchro:tablettes"))
        self.assertIn("Aucune tablette reliée pour l'instant", texte(reponse))
        self.assertContains(reponse, reverse("synchro:ajouter_tablette"))

    def test_liste_des_tablettes(self):
        _jeton, donnees = self.appairer(self.camille, nom="Liseuse du pupitre", modele="Boox Note Air")
        appareil = Appareil.objects.get(uuid=donnees["appareil"]["uuid"])
        demain = timezone.localdate() + timedelta(days=1)
        concert = Setlist(titre="Concert de printemps", date=demain)
        concert.save()
        repetition = Setlist(titre="Répétition générale", date=demain + timedelta(days=2))
        repetition.save()
        passee = Setlist(titre="Concert passé", date=timezone.localdate() - timedelta(days=3))
        passee.save()
        appareil.etat = {
            "setlists": [
                {"uuid": str(concert.uuid), "manquants": 0},
                {"uuid": str(repetition.uuid), "manquants": 2},
                {"uuid": str(passee.uuid), "manquants": 5},
            ],
            "en_attente": 3,
            "place_libre": 5 * 1024**3,
            "fichiers_manquants": 2,
        }
        appareil.derniere_synchro_reussie = timezone.now() - timedelta(minutes=10)
        appareil.decalage_horloge_s = -600
        appareil.save()
        historique.tracer(
            "synchro", None, par=self.camille, via="tablette", appareil=appareil, resume="Synchro",
            details={"ecrits": {"annotation": 7, "partie": 1}, "conflits": 0, "refus": 0},
        )
        sacha = creer_compte("sacha")
        self.appairer(sacha, nom="Tablette perdue", ip="192.168.1.31")
        services.revoquer(Appareil.objects.get(nom="Tablette perdue"), par=self.camille)

        reponse = self.client.get(reverse("synchro:tablettes"))
        self.assertContains(reponse, "Liseuse du pupitre")
        self.assertContains(reponse, "Boox Note Air")
        self.assertContains(reponse, "Concert de printemps")
        self.assertContains(reponse, "Prête")
        self.assertContains(reponse, "2 fichiers manquants")
        self.assertNotContains(reponse, "Concert passé")
        self.assertContains(reponse, "3 changements")
        self.assertContains(reponse, "5,0 Go")
        self.assertContains(reponse, "2 à télécharger")
        self.assertIn("10 min d'avance", texte(reponse))
        self.assertContains(reponse, "Date et heure automatiques")
        self.assertEqual(reponse.context["resumes"][0]["activite"]["annotations"], 7)
        self.assertContains(reponse, "Tablettes déconnectées")
        self.assertContains(reponse, "Tablette perdue")
        self.assertContains(reponse, reverse("synchro:revoquer", args=[appareil.uuid]))

    def test_appli_trop_ancienne_signalee(self):
        self.appairer(self.camille, version_app="57")
        Reglage.ecrire(Reglage.VERSION_APP_MINIMALE, 60)
        self.assertContains(self.client.get(reverse("synchro:tablettes")), "Appli trop ancienne")

    def test_ajouter_une_tablette_ou_un_telephone(self):
        explication = self.client.get(reverse("synchro:ajouter_tablette"))
        self.assertContains(explication, "Ajouter une tablette ou un téléphone")
        self.assertContains(explication, "Afficher un code")
        self.assertFalse(CodeAppairage.objects.exists(), "Ouvrir la page ne crée pas de code (seul un POST le fait).")

        reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertEqual(reponse.status_code, 200)
        code, code_distant = reponse.context["code"], reponse.context["code_distant"]
        self.assertRegex(code, r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
        self.assertRegex(code_distant, r"^[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3}$")
        objet = CodeAppairage.objects.get()
        self.assertEqual(objet.code_empreinte, regles.empreinte(code.replace("-", "")))
        self.assertEqual(objet.code_distant_empreinte, regles.empreinte(code_distant.replace("-", "")))
        self.assertEqual(self.client.session[CLE_SESSION_CODE], objet.pk)
        en_session = json.dumps(dict(self.client.session))
        for secret in (code, code_distant):
            self.assertNotIn(secret.replace("-", ""), en_session.replace("-", ""), "La session ne garde aucun des deux codes.")

        html = reponse.content.decode()
        self.assertEqual(html.count('class="qr-dessin"'), 1, "Un seul QR code, qui marche partout.")
        lien = reponse.context["lien"]
        self.assertEqual(
            regles.lire_lien_qr(lien),
            {"code": code.replace("-", ""), "code_distant": code_distant.replace("-", ""), "adresses": ADRESSES, "refusees": []},
        )
        self.assertIn(f'href="{lien.replace("&", "&amp;")}"', html, "« Ouvrir dans l'appli » : le même lien que le QR code.")
        # Les codes n'apparaissent dans aucune adresse chargée par la page (ni image, ni journal d'accès).
        for secret in (code, code_distant):
            self.assertNotRegex(html, r"<img[^>]*" + re.escape(secret.replace("-", "")))
        self.assertIn('hx-get="' + reverse("synchro:etat_code") + '"', html)

    def test_saisie_a_la_main_chaque_code_avec_son_adresse(self):
        """Deux blocs : l'adresse en https avec le code long, l'adresse locale avec le code court."""
        reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        contenu = texte(reponse)
        ailleurs = contenu[contenu.index('id="saisie-ailleurs"'):contenu.index('id="saisie-maison"')]
        maison = contenu[contenu.index('id="saisie-maison"'):]
        maison = maison[:maison.index("</section>")]
        ailleurs, maison = (re.sub(r"<(/?span|wbr)>", "", bloc) for bloc in (ailleurs, maison))
        self.assertIn("Ailleurs qu'à la maison", ailleurs)
        self.assertIn("https://partitions.exemple.org", ailleurs)
        self.assertIn(f">{reponse.context['code_distant']}<", ailleurs)
        self.assertNotIn(reponse.context["code"], ailleurs)
        self.assertNotIn("http://", ailleurs)
        self.assertIn("À la maison", maison)
        self.assertIn("http://192.168.1.10:8050", maison)
        self.assertIn(f">{reponse.context['code']}<", maison)
        self.assertNotIn("https://", maison)

    def test_la_page_ne_dit_plus_que_le_nas_refuse_hors_de_la_maison(self):
        """Ouverte à la maison ou à travers le proxy de DSM (téléphone en 4G), la page est la même."""
        proxy = {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7", "HTTP_X_FORWARDED_PROTO": "https"}
        for origine in ({"REMOTE_ADDR": "192.168.1.30"}, proxy):
            for reponse in (
                self.client.get(reverse("synchro:ajouter_tablette"), **origine),
                self.client.post(reverse("synchro:ajouter_tablette"), **origine),
            ):
                contenu = texte(reponse)
                for affirmation in ("soyez à la maison", "refuse de relier", "Faites-le à la maison", "accès depuis l'extérieur"):
                    self.assertNotIn(affirmation, contenu)
                self.assertIn("ailleurs", contenu)

    def test_une_adresse_se_coupe_avant_un_point(self):
        self.assertEqual(
            adresse_coupable("https://partitions.exemple.fr"), "https://<wbr>partitions<wbr>.exemple<wbr>.fr"
        )
        self.assertEqual(adresse_coupable("http://192.168.1.10:8050/a"), "http://<wbr>192<wbr>.168<wbr>.1<wbr>.10:8050<wbr>/a")
        self.assertEqual(adresse_coupable("http://<b>.fr"), "http://<wbr>&lt;b&gt;<wbr>.fr")
        self.assertEqual(adresse_coupable(""), "")

    def test_sans_adresse_https_la_page_dit_comment_ajouter_a_distance(self):
        with override_settings(PARTITIONS_ADRESSES=["http://192.168.1.10:8050"]):
            avant = self.client.get(reverse("synchro:ajouter_tablette"))
            apres = self.client.post(reverse("synchro:ajouter_tablette"))
        for reponse in (avant, apres):
            contenu = " ".join(texte(reponse).split())
            self.assertIn("il faut d'abord l'accès depuis l'extérieur", contenu)
            self.assertIn("guide d'installation, étape 7", contenu)
        self.assertIsNone(CodeAppairage.objects.get().code_distant_empreinte)
        self.assertIsNone(apres.context["code_distant"])
        self.assertNotContains(apres, 'id="saisie-ailleurs"')
        self.assertContains(apres, 'id="saisie-maison"')
        self.assertNotIn("code_distant", apres.context["lien"])

    def test_une_appli_ancienne_pas_encore_reliee_est_a_mettre_a_jour_d_abord(self):
        """L'appli ne reçoit ses mises à jour qu'une fois reliée : une ancienne version refuse encore hors de la maison."""
        installer = reverse("synchro:installer_appli")
        for reponse in (self.client.get(reverse("synchro:ajouter_tablette")), self.client.post(reverse("synchro:ajouter_tablette"))):
            contenu = " ".join(texte(reponse).split())
            self.assertIn("la dernière version", contenu)
            self.assertIn(f'href="{installer}"', contenu)
            self.assertNotIn("Une seule fois", contenu)
        # Avec le code, les mots de l'ancienne appli : la personne les a sous les yeux.
        self.assertIn("« seulement depuis la maison »", contenu)
        self.assertIn("8 caractères", contenu[contenu.index("« seulement depuis la maison »"):][:120])
        page = " ".join(texte(self.client.get(installer)).split())
        self.assertNotIn("Une seule installation", page)
        self.assertIn("quand l'appareil est relié au NAS, les mises à jour arrivent toutes seules", page)

    def test_adresse_https_en_service_mais_pas_declaree(self):
        """Le proxy inversé marche, mais --adresses ne connaît que la maison : refaire l'étape 7 ne changerait rien."""
        proxy = {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7", "HTTP_X_FORWARDED_PROTO": "https"}
        with override_settings(PARTITIONS_ADRESSES=["http://192.168.1.10:8050"]):
            contenu = " ".join(texte(self.client.get(reverse("synchro:ajouter_tablette"), **proxy)).split())
        self.assertIn("Le site s'ouvre déjà par une adresse en <code>https://</code> ?", contenu)
        self.assertIn("<code>--adresses</code>", contenu)
        self.assertIn("étape 5f", contenu)
        self.assertNotIn("étape 5f", texte(self.client.get(reverse("synchro:ajouter_tablette"), **proxy)))

    def test_sans_adresse_de_la_maison_seul_le_code_long_est_propose(self):
        with override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.org"]):
            reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertContains(reponse, 'id="saisie-ailleurs"')
        self.assertNotContains(reponse, 'id="saisie-maison"')
        self.assertIn(reponse.context["code_distant"], re.sub(r"<[^>]+>", "", texte(reponse)))

    def test_la_page_du_code_n_est_pas_gardee_en_cache(self):
        reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_aucune_adresse_configuree(self):
        with override_settings(PARTITIONS_ADRESSES=[]):
            reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertContains(reponse, "Aucune adresse du NAS")

    def test_suivi_de_l_appairage(self):
        adresse = reverse("synchro:etat_code")
        self.assertEqual(self.client.get(adresse).status_code, 286, "Aucun code affiché : rien à suivre.")
        self.client.post(reverse("synchro:ajouter_tablette"))
        attente = self.client.get(adresse)
        self.assertEqual(attente.status_code, 200)
        self.assertContains(attente, "En attente de l'appareil")
        # La tablette saisit le code (on n'en connaît que l'empreinte : on en fabrique un nouveau).
        code, objet = services.creer_code(self.camille)
        session = self.client.session
        session[CLE_SESSION_CODE] = objet.pk
        session.save()
        self.client.post(
            reverse("api:appairage"), {"code": code, "nom": "Liseuse"}, content_type="application/json",
            REMOTE_ADDR="192.168.1.30",
        )
        relie = self.client.get(adresse)
        self.assertEqual(relie.status_code, 286)
        self.assertContains(relie, "« Liseuse » est relié au NAS", status_code=286)

    def test_suivi_d_un_appareil_relie_hors_de_la_maison(self):
        reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.client.post(
            reverse("api:appairage"), {"code": reponse.context["code_distant"], "nom": "Téléphone"}, content_type="application/json",
            REMOTE_ADDR="172.17.0.1", HTTP_X_REAL_IP="203.0.113.7", HTTP_X_FORWARDED_PROTO="https",
        )
        relie = self.client.get(reverse("synchro:etat_code"))
        self.assertContains(relie, "« Téléphone » est relié", status_code=286)

    def test_code_expire_dans_le_suivi(self):
        self.client.post(reverse("synchro:ajouter_tablette"))
        CodeAppairage.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        reponse = self.client.get(reverse("synchro:etat_code"))
        self.assertContains(reponse, "plus valable", status_code=286)

    def test_le_code_d_un_autre_compte_n_est_pas_suivi(self):
        _code, objet = services.creer_code(creer_compte("sacha"))
        session = self.client.session
        session[CLE_SESSION_CODE] = objet.pk
        session.save()
        self.assertEqual(self.client.get(reverse("synchro:etat_code")).status_code, 286)

    def test_deconnecter(self):
        jeton, donnees = self.appairer(self.camille, nom="Liseuse")
        uuid = donnees["appareil"]["uuid"]
        confirmation = self.client.get(reverse("synchro:revoquer", args=[uuid]))
        self.assertContains(confirmation, "Déconnecter « Liseuse » ?")
        self.assertContains(confirmation, "garde")
        self.assertEqual(Appareil.objects.get(uuid=uuid).actif, True, "Ouvrir la page ne déconnecte rien.")
        reponse = self.client.post(reverse("synchro:revoquer", args=[uuid]), follow=True)
        self.assertRedirects(reponse, reverse("synchro:tablettes"))
        self.assertContains(reponse, "est déconnectée du NAS")
        self.assertFalse(Appareil.objects.get(uuid=uuid).actif)
        self.assertEqual(self.api("GET", "moi", jeton).status_code, 401)
        trace = Historique.objects.get(action="revoquer")
        self.assertEqual((trace.utilisateur, trace.via), (self.camille, "web"))
        deja = self.client.post(reverse("synchro:revoquer", args=[uuid]), follow=True)
        self.assertContains(deja, "était déjà déconnectée")
        self.assertContains(self.client.get(reverse("synchro:revoquer", args=[uuid])), "déjà déconnectée")
        self.assertEqual(self.client.get(reverse("synchro:revoquer", args=["8f0c2b1e-0000-4000-8000-000000000000"])).status_code, 404)

    def test_l_administrateur_renomme_et_deconnecte_celle_d_un_autre_trace_au_nom_de_chacun(self):
        sacha = creer_compte("sacha", administrateur=False)
        _jeton, donnees = self.appairer(sacha, nom="Galaxy")
        uuid = donnees["appareil"]["uuid"]
        liste = texte(self.client.get(reverse("synchro:tablettes")))
        self.assertIn("Vous voyez les tablettes de tous les comptes", liste)
        self.client.post(reverse("synchro:renommer", args=[uuid]), {"nom": "Liseuse"})
        trace = Historique.objects.get(action="renommer")
        self.assertEqual(trace.utilisateur, self.camille)
        self.assertEqual(trace.resume, "Tablette « Galaxy » de sacha renommée « Liseuse » par camille.")
        self.assertEqual(trace.details["proprietaire"], "sacha")
        confirmation = texte(self.client.get(reverse("synchro:revoquer", args=[uuid])))
        self.assertIn("C'est la tablette de sacha", confirmation)
        self.client.post(reverse("synchro:revoquer", args=[uuid]))
        trace = Historique.objects.get(action="revoquer")
        self.assertEqual(trace.utilisateur, self.camille)
        self.assertEqual(trace.resume, "Tablette « Liseuse » de sacha déconnectée du NAS par camille.")
        # Sur sa propre tablette, la phrase reste courte.
        _jeton, donnees = self.appairer(self.camille, nom="Pad")
        self.assertNotIn("C'est la tablette de", texte(self.client.get(reverse("synchro:revoquer", args=[donnees["appareil"]["uuid"]]))))
        self.client.post(reverse("synchro:revoquer", args=[donnees["appareil"]["uuid"]]))
        self.assertEqual(Historique.objects.filter(action="revoquer").latest("pk").resume, "Tablette « Pad » déconnectée du NAS.")

    def test_un_utilisateur_ne_voit_et_ne_touche_que_les_siennes(self):
        """Avant les rôles, chacun pouvait renommer et déconnecter toutes les tablettes de la maison."""
        sacha = creer_compte("sacha", administrateur=False)
        _jeton, donnees = self.appairer(self.camille, nom="Tablette de Camille")
        self.appairer(sacha, nom="Galaxy")
        self.client.force_login(sacha)
        liste = texte(self.client.get(reverse("synchro:tablettes")))
        self.assertIn("Galaxy", liste)
        self.assertNotIn("Tablette de Camille", liste)
        self.assertNotIn("de tous les comptes", liste)
        uuid = donnees["appareil"]["uuid"]
        for nom in ("synchro:renommer", "synchro:revoquer"):
            self.assertEqual(self.client.post(reverse(nom, args=[uuid]), {"nom": "À moi"}).status_code, 404)
        appareil = Appareil.objects.get(uuid=uuid)
        self.assertEqual((appareil.nom, appareil.actif), ("Tablette de Camille", True))

    def test_renommer(self):
        _jeton, donnees = self.appairer(self.camille, nom="Tablette")
        uuid = donnees["appareil"]["uuid"]
        reponse = self.client.post(reverse("synchro:renommer", args=[uuid]), {"nom": "  Liseuse   de Camille "}, follow=True)
        self.assertIn("s'appelle maintenant « Liseuse de Camille »", texte(reponse))
        self.assertEqual(Appareil.objects.get(uuid=uuid).nom, "Liseuse de Camille")
        self.assertEqual(Historique.objects.get(action="renommer").details["avant"], "Tablette")
        vide = self.client.post(reverse("synchro:renommer", args=[uuid]), {"nom": "  "}, follow=True)
        self.assertContains(vide, "Le nom ne peut pas être vide")
        self.assertEqual(self.client.get(reverse("synchro:renommer", args=[uuid])).status_code, 405)

    def test_installer_l_appli(self):
        dossier = Path(tempfile.mkdtemp(prefix="partitions-apk-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        with override_settings(PARTITIONS_APK=str(dossier)):
            sans = self.client.get(reverse("synchro:installer_appli"))
            self.assertIn("Installer l'appli Partitions", texte(sans))
            self.assertNotContains(sans, reverse("synchro:telecharger_appli"))
            octets = b"PK" + b"x" * 3000
            (dossier / "partitions.apk").write_bytes(octets)
            (dossier / "version.json").write_text(
                json.dumps({"version_code": 57, "version_nom": "1.4.0",
                            "sha256": hashlib.sha256(octets).hexdigest(), "taille": len(octets)}),
                encoding="utf-8",
            )
            avec = self.client.get(reverse("synchro:installer_appli"))
        self.assertContains(avec, reverse("synchro:telecharger_appli"))
        self.assertContains(avec, "1.4.0")
        self.assertContains(avec, hashlib.sha256(octets).hexdigest())
        self.assertIn("http://192.168.1.10:8050/tablettes/installer/", texte(avec))
        self.assertIn('class="qr-dessin"', avec.content.decode())

    def test_le_qr_de_la_page_installer_marche_hors_de_la_maison(self):
        """Le QR code donne l'adresse https avec un jeton de 30 minutes ; l'adresse de la maison reste proposée."""
        reponse = self.client.get(reverse("synchro:installer_appli"))
        lien = reponse.context["lien_installation"]
        adresse, _, jeton = lien.partition("?jeton=")
        self.assertEqual(adresse, "https://partitions.exemple.org/tablettes/installer/")
        self.assertTrue(installation.jeton_valable(jeton))
        self.assertLess(len(lien), 130, "Un lien court : un QR code facile à lire.")
        contenu = texte(reponse)
        self.assertNotIn(jeton, contenu, "Le jeton n'est que dans le dessin, jamais en texte.")
        self.assertIn("http://192.168.1.10:8050/tablettes/installer/", contenu)
        self.assertIn("https://partitions.exemple.org/tablettes/installer/", contenu)
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_page_installer_sans_adresse_https(self):
        with override_settings(PARTITIONS_ADRESSES=["http://192.168.1.10:8050"]):
            reponse = self.client.get(reverse("synchro:installer_appli"))
        self.assertEqual(reponse.context["lien_installation"], "http://192.168.1.10:8050/tablettes/installer/")
        self.assertNotIn("https://", re.sub(r"<svg.*?</svg>", "", texte(reponse), flags=re.DOTALL))

    def test_installer_l_appli_a_la_maison_sans_se_connecter(self):
        dossier = Path(tempfile.mkdtemp(prefix="partitions-apk-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        octets = b"PK" + b"y" * 2000
        (dossier / "partitions.apk").write_bytes(octets)
        (dossier / "version.json").write_text(
            json.dumps({"version_code": 58, "version_nom": "1.5.0", "sha256": hashlib.sha256(octets).hexdigest(), "taille": len(octets)}),
            encoding="utf-8",
        )
        liste = texte(self.client.get(reverse("synchro:tablettes")))
        self.assertIn("ouvrez http://192.168.1.10:8050/tablettes/installer/ dans le navigateur de la tablette", " ".join(liste.replace("<code>", "").replace("</code>", "").split()))
        self.client.logout()
        with override_settings(PARTITIONS_APK=str(dossier)):
            # La tablette, sur le Wi-Fi de la maison, sans session.
            page = self.client.get(reverse("synchro:installer_appli"), REMOTE_ADDR="192.168.1.42")
            apk = self.client.get(reverse("synchro:telecharger_appli"), REMOTE_ADDR="192.168.1.42")
            # Depuis Internet : à travers le proxy (en-têtes), ou une adresse publique directe.
            dehors = [
                self.client.get(reverse("synchro:installer_appli"), REMOTE_ADDR="172.17.0.1", HTTP_X_FORWARDED_FOR="203.0.113.7"),
                self.client.get(reverse("synchro:telecharger_appli"), REMOTE_ADDR="172.17.0.1", HTTP_X_REAL_IP="203.0.113.7"),
                self.client.get(reverse("synchro:telecharger_appli"), REMOTE_ADDR="203.0.113.7"),
            ]
        self.assertEqual(page.status_code, 200)
        contenu = texte(page)
        self.assertIn("Télécharger l'appli", contenu)
        self.assertIn("1.5.0", contenu)
        self.assertIn("À la maison, cette page s'ouvre sans se connecter", contenu)
        self.assertNotIn(reverse("synchro:tablettes") + '"', contenu, "Rien d'autre du site : ni navigation ni liste des tablettes.")
        self.assertNotIn("192.168.1.10", contenu)
        self.assertEqual(apk.status_code, 200)
        self.assertEqual(b"".join(apk.streaming_content), octets)
        for reponse in dehors:
            self.assertEqual(reponse.status_code, 302)
            self.assertIn(reverse("comptes:connexion"), reponse["Location"])
        # Le reste du site demande toujours la connexion, même à la maison.
        self.assertEqual(self.client.get(reverse("synchro:tablettes"), REMOTE_ADDR="192.168.1.42").status_code, 302)

    PAR_LE_PROXY = {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7", "HTTP_X_FORWARDED_PROTO": "https"}

    def _publier_apk(self, octets=b"PK" + b"z" * 1500):
        dossier = Path(tempfile.mkdtemp(prefix="partitions-apk-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        (dossier / "partitions.apk").write_bytes(octets)
        (dossier / "version.json").write_text(
            json.dumps({"version_code": 59, "version_nom": "1.6.0", "sha256": hashlib.sha256(octets).hexdigest(), "taille": len(octets)}),
            encoding="utf-8",
        )
        reglage = override_settings(PARTITIONS_APK=str(dossier))
        reglage.enable()
        self.addCleanup(reglage.disable)
        return octets

    def test_installer_par_le_lien_du_qr_hors_de_la_maison(self):
        """Un appareil neuf, en 4G, sans compte : le jeton ouvre cette page et l'APK, et rien d'autre."""
        octets = self._publier_apk()
        lien = self.client.get(reverse("synchro:installer_appli")).context["lien_installation"]
        requete = "?" + lien.partition("?")[2]
        self.client.logout()
        page = self.client.get(reverse("synchro:installer_appli") + requete, **self.PAR_LE_PROXY)
        self.assertEqual(page.status_code, 200)
        contenu = texte(page)
        self.assertIn("Télécharger l'appli", contenu)
        self.assertIn("1.6.0", contenu)
        # Rien d'autre du site : ni menu, ni lien vers une autre page, ni adresse du NAS, ni version du serveur.
        self.assertEqual(
            set(re.findall(r'<a [^>]*href="([^"]+)"', contenu)), {"#contenu", reverse("synchro:telecharger_appli") + requete}
        )
        for absent in ("192.168.1.10", "partitions.exemple.org", "camille", "pied-site", "entete-site", "barre-bas"):
            self.assertNotIn(absent, contenu)
        self.assertEqual(page["Referrer-Policy"], "no-referrer", "Le jeton ne suit pas dans l'en-tête Referer.")
        self.assertIn("no-store", page["Cache-Control"])
        self.assertNotIn("partitions_session", page.cookies, "Le lien n'ouvre aucune session.")
        apk = self.client.get(reverse("synchro:telecharger_appli") + requete, **self.PAR_LE_PROXY)
        self.assertEqual(apk.status_code, 200)
        self.assertEqual(b"".join(apk.streaming_content), octets)
        self.assertEqual(self.client.head(reverse("synchro:telecharger_appli") + requete, **self.PAR_LE_PROXY).status_code, 200)
        # Le même jeton n'ouvre aucune autre page, ni l'API.
        for nom in ("tablettes", "ajouter_tablette", "etat_code"):
            with self.subTest(nom=nom):
                autre = self.client.get(reverse(f"synchro:{nom}") + requete, **self.PAR_LE_PROXY)
                self.assertEqual(autre.status_code, 302)
                self.assertIn(reverse("comptes:connexion"), autre["Location"])
        for adresse in (reverse("web:accueil"), reverse("web:bibliotheque")):
            self.assertEqual(self.client.get(adresse + requete, **self.PAR_LE_PROXY).status_code, 302)
        jeton = requete.partition("=")[2]
        self.assertEqual(self.client.get(reverse("api:moi"), HTTP_AUTHORIZATION=f"Bearer {jeton}", **self.PAR_LE_PROXY).status_code, 401)
        self.assertEqual(self.client.get(reverse("api:application_apk") + requete, **self.PAR_LE_PROXY).status_code, 401)

    def test_installer_sans_apk_par_le_lien(self):
        requete = "?jeton=" + installation.creer_jeton()
        self.client.logout()
        with override_settings(PARTITIONS_APK="/dossier/absent"):
            page = self.client.get(reverse("synchro:installer_appli") + requete, **self.PAR_LE_PROXY)
            self.assertIn("pas encore disponible", texte(page))
            # L'APK demandé quand même : retour à la page, avec le même droit d'entrée.
            retour = self.client.get(reverse("synchro:telecharger_appli") + requete, **self.PAR_LE_PROXY)
        self.assertRedirects(retour, reverse("synchro:installer_appli") + requete, fetch_redirect_response=False)

    def test_lien_d_installation_perime_ou_faux(self):
        """Message clair, puis la page de connexion ; le jeton ne la suit pas dans son adresse."""
        self._publier_apk()
        with mock.patch("django.core.signing.time.time", return_value=time.time() - 31 * 60):
            perime = installation.creer_jeton()
        self.assertFalse(installation.jeton_valable(perime))
        bon = installation.creer_jeton()
        self.client.logout()
        for nom, jeton in (("périmé", perime), ("retouché", bon[:-1] + ("A" if bon[-1] != "A" else "B")), ("inventé", "x"), ("très long", "a" * 5000)):
            for page in ("installer_appli", "telecharger_appli"):
                with self.subTest(nom, page=page):
                    adresse = reverse(f"synchro:{page}")
                    reponse = self.client.get(adresse, {"jeton": jeton}, **self.PAR_LE_PROXY)
                    self.assertRedirects(
                        reponse, reverse("comptes:connexion") + "?next=" + reverse("synchro:installer_appli"), fetch_redirect_response=False
                    )
                    connexion = texte(self.client.get(reponse["Location"], **self.PAR_LE_PROXY))
                    self.assertIn("Ce lien d'installation ne marche plus (il dure 30 minutes)", connexion)
                    self.assertIn("connectez-vous", connexion)
                    self.assertIn("Se connecter", connexion)

    def test_jeton_perime_a_la_maison_ou_connecte_la_page_s_ouvre_quand_meme(self):
        self._publier_apk()
        adresse = reverse("synchro:installer_appli") + "?jeton=x"
        self.assertContains(self.client.get(adresse, **self.PAR_LE_PROXY), "Relier")
        self.client.logout()
        a_la_maison = self.client.get(adresse, REMOTE_ADDR="192.168.1.42")
        self.assertEqual(a_la_maison.status_code, 200)
        self.assertNotIn("jeton", texte(a_la_maison))

    def test_le_jeton_dure_trente_minutes(self):
        maintenant = time.time()
        with mock.patch("django.core.signing.time.time", return_value=maintenant):
            jeton = installation.creer_jeton()
        for minutes, attendu in ((0, True), (29, True), (31, False), (60 * 24, False)):
            with self.subTest(minutes=minutes), mock.patch("django.core.signing.time.time", return_value=maintenant + minutes * 60):
                self.assertEqual(installation.jeton_valable(jeton), attendu)
        for faux in (None, "", 42, "é", signing.TimestampSigner().sign("appli"), signing.dumps("appli")):
            with self.subTest(faux=faux):
                self.assertFalse(installation.jeton_valable(faux), "Une autre signature de l'appli ne sert pas ici.")
        self.assertRegex(jeton, r"^[A-Za-z0-9._-]+$", "Rien à encoder dans l'adresse ni dans le QR code.")

    def test_texte_de_l_ecart_d_horloge(self):
        self.assertEqual(_texte_ecart(-300), "5 min d'avance")
        self.assertEqual(_texte_ecart(7380), "2 h 03 de retard")
        self.assertEqual(_texte_ecart(45), "45 s de retard")

    def test_il_y_a(self):
        from synchro.templatetags.synchro_affichage import il_y_a

        self.assertEqual(il_y_a(timezone.now() - timedelta(seconds=20)), "à l'instant")
        self.assertEqual(il_y_a(timezone.now() - timedelta(minutes=12, seconds=5)), "il y a 12\xa0minutes")
        self.assertEqual(il_y_a(None), "")

    def test_dessin_du_qr_code(self):
        from synchro import qr

        dessin = str(qr.svg("partitions://appairer?v=1&code=K7QM4XZP", titre='Code « <b>" »'))
        self.assertTrue(dessin.lstrip().startswith("<svg "))
        self.assertNotIn("<?xml", dessin)
        self.assertIn("viewBox=", dessin)
        self.assertNotRegex(dessin.split(">", 1)[0], r'\s(width|height)=')
        self.assertIn("aria-label=\"Code « &lt;b&gt;&quot; »\"", dessin)
        self.assertNotIn("K7QM4XZP", dessin, "Le code n'est que dans le dessin, jamais en texte.")
