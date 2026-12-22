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
from datetime import timedelta
from pathlib import Path

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import appairage as regles
from bibliotheque import historique
from bibliotheque.models import Historique, Reglage, Setlist
from synchro import services
from synchro.models import Appareil, CodeAppairage
from synchro.views import CLE_SESSION_CODE, _texte_ecart

from .outils import AvecTablette, creer_compte

ADRESSES = ["http://192.168.1.10:8050", "https://partitions.exemple.org"]


def texte(reponse):
    """Le HTML de la page, entités décodées (les apostrophes sont échappées en &#x27;)."""
    return html.unescape(reponse.content.decode("utf-8"))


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

    def test_ajouter_une_tablette(self):
        explication = self.client.get(reverse("synchro:ajouter_tablette"))
        self.assertContains(explication, "Afficher un code")
        self.assertFalse(CodeAppairage.objects.exists(), "Ouvrir la page ne crée pas de code (seul un POST le fait).")

        reponse = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertEqual(reponse.status_code, 200)
        code = reponse.context["code"]
        self.assertRegex(code, r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
        objet = CodeAppairage.objects.get()
        self.assertEqual(objet.code_empreinte, regles.empreinte(code.replace("-", "")))
        self.assertEqual(self.client.session[CLE_SESSION_CODE], objet.pk)
        self.assertContains(reponse, "http://192.168.1.10:8050")
        self.assertContains(reponse, code)
        html = reponse.content.decode()
        self.assertIn("<svg", html)
        self.assertIn('class="qr-dessin"', html)
        lien = reponse.context["lien"]
        self.assertTrue(lien.startswith(f"partitions://appairer?v=1&code={code.replace('-', '')}&adresse="))
        self.assertIn(f'href="{lien.replace("&", "&amp;")}"', html)
        # Le code n'apparaît dans aucune adresse chargée par la page (ni image, ni journal d'accès).
        self.assertNotRegex(html, r"<img[^>]*" + re.escape(code.replace("-", "")))
        self.assertIn('hx-get="' + reverse("synchro:etat_code") + '"', html)

    def test_ouverte_hors_de_la_maison_la_page_le_rappelle(self):
        """
        Constat SEC-01 (§6.6) : le NAS ne relie une tablette que depuis la maison. Ouverte à travers le
        proxy de DSM (téléphone en 4G…), la page le rappelle, avant et après l'affichage du code.
        """
        rappel = "Pour relier une tablette, soyez à la maison, sur le même Wi-Fi que le NAS."
        proxy = {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7", "HTTP_X_FORWARDED_PROTO": "https"}
        self.assertContains(self.client.get(reverse("synchro:ajouter_tablette"), **proxy), rappel)
        self.assertContains(self.client.post(reverse("synchro:ajouter_tablette"), **proxy), rappel)
        a_la_maison = self.client.get(reverse("synchro:ajouter_tablette"), REMOTE_ADDR="192.168.1.30")
        self.assertNotContains(a_la_maison, rappel)
        self.assertContains(a_la_maison, "Faites-le à la maison")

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
        self.assertContains(attente, "En attente de la tablette")
        # La tablette saisit le code (on le connaît par son empreinte : on en fabrique un nouveau).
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
        self.assertContains(relie, "La tablette « Liseuse » est reliée au NAS", status_code=286)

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

    def test_l_autre_compte_de_la_maison_renomme_et_deconnecte_trace_au_nom_de_chacun(self):
        sacha = creer_compte("sacha")
        _jeton, donnees = self.appairer(sacha, nom="Galaxy")
        uuid = donnees["appareil"]["uuid"]
        liste = texte(self.client.get(reverse("synchro:tablettes")))
        self.assertIn("Chaque compte de la maison peut renommer ou déconnecter toutes les tablettes", liste)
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
        self.assertContains(avec, "http://192.168.1.10:8050/tablettes/installer/")
        self.assertIn('class="qr-dessin"', avec.content.decode())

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
        self.assertIn("Cette page ne s'ouvre qu'à la maison", contenu)
        self.assertNotIn(reverse("synchro:tablettes") + '"', contenu, "Rien d'autre du site : ni navigation ni liste des tablettes.")
        self.assertNotIn("192.168.1.10", contenu)
        self.assertEqual(apk.status_code, 200)
        self.assertEqual(b"".join(apk.streaming_content), octets)
        for reponse in dehors:
            self.assertEqual(reponse.status_code, 302)
            self.assertIn(reverse("comptes:connexion"), reponse["Location"])
        # Le reste du site demande toujours la connexion, même à la maison.
        self.assertEqual(self.client.get(reverse("synchro:tablettes"), REMOTE_ADDR="192.168.1.42").status_code, 302)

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
