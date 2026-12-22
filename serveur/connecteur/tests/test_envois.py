"""
Les adresses d'envoi temporaires de Claude (outil preparer_envoi, POST /oauth/envois/) : ce qu'elles
acceptent, ce qu'elles refusent, et quand elles se ferment.
"""
import json
import re
import shlex
import socket
import threading
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from gunicorn.http.body import Body, LengthReader
from gunicorn.http.unreader import SocketUnreader

from bibliotheque.models import Historique, Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_ensemble
from importation import indications, services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    heic,
    jpeg,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    reconnaissance_simulee,
    segment_propose,
)

from connecteur import envois
from connecteur.models import Envoi, EssaiEnvoi, JetonOAuth

from .aides import EN_HTTPS, ConnexionClaude

ADRESSE = "/oauth/envois/"


@override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr"])
class BaseEnvois(ImportsDEssai, ConnexionClaude, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("camille")
        self.jetons, _ = self.connecter_claude(self.compte)

    def outil(self, nom_outil, /, jetons=None, **arguments):
        """Par le vrai chemin (jeton OAuth) : l'adresse d'envoi est rattachée à cette connexion."""
        reponse = self.rpc((jetons or self.jetons)["access_token"], "tools/call", {"name": nom_outil, "arguments": arguments})
        self.assertEqual(reponse.status_code, 200, reponse.content)
        return reponse.json()["result"]

    def preparer(self, nombre=5, **arguments):
        resultat = self.outil("preparer_envoi", nombre=nombre, **arguments)
        self.assertFalse(resultat["isError"], resultat["content"][0]["text"])
        return json.loads(resultat["content"][0]["text"])

    def secret(self, nombre=5, **arguments):
        return re.search(r"Bearer ([\w-]+)", self.preparer(nombre, **arguments)["commande"]).group(1)

    def envoyer(self, secret, contenu=None, nom="AFRICA-SAX ALTO 1.pdf", *, client=None, entetes=None, **champs):
        fichier = SimpleUploadedFile(nom, contenu if contenu is not None else pdf_partie(1), content_type="application/octet-stream")
        return (client or Client()).post(
            ADRESSE, {"fichier": fichier, **champs}, HTTP_AUTHORIZATION=f"Bearer {secret}", **{**EN_HTTPS, **(entetes or {})}
        )


class PreparerEnvoiTests(BaseEnvois):
    def test_la_commande_est_prete_a_lancer(self):
        resultat = self.preparer(12)
        mots = shlex.split(resultat["commande"])
        self.assertEqual(mots[0], "curl")
        self.assertEqual(mots[-1], "https://partitions.exemple.fr" + ADRESSE)
        self.assertEqual(ADRESSE, reverse("connecteur:envois"))
        self.assertIn('fichier=@"/chemin/du/fichier.pdf"', mots)
        self.assertNotIn("-k", mots)
        self.assertIn("accord", resultat["suite"])
        envoi = Envoi.objects.get()
        secret = re.search(r"Bearer ([\w-]+)", resultat["commande"]).group(1)
        self.assertGreaterEqual(len(secret), 43)  # 256 bits
        self.assertNotIn(secret, mots[-1])  # jamais dans l'adresse, que les journaux gardent
        self.assertEqual((envoi.utilisateur, envoi.jeton, envoi.nombre_max), (self.compte, JetonOAuth.objects.get(), 12))
        self.assertAlmostEqual((envoi.expire_le - envoi.ouvert_le).total_seconds(), 1800)
        # Le secret n'est gardé nulle part : ni dans la base, ni dans l'historique.
        self.assertNotIn(secret, str(Envoi.objects.values()))
        self.assertNotIn(secret, str(list(Historique.objects.values())))
        self.assertTrue(Historique.objects.filter(action="ouvrir_envoi", utilisateur=self.compte, via="claude").exists())

    def test_claude_sait_quand_dire_verifie(self):
        for outil in self.rpc(self.jetons["access_token"], "tools/list").json()["result"]["tools"]:
            if outil["name"] in ("preparer_envoi", "importer_liens"):
                self.assertIn("« verifie »", outil["description"])
                self.assertIn("jamais d'après le seul nom", outil["description"])
                self.assertIn("« une_partie »", outil["description"])
                self.assertIn("libelle", outil["description"])
            if outil["name"] == "importer_liens":
                champs = outil["inputSchema"]["properties"]["fichiers"]["items"]["properties"]["indications"]["properties"]
                self.assertEqual(set(champs), {*indications.CHAMPS, "verifie", "une_partie"})
                self.assertEqual((champs["verifie"]["type"], champs["une_partie"]["type"]), ("boolean", "boolean"))
        resultat = self.preparer(1)
        self.assertNotIn("verifie", resultat["commande"])  # à ajouter exprès, jamais recopié sans avoir regardé
        self.assertIn("verifie", resultat["consigne"])
        consignes = self.rpc(self.jetons["access_token"], "initialize", {}).json()["result"]["instructions"]
        self.assertIn("verifie=true", consignes)

    def test_refus_de_l_outil(self):
        for nombre in (0, -1, 101):
            resultat = self.outil("preparer_envoi", nombre=nombre)
            self.assertTrue(resultat["isError"])
            self.assertIn("1 à 100", resultat["content"][0]["text"])
        with override_settings(PARTITIONS_ADRESSES=[]):
            resultat = self.outil("preparer_envoi", nombre=1)
        self.assertTrue(resultat["isError"])
        self.assertIn("adresse https", resultat["content"][0]["text"])
        self.assertFalse(Envoi.objects.exists())

    def test_une_nouvelle_adresse_ferme_la_precedente(self):
        ancien = self.secret()
        nouveau = self.secret()
        self.assertEqual(self.envoyer(ancien).status_code, 403)
        self.assertEqual(self.envoyer(nouveau).status_code, 201)


class DeposerTests(BaseEnvois):
    def test_un_pdf_entre_dans_import_et_attend_la_verification(self):
        ensemble = creer_ensemble("Harmonie d'essai")
        secret = self.secret(3, ensemble="Harmonie d'essai")
        reponse = self.envoyer(
            secret, dossier="123-AFRICA-TOTO", indications='{"titre": "Africa", "compositeur": "Toto", "instrument": "sax alto", "pupitre": "1"}'
        )
        self.assertEqual(reponse.status_code, 201, reponse.content)
        imp = Import.objects.get()
        corps = reponse.json()
        self.assertEqual((corps["etat"], corps["import"], corps["encore_possibles"]), ("recu", str(imp.uuid), 2))
        self.assertEqual((imp.source, imp.utilisateur, imp.etat), ("claude", self.compte, "recu"))
        self.assertEqual(imp.nom_origine, "123-AFRICA-TOTO/AFRICA-SAX ALTO 1.pdf")
        self.assertEqual(imp.indications["valeurs"]["instrument"], "Saxophone alto")
        self.assertEqual(imp.indications["ensemble"], str(ensemble.uuid))
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        self.assertTrue(imp.originaux[0]["chemin"].startswith("Originaux/"))
        self.assertFalse(Partie.objects.exists())
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())

    def test_des_valeurs_verifiees_l_emportent_et_claude_le_voit(self):
        valeurs = {"titre": "Africa", "compositeur": "", "instrument": "Percussions", "libelle": "Percussions (cymbales)", "verifie": True, "une_partie": True}
        reponse = self.envoyer(self.secret(), pdf_partie(2), indications=json.dumps(valeurs))
        self.assertEqual(reponse.status_code, 201, reponse.content)
        imp = Import.objects.get()
        self.assertEqual((imp.indications["verifie"], imp.indications["une_partie"], imp.indications["valeurs"]["compositeur"]), (True, True, ""))
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        lue = analyse_ecrite(2, {page: {"instrument": {"nom": "Clarinette", "confiance": 0.95}} for page in (0, 1)})
        with reconnaissance_simulee(lue, proposition(segments=[segment_propose(0, 0), segment_propose(1, 1)])):
            services.analyser(imp)
        lu = json.loads(self.outil("voir_import", uuid=str(imp.uuid))["content"][0]["text"])
        self.assertTrue(lu["page_et_indications_en_desaccord"])
        self.assertFalse(lu["sur"])
        ferait = lu["ce_que_ferait_la_validation"]
        self.assertEqual(ferait["oeuvres"][0]["oeuvre"], {"titre": "Africa", "compositeur": None})
        self.assertEqual([(p["libelle"], p["pages"]) for p in ferait["oeuvres"][0]["parties"]], [("Percussions (cymbales)", "p. 1 à 2")])
        self.assertEqual(
            [(e["champ"], e["indique"], e["propose"]) for e in ferait["indications"]["ecarts"]],
            [("Découpage", "une seule partie : pages 1 à 2", "indique"), ("Titre", "Africa", "indique"),
             ("Compositeur", "", "indique"), ("Instrument", "Percussions", "indique")],
        )  # fmt: skip

    def test_les_photos_et_les_gros_fichiers(self):
        secret = self.secret()
        self.assertEqual(self.envoyer(secret, jpeg(), "photo.jpg").json()["etat"], "recu")
        self.assertEqual(self.envoyer(secret, heic(), "photo sans extension").json()["etat"], "recu")
        gros = pdf_partie(1, graine=2) + b"\n" + b"%" * 3 * 1024 * 1024  # plus de 2,5 Mo : passe par le disque
        self.assertEqual(self.envoyer(secret, gros, "gros.pdf").json()["etat"], "recu")
        self.assertEqual(set(Import.objects.values_list("nom_origine", flat=True)), {"photo.jpg", "photo sans extension.heic", "gros.pdf"})
        self.assertEqual([f.name for f in (Path(settings.PARTITIONS_DONNEES) / "tmp").glob("*") if f.is_file()], [])

    def test_deja_recu_ne_compte_pas(self):
        secret = self.secret(2)
        contenu = pdf_partie(1)
        premier = self.envoyer(secret, contenu).json()
        encore = self.envoyer(secret, contenu, "autre nom.pdf")
        self.assertEqual((encore.status_code, encore.json()["etat"], encore.json()["import"]), (200, "deja_recu", premier["import"]))
        services.traiter_arrivee(Import.objects.get())
        self.assertEqual(self.envoyer(secret, contenu).json()["etat"], "deja_recu")
        self.assertEqual(Import.objects.count(), 1)
        self.assertEqual(Envoi.objects.get().nombre_recus, 1)

    def test_chaque_refus_dit_pourquoi_et_rien_n_entre(self):
        secret = self.secret()
        cas = [
            ({"contenu": b"PK\x03\x04 un document", "nom": "a.pdf"}, 415, "ni un PDF ni une photo"),
            ({"contenu": b"<html>non</html>", "nom": "a.pdf"}, 415, "ni un PDF ni une photo"),
            ({"contenu": b"", "nom": "vide.pdf"}, 415, "ni un PDF"),
            ({"indications": "pas du json"}, 422, "JSON"),
            ({"indications": '["liste"]'}, 422, "objet"),
            ({"indications": "[" * 200_000}, 422, "JSON"),
            ({"indications": '{"instrument": "Theremin"}'}, 422, "lister_instruments"),
            ({"indications": '{"tempo": "120"}'}, 422, "tempo"),
            ({"indications": '{"titre": "Africa", "verifie": "oui"}'}, 422, "true"),
            ({"indications": '{"titre": "", "verifie": true}'}, 422, "titre"),
            ({"indications": '{"libelle": "' + "x" * 201 + '"}'}, 422, "200"),
            ({"dossier": "x" * 300}, 422, "200"),
        ]
        for options, statut, attendu in cas:
            with self.subTest(attendu=attendu, options=str(options)[:60]):
                reponse = self.envoyer(secret, **options)
                self.assertEqual((reponse.status_code, reponse.json()["etat"]), (statut, "refuse"), reponse.content)
                self.assertIn(attendu, reponse.json()["message"])
        sans_fichier = Client().post(ADRESSE, {"dossier": "x"}, HTTP_AUTHORIZATION=f"Bearer {secret}", **EN_HTTPS)
        self.assertEqual(sans_fichier.status_code, 400)
        deux = [SimpleUploadedFile("a.pdf", pdf_partie(1)), SimpleUploadedFile("b.pdf", pdf_partie(1, graine=2))]
        self.assertIn(
            "Un seul fichier", Client().post(ADRESSE, {"fichier": deux}, HTTP_AUTHORIZATION=f"Bearer {secret}", **EN_HTTPS).json()["message"]
        )
        self.assertFalse(Import.objects.exists())
        envoi = Envoi.objects.get()
        self.assertEqual((envoi.nombre_recus, envoi.taille_recue), (0, 0))

    def test_un_texte_coupe_au_milieu_d_un_emoji_ne_bloque_pas_la_page_import(self):
        reponse = self.envoyer(self.secret(), indications='{"titre": "Africa \\ud83c", "compositeur": "Toto"}')
        self.assertEqual(reponse.status_code, 201, reponse.content)
        imp = Import.objects.get()
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        illisible = oeuvre_proposee(titre="AFRICA SAX ALTO 1", compositeur="", confiance={"titre": 0.4})
        with reconnaissance_simulee(analyse_ecrite(1), proposition(oeuvres=[illisible], segments=[segment_propose(0, 0)])):
            services.analyser(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Africa")
        self.client.force_login(self.compte)
        for nom, arguments in (("liste", []), ("sections", []), ("verifier", [imp.uuid])):
            self.assertEqual(self.client.get(reverse(f"importation:{nom}", args=arguments)).status_code, 200)
        for nom, arguments in (("lister_imports", {}), ("voir_import", {"uuid": str(imp.uuid)}), ("etat_bibliotheque", {})):
            self.assertFalse(self.outil(nom, **arguments)["isError"])

    def test_un_nom_de_fichier_n_est_jamais_un_chemin(self):
        secret = self.secret()
        self.envoyer(secret, nom="x.pdf", dossier="../../etc")
        nom = Import.objects.get().nom_origine
        self.assertEqual(nom.count("/"), 1)
        services.traiter_arrivee(Import.objects.get())
        self.assertNotIn("..", Import.objects.get().originaux[0]["chemin"])

    def test_trop_gros(self):
        secret = self.secret()
        with override_settings(PARTITIONS_TAILLE_MAX_FICHIER=1024):
            # Refusé d'après la taille annoncée, sans lire le fichier.
            with mock.patch("django.core.handlers.wsgi.WSGIRequest._load_post_and_files") as lecture:
                reponse = self.envoyer(secret, b"%PDF-1.4" + b"0" * 2 * 1024 * 1024)
            lecture.assert_not_called()
            self.assertEqual(reponse.status_code, 413)
            # À peine trop gros : refusé par la réception ordinaire.
            self.assertEqual(self.envoyer(secret, b"%PDF-1.4" + b"0" * 5000).status_code, 413)
        self.assertFalse(Import.objects.exists())

    def test_nombre_et_taille_en_tout(self):
        secret = self.secret(1)
        self.assertEqual(self.envoyer(secret).status_code, 201)
        reponse = self.envoyer(secret, pdf_partie(1, graine=2))
        self.assertEqual(reponse.status_code, 409)
        self.assertIn("preparer_envoi", reponse.json()["message"])
        with mock.patch.object(envois, "TAILLE_MAX", 100):
            secret = self.secret(5)
        self.assertEqual(self.envoyer(secret, pdf_partie(1, graine=3)).status_code, 409)
        self.assertEqual(Import.objects.count(), 1)

    def test_un_echec_de_l_appli_rend_sa_place(self):
        secret = self.secret()
        with mock.patch.object(services, "recevoir", side_effect=OSError(28, "plein")), self.assertLogs("connecteur.envois", "ERROR"):
            reponse = self.envoyer(secret)
        self.assertEqual(reponse.status_code, 500)
        self.assertIn("détail n°", reponse.json()["message"])
        self.assertNotIn("plein", reponse.json()["message"])
        self.assertEqual(Envoi.objects.get().nombre_recus, 0)


class FermetureTests(BaseEnvois):
    def refuse_comme_inconnu(self, secret):
        """Refusé, avec exactement la réponse d'un secret inventé."""
        EssaiEnvoi.objects.all().delete()
        inconnu, vu = self.envoyer("inconnu"), self.envoyer(secret)
        self.assertEqual((vu.status_code, vu.content), (inconnu.status_code, inconnu.content))
        self.assertEqual(vu.status_code, 403)
        self.assertFalse(Import.objects.exists())

    def test_perimee(self):
        secret = self.secret()
        Envoi.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        self.refuse_comme_inconnu(secret)

    def test_connexion_de_claude_retiree(self):
        secret = self.secret()
        self.client.force_login(self.compte)
        self.client.post(reverse("connecteur:retirer", args=[JetonOAuth.objects.get().pk]))
        self.assertFalse(Envoi.objects.exists())
        self.refuse_comme_inconnu(secret)

    def test_connexion_de_claude_expiree(self):
        secret = self.secret()
        JetonOAuth.objects.update(rafraichissement_expire_le=timezone.now() - timedelta(seconds=1))
        self.refuse_comme_inconnu(secret)

    def test_compte_desactive(self):
        secret = self.secret()
        self.compte.is_active = False
        self.compte.save()
        self.refuse_comme_inconnu(secret)

    def test_bouton_fermer(self):
        secret = self.secret()
        adresse = reverse("connecteur:fermer_envoi", args=[Envoi.objects.get().pk])
        self.assertEqual(self.client.post(adresse).status_code, 302)  # personne n'est connecté : rien ne change
        self.assertEqual(self.envoyer(secret, jpeg(), "a.jpg").status_code, 201)
        Import.objects.all().delete()
        self.client.force_login(self.compte)
        page = self.client.get(reverse("connecteur:connexions"))
        self.assertContains(page, "Envois ouverts")
        self.assertContains(page, "1 sur 5")
        self.assertNotContains(page, secret)
        self.assertEqual(self.client.get(adresse).status_code, 405)
        page = self.client.post(adresse, follow=True)
        self.assertContains(page, "est fermée")
        self.assertNotContains(page, "Envois ouverts")
        self.assertTrue(Historique.objects.filter(action="fermer_envoi", utilisateur=self.compte).exists())
        self.refuse_comme_inconnu(secret)

    def test_fermee_pendant_que_le_fichier_arrive(self):
        secret = self.secret()
        vrai = envois.indications.a_garder

        def fermer(*arguments):
            Envoi.objects.update(ferme_le=timezone.now())
            return vrai(*arguments)

        with mock.patch.object(envois.indications, "a_garder", side_effect=fermer):
            self.assertEqual(self.envoyer(secret).status_code, 403)
        self.assertFalse(Import.objects.exists())


class SecuriteTests(BaseEnvois):
    def test_elle_ne_permet_que_de_deposer(self):
        secret = self.secret()
        entetes = {"HTTP_AUTHORIZATION": f"Bearer {secret}", **EN_HTTPS}
        for methode in ("get", "put", "delete", "head"):
            self.assertEqual(getattr(self.client, methode)(ADRESSE, **entetes).status_code, 405)
        # Ce secret n'est pas un jeton : ni pour Claude, ni pour une tablette, ni pour le site.
        self.assertEqual(self.rpc(secret, "tools/list").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/moi", **entetes).status_code, 401)
        self.assertEqual(self.client.get("/import/", **entetes).status_code, 302)

    def test_ni_session_ni_jeton_de_claude(self):
        self.secret()
        personne = Client()
        personne.force_login(self.compte)
        self.assertEqual(self.envoyer("", client=personne).status_code, 403)
        self.assertEqual(self.envoyer(self.jetons["access_token"]).status_code, 403)
        self.assertEqual(Client().post(ADRESSE, {}, **EN_HTTPS).status_code, 403)

    def test_le_secret_est_controle_avant_de_lire_le_fichier(self):
        with mock.patch("django.core.handlers.wsgi.WSGIRequest._load_post_and_files") as lecture:
            self.assertEqual(self.envoyer("inconnu").status_code, 403)
        lecture.assert_not_called()

    def test_un_envoi_refuse_est_lu_jusqu_au_bout_mais_sans_exces(self):
        """Sinon la connexion se ferme avant la réponse, et Claude voit une coupure au lieu du message."""
        corps = b"x" * 300_000

        def reste(secret):
            demande = RequestFactory().post(
                ADRESSE, corps, content_type="multipart/form-data; boundary=x", HTTP_AUTHORIZATION=f"Bearer {secret}", **EN_HTTPS
            )
            self.assertGreaterEqual(envois.recevoir(demande).status_code, 400)
            return len(demande.read())

        with mock.patch.object(envois, "MARGE_FORMULAIRE", 0), override_settings(PARTITIONS_TAILLE_MAX_FICHIER=1000):
            self.assertEqual(reste(self.secret()), 0)  # trop gros
        self.assertEqual(reste("faux"), 0)
        with mock.patch.object(envois, "A_VIDER_SANS_SECRET", 100_000):
            self.assertEqual(reste("faux"), 200_000)
        with mock.patch.object(envois, "DUREE_VIDAGE_S", -1):
            self.assertEqual(reste("faux"), 300_000)

    def test_un_envoi_au_goutte_a_goutte_ne_retient_pas_l_appli(self):
        """
        gunicorn attend tout le bloc demandé : sans rien pour l'interrompre, un octet de temps en temps garderait
        un fil de l'appli des heures, même sans secret. Les vraies classes de gunicorn lisent une vraie prise.
        """
        serveur, client = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(serveur.close)
        fini = threading.Event()

        def goutter():
            while not fini.wait(0.05):
                try:
                    client.send(b"x")
                except OSError:
                    return

        fil = threading.Thread(target=goutter, daemon=True)
        fil.start()
        self.addCleanup(fil.join, 5)
        self.addCleanup(fini.set)
        demande = RequestFactory().generic(
            "POST", ADRESSE, HTTP_AUTHORIZATION="Bearer faux", CONTENT_LENGTH="10000000",
            **{"wsgi.input": Body(LengthReader(SocketUnreader(serveur), 10_000_000)), "gunicorn.socket": serveur, **EN_HTTPS},
        )  # fmt: skip
        secours = threading.Timer(10, client.shutdown, [socket.SHUT_WR])  # l'essai se termine même si rien ne l'interrompt
        secours.start()
        self.addCleanup(secours.cancel)
        debut = time.monotonic()
        with mock.patch.object(envois, "DUREE_VIDAGE_S", 1):
            reponse = envois.recevoir(demande)
        self.assertLess(time.monotonic() - debut, 5)
        self.assertEqual(reponse.status_code, 403)
        serveur.sendall(b"HTTP/1.1 403 ")  # la réponse part encore : seule la lecture est fermée
        self.assertEqual(client.recv(20), b"HTTP/1.1 403 ")

    def test_https_obligatoire(self):
        secret = self.secret()
        fichier = SimpleUploadedFile("a.pdf", pdf_partie(1))
        with override_settings(MODE_DEVELOPPEMENT=False, SECURE_SSL_REDIRECT=False):
            reponse = Client().post(ADRESSE, {"fichier": fichier}, HTTP_AUTHORIZATION=f"Bearer {secret}")
        self.assertEqual(reponse.status_code, 403)
        self.assertIn("https", reponse.json()["message"])

    def test_essais_limites_par_adresse_reelle(self):
        secret = self.secret()
        attaquant = {"HTTP_X_REAL_IP": "203.0.113.9"}
        for _ in range(envois.ESSAIS_MAX):
            self.assertEqual(self.envoyer("faux", entetes=attaquant).status_code, 403)
        self.assertEqual(self.envoyer("faux", entetes=attaquant).status_code, 429)
        self.assertEqual(self.envoyer(secret, entetes=attaquant).status_code, 429)  # même avec le bon : il attend
        self.assertEqual(self.envoyer(secret, entetes={"HTTP_X_REAL_IP": "203.0.113.10"}).status_code, 201)
        EssaiEnvoi.objects.update(quand=timezone.now() - envois.FENETRE_ESSAIS - timedelta(seconds=1))
        self.assertEqual(self.envoyer("faux", entetes=attaquant).status_code, 403)

    def test_le_secret_n_est_jamais_journalise(self):
        import logging

        from config.journal import FiltreSecrets

        secret = self.secret()
        ligne = logging.LogRecord("x", logging.INFO, "", 0, "Demande : %s", (f"Authorization: Bearer {secret}",), None)
        FiltreSecrets().filter(ligne)
        self.assertNotIn(secret, ligne.getMessage())
        with self.assertLogs(level="DEBUG") as journaux:
            logging.getLogger("test").info("au moins une ligne")
            self.envoyer(secret)
            self.envoyer(secret + "x")
        self.assertNotIn(secret, "\n".join(journaux.output))
