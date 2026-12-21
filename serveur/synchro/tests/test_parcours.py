"""
Parcours complet d'une tablette contre le vrai serveur (architecture §6) :
appairage depuis la page web -> preuve d'identité -> GET /moi -> tirage paginé -> envoi d'une
annotation -> PDF avec reprise par Range -> miniature -> envoi d'un fichier (import) -> état des
imports -> révocation (401, rien n'est effacé côté serveur).
"""
import uuid

from django.test import TestCase, override_settings
from django.urls import reverse

from bibliotheque import appairage as regles
from bibliotheque import revisions
from bibliotheque.models import Annotation, Historique, Reglage, Tache
from bibliotheque.tests.outils import creer_oeuvre, creer_partie
from importation.models import Import
from synchro.models import Appareil

from .outils import AvecTablette, DossiersTemporaires, contenu, creer_compte, defi, pdf_contrat, ranger_pdf

ADRESSES = ["http://192.168.1.10:8050", "https://partitions.exemple.org/", "http://8.8.8.8:8050"]


@override_settings(PARTITIONS_ADRESSES=ADRESSES)
class ParcoursCompletTests(AvecTablette, DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto")
        self.fichier = ranger_pdf(self.bibliotheque, "Bibliothèque/Africa (Toto)/Africa - Trompette.pdf")
        self.partie = creer_partie(self.oeuvre, "Trompette", fichier=self.fichier, transposition="sib", pupitre="2")

    def test_parcours_complet(self):
        # 1. Sur le site : « Ajouter une tablette » affiche un code et le QR code.
        self.client.force_login(self.camille)
        page = self.client.post(reverse("synchro:ajouter_tablette"))
        self.assertEqual(page.status_code, 200)
        code_affiche = page.context["code"]
        self.assertRegex(code_affiche, r"^[0-9A-Z]{4}-[0-9A-Z]{4}$")
        self.assertContains(page, "<svg")
        self.client.logout()

        # 2. Sur la tablette : appairage avec le code tapé à la main (minuscules, espace au lieu du tiret).
        saisi = code_affiche.lower().replace("-", " ")
        reponse = self.client.post(
            reverse("api:appairage"),
            {"code": saisi, "nom": "Liseuse de Camille", "modele": "Boox Note Air", "version_app": "57"},
            content_type="application/json",
            REMOTE_ADDR="192.168.1.30",
        )
        self.assertEqual(reponse.status_code, 201, reponse.content)
        appairage = reponse.json()
        jeton = appairage["jeton"]
        self.assertGreaterEqual(len(jeton), 43)
        self.assertEqual(appairage["utilisateur"], {"uuid": str(self.camille.profil.uuid), "nom_affiche": self.camille.profil.nom_affiche})
        self.assertEqual(appairage["appareil"]["nom"], "Liseuse de Camille")
        self.assertEqual(appairage["appareil"]["perimetre"], "mes_parties")
        # Adresses normalisées, dans l'ordre ; l'adresse http publique est écartée (politique §6.6).
        self.assertEqual(appairage["adresses"], ["http://192.168.1.10:8050", "https://partitions.exemple.org"])
        self.assertEqual(appairage["epoque"], Reglage.lire(Reglage.EPOQUE))
        appareil = Appareil.objects.get(uuid=appairage["appareil"]["uuid"])
        self.assertEqual(appareil.jeton_empreinte, regles.empreinte(jeton), "Seul le SHA-256 du jeton est gardé.")
        self.assertEqual(appareil.modele, "Boox Note Air")
        self.assertTrue(Historique.objects.filter(action="appairer", objet_uuid=appareil.uuid).exists())
        # Le code ne sert qu'une fois.
        deuxieme = self.client.post(reverse("api:appairage"), {"code": saisi}, content_type="application/json")
        self.assertEqual(deuxieme.status_code, 422)
        self.assertEqual(deuxieme.json()["erreur"], "code_expire")

        # 3. Preuve d'identité avant d'envoyer le jeton en http.
        mon_defi = defi()
        preuve = self.client.post(
            reverse("api:identite"), {"appareil": str(appareil.uuid), "defi": mon_defi}, content_type="application/json"
        )
        self.assertEqual(preuve.status_code, 200)
        self.assertTrue(regles.preuve_concorde(preuve.json()["preuve"], regles.empreinte(jeton), mon_defi))

        # 4. GET /moi.
        moi = self.api("GET", "moi", jeton)
        self.assertEqual(moi.status_code, 200)
        self.assertEqual(moi["Cache-Control"], "no-store")
        serveur = moi.json()["serveur"]
        self.assertEqual(serveur["revision"], revisions.valeur_actuelle())
        self.assertEqual(serveur["epoque"], appairage["epoque"])
        self.assertEqual(serveur["version_app_minimale"], 0)
        self.assertEqual(moi.json()["appareil"]["uuid"], str(appareil.uuid))

        # 5. Tirage paginé jusqu'au bout (petites pages) : la partie, son œuvre et le profil arrivent.
        depuis, pages, vus = 0, 0, {}
        while True:
            page_tiree = self.api("GET", "synchro", jeton, requete=f"depuis={depuis}&limite=7").json()
            pages += 1
            self.assertFalse(page_tiree["reinitialiser"])
            self.assertLessEqual(len(page_tiree["objets"]), 7)
            for objet in page_tiree["objets"]:
                vus[objet["uuid"]] = objet
            self.assertGreaterEqual(page_tiree["revision"], depuis, "Le curseur n'avance jamais à reculons.")
            depuis = page_tiree["revision"]
            if not page_tiree["encore"]:
                break
        self.assertGreater(pages, 2)
        self.assertEqual(depuis, revisions.valeur_actuelle())
        self.assertEqual(vus[str(self.partie.uuid)]["donnees"]["fichier"]["sha256"], self.fichier.sha256)
        self.assertIn(str(self.oeuvre.uuid), vus)
        self.assertIn(str(self.camille.profil.uuid), vus)
        appareil.refresh_from_db()
        self.assertEqual(appareil.revision_vue, depuis)

        # 6. Envoi d'une annotation créée hors ligne.
        annotation = str(uuid.uuid4())
        envoi = self.api(
            "POST",
            "synchro",
            jeton,
            donnees={
                "horloge_envoi": "2026-12-22T09:02:11Z",
                "changements": [
                    {
                        "type": "annotation", "uuid": annotation, "id_changement": str(uuid.uuid4()), "supprime": False,
                        "base_revision": None, "modifie_le": "2026-12-22T09:00:00Z", "age_ms": 120000,
                        "donnees": {
                            "utilisateur": str(self.camille.profil.uuid), "partie": str(self.partie.uuid), "page": 0,
                            "type": "trait", "cree_le_client": "2026-12-22T09:00:00Z",
                            "donnees": {"points": [[0.1, 0.1, 1.0], [0.2, 0.2, 1.0]], "couleur": "#000000", "epaisseur": 0.003, "opacite": 1.0},
                        },
                    }
                ],
            },
        )
        self.assertEqual(envoi.status_code, 200, envoi.content)
        resultat = envoi.json()["resultats"][0]
        self.assertEqual(resultat["statut"], "applique")
        self.assertEqual(resultat["objet"]["uuid"], annotation)
        self.assertTrue(Annotation.objets_actifs.filter(uuid=annotation, utilisateur=self.camille).exists())
        appareil.refresh_from_db()
        self.assertNotEqual(appareil.decalage_horloge_s, 0, "L'écart d'horloge de la tablette est mesuré (§6.4.4).")

        # 7. Le PDF, téléchargé en deux fois (coupure puis reprise par Range et If-Range).
        octets = pdf_contrat()
        sha = self.fichier.sha256
        debut = self.api("GET", "fichier", jeton, args=[sha], HTTP_RANGE="bytes=0-999")
        self.assertEqual(debut.status_code, 206)
        self.assertEqual(debut["Content-Range"], f"bytes 0-999/{len(octets)}")
        partiel = contenu(debut)
        suite = self.api("GET", "fichier", jeton, args=[sha], HTTP_RANGE=f"bytes={len(partiel)}-", HTTP_IF_RANGE=f'"{sha}"')
        self.assertEqual(suite.status_code, 206)
        self.assertEqual(partiel + contenu(suite), octets)
        self.assertEqual(suite["ETag"], f'"{sha}"')
        self.assertEqual(suite["Accept-Ranges"], "bytes")

        # 8. Une miniature de la première page.
        image = self.api("GET", "miniature", jeton, args=[sha, 0], requete="largeur=200")
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image["Content-Type"], "image/jpeg")
        self.assertEqual(contenu(image)[:3], b"\xff\xd8\xff")

        # 9. Une partition reçue sur la tablette part au NAS (un fichier par requête), sans doublon au renvoi.
        uuid_import, uuid_partie = str(uuid.uuid4()), str(uuid.uuid4())
        from django.core.files.uploadedfile import SimpleUploadedFile

        def envoyer():
            return self.client.post(
                reverse("api:imports"),
                {
                    "fichier": SimpleUploadedFile("scan.pdf", pdf_contrat("partie-essai.pdf"), "application/pdf"),
                    "uuid": uuid_import, "uuid_partie": uuid_partie, "nom": "Scan du 21 décembre.pdf",
                },
                HTTP_AUTHORIZATION=f"Bearer {jeton}",
            )

        recu = envoyer()
        self.assertEqual(recu.status_code, 201, recu.content)
        self.assertEqual(recu.json(), {"import": {"uuid": uuid_import, "etat": "recu", "nom": "Scan du 21 décembre.pdf"}})
        imp = Import.objects.get(uuid=uuid_import)
        self.assertEqual((imp.source, imp.utilisateur, str(imp.uuid_partie)), ("appli", self.camille, uuid_partie))
        self.assertEqual(Tache.objects.filter(type="recevoir_arrivee").count(), 1)
        rejoue = envoyer()
        self.assertEqual(rejoue.status_code, 200)
        self.assertEqual(rejoue.json()["import"]["uuid"], uuid_import)
        self.assertEqual(Import.objects.count(), 1, "Un envoi rejoué ne crée pas de doublon.")
        etats = self.api("GET", "imports", jeton, requete=f"uuids={uuid_import},{uuid.uuid4()},pas-un-uuid")
        self.assertEqual(
            etats.json(),
            {"imports": [{"uuid": uuid_import, "etat": "recu", "oeuvres": [], "parties": [], "doublon_parties": []}]},
        )

        # 10. Révocation depuis le site : la tablette reçoit 401 « jeton_invalide » partout.
        self.client.force_login(self.camille)
        revocation = self.client.post(reverse("synchro:revoquer", args=[appareil.uuid]))
        self.assertRedirects(revocation, reverse("synchro:tablettes"))
        self.client.logout()
        for nom, args in (("moi", ()), ("synchro", ()), ("fichier", (sha,)), ("imports", ()), ("journal", ())):
            with self.subTest(nom=nom):
                methode = "POST" if nom == "journal" else "GET"
                refus = self.api(methode, nom, jeton, args=args)
                self.assertEqual(refus.status_code, 401)
                self.assertEqual(refus.json()["erreur"], "jeton_invalide")
                self.assertEqual(refus["WWW-Authenticate"], 'Bearer realm="partitions"')
        inconnu = self.client.post(
            reverse("api:identite"), {"appareil": str(appareil.uuid), "defi": defi()}, content_type="application/json"
        )
        self.assertEqual(inconnu.status_code, 404, "Une tablette révoquée n'a plus de preuve d'identité.")
        # Rien n'a été effacé : l'annotation envoyée et l'import restent.
        self.assertTrue(Annotation.objets_actifs.filter(uuid=annotation).exists())
        self.assertTrue(Import.objects.filter(uuid=uuid_import).exists())
        self.assertTrue(Historique.objects.filter(action="revoquer", objet_uuid=appareil.uuid).exists())

        # 11. On la ré-appaire avec un nouveau code : nouvel appareil, nouveau jeton, l'ancien reste refusé.
        nouveau_jeton, _donnees = self.appairer(self.camille, nom="Liseuse de Camille")
        self.assertEqual(self.api("GET", "moi", nouveau_jeton).status_code, 200)
        self.assertEqual(self.api("GET", "moi", jeton).status_code, 401)
