"""
Bornes et garde-fous de l'API v1 (architecture §6.1, §6.7, §12.3) : jeton (401), tailles (413),
version de l'appli (426), CSRF exempté seulement sous /api/v1, réponses JSON (404, 405, 500, 503),
no-store, vu_le toutes les 5 minutes, journal de la tablette borné, PATCH /moi vérifié.
"""
import json
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bibliotheque import echanges
from bibliotheque.models import Historique, Reglage
from synchro import services, vues_api
from synchro.models import Appareil, JournalAppareil

from .outils import AvecTablette, DossiersTemporaires, creer_compte, entete_jeton


def erreur(reponse):
    """Le code d'erreur de la liste fermée (ou None pour une réponse sans code)."""
    return reponse.json().get("erreur")


class JetonTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.jeton, self.donnees = self.appairer(self.camille)
        self.appareil = Appareil.objects.get(uuid=self.donnees["appareil"]["uuid"])

    def verifier_401(self, reponse):
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(erreur(reponse), "jeton_invalide")
        self.assertEqual(reponse["WWW-Authenticate"], 'Bearer realm="partitions"')
        self.assertEqual(reponse["Cache-Control"], "no-store")

    def test_jeton_absent_mal_ecrit_ou_faux(self):
        adresse = reverse("api:moi")
        for entetes in (
            {},
            {"HTTP_AUTHORIZATION": self.jeton},
            {"HTTP_AUTHORIZATION": f"Basic {self.jeton}"},
            {"HTTP_AUTHORIZATION": "Bearer "},
            {"HTTP_AUTHORIZATION": "Bearer faux"},
            {"HTTP_AUTHORIZATION": "Bearer " + "x" * 5000},
            {"HTTP_AUTHORIZATION": "Bearer jéton"},
        ):
            with self.subTest(entetes=str(entetes)[:60]):
                self.verifier_401(self.client.get(adresse, **entetes))

    def test_le_schema_bearer_ignore_la_casse(self):
        self.assertEqual(self.client.get(reverse("api:moi"), HTTP_AUTHORIZATION=f"bearer {self.jeton}").status_code, 200)

    def test_jeton_revoque_ou_compte_desactive(self):
        services.revoquer(self.appareil, par=self.camille)
        self.verifier_401(self.api("GET", "moi", self.jeton))
        Appareil.objects.filter(pk=self.appareil.pk).update(actif=True)
        self.assertEqual(self.api("GET", "moi", self.jeton).status_code, 200)
        self.camille.is_active = False
        self.camille.save()
        self.verifier_401(self.api("GET", "moi", self.jeton))

    def test_la_session_web_ne_remplace_pas_le_jeton(self):
        self.client.force_login(self.camille)
        self.verifier_401(self.client.get(reverse("api:moi")))
        self.verifier_401(self.client.get(reverse("api:synchro")))

    def test_chaque_route_exige_le_jeton(self):
        for nom, args in (
            ("moi", ()),
            ("synchro", ()),
            ("fichier", ("0" * 64,)),
            ("miniature", ("0" * 64, 1)),
            ("imports", ()),
            ("application", ()),
            ("application_apk", ()),
            ("journal", ()),
        ):
            with self.subTest(nom=nom):
                methode = "POST" if nom == "journal" else "GET"
                self.verifier_401(self.api(methode, nom, args=args))

    def test_vu_le_au_plus_toutes_les_cinq_minutes(self):
        ancien = timezone.now() - timedelta(minutes=3)
        Appareil.objects.filter(pk=self.appareil.pk).update(vu_le=ancien)
        self.api("GET", "moi", self.jeton)
        self.appareil.refresh_from_db()
        self.assertEqual(self.appareil.vu_le, ancien, "Moins de 5 minutes : vu_le n'est pas réécrit.")
        Appareil.objects.filter(pk=self.appareil.pk).update(vu_le=timezone.now() - timedelta(minutes=6))
        self.api("GET", "moi", self.jeton)
        self.appareil.refresh_from_db()
        self.assertLess(timezone.now() - self.appareil.vu_le, timedelta(seconds=5))

    def test_l_entete_x_version_app_met_a_jour_la_version(self):
        self.api("GET", "moi", self.jeton, HTTP_X_VERSION_APP=" 58 ")
        self.appareil.refresh_from_db()
        self.assertEqual(self.appareil.version_app, "58")


