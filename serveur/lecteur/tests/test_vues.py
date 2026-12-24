"""
Pages et API JSON du lecteur web (architecture §8.2, §8.4).

- pages : session obligatoire (redirection vers la connexion), configuration du lecteur ;
- GET /lecteur/api/annotations : mes annotations et celles de qui partage avec moi, au format §6.2 ;
- POST /lecteur/api/synchro : même corps et même réponse que POST /api/v1/synchro (§6.4), par
  appliquer_changements(via="web", appareil=None) ; 401, 403 CSRF, 413, 400, 503 ;
- miniatures, symboles et police des annotations ;
- sélecteur des autres parties (CDC L10) et partitions reçues lisibles dans une setlist
  (/fichiers/imports/<uuid>.pdf) ;
- aspect : la police du site préchargée, les couleurs de la charte.
"""
import json
import re
import shutil
import uuid
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import OperationalError
from django.test import Client, TestCase

from bibliotheque import droits, echanges
from bibliotheque.models import Annotation, ChoixPartie, Ensemble, Fichier, Historique, Lecture, Partie, Setlist
from bibliotheque.tests.outils import (
    MOT_DE_PASSE,
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
)
from importation.models import Import
from lecteur import views
from web import ecritures


def config_de(reponse):
    """La configuration du lecteur, écrite dans la page par json_script."""
    texte = reponse.content.decode()
    debut = texte.index('<script id="config-lecteur" type="application/json">') + len(
        '<script id="config-lecteur" type="application/json">'
    )
    return json.loads(texte[debut : texte.index("</script>", debut)])


def changement_annotation(profil, partie, **autres):
    changement = {
        "type": "annotation",
        "uuid": str(uuid.uuid4()),
        "id_changement": str(uuid.uuid4()),
        "supprime": False,
        "base_revision": None,
        "modifie_le": "2026-12-21T20:15:03Z",
        "donnees": {
            "utilisateur": str(profil.uuid),
            "partie": str(partie.uuid),
            "page": 0,
            "type": "trait",
            "donnees": {"points": [[0.1, 0.2, 1.0], [0.3, 0.2, 0.8]], "couleur": "#C62828", "epaisseur": 0.003, "opacite": 1.0},
            "cree_le_client": "2026-12-21T20:15:03Z",
        },
    }
    changement.update(autres)
    return changement


