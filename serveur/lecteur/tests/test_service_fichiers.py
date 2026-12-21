"""
Service des PDF avec plages d'octets vu depuis le lecteur web, par /fichiers/<sha256>.pdf.

C'est le même service que l'API des tablettes (synchro/fichiers.py, architecture §6.1) : 200 ou 206,
416, 404 « fichier_introuvable », 503 « fichier_indisponible » (Retry-After, tâche « verification »),
409 « fichier_altere ». Ces tests vérifient qu'il est bien branché derrière la session du lecteur.
"""
import hashlib
import os
import shutil

from django.conf import settings
from django.test import Client, TestCase

from bibliotheque.models import Fichier, Historique, Tache
from bibliotheque.tests.outils import MOT_DE_PASSE, DossiersTemporaires, creer_compte
from synchro import erreurs, fichiers


class ServiceFichiersTests(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte()
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)
        self.fichier = self.ranger("partie-essai.pdf", "Bibliothèque/Essai/Partie.pdf")
        self.contenu = (self.bibliotheque / self.fichier.chemin).read_bytes()
        self.taille = len(self.contenu)
        self.url = f"/fichiers/{self.fichier.sha256}.pdf"

    def ranger(self, nom, chemin):
        cible = self.bibliotheque / chemin
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(settings.PARTITIONS_CONTRATS / "pdf" / nom, cible)
        etat = cible.stat()
        return Fichier.objects.create(
            sha256=hashlib.sha256(cible.read_bytes()).hexdigest(),
            chemin=chemin,
            taille=etat.st_size,
            mtime=etat.st_mtime,
            nb_pages=3,
        )

    def lire(self, reponse):
        return b"".join(reponse.streaming_content)

    # -- réponses normales ---------------------------------------------------------------------

    def test_fichier_complet_avec_ses_entetes(self):
        reponse = self.client.get(self.url)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.lire(reponse), self.contenu)
        self.assertEqual(reponse["Accept-Ranges"], "bytes")
        self.assertEqual(reponse["ETag"], f'"{self.fichier.sha256}"')
        self.assertEqual(reponse["Content-Length"], str(self.taille))
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertNotIn("Content-Disposition", reponse)  # le nom du fichier sur le NAS ne sort pas

    def test_plage_a_b(self):
        reponse = self.client.get(self.url, HTTP_RANGE="bytes=0-99")
        self.assertEqual(reponse.status_code, 206)
        self.assertEqual(reponse["Content-Range"], f"bytes 0-99/{self.taille}")
        self.assertEqual(reponse["Content-Length"], "100")
        self.assertEqual(self.lire(reponse), self.contenu[:100])

    def test_plage_ouverte_et_fin_au_dela_du_fichier(self):
        reponse = self.client.get(self.url, HTTP_RANGE="bytes=100-")
        self.assertEqual(reponse.status_code, 206)
        self.assertEqual(reponse["Content-Range"], f"bytes 100-{self.taille - 1}/{self.taille}")
        self.assertEqual(self.lire(reponse), self.contenu[100:])
        reponse = self.client.get(self.url, HTTP_RANGE=f"bytes=10-{self.taille + 500}")
        self.assertEqual(reponse.status_code, 206)
        self.assertEqual(self.lire(reponse), self.contenu[10:])

    def test_derniers_octets(self):
        reponse = self.client.get(self.url, HTTP_RANGE="bytes=-50")
        self.assertEqual(reponse.status_code, 206)
        self.assertEqual(self.lire(reponse), self.contenu[-50:])

    def test_plages_invalides_416(self):
        for plage in (f"bytes={self.taille}-", "bytes=50-10", "bytes=abc", "bytes=-0", "bytes=-"):
            with self.subTest(plage=plage):
                reponse = self.client.get(self.url, HTTP_RANGE=plage)
                self.assertEqual(reponse.status_code, 416)
                self.assertEqual(reponse["Content-Range"], f"bytes */{self.taille}")

    def test_unite_inconnue_ou_plages_multiples_ignorees(self):
        # Permis par la RFC 9110 : l'en-tête est ignoré et le fichier entier est servi.
        for plage in ("pages=1-2", "bytes=0-1,5-6"):
            with self.subTest(plage=plage):
                reponse = self.client.get(self.url, HTTP_RANGE=plage)
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(self.lire(reponse), self.contenu)

    def test_if_range(self):
        etiquette = f'"{self.fichier.sha256}"'
        reponse = self.client.get(self.url, HTTP_RANGE="bytes=0-9", HTTP_IF_RANGE=etiquette)
        self.assertEqual(reponse.status_code, 206)
        reponse = self.client.get(self.url, HTTP_RANGE="bytes=0-9", HTTP_IF_RANGE='"autre"')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.lire(reponse), self.contenu)

    def test_if_none_match_304(self):
        reponse = self.client.get(self.url, HTTP_IF_NONE_MATCH=f'"{self.fichier.sha256}"')
        self.assertEqual(reponse.status_code, 304)
        self.assertEqual(reponse["ETag"], f'"{self.fichier.sha256}"')

    def test_head(self):
        reponse = self.client.head(self.url)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Length"], str(self.taille))

    def test_empreinte_en_majuscules(self):
        reponse = self.client.get(f"/fichiers/{self.fichier.sha256.upper()}.pdf")
        self.assertEqual(reponse.status_code, 200)

    # -- erreurs ----------------------------------------------------------------------------------

    def test_sans_session_401_json_jamais_de_redirection(self):
        reponse = Client().get(self.url)
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.json()["erreur"], "session_expiree")

    def test_empreinte_inconnue_404(self):
        reponse = self.client.get(f"/fichiers/{'0' * 64}.pdf")
        self.assertEqual(reponse.status_code, 404)
        corps = reponse.json()
        self.assertEqual(corps["erreur"], "fichier_introuvable")
        self.assertEqual(len(corps["detail"]), 4)
        self.assertEqual(reponse["Cache-Control"], "no-store")

    def test_fichier_absent_du_disque_503_et_verification(self):
        os.unlink(self.bibliotheque / self.fichier.chemin)
        for _ in range(2):
            reponse = self.client.get(self.url)
            self.assertEqual(reponse.status_code, 503)
            self.assertEqual(reponse.json()["erreur"], "fichier_indisponible")
            self.assertEqual(reponse["Retry-After"], "300")
        # Une seule tâche de vérification, même pour deux demandes.
        taches = Tache.objects.filter(type="verification")
        self.assertEqual(taches.count(), 1)
        self.assertEqual(taches.get().priorite, 3)
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.etat, Fichier.Etat.OK)  # c'est la vérification qui tranche

    def test_relit_la_ligne_si_le_fichier_a_ete_deplace(self):
        ancien = self.fichier.chemin
        nouveau = "Bibliothèque/Rangé ailleurs/Partie.pdf"
        (self.bibliotheque / nouveau).parent.mkdir(parents=True)
        os.link(self.bibliotheque / ancien, self.bibliotheque / nouveau)
        os.unlink(self.bibliotheque / ancien)
        Fichier.objects.filter(pk=self.fichier.pk).update(chemin=nouveau)  # la vérification l'a retrouvé
        flux, taille, ligne = fichiers.ouvrir_fichier(self.fichier.sha256)
        flux.close()
        self.assertEqual(ligne.chemin, nouveau)
        self.assertEqual(taille, self.taille)
        reponse = self.client.get(self.url)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.lire(reponse), self.contenu)

    def test_fichier_altere_409_trace_une_seule_fois(self):
        chemin = self.bibliotheque / self.fichier.chemin
        with open(chemin, "ab") as flux:
            flux.write(b"\n% ajout\n")
        for _ in range(2):
            reponse = self.client.get(self.url)
            self.assertEqual(reponse.status_code, 409)
            self.assertEqual(reponse.json()["erreur"], "fichier_altere")
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.etat, Fichier.Etat.ALTERE)
        self.assertEqual(Historique.objects.filter(action="fichier_altere").count(), 1)

    def test_meme_contenu_autre_date_servi_et_date_retenue(self):
        chemin = self.bibliotheque / self.fichier.chemin
        os.utime(chemin, (1_700_000_000, 1_700_000_000))
        reponse = self.client.get(self.url)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.lire(reponse), self.contenu)
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.mtime, 1_700_000_000)
        self.assertEqual(self.fichier.etat, Fichier.Etat.OK)

    def test_methode_refusee(self):
        reponse = self.client.post(self.url)
        self.assertEqual(reponse.status_code, 405)