class VersionMinimaleTests(AvecTablette, DossiersTemporaires, TestCase):
    """§6.7 : sous version_app_minimale, synchro et envois refusés (426), le reste permis."""

    def setUp(self):
        super().setUp()
        self.jeton, _donnees = self.appairer(creer_compte("camille"), version_app="57")
        Reglage.ecrire(Reglage.VERSION_APP_MINIMALE, 60)

    def test_426_sur_la_synchro_et_les_imports(self):
        for methode, nom, donnees in (
            ("GET", "synchro", None),
            ("POST", "synchro", {"changements": []}),
            ("GET", "imports", None),
        ):
            with self.subTest(methode=methode, nom=nom):
                reponse = self.api(methode, nom, self.jeton, donnees=donnees)
                self.assertEqual(reponse.status_code, 426)
                self.assertEqual(erreur(reponse), "version_trop_ancienne")
        envoi = self.client.post(
            reverse("api:imports"), {"fichier": SimpleUploadedFile("a.pdf", b"%PDF-1.4")}, **entete_jeton(self.jeton)
        )
        self.assertEqual(envoi.status_code, 426)

    def test_moi_application_et_journal_restent_permis(self):
        moi = self.api("GET", "moi", self.jeton)
        self.assertEqual(moi.status_code, 200)
        self.assertEqual(moi.json()["serveur"]["version_app_minimale"], 60)
        self.assertIn(self.api("GET", "application", self.jeton).status_code, (200, 404))
        self.assertEqual(self.api("POST", "journal", self.jeton, donnees={"evenements": []}).status_code, 200)

    def test_la_mise_a_jour_debloque(self):
        self.assertEqual(self.api("GET", "synchro", self.jeton, HTTP_X_VERSION_APP="60").status_code, 200)

    def test_version_illisible_ou_reglage_a_zero(self):
        self.assertEqual(self.api("GET", "synchro", self.jeton, HTTP_X_VERSION_APP="1.2.3").status_code, 200)
        Reglage.ecrire(Reglage.VERSION_APP_MINIMALE, 0)
        self.assertEqual(self.api("GET", "synchro", self.jeton, HTTP_X_VERSION_APP="1").status_code, 200)