class PagesTests(TestCase):
    def setUp(self):
        self.compte = creer_compte()
        # Les annotations d'un autre compte ne se voient que s'il partage avec moi (§4.7).
        self.autre = creer_compte(partage_avec=[self.compte])
        self.a_part = creer_compte()
        self.oeuvre = creer_oeuvre("Marche d'essai")
        self.partie = creer_partie(self.oeuvre, "Clarinette", pupitre="1")
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)

    def test_sans_session_redirection_vers_la_connexion(self):
        reponse = Client().get(f"/lecteur/parties/{self.partie.uuid}/")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/comptes/connexion/?next=", reponse["Location"])

    def test_page_partie(self):
        reponse = self.client.get(f"/lecteur/parties/{self.partie.uuid}/")
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "lecteur/lecteur.mjs")
        self.assertContains(reponse, 'name="csrf-token"')
        config = config_de(reponse)
        self.assertEqual(config["mode"], "partie")
        self.assertEqual(config["moi"]["uuid"], str(self.compte.profil.uuid))
        self.assertEqual(set(config["comptes"]), {str(self.compte.profil.uuid), str(self.autre.profil.uuid)})
        partie = config["partie"]
        self.assertEqual(partie["uuid"], str(self.partie.uuid))
        self.assertEqual(partie["sha256"], self.partie.fichier.sha256)
        self.assertEqual(partie["libelle"], self.partie.libelle_affiche)
        self.assertTrue(partie["disponible"])
        # Position de lecture : uuid déterministe, pas encore créée.
        self.assertEqual(config["lecture"]["uuid"], str(Lecture.uuid_pour(self.compte, self.partie)))
        self.assertFalse(config["lecture"]["existe"])
        self.assertEqual(config["adresses"]["synchro"], "/lecteur/api/synchro")
        self.assertIn("__SHA__", config["adresses"]["fichier"])
        self.assertTrue(config["pdfjs"]["module"].endswith("lecteur/vendor/pdfjs/pdf.min.mjs"))
        self.assertEqual(config["erreurs"]["session_expiree"]["action"], "Reconnectez-vous.")

    def test_fermer_ramene_a_la_formation_d_origine(self):
        formation = creer_ensemble("Harmonie de démonstration")
        adresse = f"/lecteur/parties/{self.partie.uuid}/"
        config = config_de(self.client.get(adresse))
        self.assertEqual(config["retour"], f"/oeuvres/{self.oeuvre.uuid}/")
        self.assertEqual(config["adresses"]["partie"], "/lecteur/parties/__UUID__/")
        reponse = self.client.get(adresse, {"formation": str(formation.uuid)})
        config = config_de(reponse)
        retour = f"/formations/{formation.uuid}/#morceau-{self.oeuvre.uuid}"
        self.assertEqual(config["retour"], retour)
        self.assertContains(reponse, f'href="{retour}"')
        # « Autres parties » ouvre une autre partie du morceau sans perdre ce retour.
        self.assertEqual(config["adresses"]["partie"], f"/lecteur/parties/__UUID__/?formation={formation.uuid}")

    def test_un_retour_invente_est_ignore(self):
        """Seule une formation que ce compte voit sert de retour : jamais une adresse reçue."""
        cachee, jetee = creer_ensemble("Big band du jeudi"), creer_ensemble("Ancien groupe")
        jetee.supprime = True
        jetee.save()
        lecteur = creer_compte(administrateur=False)
        droits.ouvrir_formation(lecteur, jetee, relever=False)
        ouverte = creer_ensemble("Harmonie de démonstration")  # celle qui lui montre le morceau
        ecritures.mettre_au_repertoire(ouverte, self.oeuvre, "actuel", par=self.compte)
        droits.ouvrir_formation(lecteur, ouverte, relever=False)
        self.client.force_login(lecteur)
        for valeur in ("", "https://exemple.org/", "//exemple.org", str(uuid.uuid4()), str(cachee.uuid), str(jetee.uuid)):
            config = config_de(self.client.get(f"/lecteur/parties/{self.partie.uuid}/", {"formation": valeur}))
            self.assertEqual(config["retour"], f"/oeuvres/{self.oeuvre.uuid}/", valeur)
            self.assertEqual(config["adresses"]["partie"], "/lecteur/parties/__UUID__/", valeur)

    def test_position_de_lecture_memorisee(self):
        Lecture(utilisateur=self.compte, partie=self.partie, derniere_position=2).save()
        config = config_de(self.client.get(f"/lecteur/parties/{self.partie.uuid}/"))
        self.assertTrue(config["lecture"]["existe"])
        self.assertEqual(config["lecture"]["derniere_position"], 2)

    def test_partie_inconnue_ou_a_la_corbeille(self):
        self.assertEqual(self.client.get(f"/lecteur/parties/{uuid.uuid4()}/").status_code, 404)
        self.partie.supprime = True
        self.partie.save()
        self.assertEqual(self.client.get(f"/lecteur/parties/{self.partie.uuid}/").status_code, 404)

    def test_fichier_manquant_signale(self):
        fichier = self.partie.fichier
        fichier.etat = Fichier.Etat.MANQUANT
        fichier.save()
        config = config_de(self.client.get(f"/lecteur/parties/{self.partie.uuid}/"))
        self.assertFalse(config["partie"]["disponible"])

    def test_page_setlist_et_preparation(self):
        ensemble = creer_ensemble()
        creer_pupitre(ensemble, self.compte, "Clarinette", pupitre="1")
        tacet = creer_oeuvre("En tacet")
        creer_partie(tacet, "Clarinette", pupitre="1")
        ChoixPartie(utilisateur=self.compte, oeuvre=tacet, ensemble=ensemble, partie=None).save()
        sans_partie = creer_oeuvre("Pour trompette")
        creer_partie(sans_partie, "Trompette")
        corbeille = creer_oeuvre("À la corbeille")
        corbeille.supprime = True
        corbeille.save()
        purgee = str(uuid.uuid4())
        setlist = Setlist(
            titre="Concert",
            ensemble=ensemble,
            elements=[
                {"cle": "e1", "type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "enchainer": True},
                {"cle": "e2", "type": "pause", "texte": "Entracte"},
                {"cle": "e3", "type": "oeuvre", "oeuvre": str(tacet.uuid)},
                {"cle": "e4", "type": "oeuvre", "oeuvre": str(sans_partie.uuid)},
                {"cle": "e5", "type": "oeuvre", "oeuvre": str(corbeille.uuid)},
                {"cle": "e6", "type": "oeuvre", "oeuvre": purgee},
                {"cle": "e7", "type": "fichier", "import": str(uuid.uuid4()), "titre": "Reçue"},
            ],
        )
        setlist.save()
        reponse = self.client.get(f"/lecteur/setlists/{setlist.uuid}/")
        self.assertEqual(reponse.status_code, 200)
        config = config_de(reponse)
        self.assertEqual(config["mode"], "setlist")
        self.assertEqual(len(config["setlist"]["elements"]), 7)
        preparation = config["preparation"]
        self.assertEqual(preparation["maPartie"][str(self.oeuvre.uuid)], str(self.partie.uuid))
        self.assertEqual(preparation["maPartie"][str(tacet.uuid)], "tacet")
        self.assertIsNone(preparation["maPartie"][str(sans_partie.uuid)])
        self.assertNotIn(str(corbeille.uuid), preparation["maPartie"])
        self.assertTrue(preparation["oeuvres"][str(corbeille.uuid)]["supprime"])
        self.assertNotIn(purgee, preparation["oeuvres"])
        self.assertEqual(preparation["parties"][str(self.partie.uuid)]["nb_pages"], 1)
        # Partition reçue inconnue du NAS : pas lisible (« pas encore rangée »).
        self.assertEqual(preparation["recues"], {})
        # Sélecteur : les parties de chaque œuvre ; celles qui ne sont pas « ma partie » sont décrites
        # à part (chargées seulement si on les choisit).
        self.assertEqual([p["uuid"] for p in preparation["autres"][str(sans_partie.uuid)]], [str(sans_partie.parties.get().uuid)])
        self.assertIn(str(sans_partie.parties.get().uuid), preparation["infos_autres"])
        self.assertNotIn(str(self.partie.uuid), preparation["infos_autres"])
        self.assertNotIn(str(corbeille.uuid), preparation["autres"])  # œuvre à la corbeille : rien à proposer

    def test_autres_parties_proposees(self):
        """Menu « Autres parties » : ordre de la fiche, d'abord celles qui vont à mes pupitres (L10)."""
        ensemble = creer_ensemble()
        creer_pupitre(ensemble, self.compte, "Clarinette", pupitre="1")
        deuxieme = creer_partie(self.oeuvre, "Clarinette", pupitre="2", ordre=1)
        grille = creer_partie(self.oeuvre, type=Partie.Type.GRILLE, ordre=2)
        trompette = creer_partie(self.oeuvre, "Trompette", ordre=3)
        corbeille = creer_partie(self.oeuvre, "Flûte", ordre=4)
        corbeille.supprime = True
        corbeille.save()
        config = config_de(self.client.get(f"/lecteur/parties/{self.partie.uuid}/"))
        self.assertEqual(
            [(p["uuid"], p["correspond"]) for p in config["autres"]],
            [
                (str(self.partie.uuid), True),
                (str(deuxieme.uuid), True),  # même instrument, autre pupitre
                (str(grille.uuid), True),  # grille : va à tous les pupitres (§7.1)
                (str(trompette.uuid), False),
            ],
        )
        self.assertEqual(config["autres"][2]["libelle"], grille.libelle_affiche)
        self.assertEqual(config["partie"]["oeuvre"], str(self.oeuvre.uuid))
        self.assertEqual(config["adresses"]["partie"], "/lecteur/parties/__UUID__/")
        self.assertEqual(config["adresses"]["fichier_recu"], "/fichiers/imports/__UUID__.pdf")
        # Le compte sans pupitre : rien ne « correspond » (pas même la grille), tout reste proposé.
        self.client.login(username=self.autre.username, password=MOT_DE_PASSE)
        config = config_de(self.client.get(f"/lecteur/parties/{self.partie.uuid}/"))
        self.assertEqual([p["correspond"] for p in config["autres"]], [False, False, False, False])

    def test_setlist_vide(self):
        """Ouverte quand même (lien gardé, setlist vidée ailleurs) : le lecteur dit quoi faire selon ce qu'on peut."""
        utilisateur = creer_compte(administrateur=False)
        setlist = Setlist(titre="Bal", elements=[], proprietaire=self.compte)
        setlist.save()
        config = config_de(self.client.get(f"/lecteur/setlists/{setlist.uuid}/"))
        self.assertEqual((config["setlist"]["elements"], config["setlist"]["peut_modifier"]), ([], True))
        droits.ouvrir_formation(utilisateur, creer_ensemble())
        setlist.ensemble = droits.visibles(utilisateur, Ensemble).get()
        setlist.save()
        self.client.force_login(utilisateur)
        page = self.client.get(f"/lecteur/setlists/{setlist.uuid}/")
        self.assertFalse(config_de(page)["setlist"]["peut_modifier"])
        self.assertContains(page, 'id="special-fermer"', count=1)

    def test_setlist_a_la_corbeille(self):
        setlist = Setlist(titre="Ancienne", elements=[])
        setlist.save()
        setlist.supprime = True
        setlist.save()
        self.assertEqual(self.client.get(f"/lecteur/setlists/{setlist.uuid}/").status_code, 404)


class ApiAnnotationsTests(TestCase):
    def setUp(self):
        self.compte = creer_compte()
        self.autre = creer_compte(partage_avec=[self.compte])
        self.partie = creer_partie(creer_oeuvre())
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)

    def ecrire(self, compte, **autres):
        resultat = echanges.appliquer_changements(
            [changement_annotation(compte.profil, self.partie, **autres)],
            utilisateur=compte,
            appareil=None,
            via="web",
            horloge_envoi=None,
        )
        return resultat["resultats"][0]

    def test_sans_session_401(self):
        reponse = Client().get(f"/lecteur/api/annotations?partie={self.partie.uuid}")
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.json()["erreur"], "session_expiree")

    def test_parametre_et_partie(self):
        self.assertEqual(self.client.get("/lecteur/api/annotations").status_code, 400)
        self.assertEqual(self.client.get("/lecteur/api/annotations?partie=abc").status_code, 400)
        reponse = self.client.get(f"/lecteur/api/annotations?partie={uuid.uuid4()}")
        self.assertEqual(reponse.status_code, 404)
        self.assertIn("message", reponse.json())

    def test_annotations_de_ceux_qui_partagent_sans_les_supprimees(self):
        mienne = self.ecrire(self.compte)
        sienne = self.ecrire(self.autre)
        self.ecrire(creer_compte())  # un compte qui ne partage rien : pas même pour un administrateur
        effacee = self.ecrire(self.compte)
        echanges.appliquer_changements(
            [{"type": "annotation", "uuid": effacee["uuid"], "id_changement": str(uuid.uuid4()), "supprime": True,
              "base_revision": effacee["revision"], "modifie_le": "2026-12-21T21:00:00Z", "donnees": {}}],
            utilisateur=self.compte, appareil=None, via="web", horloge_envoi=None,
        )
        reponse = self.client.get(f"/lecteur/api/annotations?partie={self.partie.uuid}")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Cache-Control"], "no-store")
        corps = reponse.json()
        self.assertEqual(corps["partie"], str(self.partie.uuid))
        self.assertGreaterEqual(corps["revision"], max(o["revision"] for o in corps["objets"]))
        self.assertEqual({o["uuid"] for o in corps["objets"]}, {mienne["uuid"], sienne["uuid"]})
        objet = next(o for o in corps["objets"] if o["uuid"] == sienne["uuid"])
        self.assertEqual(objet, echanges.serialiser(Annotation.objects.get(uuid=sienne["uuid"])))
        self.assertEqual(objet["donnees"]["utilisateur"], str(self.autre.profil.uuid))


