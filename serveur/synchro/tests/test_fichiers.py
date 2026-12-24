"""
Service des fichiers (architecture §6.1) : plages (Range, 206, 416, If-Range), ETag et 304, fichier
déplacé pendant la lecture, introuvable (503 + vérification), altéré (409), miniatures et APK.
"""
import builtins
import hashlib
import io
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from bibliotheque.models import Fichier, Historique, Tache
from synchro import fichiers

from .outils import AvecTablette, DossiersTemporaires, contenu, creer_compte, entete_jeton, pdf_contrat, ranger_pdf


class PlagesTests(SimpleTestCase):
    def test_plages_valables(self):
        for entete, attendu in (
            (None, None),
            ("", None),
            ("bytes=0-99", (0, 99)),
            ("bytes=100-", (100, 999)),
            ("bytes=990-5000", (990, 999)),
            ("bytes=-10", (990, 999)),
            ("bytes=-5000", (0, 999)),
            ("Bytes = 5-5", (5, 5)),
            ("items=0-10", None),  # autre unité : ignorée
            ("bytes=0-1,5-6", None),  # plusieurs plages : fichier entier
            ("pas-de-signe-egal", None),
        ):
            with self.subTest(entete=entete):
                self.assertEqual(fichiers.lire_plage(entete, 1000), attendu)

    def test_plages_impossibles(self):
        for entete, taille in (
            ("bytes=1000-", 1000),
            ("bytes=50-10", 1000),
            ("bytes=-0", 1000),
            ("bytes=-", 1000),
            ("bytes=a-b", 1000),
            ("bytes=0-", 0),
            ("bytes=-5", 0),
        ):
            with self.subTest(entete=entete, taille=taille):
                with self.assertRaises(fichiers.PlageImpossible):
                    fichiers.lire_plage(entete, taille)


