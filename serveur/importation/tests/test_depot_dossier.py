"""
Tests de l'import d'un dossier du NAS (importation/dossier.py, besoin I3, architecture §10.1).

Le NAS est simulé par un dossier temporaire : PARTITIONS_RACINE_NAS pointe dessus et le partage
« /volume1/musique » est monté dessous, comme dans le worker (/nas/volume1/musique).
"""
import io
import json
import os
import unicodedata
import urllib.error
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from bibliotheque import fichiers
from bibliotheque.models import Historique, Tache
from bibliotheque.tests.outils import creer_compte

from importation import dossier, services
from importation.models import Import
from importation.taches import importer_dossier
from importation.tests.test_services_outils import ImportsDEssai, jpeg, pdf_partie


class ExplorationTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.nas = self.dossier_temporaire / "nas"
        self.musique = self.nas / "volume1" / "musique"
        self.ecrire("Harmonie/Marche/scan 1.pdf", pdf_partie(1, graine=1))
        self.ecrire("Harmonie/Marche/scan 2.pdf", pdf_partie(1, graine=2))
        self.ecrire("Harmonie/Valse.pdf", pdf_partie(1, graine=3))
        self.ecrire("Harmonie/notes.txt", b"pas une partition")
        self.ecrire("Harmonie/@eaDir/miniature.jpg", jpeg())
        self.ecrire("Harmonie/._Valse.pdf", b"parasite")
        self.ecrire("Groupe/photo.jpg", jpeg())
        (self.musique / "Vide").mkdir()
        # Un autre dossier du NAS, NON ouvert à Partitions.
        secret = self.nas / "volume1" / "prive"
        secret.mkdir(parents=True)
        (secret / "releve.pdf").write_bytes(pdf_partie(1, graine=9))
        reglages = override_settings(PARTITIONS_RACINE_NAS=self.nas, PARTITIONS_PARTAGES=["/volume1/musique/", "volume1/musique"])
        reglages.enable()
        self.addCleanup(reglages.disable)

    def ecrire(self, relatif, contenu):
        chemin = self.musique / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        return chemin

    # -- explorer -------------------------------------------------------------

    def test_racine_liste_les_dossiers_partages(self):
        reponse = dossier.explorer("")
        self.assertEqual(dossier.partages(), ["/volume1/musique"], "Sans doublon, chemin normalisé.")
        self.assertIsNone(reponse["parent"])
        self.assertEqual(reponse["dossiers"], [{"nom": "/volume1/musique", "chemin": "/volume1/musique", "nb_fichiers": 4, "complet": True}])

    def test_sous_dossiers_et_fichiers_comptes(self):
        reponse = dossier.explorer("/volume1/musique/Harmonie")
        self.assertEqual(reponse["chemin"], "/volume1/musique/Harmonie")
        self.assertEqual(reponse["parent"], "/volume1/musique")
        self.assertEqual(
            reponse["dossiers"],
            [{"nom": "Marche", "chemin": "/volume1/musique/Harmonie/Marche", "nb_fichiers": 2, "complet": True}],
            "@eaDir est ignoré.",
        )
        self.assertEqual([fichier["nom"] for fichier in reponse["fichiers"]], ["Valse.pdf"], "Ni .txt ni fichier parasite.")
        self.assertEqual(reponse["nb_fichiers"], 1)
        self.assertEqual(reponse["nb_fichiers_total"], 3)
        self.assertEqual(dossier.explorer("/volume1/musique")["parent"], "", "Au-dessus d'un partage : la liste des partages.")

    def test_comptage_borne(self):
        with mock.patch.object(dossier, "LIMITE_COMPTAGE", 1):
            reponse = dossier.explorer("/volume1/musique/Harmonie")
        self.assertEqual(reponse["dossiers"][0]["nb_fichiers"], 1)
        self.assertFalse(reponse["dossiers"][0]["complet"])
        self.assertFalse(reponse["complet"])

    def test_chemins_refuses(self):
        refuses = [
            "/volume1/prive",  # pas ouvert à Partitions
            "/volume1/musique/../prive",  # remontée
            "/volume1/musique/Inexistant",
            "/volume1/musique/Harmonie/Valse.pdf",  # un fichier, pas un dossier
        ]
        for chemin in refuses:
            with self.subTest(chemin=chemin), self.assertRaises(dossier.CheminRefuse):
                dossier.explorer(chemin)

    def test_chemin_tape_en_nfd_ou_dossier_ecrit_en_nfd(self):
        # Un dossier créé depuis un Mac est écrit en NFD sur le disque (« e » + accent).
        nfd = unicodedata.normalize("NFD", "Répertoire été")
        self.ecrire(f"{nfd}/Marche.pdf", pdf_partie(1, graine=4))
        self.ecrire("Créé/Valse.pdf", pdf_partie(1, graine=5))
        racine = dossier.explorer("/volume1/musique")
        noms = [entree["nom"] for entree in racine["dossiers"]]
        self.assertIn("Répertoire été", noms, "Le nom affiché est en NFC.")
        self.assertNotIn(nfd, noms)
        # Le chemin rendu par l'explorateur, le même tapé au clavier (NFC) ou collé depuis un Mac (NFD).
        for tape in ("/volume1/musique/Répertoire été", unicodedata.normalize("NFD", "/volume1/musique/Répertoire été/")):
            with self.subTest(tape=tape):
                reponse = dossier.explorer(tape)
                self.assertEqual(reponse["chemin"], "/volume1/musique/Répertoire été", "Chemin rendu en NFC.")
                self.assertEqual([fichier["nom"] for fichier in reponse["fichiers"]], ["Marche.pdf"])
        # Dossier écrit en NFC sur le disque, chemin collé en NFD.
        reponse = dossier.explorer(unicodedata.normalize("NFD", "/volume1/musique/Créé"))
        self.assertEqual(reponse["chemin"], "/volume1/musique/Créé")
        self.assertEqual(reponse["nb_fichiers"], 1)
        self.assertEqual(dossier.normaliser_chemin(" volume1//musique/Cre\u0301e\u0301/ "), "/volume1/musique/Créé")

    def test_chemin_de_file_station_complete_par_le_volume(self):
        # File Station montre « /musique/Harmonie » : le dossier partagé du même nom est retrouvé.
        self.assertEqual(dossier.normaliser_chemin("/musique/Harmonie"), "/volume1/musique/Harmonie")
        self.assertEqual(dossier.normaliser_chemin("musique"), "/volume1/musique")
        self.assertEqual(dossier.explorer("/musique/Harmonie")["chemin"], "/volume1/musique/Harmonie")
        # Un chemin complet, ou qui ne ressemble à aucun partage, est gardé tel quel (et refusé plus loin).
        self.assertEqual(dossier.normaliser_chemin("/volume1/prive"), "/volume1/prive")
        self.assertEqual(dossier.normaliser_chemin("/prive/releve"), "/prive/releve")
        with self.assertRaises(dossier.CheminRefuse):
            dossier.explorer("/prive")
        # Deux partages du même nom sur deux volumes : ambigu, rien n'est deviné.
        with override_settings(PARTITIONS_PARTAGES=["/volume1/musique", "/volume2/musique"]):
            self.assertEqual(dossier.normaliser_chemin("/musique/Harmonie"), "/musique/Harmonie")

    def test_page_avec_un_chemin_tape(self):
        compte = creer_compte()
        self.client.force_login(compte)
        with override_settings(PARTITIONS_JETON_INTERNE="", MODE_DEVELOPPEMENT=True):
            reponse = self.client.get(reverse("importation:explorer"), {"chemin": unicodedata.normalize("NFD", "/musique/Harmonie/")})
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "Aller directement à un dossier")
        self.assertContains(reponse, 'value="/volume1/musique/Harmonie"')
        self.assertContains(reponse, "Valse.pdf")

    def test_lien_symbolique_vers_l_exterieur_refuse(self):
        os.symlink(self.nas / "volume1" / "prive", self.musique / "raccourci")
        with self.assertRaises(dossier.CheminRefuse):
            dossier.explorer("/volume1/musique/raccourci")
        noms = [entree["nom"] for entree in dossier.explorer("/volume1/musique")["dossiers"]]
        self.assertNotIn("raccourci", noms, "Les liens symboliques ne sont pas proposés.")

    def test_reponse_pour_le_serveur_interne(self):
        statut, contenu = dossier.reponse_explorer("/volume1/musique")
        self.assertEqual(statut, 200)
        self.assertEqual([entree["nom"] for entree in contenu["dossiers"]], ["Groupe", "Harmonie", "Vide"])
        statut, contenu = dossier.reponse_explorer("/volume1/prive")
        self.assertEqual(statut, 404)
        self.assertEqual(contenu["erreur"], "introuvable")
        self.assertIn("dossiers partagés ouverts à Partitions", contenu["message"])

    # -- demander_exploration (app -> worker) ---------------------------------

    @override_settings(PARTITIONS_JETON_INTERNE="", MODE_DEVELOPPEMENT=True)
    def test_poste_de_developpement_explore_directement(self):
        self.assertEqual(dossier.demander_exploration("/volume1/musique")["chemin"], "/volume1/musique")

    @override_settings(PARTITIONS_JETON_INTERNE="", MODE_DEVELOPPEMENT=False)
    def test_sans_jeton_en_production_refus_clair(self):
        with self.assertRaisesMessage(dossier.ExplorationImpossible, "jeton interne"):
            dossier.demander_exploration("/volume1/musique")

    @override_settings(PARTITIONS_JETON_INTERNE="jeton-essai", PARTITIONS_WORKER_URL="http://worker:8001/")
    def test_appel_du_worker_avec_le_jeton(self):
        reponse = mock.MagicMock()
        reponse.__enter__.return_value.read.return_value = json.dumps({"chemin": "/volume1/musique", "dossiers": []}).encode()
        with mock.patch("exploitation.client_worker._OUVREUR.open", return_value=reponse) as appel:
            resultat = dossier.demander_exploration("/volume1/musique/Été")
        self.assertEqual(resultat["chemin"], "/volume1/musique")
        requete = appel.call_args.args[0]
        self.assertEqual(requete.full_url, "http://worker:8001/explorer?chemin=%2Fvolume1%2Fmusique%2F%C3%89t%C3%A9")
        self.assertEqual(requete.get_header("X-jeton-interne"), "jeton-essai")

    @override_settings(PARTITIONS_JETON_INTERNE="jeton-essai")
    def test_erreurs_du_worker(self):
        introuvable = urllib.error.HTTPError(
            "http://worker:8001/explorer", 404, "Not Found", {}, io.BytesIO(json.dumps({"erreur": "introuvable", "message": "Le dossier n'existe pas."}).encode())
        )
        with mock.patch("exploitation.client_worker._OUVREUR.open", side_effect=introuvable):
            with self.assertRaisesMessage(dossier.CheminRefuse, "Le dossier n'existe pas."):
                dossier.demander_exploration("/volume1/musique/x")
        refus = urllib.error.HTTPError("http://worker:8001/explorer", 403, "Forbidden", {}, io.BytesIO(b"non"))
        with mock.patch("exploitation.client_worker._OUVREUR.open", side_effect=refus):
            with self.assertRaisesMessage(dossier.ExplorationImpossible, "Réessayez"):
                dossier.demander_exploration("/volume1/musique")
        with mock.patch("exploitation.client_worker._OUVREUR.open", side_effect=urllib.error.URLError("connexion refusée")):
            with self.assertRaisesMessage(dossier.ExplorationImpossible, "ne répond pas"):
                dossier.demander_exploration("/volume1/musique")

    # -- importer --------------------------------------------------------------

    def test_planifier_import_cree_la_tache_et_la_trace(self):
        compte = creer_compte()
        tache = dossier.planifier_import("volume1/musique/Harmonie/", utilisateur=compte)
        self.assertEqual(tache.type, "importer_dossier")
        self.assertEqual(tache.parametres, {"chemin": "/volume1/musique/Harmonie", "utilisateur": compte.pk})
        self.assertTrue(Historique.objects.filter(action="importer_dossier", utilisateur=compte).exists())
        with self.assertRaises(dossier.CheminRefuse):
            dossier.planifier_import("", utilisateur=compte)

    def test_import_copie_sans_toucher_aux_sources_puis_saute_les_deja_connus(self):
        compte = creer_compte()
        sources = {chemin: chemin.read_bytes() for chemin in self.musique.rglob("*") if chemin.is_file()}
        dates = {chemin: chemin.stat().st_mtime_ns for chemin in sources}
        tache = dossier.planifier_import("/volume1/musique/Harmonie", utilisateur=compte)

        resultat = importer_dossier(tache)

        self.assertEqual(resultat["total"], 3)
        self.assertEqual(resultat["importes"], 3)
        self.assertEqual(resultat["deja_connus"], 0)
        self.assertEqual(resultat["erreurs"], 0)
        imports = Import.objects.order_by("nom_origine")
        self.assertEqual([imp.nom_origine for imp in imports], ["Marche/scan 1.pdf", "Marche/scan 2.pdf", "Valse.pdf"])
        for imp in imports:
            self.assertEqual(imp.source, Import.Source.DOSSIER)
            self.assertEqual(imp.utilisateur, compte)
            self.assertEqual(imp.etat, Import.Etat.ANALYSE)
            self.assertTrue(imp.originaux[0]["chemin"].startswith(f"{fichiers.DOSSIER_ORIGINAUX}/"))
        self.assertEqual(services.sous_dossier(imports[0]), "Marche")
        # Les sources n'ont pas bougé d'un octet (montage en lecture seule dans le worker).
        for chemin, contenu in sources.items():
            self.assertEqual(chemin.read_bytes(), contenu)
            self.assertEqual(chemin.stat().st_mtime_ns, dates[chemin])
        # Avancement écrit dans la tâche (pour la page des imports).
        tache.refresh_from_db()
        self.assertEqual(tache.resultat["fait"], 3)

        # Relancer l'import du même dossier ne crée rien en double.
        resultat = dossier.importer("/volume1/musique/Harmonie", utilisateur=compte)
        self.assertEqual((resultat["importes"], resultat["deja_connus"]), (0, 3))
        self.assertEqual(Import.objects.count(), 3)

    def test_fichier_illisible_compte_en_erreur_sans_bloquer_les_autres(self):
        self.ecrire("Groupe/abime.pdf", b"%PDF-1.4 abime")
        resultat = dossier.importer("/volume1/musique/Groupe")
        self.assertEqual(resultat["importes"], 2)
        abime = Import.objects.get(nom_origine="abime.pdf")
        self.assertEqual(abime.etat, Import.Etat.ERREUR)
        self.assertIn("abîmé", abime.message)
        self.assertEqual(Import.objects.get(nom_origine="photo.jpg").etat, Import.Etat.ANALYSE)

    def test_copie_impossible_comptee_en_erreur(self):
        vrai_copier = fichiers.copier

        def copier(source, destination, **options):
            if source.name == "Valse.pdf":
                raise PermissionError("lecture refusée")
            return vrai_copier(source, destination, **options)

        with mock.patch.object(fichiers, "copier", side_effect=copier), self.assertLogs("importation.dossier", "ERROR"):
            resultat = dossier.importer("/volume1/musique/Harmonie")
        self.assertEqual((resultat["importes"], resultat["erreurs"]), (2, 1))

    def test_preparation_interrompue_confiee_au_worker(self):
        with mock.patch.object(services, "preparer", side_effect=OSError("disque occupé")), self.assertLogs("importation.dossier", "ERROR"):
            resultat = dossier.importer("/volume1/musique/Groupe")
        self.assertEqual(resultat["importes"], 1)
        imp = Import.objects.get()
        self.assertEqual(imp.etat, Import.Etat.RECU)
        self.assertTrue(Tache.objects.filter(type="recevoir_arrivee", parametres__import=str(imp.uuid)).exists())

    def test_tache_sur_un_dossier_disparu(self):
        tache = dossier.planifier_import("/volume1/musique/Parti", utilisateur=None)
        resultat = importer_dossier(tache)
        self.assertIn("n'existe pas", resultat["erreur"])
        self.assertEqual(Import.objects.count(), 0)