class ApiSynchroTests(TestCase):
    def setUp(self):
        self.compte = creer_compte()
        self.autre = creer_compte()
        self.partie = creer_partie(creer_oeuvre(), pages=[{"rotation": 0}])
        self.client = Client(enforce_csrf_checks=True)
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)
        self.client.get(f"/lecteur/parties/{self.partie.uuid}/")  # pose le cookie CSRF
        self.jeton = self.client.cookies[settings.CSRF_COOKIE_NAME].value

    def envoyer(self, corps, **entetes):
        entetes.setdefault("HTTP_X_CSRFTOKEN", self.jeton)
        donnees = corps if isinstance(corps, (bytes, str)) else json.dumps(corps)
        return self.client.post("/lecteur/api/synchro", donnees, content_type="application/json", **entetes)

    def test_sans_session_401_avant_le_controle_csrf(self):
        reponse = Client(enforce_csrf_checks=True).post("/lecteur/api/synchro", "{}", content_type="application/json")
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.json()["erreur"], "session_expiree")

    def test_csrf_obligatoire_dans_l_entete(self):
        reponse = self.client.post("/lecteur/api/synchro", "{}", content_type="application/json")
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(reponse.json()["erreur"], "csrf_invalide")
        # Le jeton dans un champ de formulaire ne suffit pas : l'en-tête X-CSRFToken est exigé.
        reponse = self.client.post("/lecteur/api/synchro", {"csrfmiddlewaretoken": self.jeton})
        self.assertEqual(reponse.status_code, 403)
        reponse = self.envoyer({"changements": []}, HTTP_X_CSRFTOKEN="mauvais" * 8)
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(reponse.json()["erreur"], "csrf_invalide")

    def test_get_refuse(self):
        self.assertEqual(self.client.get("/lecteur/api/synchro").status_code, 405)

    def test_meme_reponse_que_appliquer_changements(self):
        changement = changement_annotation(self.compte.profil, self.partie)
        reponse = self.envoyer({"horloge_envoi": "2026-12-21T20:15:05Z", "changements": [changement]})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Cache-Control"], "no-store")
        corps = reponse.json()
        self.assertEqual(list(corps), ["resultats"])
        resultat = corps["resultats"][0]
        self.assertEqual(resultat["statut"], "applique")
        self.assertEqual(resultat["id_changement"], changement["id_changement"])
        annotation = Annotation.objects.get(uuid=changement["uuid"])
        self.assertEqual(resultat["objet"], echanges.serialiser(annotation))
        self.assertEqual(annotation.utilisateur, self.compte)
        bilan = Historique.objects.get(action="synchro")
        self.assertEqual(bilan.via, "web")
        self.assertIsNone(bilan.appareil)
        # Renvoi du même changement (réponse perdue) : idempotent.
        reponse = self.envoyer({"horloge_envoi": "2026-12-21T20:16:00Z", "changements": [changement]})
        self.assertEqual(reponse.json()["resultats"][0]["statut"], "applique")
        self.assertEqual(Annotation.objects.filter(uuid=changement["uuid"]).count(), 1)

    def test_annotation_de_l_autre_compte_refusee(self):
        changement = changement_annotation(self.autre.profil, self.partie)
        resultat = self.envoyer({"changements": [changement]}).json()["resultats"][0]
        self.assertEqual(resultat["statut"], "refuse")
        self.assertEqual(resultat["erreur"], "proprietaire")
        self.assertFalse(Annotation.objects.filter(uuid=changement["uuid"]).exists())

    def test_rotation_et_position_de_lecture(self):
        rotation = {
            "type": "partie", "uuid": str(self.partie.uuid), "id_changement": str(uuid.uuid4()), "supprime": False,
            "base_revision": self.partie.revision, "modifie_le": "2026-12-21T20:15:03Z",
            "donnees": {"pages": {"0": {"rotation": 90}}}, "base": {"pages": {"0": {"rotation": 0}}},
        }
        lecture = {
            "type": "lecture", "uuid": str(Lecture.uuid_pour(self.compte, self.partie)), "id_changement": str(uuid.uuid4()),
            "supprime": False, "base_revision": None, "modifie_le": "2026-12-21T20:15:03Z",
            "donnees": {"utilisateur": str(self.compte.profil.uuid), "partie": str(self.partie.uuid),
                        "derniere_position": 0, "minutage": None},
        }
        resultats = self.envoyer({"changements": [rotation, lecture]}).json()["resultats"]
        self.assertEqual([r["statut"] for r in resultats], ["applique", "applique"])
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pages[0]["rotation"], 90)
        self.assertTrue(Lecture.objects.filter(utilisateur=self.compte, partie=self.partie).exists())

    def test_corps_illisible_400(self):
        for corps in (b"pas du json", json.dumps([1, 2]), json.dumps({"changements": "non"})):
            with self.subTest(corps=corps):
                reponse = self.envoyer(corps)
                self.assertEqual(reponse.status_code, 400)
                self.assertIn("message", reponse.json())

    def test_trop_de_changements_ou_trop_gros_413(self):
        changements = [changement_annotation(self.compte.profil, self.partie) for _ in range(201)]
        reponse = self.envoyer({"changements": changements})
        self.assertEqual(reponse.status_code, 413)
        self.assertEqual(reponse.json()["erreur"], "requete_trop_grosse")
        gros = {"changements": [], "rembourrage": "x" * (echanges.TAILLE_MAX_ENVOI + 10)}
        reponse = self.envoyer(gros)
        self.assertEqual(reponse.status_code, 413)
        self.assertEqual(reponse.json()["erreur"], "requete_trop_grosse")
        self.assertFalse(Annotation.objects.exists())

    def test_base_occupee_503(self):
        with mock.patch.object(echanges, "appliquer_changements", side_effect=OperationalError("database is locked")):
            reponse = self.envoyer({"changements": []})
        self.assertEqual(reponse.status_code, 503)
        self.assertEqual(reponse.json()["erreur"], "serveur_occupe")
        self.assertIn("Retry-After", reponse)