class FichiersTests(AvecTablette, DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.jeton, _donnees = self.appairer(creer_compte("camille"))
        self.octets = pdf_contrat()
        self.fichier = ranger_pdf(self.bibliotheque, "Harmonie/Essai/Essai - Clarinette 1.pdf", self.octets)
        self.etag = f'"{self.fichier.sha256}"'

    def telecharger(self, sha256=None, **entetes):
        return self.api("GET", "fichier", self.jeton, args=[sha256 or self.fichier.sha256], **entetes)

    def test_fichier_entier(self):
        reponse = self.telecharger()
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(contenu(reponse), self.octets)
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(reponse["Content-Length"], str(len(self.octets)))
        self.assertEqual(reponse["Accept-Ranges"], "bytes")
        self.assertEqual(reponse["ETag"], self.etag)
        self.assertEqual(reponse["Cache-Control"], "private, no-cache")

    def test_plages_et_reprise(self):
        taille = len(self.octets)
        debut = self.telecharger(HTTP_RANGE="bytes=0-99")
        self.assertEqual(debut.status_code, 206)
        self.assertEqual(debut["Content-Range"], f"bytes 0-99/{taille}")
        self.assertEqual(debut["Content-Length"], "100")
        premiers = contenu(debut)
        self.assertEqual(premiers, self.octets[:100])
        suite = self.telecharger(HTTP_RANGE="bytes=100-", HTTP_IF_RANGE=self.etag)
        self.assertEqual(suite.status_code, 206)
        self.assertEqual(premiers + contenu(suite), self.octets)
        fin = self.telecharger(HTTP_RANGE="bytes=-16")
        self.assertEqual(contenu(fin), self.octets[-16:])

    def test_plage_impossible(self):
        reponse = self.telecharger(HTTP_RANGE=f"bytes={len(self.octets)}-")
        self.assertEqual(reponse.status_code, 416)
        self.assertEqual(reponse["Content-Range"], f"bytes */{len(self.octets)}")

    def test_if_range_different_donne_le_fichier_entier(self):
        reponse = self.telecharger(HTTP_RANGE="bytes=100-", HTTP_IF_RANGE='"autre-version"')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(contenu(reponse), self.octets)
        # Avec un If-Range différent, même une plage impossible donne le fichier entier.
        self.assertEqual(self.telecharger(HTTP_RANGE="bytes=99999999-", HTTP_IF_RANGE='"x"').status_code, 200)

    def test_revalidation_304(self):
        for valeur in (self.etag, f'"autre", W/{self.etag}', "*"):
            with self.subTest(valeur=valeur):
                reponse = self.telecharger(HTTP_IF_NONE_MATCH=valeur)
                self.assertEqual(reponse.status_code, 304)
                self.assertEqual(reponse["ETag"], self.etag)
        self.assertEqual(self.telecharger(HTTP_IF_NONE_MATCH='"autre"').status_code, 200)

    def test_head(self):
        reponse = self.client.head(reverse("api:fichier", args=[self.fichier.sha256]), **entete_jeton(self.jeton))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Length"], str(len(self.octets)))
        self.assertEqual(reponse.content, b"")

    def test_empreinte_inconnue(self):
        reponse = self.telecharger("f" * 64)
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse.json()["erreur"], "fichier_introuvable")
        majuscules = self.client.get(f"/api/v1/fichiers/{'F' * 64}", **entete_jeton(self.jeton))
        self.assertEqual(majuscules.status_code, 404)

    def test_fichier_introuvable_sur_le_disque(self):
        self.fichier.chemin_absolu.unlink()
        reponse = self.telecharger()
        self.assertEqual(reponse.status_code, 503)
        self.assertEqual(reponse.json()["erreur"], "fichier_indisponible")
        self.assertEqual(reponse["Retry-After"], "300")
        self.assertEqual(Tache.objects.filter(type="verification").count(), 1)
        self.telecharger()
        self.assertEqual(Tache.objects.filter(type="verification").count(), 1, "Pas de seconde vérification en attente.")

    def test_fichier_deplace_pendant_la_lecture(self):
        """Le worker déplace le fichier juste après que la ligne a été lue : on relit la ligne et on réessaie."""
        ancien = self.fichier.chemin_absolu
        nouveau_chemin = "Harmonie/Essai/Essai - Clarinette 1 (rangé).pdf"
        vrai_open = builtins.open
        appels = []

        def open_simule(chemin, *args, **kwargs):
            if Path(chemin) == ancien and not appels:
                appels.append(chemin)
                os.link(ancien, self.bibliotheque / nouveau_chemin)
                ancien.unlink()
                Fichier.objects.filter(pk=self.fichier.pk).update(chemin=nouveau_chemin)
                raise FileNotFoundError(chemin)
            return vrai_open(chemin, *args, **kwargs)

        with mock.patch.object(fichiers, "open", open_simule, create=True):
            reponse = self.telecharger()
            octets = contenu(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(octets, self.octets)
        self.assertEqual(len(appels), 1)
        self.assertFalse(Tache.objects.exists())

    def test_droits_refuses(self):
        with mock.patch.object(fichiers, "open", side_effect=PermissionError("refusé"), create=True):
            reponse = self.telecharger()
        self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (503, "fichier_indisponible"))

    def test_fichier_altere(self):
        chemin = self.fichier.chemin_absolu
        os.chmod(chemin, 0o644)
        chemin.write_bytes(self.octets + b"\n% ajout\n")
        for _essai in range(2):
            reponse = self.telecharger()
            self.assertEqual(reponse.status_code, 409)
            self.assertEqual(reponse.json()["erreur"], "fichier_altere")
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.etat, Fichier.Etat.ALTERE)
        self.assertEqual(Historique.objects.filter(action="fichier_altere").count(), 1)
        self.assertEqual(chemin.read_bytes(), self.octets + b"\n% ajout\n", "Le service ne touche jamais au fichier.")

    def test_date_changee_contenu_identique(self):
        chemin = self.fichier.chemin_absolu
        os.utime(chemin, (1_700_000_000, 1_700_000_000))
        Fichier.objects.filter(pk=self.fichier.pk).update(etat=Fichier.Etat.MANQUANT)
        reponse = self.telecharger()
        self.assertEqual(reponse.status_code, 200)
        contenu(reponse)
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.mtime, 1_700_000_000)
        self.assertEqual(self.fichier.etat, Fichier.Etat.OK)
        self.assertTrue(Historique.objects.filter(action="fichier_retabli").exists())