class TaillesTests(AvecTablette, DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.jeton, _donnees = self.appairer(creer_compte("camille"))

    def test_envoi_de_synchro_au_dela_d_un_mega(self):
        corps = json.dumps({"changements": [], "bourrage": "x" * echanges.TAILLE_MAX_ENVOI})
        reponse = self.api("POST", "synchro", self.jeton, donnees=corps)
        self.assertEqual(reponse.status_code, 413)
        self.assertEqual(erreur(reponse), "requete_trop_grosse")

    def test_plus_de_deux_cents_changements(self):
        changements = [{"type": "annotation", "uuid": f"00000000-0000-4000-8000-{numero:012d}"} for numero in range(201)]
        reponse = self.api("POST", "synchro", self.jeton, donnees={"changements": changements})
        self.assertEqual((reponse.status_code, erreur(reponse)), (413, "requete_trop_grosse"))

    def test_envoi_mal_forme(self):
        for corps in ("pas du json", "[]", json.dumps({"changements": "non"}), json.dumps({})):
            with self.subTest(corps=corps):
                reponse = self.api("POST", "synchro", self.jeton, donnees=corps)
                self.assertEqual(reponse.status_code, 400)
                self.assertIsNone(erreur(reponse))
                self.assertTrue(reponse.json()["message"])

    def test_marque_de_restitution(self):
        """« restitution »: true (§6.4) : l'annotation d'un autre compte, inconnue du NAS, est rendue ; sans la marque, refusée."""
        from bibliotheque.models import Annotation
        from bibliotheque.tests.outils import creer_fichier, creer_oeuvre, creer_partie

        autre = creer_compte("sacha", partage_avec=[Appareil.objects.get().utilisateur])
        partie = creer_partie(creer_oeuvre("Africa"), "Trompette", fichier=creer_fichier())

        def changement(numero):
            return {
                "type": "annotation", "uuid": f"00000000-0000-4000-8000-{numero:012d}", "id_changement": f"10000000-0000-4000-8000-{numero:012d}",
                "supprime": False, "base_revision": None, "modifie_le": None, "age_ms": None,
                "donnees": {"utilisateur": str(autre.profil.uuid), "partie": str(partie.uuid), "page": 0, "type": "texte",
                            "donnees": {"texte": "rit."}},
            }

        for corps, statut in (({"changements": [changement(1)]}, "refuse"),
                              ({"changements": [changement(2)], "restitution": "oui"}, "refuse"),
                              ({"changements": [changement(3)], "restitution": True}, "applique")):
            with self.subTest(corps=corps):
                reponse = self.api("POST", "synchro", self.jeton, donnees=corps)
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(reponse.json()["resultats"][0]["statut"], statut, reponse.json())
        self.assertEqual(list(Annotation.objects.values_list("utilisateur", flat=True)), [autre.pk])

    def test_parametres_du_tirage(self):
        for requete in ("depuis=-1", "depuis=abc", "limite=1.5", "limite=" + "9" * 30):
            with self.subTest(requete=requete):
                self.assertEqual(self.api("GET", "synchro", self.jeton, requete=requete).status_code, 400)
        self.assertEqual(self.api("GET", "synchro", self.jeton, requete="depuis=&limite=").status_code, 200)

    @override_settings(PARTITIONS_TAILLE_MAX_FICHIER=1000)
    def test_import_trop_gros(self):
        # Refusé par l'importation (taille réelle au-dessus de la limite).
        reponse = self.client.post(
            reverse("api:imports"),
            {"fichier": SimpleUploadedFile("gros.pdf", b"%PDF-1.4\n" + b"0" * 5000)},
            **entete_jeton(self.jeton),
        )
        self.assertEqual((reponse.status_code, erreur(reponse)), (413, "fichier_trop_gros"))
        # Refusé avant lecture, sur la taille annoncée.
        annonce = self.client.post(
            reverse("api:imports"), {"fichier": SimpleUploadedFile("a.pdf", b"%PDF")},
            CONTENT_LENGTH=str(5 * 1024 * 1024), **entete_jeton(self.jeton),
        )
        self.assertEqual((annonce.status_code, erreur(annonce)), (413, "fichier_trop_gros"))

    def test_import_sans_fichier_ou_uuid_invalide(self):
        sans = self.client.post(reverse("api:imports"), {"nom": "x"}, **entete_jeton(self.jeton))
        self.assertEqual(sans.status_code, 400)
        mauvais = self.client.post(
            reverse("api:imports"), {"fichier": SimpleUploadedFile("a.pdf", b"%PDF-1.4"), "uuid": "pas-un-uuid"},
            **entete_jeton(self.jeton),
        )
        self.assertEqual(mauvais.status_code, 400)

    def test_trop_d_uuids_demandes(self):
        uuids = ",".join(f"00000000-0000-4000-8000-{numero:012d}" for numero in range(201))
        reponse = self.api("GET", "imports", self.jeton, requete=f"uuids={uuids}")
        self.assertEqual((reponse.status_code, erreur(reponse)), (413, "requete_trop_grosse"))
        vide = self.api("GET", "imports", self.jeton, requete="uuids=n'importe,quoi")
        self.assertEqual(vide.json(), {"imports": []})

    def test_appairage_au_corps_enorme(self):
        reponse = self.client.post(
            reverse("api:appairage"), json.dumps({"code": "x", "nom": "y" * 20000}), content_type="application/json"
        )
        self.assertEqual((reponse.status_code, erreur(reponse)), (413, "requete_trop_grosse"))


class JournalTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.jeton, donnees = self.appairer(creer_compte("camille"))
        self.appareil = Appareil.objects.get(uuid=donnees["appareil"]["uuid"])

    def envoyer(self, evenements):
        return self.api("POST", "journal", self.jeton, donnees={"evenements": evenements})

    def test_evenements_enregistres_et_bornes(self):
        reponse = self.envoyer(
            [
                {"quand": "2026-12-20T10:00:00+01:00", "niveau": "ERREUR", "message": "m" * 3000, "details": {"a": 1}},
                {"quand": "pas une date", "niveau": "bavard", "message": "ok", "details": {"gros": "x" * 10000}},
                {"quand": "0001-01-01T00:00:00+01:00", "message": "date hors calendrier"},
                {"message": 12},
                "pas un objet",
            ]
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json(), {"enregistres": 3, "ignores": 2})
        premier, second, troisieme = JournalAppareil.objects.filter(appareil=self.appareil).order_by("id")
        self.assertEqual(premier.niveau, "erreur")
        self.assertEqual(len(premier.message), 2000)
        self.assertEqual(premier.quand.isoformat(), "2026-12-20T09:00:00+00:00")
        self.assertEqual(second.niveau, "info")
        self.assertTrue(second.details["tronque"])
        self.assertLessEqual(len(json.dumps(second.details).encode()), 8 * 1024)
        self.assertLess(timezone.now() - troisieme.quand, timedelta(seconds=5))

    def test_plus_de_cinq_cents_evenements(self):
        reponse = self.envoyer([{"message": "x"}] * 501)
        self.assertEqual((reponse.status_code, erreur(reponse)), (413, "requete_trop_grosse"))
        self.assertFalse(JournalAppareil.objects.exists())

    def test_plafond_par_jour(self):
        with mock.patch.object(vues_api, "EVENEMENTS_PAR_JOUR", 4):
            self.assertEqual(self.envoyer([{"message": "a"}] * 3).json(), {"enregistres": 3, "ignores": 0})
            self.assertEqual(self.envoyer([{"message": "b"}] * 3).json(), {"enregistres": 1, "ignores": 2})
        self.assertEqual(JournalAppareil.objects.count(), 4)

    def test_corps_mal_forme(self):
        self.assertEqual(self.api("POST", "journal", self.jeton, donnees={"evenements": "x"}).status_code, 400)
        self.assertEqual(self.api("POST", "journal", self.jeton, donnees="{").status_code, 400)


class MoiTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.jeton, donnees = self.appairer(self.camille)
        self.appareil = Appareil.objects.get(uuid=donnees["appareil"]["uuid"])

    def test_modifier_et_tracer(self):
        reponse = self.api(
            "PATCH", "moi", self.jeton,
            donnees={"nom": "Tablette du pupitre", "perimetre": "tout", "inclure_autre_compte": True,
                     "etat": {"parties": 12}, "inconnu": 1},
        )
        self.assertEqual(reponse.status_code, 200, reponse.content)
        self.assertEqual(reponse.json()["appareil"]["nom"], "Tablette du pupitre")
        self.appareil.refresh_from_db()
        self.assertEqual((self.appareil.perimetre, self.appareil.inclure_autre_compte), ("tout", True))
        self.assertEqual(self.appareil.etat, {"parties": 12})
        self.assertIsNotNone(self.appareil.derniere_synchro_reussie)
        trace = Historique.objects.get(action="modifier")
        self.assertEqual(trace.via, "tablette")
        self.assertEqual(trace.details["nom"]["apres"], "Tablette du pupitre")

    def test_rien_n_est_ecrit_si_un_champ_est_faux(self):
        for donnees in (
            {"nom": "Bon nom", "perimetre": "nulle_part"},
            {"nom": "Bon nom", "inclure_autre_compte": "oui"},
            {"nom": "   "},
            {"nom": "Bon nom", "version_app": 3},
            {"nom": "Bon nom", "etat": [1]},
            {"nom": "Bon nom", "etat": {"x": "y" * (65 * 1024)}},
        ):
            with self.subTest(donnees=str(donnees)[:80]):
                reponse = self.api("PATCH", "moi", self.jeton, donnees=donnees)
                self.assertIn(reponse.status_code, (400, 413))
                self.appareil.refresh_from_db()
                self.assertEqual(self.appareil.nom, "Tablette d'essai")

    def test_etat_du_serveur(self):
        serveur = self.api("GET", "moi", self.jeton).json()["serveur"]
        self.assertEqual(
            set(serveur), {"version", "revision", "seuil", "epoque", "revision_restauration", "version_app_minimale"}
        )
        self.assertEqual(serveur["epoque"], Reglage.lire(Reglage.EPOQUE))
        # Compteur de la dernière sauvegarde restaurée (§6.5), publié avec l'époque : 0 sans restauration.
        self.assertEqual(serveur["revision_restauration"], 0)
        Reglage.ecrire(Reglage.REVISION_RESTAURATION, 236)
        self.assertEqual(self.api("GET", "moi", self.jeton).json()["serveur"]["revision_restauration"], 236)


class EnveloppeTests(AvecTablette, TestCase):
    def setUp(self):
        super().setUp()
        self.jeton, _donnees = self.appairer(creer_compte("camille"))

    def test_methode_non_permise(self):
        reponse = self.client.delete(reverse("api:moi"), **entete_jeton(self.jeton))
        self.assertEqual(reponse.status_code, 405)
        self.assertEqual(reponse["Allow"], "GET, HEAD, PATCH")
        self.assertEqual(reponse["Content-Type"], "application/json")
        self.assertEqual(self.client.get(reverse("api:appairage")).status_code, 405)

    def test_adresse_inconnue_en_json(self):
        reponse = self.client.get("/api/v1/n-existe-pas", **entete_jeton(self.jeton))
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse["Content-Type"], "application/json")
        self.assertIn("message", reponse.json())

    def test_erreur_imprevue_en_json(self):
        with mock.patch.object(vues_api, "_moi", side_effect=RuntimeError("panne")):
            reponse = self.api("GET", "moi", self.jeton)
        self.assertEqual(reponse.status_code, 500)
        self.assertRegex(reponse.json()["detail"], r"^[0-9A-F]{4}$")
        self.assertNotIn("panne", reponse.json()["message"], "La cause reste dans le journal du conteneur.")

    def test_base_occupee(self):
        with mock.patch.object(vues_api, "_moi", side_effect=OperationalError("database is locked")):
            reponse = self.api("GET", "moi", self.jeton)
        self.assertEqual((reponse.status_code, erreur(reponse)), (503, "serveur_occupe"))
        self.assertEqual(reponse["Retry-After"], "5")

    def test_no_store_et_json_lisible(self):
        reponse = self.api("GET", "moi", self.jeton)
        self.assertEqual(reponse["Cache-Control"], "no-store")
        self.assertIn("Tablette d", reponse.content.decode("utf-8"))

    def test_head(self):
        reponse = self.client.head(reverse("api:moi"), **entete_jeton(self.jeton))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.content, b"")