class MiniaturesEtRessourcesTests(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte()
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)
        cible = self.bibliotheque / "Bibliothèque" / "Essai.pdf"
        cible.parent.mkdir(parents=True)
        shutil.copyfile(settings.PARTITIONS_CONTRATS / "pdf" / "partie-essai.pdf", cible)
        import hashlib

        self.fichier = Fichier.objects.create(
            sha256=hashlib.sha256(cible.read_bytes()).hexdigest(),
            chemin="Bibliothèque/Essai.pdf",
            taille=cible.stat().st_size,
            mtime=cible.stat().st_mtime,
            nb_pages=3,
        )

    def test_miniature(self):
        reponse = self.client.get(f"/fichiers/{self.fichier.sha256}/pages/1.jpg?largeur=200")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "image/jpeg")
        self.assertTrue(b"".join(reponse.streaming_content).startswith(b"\xff\xd8"))

    def test_miniature_titre(self):
        url = f"/fichiers/{self.fichier.sha256}/pages/0.jpg?cadre=titre"
        self.assertEqual(self.client.get(url)["Content-Type"], "image/jpeg")
        self.assertEqual(self.client.get(url + "&rotation=180").status_code, 200)
        self.assertEqual(self.client.get(url + "&rotation=20").status_code, 400)
        self.assertEqual(Client().get(url).status_code, 401)

    def test_miniature_erreurs(self):
        url = f"/fichiers/{self.fichier.sha256}/pages/0.jpg"
        self.assertEqual(self.client.get(url + "?largeur=300").status_code, 400)
        self.assertEqual(self.client.get(url.replace("/0.jpg", "/9.jpg")).status_code, 404)
        reponse = self.client.get(f"/fichiers/{'1' * 64}/pages/0.jpg")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse.json()["erreur"], "fichier_introuvable")
        self.assertEqual(Client().get(url).status_code, 401)

    def test_miniature_fichier_absent_503(self):
        (self.bibliotheque / self.fichier.chemin).unlink()
        reponse = self.client.get(f"/fichiers/{self.fichier.sha256}/pages/0.jpg?largeur=400")
        self.assertEqual(reponse.status_code, 503)
        self.assertEqual(reponse.json()["erreur"], "fichier_indisponible")

    def test_symboles(self):
        views.dessins_symboles.cache_clear()
        reponse = self.client.get("/lecteur/ressources/symboles.json")
        self.assertEqual(reponse.status_code, 200)
        symboles = reponse.json()["symboles"]
        attendus = {p.stem for p in (settings.PARTITIONS_CONTRATS / "symboles").glob("*.svg")}
        self.assertEqual(set(symboles), attendus)
        self.assertIn("point_orgue", symboles)
        for nom, chemins in symboles.items():
            self.assertTrue(chemins, nom)
            for chemin in chemins:
                self.assertTrue(chemin.startswith("M"), nom)

    def test_police(self):
        reponse = self.client.get("/lecteur/ressources/NotoSans-Regular.ttf")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "font/ttf")
        contenu = b"".join(reponse.streaming_content)
        self.assertEqual(contenu, (settings.PARTITIONS_CONTRATS / "polices" / "NotoSans-Regular.ttf").read_bytes())


