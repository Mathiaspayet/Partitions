"""
Télécharger un fichier de Google Drive (connecteur/drive.py) : lire un lien sans jamais le suivre, ne joindre
que Google, et ne garder que de vrais PDF ou photos. Google est joué par un faux serveur https local.
"""
import io
import time
from unittest import mock

from django.test import SimpleTestCase

from connecteur import drive
from importation import signatures
from importation.tests.test_services_outils import heic, jpeg, pdf_partie

from .faux_google import FauxGoogle

ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
MO = 1024 * 1024
LIMITE = "limite les téléchargements"
PAGE_ROBOT = (
    b"<html><head><title>Sorry...</title></head><body><h1>We&#39;re sorry...</h1><p>... but your computer or network may be "
    b"sending automated queries. To protect our users, we can&#39;t process your request right now.</p></body></html>"
)
PAGE_TRAFIC = b"<!DOCTYPE html><html><body>Our systems have detected unusual traffic from your computer network.</body></html>"


class LireLienTests(SimpleTestCase):
    def test_les_formes_reconnues(self):
        for lien in (
            f"https://drive.google.com/file/d/{ID}/view?usp=sharing",
            f"https://drive.google.com/file/d/{ID}/view",
            f"https://drive.google.com/file/d/{ID}",
            f"https://drive.google.com/file/u/0/d/{ID}/edit",
            f"  https://drive.google.com/file/d/{ID}/preview  ",
            f"https://drive.google.com/open?id={ID}",
            f"https://drive.google.com/uc?id={ID}&export=download",
            f"https://DRIVE.google.com:443/uc?export=download&id={ID}",
        ):
            with self.subTest(lien=lien):
                self.assertEqual(drive.lire_lien(lien), (ID, ""))
        self.assertEqual(drive.lire_lien(f"https://drive.google.com/file/d/{ID}/view?resourcekey=0-aB_c"), (ID, "0-aB_c"))

    def test_un_dossier_est_refuse_avec_l_explication(self):
        for lien in (
            f"https://drive.google.com/drive/folders/{ID}?usp=sharing",
            f"https://drive.google.com/drive/u/0/folders/{ID}",
            f"https://drive.google.com/folderview?id={ID}",
        ):
            with self.subTest(lien=lien):
                with self.assertRaisesMessage(drive.LienRefuse, "Listez le contenu du dossier"):
                    drive.lire_lien(lien)

    def test_tout_le_reste_est_refuse(self):
        for lien in (
            None, "", 12, "bonjour", "x" * 600,
            f"http://drive.google.com/file/d/{ID}/view",
            f"https://drive.google.com.exemple.fr/file/d/{ID}/view",
            f"https://exemple.fr/file/d/{ID}/view",
            f"https://drive.google.com@exemple.fr/file/d/{ID}/view",
            f"https://moi:secret@drive.google.com/file/d/{ID}/view",
            f"https://drive.google.com:8443/file/d/{ID}/view",
            f"https://drive.google.com:abc/file/d/{ID}/view",
            f"https://docs.google.com/document/d/{ID}/edit",
            "https://192.168.1.1/file/d/" + ID, "https://[::1]/file/d/" + ID, "https://[/file/d/" + ID,
            "file:///etc/passwd",
            "https://drive.google.com/file/d/court/view",
            "https://drive.google.com/file/d/" + "a" * 101,
            "https://drive.google.com/uc?id=../../etc/passwd",
            f"https://drive.google.com/uc?id={ID}%26confirm=x",
            f"https://drive.google.com/open?id={ID}&resourcekey=a/b",
            "https://drive.google.com/uc", "https://drive.google.com/",
        ):  # fmt: skip
            with self.subTest(lien=lien):
                with self.assertRaises(drive.LienRefuse) as refus:
                    drive.lire_lien(lien)
                self.assertGreater(len(str(refus.exception)), 20)

    def test_l_adresse_est_construite_ici(self):
        self.assertEqual(
            drive.adresse(ID, "0-abc"),
            f"https://drive.usercontent.google.com/download?id={ID}&export=download&confirm=t&resourcekey=0-abc",
        )
        with self.assertRaises(ValueError):
            drive.adresse("a&b=c&d=e&f=g")