class CsrfTests(AvecTablette, TestCase):
    """Seule l'API (jeton, pas de cookie) est exemptée de CSRF : les pages web restent protégées."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.navigateur = Client(enforce_csrf_checks=True)

    def test_api_sans_jeton_csrf(self):
        code, _objet = services.creer_code(self.camille)
        reponse = self.navigateur.post(reverse("api:appairage"), {"code": code}, content_type="application/json")
        self.assertEqual(reponse.status_code, 201)
        jeton = reponse.json()["jeton"]
        envoi = self.navigateur.post(
            reverse("api:synchro"), {"changements": []}, content_type="application/json", **entete_jeton(jeton)
        )
        self.assertEqual(envoi.status_code, 200)

    def test_pages_web_protegees(self):
        self.navigateur.force_login(self.camille)
        self.assertEqual(self.navigateur.post(reverse("synchro:ajouter_tablette")).status_code, 403)
        jeton, donnees = self.appairer(self.camille)
        uuid = donnees["appareil"]["uuid"]
        self.assertEqual(self.navigateur.post(reverse("synchro:revoquer", args=[uuid])).status_code, 403)
        self.assertEqual(self.navigateur.post(reverse("synchro:renommer", args=[uuid]), {"nom": "x"}).status_code, 403)
        self.assertEqual(self.api("GET", "moi", jeton).status_code, 200, "La tablette n'a pas été révoquée.")


class JournalDuConteneurTests(AvecTablette, TestCase):
    """Ni jeton, ni en-tête Authorization, ni code d'appairage dans le journal du conteneur."""

    def test_aucun_secret_dans_le_journal(self):
        import logging

        for nom in ("partitions.api", "partitions.appairage", "partitions.fichiers"):
            logging.getLogger(nom).setLevel(logging.DEBUG)
        camille = creer_compte("camille")
        code, _objet = services.creer_code(camille)
        faux = "ZZZZ-ZZZZ"
        proxy = {"REMOTE_ADDR": "172.17.0.1", "HTTP_X_REAL_IP": "203.0.113.7", "HTTP_X_FORWARDED_PROTO": "https"}
        with self.assertLogs("partitions", level="DEBUG") as captures:
            self.client.post(reverse("api:appairage"), {"code": faux}, content_type="application/json")
            reponse = self.client.post(reverse("api:appairage"), {"code": code}, content_type="application/json")
            jeton = reponse.json()["jeton"]
            self.client.get(reverse("api:moi"), HTTP_AUTHORIZATION=f"Bearer {jeton}x")
            with mock.patch.object(vues_api, "_moi", side_effect=RuntimeError("panne")):
                self.client.get(reverse("api:moi"), HTTP_AUTHORIZATION=f"Bearer {jeton}")
            self.client.post(reverse("api:appairage"), {"code": code}, content_type="application/json")
            with override_settings(PARTITIONS_ADRESSES=["https://partitions.exemple.fr"]):
                distant = services.creer_codes(camille).distant
            for corps, entetes in (({"code": distant}, {}), ({"code": "Y" * 16}, proxy), ({"code": distant}, proxy), ({"code": distant}, proxy)):
                derniere = self.client.post(reverse("api:appairage"), corps, content_type="application/json", **entetes)
            self.assertEqual(derniere.json()["erreur"], "code_expire", "Le code à distance a servi, puis a été refusé.")
        texte = "\n".join(captures.output)
        for secret in (jeton, code, faux, "ZZZZZZZZ", "Bearer", distant, "Y" * 16):
            self.assertNotIn(secret, texte)