def variables_css(chemin, debut):
    """Les variables du premier bloc qui suit `debut` dans une feuille de style (sans les commentaires)."""
    css = re.sub(r"/\*.*?\*/", "", Path(finders.find(chemin)).read_text(encoding="utf-8"), flags=re.S)
    bloc = css[css.index(debut) :]
    bloc = bloc[bloc.index("--") : bloc.index("}")]
    return {nom: " ".join(valeur.split()) for nom, valeur in re.findall(r"--([a-z0-9-]+):\s*([^;]+);", bloc)}


class AspectTests(TestCase):
    """Le lecteur a sa propre feuille de style : elle doit rester accordée à celle du site (§8.4)."""

    JOUR = ":root {"
    NUIT = "@media screen and (prefers-color-scheme: dark)"
    # Propres au lecteur, ou écrites autrement exprès (la charte a une police d'attente en plus).
    PROPRES = {"annonce", "sur-annonce", "contour-encre", "fond-lecture", "encre-lecture", "accent-lecture", "ombre-lecture"}
    PROPRES |= {"police-texte"}

    def test_memes_couleurs_que_le_site(self):
        for moment in (self.JOUR, self.NUIT):
            charte, lecteur = variables_css("web/partitions.css", moment), variables_css("lecteur/lecteur.css", moment)
            self.assertIn("surface", lecteur)
            for nom in set(lecteur) - self.PROPRES:
                with self.subTest(moment=moment, variable=nom):
                    self.assertEqual(lecteur[nom], charte.get(nom))

    def test_page_sombre_barres_de_nuit(self):
        """Page anthracite ou noire, même le jour : exactement les barres de la nuit."""
        nuit = variables_css("lecteur/lecteur.css", self.NUIT)
        sombre = variables_css("lecteur/lecteur.css", 'body[data-theme="anthracite"],')
        self.assertEqual({nom: sombre[nom] for nom in nuit}, nuit)

    def test_la_nuit_ne_change_pas_la_page(self):
        """Le papier et ce qui est écrit dessus suivent le thème de lecture, jamais l'heure (scène, règle d'or 6)."""
        nuit = variables_css("lecteur/lecteur.css", self.NUIT)
        self.assertEqual([nom for nom in nuit if nom.endswith("-lecture")], [])

    def test_police_du_site_prechargee(self):
        """Demandée dès l'ouverture : le menu et la palette l'ont déjà si le réseau tombe ensuite."""
        compte = creer_compte()
        partie = creer_partie(creer_oeuvre("Marche d'essai"), "Clarinette", pupitre="1")
        self.client.login(username=compte.username, password=MOT_DE_PASSE)
        police = settings.STATIC_URL + "web/polices/instrument-sans.woff2"
        page = self.client.get(f"/lecteur/parties/{partie.uuid}/")
        self.assertContains(page, f'<link rel="preload" href="{police}" as="font" type="font/woff2" crossorigin>', html=True)
        css = Path(finders.find("lecteur/lecteur.css")).read_text(encoding="utf-8")
        self.assertIn('url("../web/polices/instrument-sans.woff2")', css)
        self.assertEqual(self.client.get(police).status_code, 200)