class AdressesPermisesTests(SimpleTestCase):
    def test_jamais_le_reseau_local(self):
        reseau = drive.Reseau()
        for ip in ("142.250.1.1", "2a00:1450:4007:80e::200e"):
            self.assertTrue(reseau.permise(ip), ip)
        for ip in (
            "127.0.0.1", "10.0.0.5", "192.168.1.10", "172.16.4.4", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
            "255.255.255.255", "::1", "::", "fe80::1", "fe80::1%eth0", "fd00::1", "::ffff:192.168.1.10", "2002:c0a8:0101::1", "ff02::1", "pas une ip",
        ):  # fmt: skip
            self.assertFalse(reseau.permise(ip), ip)

    def test_un_nom_google_qui_mene_au_reseau_local_n_est_pas_joint(self):
        """DNS détourné : l'adresse est contrôlée au moment de se connecter, et aucune connexion n'est ouverte."""
        reseau = drive.Reseau()
        with (
            mock.patch.object(drive, "RESEAU", reseau),
            mock.patch.object(reseau, "adresses", return_value=["192.168.1.1", "127.0.0.1"]),
            mock.patch("connecteur.drive.socket.create_connection") as connexion,
            self.assertRaisesMessage(drive.Refuse, "réseau local"),
        ):
            drive.telecharger(ID, "", io.BytesIO(), taille_max=MO)
        connexion.assert_not_called()

    def test_la_connexion_va_a_l_adresse_verifiee(self):
        reseau = drive.Reseau()
        with (
            mock.patch.object(drive, "RESEAU", reseau),
            mock.patch.object(reseau, "adresses", return_value=["10.0.0.1", "142.250.1.1"]),
            mock.patch("connecteur.drive.socket.create_connection", side_effect=ConnectionRefusedError) as connexion,
            self.assertRaises(drive.Passager),
        ):
            drive.telecharger(ID, "", io.BytesIO(), taille_max=MO)
        self.assertEqual([appel.args[0] for appel in connexion.call_args_list], [("142.250.1.1", 443)])