class LirePlageTests(TestCase):
    def test_cas(self):
        self.assertIsNone(fichiers.lire_plage(None, 100))
        self.assertIsNone(fichiers.lire_plage("", 100))
        self.assertIsNone(fichiers.lire_plage("bytes=1-2,4-5", 100))  # plusieurs plages : tout le fichier
        self.assertEqual(fichiers.lire_plage("bytes=0-0", 100), (0, 0))
        self.assertEqual(fichiers.lire_plage("bytes=99-", 100), (99, 99))
        self.assertEqual(fichiers.lire_plage("bytes=-500", 100), (0, 99))
        self.assertEqual(fichiers.lire_plage(" bytes = 1 - 2 ", 100), (1, 2))
        for invalide in ("bytes=100-", "bytes=3-2", "bytes=x-y"):
            with self.assertRaises(fichiers.PlageImpossible):
                fichiers.lire_plage(invalide, 100)
        with self.assertRaises(fichiers.PlageImpossible):
            fichiers.lire_plage("bytes=0-", 0)  # fichier vide : aucune plage possible

    def test_erreurs_de_la_liste_fermee(self):
        reponse = erreurs.reponse_erreur("serveur_occupe")
        self.assertEqual(reponse.status_code, 503)
        with self.assertRaises(ValueError):
            erreurs.reponse_erreur("code_invente")
        # Le lecteur affiche aussi les refus « par changement » (§6.4) : ils sont dans la liste.
        self.assertIn("proprietaire", erreurs.erreurs_contrat())
        self.assertIn("session_expiree", erreurs.erreurs_contrat())