class PdfjsEmbarqueTests(TestCase):
    """pdf.js est copié tel quel (version 6.5.438, variante legacy), avec sa licence."""

    def test_copie_complete(self):
        dossier = Path(views.__file__).resolve().parent / "static" / "lecteur" / "vendor" / "pdfjs"
        for nom in ("LICENSE", "LISEZMOI.md", "pdf.min.mjs", "pdf.worker.min.mjs", "wasm/openjpeg.wasm", "wasm/jbig2.wasm"):
            self.assertTrue((dossier / nom).is_file(), nom)
        self.assertIn("Apache License", (dossier / "LICENSE").read_text(encoding="utf-8"))
        for nom in ("pdf.min.mjs", "pdf.worker.min.mjs"):
            self.assertIn('"6.5.438"', (dossier / nom).read_text(encoding="utf-8"), nom)
        self.assertGreater(len(list((dossier / "standard_fonts").iterdir())), 10)
        self.assertGreater(len(list((dossier / "cmaps").glob("*.bcmap"))), 100)


class PartitionsRecuesTests(DossiersTemporaires, TestCase):
    """Élément « fichier » d'une setlist : la partition reçue pas encore rangée se lit sur le web."""

    def setUp(self):
        super().setUp()
        self.compte = creer_compte()
        self.client.login(username=self.compte.username, password=MOT_DE_PASSE)
        source = settings.PARTITIONS_CONTRATS / "pdf" / "partie-essai.pdf"
        self.contenu = source.read_bytes()
        cible = self.bibliotheque / "Originaux" / "2026" / "Scan du concert.pdf"
        cible.parent.mkdir(parents=True)
        cible.write_bytes(self.contenu)
        self.recue = Import.objects.create(
            source=Import.Source.APPLI,
            nom_origine="Scan du concert.pdf",
            chemin_pdf="Originaux/2026/Scan du concert.pdf",
            nb_pages=3,
        )
        self.sans_pdf = Import.objects.create(source=Import.Source.APPLI, nom_origine="Pas encore envoyé.pdf")

    def setlist(self):
        setlist = Setlist(
            titre="Concert",
            elements=[
                {"cle": "e1", "type": "fichier", "import": str(self.recue.uuid), "titre": "Scan du concert"},
                {"cle": "e2", "type": "fichier", "import": str(self.sans_pdf.uuid), "titre": "Ailleurs"},
            ],
        )
        setlist.save()
        return setlist

    def test_preparation_de_la_setlist(self):
        config = config_de(self.client.get(f"/lecteur/setlists/{self.setlist().uuid}/"))
        recues = config["preparation"]["recues"]
        self.assertEqual(list(recues), [str(self.recue.uuid)])
        recue = recues[str(self.recue.uuid)]
        self.assertEqual(recue["uuid"], f"import:{self.recue.uuid}")
        self.assertEqual(recue["sha256"], f"import:{self.recue.uuid}")
        self.assertEqual(recue["nb_pages"], 3)
        self.assertEqual(recue["titre"], "Scan du concert")
        self.assertTrue(recue["recue"])
        self.assertTrue(recue["disponible"])

    def test_pdf_servi_avec_la_session(self):
        adresse = f"/fichiers/imports/{self.recue.uuid}.pdf"
        reponse = self.client.get(adresse)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(reponse.streaming_content), self.contenu)
        partiel = self.client.get(adresse, HTTP_RANGE="bytes=0-9")
        self.assertEqual(partiel.status_code, 206)
        self.assertEqual(b"".join(partiel.streaming_content), self.contenu[:10])
        self.assertEqual(Client().get(adresse).status_code, 401)

    def test_pdf_absent_ou_import_inconnu(self):
        for adresse in (f"/fichiers/imports/{self.sans_pdf.uuid}.pdf", f"/fichiers/imports/{uuid.uuid4()}.pdf"):
            reponse = self.client.get(adresse)
            self.assertEqual(reponse.status_code, 404, adresse)
            self.assertEqual(reponse.json()["erreur"], "fichier_introuvable")
        (self.bibliotheque / self.recue.chemin_pdf).unlink()
        self.assertEqual(self.client.get(f"/fichiers/imports/{self.recue.uuid}.pdf").status_code, 404)
        config = config_de(self.client.get(f"/lecteur/setlists/{self.setlist().uuid}/"))
        self.assertEqual(config["preparation"]["recues"], {})

    def test_chemin_hors_de_la_bibliotheque_refuse(self):
        self.recue.chemin_pdf = "../../etc/passwd"
        self.recue.save()
        self.assertEqual(self.client.get(f"/fichiers/imports/{self.recue.uuid}.pdf").status_code, 404)