class TelechargerTests(SimpleTestCase):
    def setUp(self):
        self.google = self.enterContext(FauxGoogle())
        self.enterContext(mock.patch.object(drive, "RESEAU", self.google.reseau))

    def telecharger(self, reponse, *, cle="", taille_max=5 * MO, **options):
        self.google.fichiers[ID] = reponse
        self.sortie = io.BytesIO()
        return drive.telecharger(ID, cle, self.sortie, taille_max=taille_max, **options)

    def refus(self, reponse, genre=drive.Refuse, **options):
        with self.assertRaises(genre) as refus:
            self.telecharger(reponse, **options)
        return refus.exception.message

    def test_un_pdf(self):
        contenu = pdf_partie(1)
        recu = self.telecharger(self.google.fichier(contenu, nom="ÉTÉ-SAX ALTO 1.pdf"), cle="0-cle")
        self.assertEqual(recu, {"nom": "ÉTÉ-SAX ALTO 1.pdf", "taille": len(contenu), "genre": "pdf"})
        self.assertEqual(self.sortie.getvalue(), contenu)
        [(hote, chemin, entetes)] = self.google.recues
        self.assertEqual(hote, "drive.usercontent.google.com")
        self.assertEqual(chemin, f"/download?id={ID}&export=download&confirm=t&resourcekey=0-cle")
        self.assertEqual(set(entetes), {"Host", "Accept-Encoding", "User-Agent", "Accept", "Accept-Language", "Connection"})
        # ni cookie, ni identifiant ; la langue, pour des pages d'erreur toujours en anglais (_refuser_la_page)
        self.assertEqual(entetes["Accept-Language"], "en")

    def test_les_photos_et_le_nom_en_latin1(self):
        for genre, contenu in (("jpeg", jpeg()), ("heic", heic()), ("png", b"\x89PNG\r\n\x1a\n" + b"0" * 50)):
            with self.subTest(genre=genre):
                self.assertEqual(self.telecharger(self.google.fichier(contenu))["genre"], genre)
        self.assertEqual(drive._nom_annonce('attachment; filename="' + "Été.pdf".encode().decode("latin-1") + '"'), "Été.pdf")
        self.assertEqual(drive._nom_annonce("attachment"), "")

    def test_redirections_suivies_chez_google_seulement(self):
        contenu = pdf_partie(1)
        self.google.fichiers["suite"] = self.google.fichier(contenu)
        recu = self.telecharger(self.google.redirection("https://doc-0k-1c-docs.googleusercontent.com/f/x?id=suite"))
        self.assertEqual(recu["taille"], len(contenu))
        self.assertEqual(self.google.reseau.demandes, ["drive.usercontent.google.com", "doc-0k-1c-docs.googleusercontent.com"])
        for vers in (
            "https://exemple.fr/f.pdf", "https://192.168.1.1/", "https://127.0.0.1/", "https://localhost/", "http://drive.google.com/uc?id=suite",
            "https://drive.google.com:8080/uc?id=suite", "https://x@drive.google.com/uc?id=suite", "file:///etc/passwd",
            "https://sites.googleusercontent.com/x", "https://doc-0k-1c-docs.googleusercontent.com.exemple.fr/", "//exemple.fr/",
        ):  # fmt: skip
            with self.subTest(vers=vers):
                self.google.reseau.demandes.clear()
                self.assertIn("inattendue", self.refus(self.google.redirection(vers)))
                self.assertEqual(self.google.reseau.demandes, ["drive.usercontent.google.com"])

    def test_redirections_sans_fin(self):
        self.assertIn("trop de fois", self.refus(self.google.redirection(f"https://drive.google.com/uc?id={ID}")))
        self.assertEqual(len(self.google.recues), drive.REDIRECTIONS_MAX + 1)

    def test_fichier_non_partage(self):
        for reponse in (
            self.google.non_partage,
            self.google.redirection("https://accounts.google.com/ServiceLogin?continue=x"),
            self.google.reponse(b"<html>Forbidden</html>", statut=403, genre="text/html"),
        ):
            message = self.refus(reponse)
            self.assertIn("pas partagé par lien", message)
            self.assertIn("Tous les utilisateurs disposant du lien", message)
        self.assertIn("ne trouve pas ce fichier", self.refus(self.google.absent))

    def test_echecs_passagers(self):
        contenu = pdf_partie(1)
        for nom, reponse, attendu in (
            ("quota", self.google.limite, "limite les téléchargements"),
            ("429", self.google.reponse(b"", statut=429), "limite les téléchargements"),
            ("robot, 302", self.google.redirection("https://www.google.com/sorry/index?continue=https://drive.google.com/uc"), LIMITE),
            ("robot, 307", self.google.redirection("https://ipv4.google.fr/sorry/?q=x", statut=307), LIMITE),
            ("robot, 403", self.google.reponse(PAGE_ROBOT, statut=403, genre="text/html"), LIMITE),
            ("robot, 200", self.google.reponse(PAGE_TRAFIC, genre="text/html"), LIMITE),
            ("503", self.google.reponse(b"", statut=503), "indisponible"),
            ("coupé", self.google.reponse(contenu, annonce=len(contenu) + 10), "interrompu"),
            ("vide", self.google.reponse(b"", annonce=0), "vide"),
        ):
            with self.subTest(nom=nom):
                self.assertIn(attendu, self.refus(reponse, drive.Passager))

    def test_la_page_robot_n_est_jamais_demandee(self):
        """Google redirige vers sa page « sorry » : reconnue à son adresse, elle n'est pas suivie."""
        self.refus(self.google.redirection("https://www.google.com/sorry/index?continue=x"), drive.Passager)
        self.assertEqual(self.google.reseau.demandes, ["drive.usercontent.google.com"])
        for vers in ("https://www.google.com/sorryx", "https://www.google.com.exemple.fr/sorry/", "http://www.google.com/sorry/", "https://google.exemple.fr/sorry/"):
            with self.subTest(vers=vers):
                self.assertIn("inattendue", self.refus(self.google.redirection(vers)))

    def test_contenu_inattendu(self):
        self.assertIn("ni un PDF ni une photo", self.refus(self.google.fichier(b"PK\x03\x04 un document" * 100, nom="faux.pdf")))

    def test_taille_maximale(self):
        gros = b"%PDF-1.7\n" + b"0" * (3 * MO)
        for nom, reponse in (("annoncée", self.google.fichier(gros)), ("non annoncée", self.google.reponse(gros, annonce=0))):
            with self.subTest(nom=nom):
                self.assertIn("trop gros", self.refus(reponse, taille_max=MO))
                self.assertLessEqual(len(self.sortie.getvalue()), MO)

    def test_trop_lent_et_disque_plein(self):
        contenu = pdf_partie(1)
        with mock.patch.object(drive, "DUREE_MAX_S", -1):
            self.assertIn("trop lent", self.refus(self.google.fichier(contenu), drive.Passager))
        self.google.fichiers[ID] = self.google.fichier(contenu)
        plein = mock.Mock(write=mock.Mock(side_effect=OSError(28, "plein")))
        with self.assertRaisesMessage(drive.Passager, "disque plein"):
            drive.telecharger(ID, "", plein, taille_max=MO)

    def test_la_duree_totale_compte_aussi_avant_le_fichier(self):
        """Un serveur au goutte-à-goutte (en-têtes, premiers octets, page web) ne retient pas le worker."""

        def goutte_a_goutte(avant, lent):
            def repondre(gestionnaire):
                gestionnaire.wfile.write(avant)
                for octet in lent:
                    gestionnaire.wfile.write(bytes([octet]))
                    gestionnaire.wfile.flush()
                    time.sleep(0.05)
                gestionnaire.close_connection = True

            return repondre

        for nom, avant, lent in (
            ("en-têtes", b"HTTP/1.1 200 OK\r\n", b"X-Lent: " + b"a" * 200),
            ("premiers octets", b"HTTP/1.1 200 OK\r\n\r\n", b" " * 200),
            ("page web", b"HTTP/1.1 200 OK\r\n\r\n<!DOCTYPE html>" + b" " * signatures.OCTETS_A_LIRE, b" " * 200),
            ("page d'erreur", b"HTTP/1.1 403 Forbidden\r\n\r\n", b" " * 200),
        ):
            with self.subTest(nom=nom), mock.patch.object(drive, "DUREE_MAX_S", 1):
                debut = time.monotonic()
                self.assertIn("trop lent", self.refus(goutte_a_goutte(avant, lent), drive.Passager))
                self.assertLess(time.monotonic() - debut, 4)

    def test_un_serveur_muet_rend_la_main(self):
        with mock.patch.object(drive, "DUREE_MAX_S", 1):
            debut = time.monotonic()
            self.assertIn("trop lent", self.refus(lambda gestionnaire: time.sleep(5), drive.Passager))
            self.assertLess(time.monotonic() - debut, 4)

    def test_un_faux_certificat_est_refuse(self):
        """Quelqu'un qui se fait passer pour Google (sans son certificat) n'est pas écouté."""
        vrai = drive.Reseau()
        with mock.patch.object(self.google.reseau, "contexte", vrai.contexte):
            self.assertIn("certificat", self.refus(self.google.fichier(pdf_partie(1)), drive.Passager))
        with FauxGoogle(hotes=["exemple.fr"]) as autre, mock.patch.object(drive, "RESEAU", autre.reseau):
            self.assertIn("certificat", self.refus(self.google.fichier(pdf_partie(1)), drive.Passager))
        self.assertEqual(self.google.recues, [])


class SignaturesTests(SimpleTestCase):
    def test_reconnaitre(self):
        self.assertEqual(signatures.reconnaitre(b"\xef\xbb\xbf\n%PDF-1.4"), "pdf")
        self.assertIsNone(signatures.reconnaitre(b""))
        self.assertIsNone(signatures.reconnaitre(b"\x00\x00\x00\x18ftypisom"))  # une vidéo
        self.assertTrue(signatures.est_une_page_web(b"\n <!DOCTYPE HTML><html>"))
        self.assertFalse(signatures.est_une_page_web(b"PK\x03\x04"))

    def test_extension_du_nom(self):
        for nom, genre, attendu in (
            ("SAX ALTO 1", "pdf", "SAX ALTO 1.pdf"),
            ("A.PDF", "pdf", "A.PDF"),
            ("scan.pdf", "jpeg", "scan.jpg"),
            ("photo.JPEG", "jpeg", "photo.JPEG"),
            ("Trompette 1.2", "pdf", "Trompette 1.2.pdf"),
        ):
            self.assertEqual(signatures.avec_la_bonne_extension(nom, genre), attendu)