class MiniaturesTests(AvecTablette, DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.jeton, _donnees = self.appairer(creer_compte("camille"))
        self.fichier = ranger_pdf(self.bibliotheque, "Essai/essai.pdf")

    def miniature(self, page=0, requete="", sha256=None, **entetes):
        return self.api("GET", "miniature", self.jeton, args=[sha256 or self.fichier.sha256, page], requete=requete, **entetes)

    def test_miniature_et_cache(self):
        reponse = self.miniature(requete="largeur=200")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "image/jpeg")
        self.assertTrue(contenu(reponse).startswith(b"\xff\xd8"))
        etag = reponse["ETag"]
        self.assertEqual(etag, f'"{self.fichier.sha256}-0-200"')
        self.assertEqual(reponse["Cache-Control"], "private, max-age=604800")
        self.assertEqual(self.miniature(requete="largeur=200", HTTP_IF_NONE_MATCH=etag).status_code, 304)
        self.assertEqual(self.miniature().status_code, 200, "400 pixels par défaut.")

    def test_largeur_page_ou_empreinte_refusees(self):
        self.assertEqual(self.miniature(requete="largeur=333").status_code, 400)
        self.assertEqual(self.miniature(requete="largeur=abc").status_code, 400)
        hors = self.miniature(page=self.fichier.nb_pages)
        self.assertEqual(hors.status_code, 404)
        self.assertNotIn("erreur", hors.json())
        inconnue = self.miniature(sha256="a" * 64)
        self.assertEqual((inconnue.status_code, inconnue.json()["erreur"]), (404, "fichier_introuvable"))

    def test_titre_de_la_page(self):
        """?cadre=titre : 560 × 728, à l'endroit ; mêmes en-têtes que la page entière."""
        reponse = self.miniature(requete="cadre=titre")
        self.assertEqual((reponse.status_code, reponse["Content-Type"]), (200, "image/jpeg"))
        with Image.open(io.BytesIO(contenu(reponse))) as image:
            self.assertEqual(image.size, (560, 728))
        etag = reponse["ETag"]
        self.assertEqual(etag, f'"{self.fichier.sha256}-0-titre"')
        self.assertEqual(reponse["Cache-Control"], "private, max-age=604800")
        self.assertEqual(self.miniature(requete="cadre=titre", HTTP_IF_NONE_MATCH=etag).status_code, 304)
        tournee = self.miniature(page=1, requete="cadre=titre&rotation=90&zone=0-510")
        self.assertEqual((tournee.status_code, tournee["ETag"]), (200, f'"{self.fichier.sha256}-1-titre-r90-z0-510"'))

    def test_titre_refuse(self):
        for requete in ("cadre=pied", "cadre=", "cadre=titre&rotation=45", "cadre=titre&zone=5", "cadre=titre&zone=600-500"):
            with self.subTest(requete):
                reponse = self.miniature(requete=requete)
                self.assertEqual(reponse.status_code, 400)
                self.assertNotIn("erreur", reponse.json())
        self.assertEqual(self.miniature(page=self.fichier.nb_pages, requete="cadre=titre").status_code, 404)
        self.assertEqual(self.miniature(sha256="a" * 64, requete="cadre=titre").status_code, 404)

    def test_pdf_absent_du_disque(self):
        self.fichier.chemin_absolu.unlink()
        reponse = self.miniature(page=1)
        self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (503, "fichier_indisponible"))
        self.assertTrue(Tache.objects.filter(type="verification").exists())


class ApkTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.jeton, _donnees = self.appairer(self.camille)
        self.dossier = Path(tempfile.mkdtemp(prefix="partitions-apk-"))
        self.addCleanup(shutil.rmtree, self.dossier, ignore_errors=True)
        reglage = override_settings(PARTITIONS_APK=str(self.dossier))
        reglage.enable()
        self.addCleanup(reglage.disable)

    def poser_apk(self, octets=b"PK\x03\x04" + b"appli" * 1000, **version):
        (self.dossier / "partitions.apk").write_bytes(octets)
        description = {
            "version_code": 57,
            "version_nom": "1.4.0",
            "sha256": hashlib.sha256(octets).hexdigest(),
            "taille": len(octets),
            **version,
        }
        (self.dossier / "version.json").write_text(json.dumps(description), encoding="utf-8")
        return octets, description

    def test_pas_d_apk(self):
        for nom in ("application", "application_apk"):
            with self.subTest(nom=nom):
                reponse = self.api("GET", nom, self.jeton)
                self.assertEqual((reponse.status_code, reponse.json()["erreur"]), (404, "fichier_introuvable"))

    def test_version_et_telechargement_avec_reprise(self):
        octets, description = self.poser_apk()
        self.assertEqual(self.api("GET", "application", self.jeton).json(), description)
        entier = self.api("GET", "application_apk", self.jeton)
        self.assertEqual(entier.status_code, 200)
        self.assertEqual(entier["Content-Type"], "application/vnd.android.package-archive")
        self.assertEqual(entier["Content-Disposition"], 'attachment; filename="partitions.apk"')
        self.assertEqual(entier["ETag"], f'"{description["sha256"]}"')
        self.assertEqual(contenu(entier), octets)
        reprise = self.api("GET", "application_apk", self.jeton, HTTP_RANGE="bytes=1000-")
        self.assertEqual(reprise.status_code, 206)
        self.assertEqual(contenu(reprise), octets[1000:])

    def test_description_incomplete_ou_mal_formee(self):
        for version in ({"version_code": "57"}, {"sha256": "court"}):
            with self.subTest(version=version):
                self.poser_apk(**version)
                self.assertEqual(self.api("GET", "application", self.jeton).status_code, 404)
        (self.dossier / "version.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.api("GET", "application", self.jeton).status_code, 404)

    def test_dossier_par_defaut(self):
        with override_settings(PARTITIONS_APK=None), mock.patch.dict(os.environ, {"PARTITIONS_APK": ""}):
            self.assertEqual(fichiers.dossier_apk().name, "apk")
        with override_settings(PARTITIONS_APK=None), mock.patch.dict(os.environ, {"PARTITIONS_APK": "/ailleurs/apk"}):
            self.assertEqual(fichiers.dossier_apk(), Path("/ailleurs/apk"))

    def test_telechargement_par_la_page_web(self):
        adresse = reverse("synchro:telecharger_appli")
        # Sans session, depuis Internet (à travers le proxy inversé) : la connexion est demandée.
        anonyme = self.client.get(adresse, HTTP_X_FORWARDED_FOR="203.0.113.7")
        self.assertEqual(anonyme.status_code, 302)
        self.assertIn("/connexion", anonyme["Location"])
        # Sans session, à la maison : pas encore d'APK, retour à la page d'installation.
        self.assertRedirects(self.client.get(adresse), reverse("synchro:installer_appli"), fetch_redirect_response=False)
        self.client.force_login(self.camille)
        sans = self.client.get(adresse)
        self.assertRedirects(sans, reverse("synchro:installer_appli"), fetch_redirect_response=False)
        octets, _description = self.poser_apk()
        reponse = self.client.get(adresse)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(contenu(reponse), octets)
