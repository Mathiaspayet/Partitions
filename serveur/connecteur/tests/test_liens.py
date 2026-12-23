"""
Importer des fichiers de Google Drive par leurs liens : demande (outil importer_liens), téléchargement par
le worker (tâche importer_lien), suivi (lister_liens, lister_imports, page Import).
"""
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bibliotheque import taches
from bibliotheque.models import Historique, Tache
from bibliotheque.tests.outils import creer_compte, creer_ensemble
from exploitation import execution
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie, pdf_protege

from connecteur import drive, liens
from connecteur.models import LienDrive

from .aides import AppelOutils
from .faux_google import FauxGoogle

ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz01234"


def lien(numero=1):
    return f"https://drive.google.com/file/d/{ID}{numero}/view?usp=sharing"


class BaseLiens(ImportsDEssai, AppelOutils, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("camille")
        self.google = self.enterContext(FauxGoogle())
        self.enterContext(mock.patch.object(drive, "RESEAU", self.google.reseau))

    def en_ligne(self, numero=1, contenu=None, nom=None):
        self.google.fichiers[f"{ID}{numero}"] = self.google.fichier(contenu or pdf_partie(1, graine=numero), nom=nom)

    def worker(self, *, heure=None):
        """Les téléchargements dont l'heure est venue, dans l'ordre, comme le fait le worker."""
        heure = heure or timezone.now()
        faites = []
        for tache in Tache.objects.filter(type="importer_lien", etat=Tache.Etat.ATTENTE).order_by("id"):
            if tache.pas_avant is None or tache.pas_avant <= heure:
                faites.append(execution.executer(tache))
        return faites

    def temporaires(self):
        return [f.name for f in (Path(settings.PARTITIONS_DONNEES) / "tmp").glob("*") if f.is_file()]


class ImporterLiensTests(BaseLiens):
    def test_un_dossier_de_plusieurs_fichiers(self):
        ensemble = creer_ensemble("Harmonie d'essai")
        self.en_ligne(1)
        self.en_ligne(2, nom="AFRICA-TROMPETTE 1.pdf")
        resultat = self.outil(
            "importer_liens",
            ensemble="Harmonie d'essai",
            fichiers=[
                {"lien": lien(1), "nom": "AFRICA-SAX ALTO 1.pdf", "dossier": "123-AFRICA-TOTO", "indications": {"titre": "Africa", "instrument": "sax alto", "pupitre": "1"}},
                {"lien": lien(2), "dossier": "123-AFRICA-TOTO"},
            ],
        )
        self.assertIn("2 fichier(s) à télécharger", resultat["fait"])
        self.assertEqual([f["etat"] for f in resultat["fichiers"]], ["en_attente", "en_attente"])
        self.assertEqual(self.google.recues, [])  # l'outil répond avant tout téléchargement
        self.assertFalse(Import.objects.exists())
        self.assertEqual(self.outil("lister_imports")["fichiers_google_drive"], {"en_attente": 2, "refuses": 0, "detail": "lister_liens"})

        self.assertEqual([t.etat for t in self.worker()], ["terminee", "terminee"])
        premier, second = Import.objects.order_by("id")
        self.assertEqual((premier.source, premier.utilisateur, premier.etat), ("claude", self.compte, "recu"))
        self.assertEqual(premier.nom_origine, "123-AFRICA-TOTO/AFRICA-SAX ALTO 1.pdf")
        self.assertEqual(second.nom_origine, "123-AFRICA-TOTO/AFRICA-TROMPETTE 1.pdf")  # nom donné par Google
        self.assertEqual(premier.indications["valeurs"], {"titre": "Africa", "instrument": "Saxophone alto", "pupitre": "1"})
        self.assertEqual(premier.indications["ensemble"], str(ensemble.uuid))
        self.assertEqual(self.temporaires(), [])
        # La suite est celle de tous les imports : original rangé, puis analyse.
        services.traiter_arrivee(premier)
        premier.refresh_from_db()
        self.assertTrue(premier.originaux[0]["chemin"].startswith("Originaux/"))
        self.assertTrue(Tache.objects.filter(type="analyser_import").exists())

        suivi = self.outil("lister_liens")
        self.assertEqual(suivi["compte"], {"en_attente": 0, "recu": 2, "refuse": 0})
        self.assertEqual(suivi["fichiers"][0]["import"], {"uuid": str(premier.uuid), "etat": premier.etat})
        self.assertNotIn("fichiers_google_drive", self.outil("lister_imports"))
        trace = Historique.objects.get(action="importer_liens")
        self.assertEqual((trace.via, trace.utilisateur), ("claude", self.compte))

    def test_chaque_refus_est_dit_les_autres_passent(self):
        fichiers = [
            {"lien": lien(1)},
            {"lien": "https://drive.google.com/drive/folders/" + ID},
            {"lien": "https://exemple.fr/a.pdf"},
            {"lien": lien(2), "indications": {"instrument": "Theremin"}},
            {"lien": lien(3), "titre": "Africa"},
            {"lien": lien(1)},
            {"nom": "sans lien.pdf"},
            {"lien": lien(4), "indications": {"titre": "Africa", "verifie": "true"}},
        ]
        resultat = self.outil("importer_liens", fichiers=fichiers)
        self.assertEqual([f["etat"] for f in resultat["fichiers"]], ["en_attente"] + ["refuse"] * 7)
        messages = [f.get("message", "") for f in resultat["fichiers"]]
        for numero, attendu in enumerate(["", "dossier", "Google Drive", "lister_instruments", "Champ inconnu : titre", "déjà plus haut", "Aucun lien", "true"]):
            self.assertIn(attendu, messages[numero])
        self.assertEqual(LienDrive.objects.count(), 1)

    def test_nombre_de_fichiers(self):
        self.assertIn("au moins un", self.erreur("importer_liens", fichiers=[]))
        self.assertIn("50", self.erreur("importer_liens", fichiers=[{"lien": lien(n)} for n in range(51)]))
        self.assertFalse(LienDrive.objects.exists())

    def test_le_meme_lien_redemande_ne_donne_pas_un_second_import(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        encore = self.outil("importer_liens", fichiers=[{"lien": f"https://drive.google.com/uc?id={ID}1", "nom": "AFRICA-FLUTE.pdf"}])
        self.assertTrue(encore["fichiers"][0]["deja_demande"])
        self.assertEqual(Tache.objects.filter(type="importer_lien").count(), 1)
        self.worker()
        imp = Import.objects.get()
        self.assertEqual(imp.nom_origine, "AFRICA-FLUTE.pdf")  # ce qui est précisé en attendant compte
        encore = self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.assertEqual((encore["fichiers"][0]["etat"], encore["fichiers"][0]["import"]["uuid"]), ("recu", str(imp.uuid)))
        self.assertEqual(self.worker(), [])
        self.assertEqual(Import.objects.count(), 1)

    def test_un_import_ecarte_peut_etre_redemande(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.worker()
        imp = Import.objects.get()
        services.traiter_arrivee(imp)
        imp.refresh_from_db()
        services.ecarter(imp, par=self.compte, via="web")
        encore = self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.assertNotIn("deja_demande", encore["fichiers"][0])
        self.worker()
        self.assertEqual(Import.objects.exclude(etat=Import.Etat.ECARTE).count(), 1)

    def test_un_import_en_erreur_est_retelecharge(self):
        """Le propriétaire a remplacé le fichier chez Google : le même lien doit pouvoir repartir."""
        self.en_ligne(1, pdf_protege())
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.worker()
        abime = Import.objects.get()
        services.traiter_arrivee(abime)
        abime.refresh_from_db()
        self.assertEqual(abime.etat, Import.Etat.ERREUR)
        # Rien n'a changé chez Google : pas de second import, et l'état dit que le premier est en erreur.
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.worker()
        [suivi] = self.outil("lister_liens")["fichiers"]
        self.assertEqual((suivi["etat"], suivi["import"]), ("recu", {"uuid": str(abime.uuid), "etat": "erreur"}))
        self.assertEqual(Import.objects.count(), 1)
        # Une version lisible : elle entre.
        self.en_ligne(1, pdf_partie(1))
        self.assertNotIn("deja_demande", self.outil("importer_liens", fichiers=[{"lien": lien(1)}])["fichiers"][0])
        self.worker()
        nouveau = LienDrive.objects.get().import_recu
        self.assertNotEqual(nouveau.pk, abime.pk)
        services.traiter_arrivee(nouveau)
        nouveau.refresh_from_db()
        self.assertEqual(nouveau.etat, Import.Etat.ANALYSE)

    def test_ce_qui_est_redonne_pendant_le_telechargement_compte(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        vrai = drive.telecharger

        def telecharger(*arguments, **options):
            encore = self.outil(
                "importer_liens",
                fichiers=[{"lien": lien(1), "nom": "AFRICA-FLUTE.pdf", "dossier": "123-AFRICA", "indications": {"instrument": "Flûte", "verifie": True}}],
            )
            self.assertTrue(encore["fichiers"][0]["deja_demande"])
            return vrai(*arguments, **options)

        with mock.patch.object(drive, "telecharger", side_effect=telecharger):
            self.worker()
        imp = Import.objects.get()
        self.assertEqual(imp.nom_origine, "123-AFRICA/AFRICA-FLUTE.pdf")
        self.assertEqual(imp.indications, {"valeurs": {"instrument": "Flûte"}, "ensemble": None, "verifie": True})
        suivi = LienDrive.objects.get()
        self.assertEqual((suivi.etat, suivi.nom, suivi.dossier), ("recu", "AFRICA-FLUTE.pdf", "123-AFRICA"))

    def test_ce_qui_est_redonne_pendant_un_essai_rate_compte_aussi(self):
        self.google.fichiers[f"{ID}1"] = self.google.reponse(b"", statut=503)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        vrai = drive.telecharger

        def telecharger(*arguments, **options):
            self.outil("importer_liens", fichiers=[{"lien": lien(1), "nom": "AFRICA-FLUTE.pdf"}])
            return vrai(*arguments, **options)

        with mock.patch.object(drive, "telecharger", side_effect=telecharger):
            self.worker()
        suivi = LienDrive.objects.get()
        self.assertEqual((suivi.etat, suivi.essais, suivi.nom), ("en_attente", 1, "AFRICA-FLUTE.pdf"))

    def test_ce_qui_est_redonne_apres_la_reception_est_dit_trop_tard(self):
        self.en_ligne(1)
        premiere = {"lien": lien(1), "nom": "AFRICA-FLUTE.pdf", "indications": {"titre": "Africa"}}
        self.outil("importer_liens", fichiers=[premiere])
        self.worker()
        self.assertNotIn("remarque", self.outil("importer_liens", fichiers=[premiere])["fichiers"][0])
        self.assertNotIn("remarque", self.outil("importer_liens", fichiers=[{"lien": lien(1)}])["fichiers"][0])
        [encore] = self.outil("importer_liens", fichiers=[{**premiere, "indications": {"titre": "Rosanna"}, "dossier": "7-ROSANNA"}])["fichiers"]
        self.assertIn("le dossier et les indications", encore["remarque"])
        self.assertNotIn("nom", encore["remarque"])
        self.assertIn("corriger_import", encore["remarque"])
        self.assertEqual(Import.objects.get().indications["valeurs"], {"titre": "Africa"})

    def test_une_panne_en_cours_de_liste_n_en_laisse_pas_la_moitie(self):
        """« Erreur interne » veut dire que rien n'a été demandé : Claude peut tout redonner."""
        vrai = liens.demander
        with (
            mock.patch.object(liens, "demander", side_effect=[mock.DEFAULT, OSError("panne")], wraps=vrai),
            self.assertLogs("connecteur.mcp_outils", "ERROR"),
        ):
            self.assertIn("Erreur interne", self.erreur("importer_liens", fichiers=[{"lien": lien(1)}, {"lien": lien(2)}]))
        self.assertFalse(LienDrive.objects.exists())
        self.assertFalse(Tache.objects.exists())

    def test_le_meme_contenu_par_un_autre_lien(self):
        contenu = pdf_partie(1)
        self.en_ligne(1, contenu)
        self.en_ligne(2, contenu)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}, {"lien": lien(2)}])
        self.worker()
        self.assertEqual(Import.objects.count(), 1)
        suivi = self.outil("lister_liens")["fichiers"]
        self.assertEqual(suivi[1]["etat"], "recu")
        self.assertIn("vient d'être reçu", suivi[1]["message"])
        # Rangé dans Originaux/ depuis : reconnu par son empreinte.
        services.traiter_arrivee(Import.objects.get())
        self.en_ligne(3, contenu)
        self.outil("importer_liens", fichiers=[{"lien": lien(3)}])
        self.worker()
        self.assertEqual(Import.objects.count(), 1)
        self.assertEqual(LienDrive.objects.get(identifiant=f"{ID}3").import_recu, Import.objects.get())


class EchecsTests(BaseLiens):
    def demander(self, reponse, numero=1):
        self.google.fichiers[f"{ID}{numero}"] = reponse
        self.outil("importer_liens", fichiers=[{"lien": lien(numero)}])

    def suivi(self, numero=1):
        return LienDrive.objects.get(identifiant=f"{ID}{numero}")

    def test_un_fichier_non_partage_est_refuse_puis_redemande(self):
        self.demander(self.google.non_partage)
        [tache] = self.worker()
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE)
        refus = self.outil("lister_liens", etat="refuse")["fichiers"][0]
        self.assertIn("pas partagé par lien", refus["message"])
        self.assertFalse(Import.objects.exists())
        self.assertFalse(Tache.objects.filter(etat=Tache.Etat.ATTENTE).exists())  # pas d'essai inutile
        self.assertEqual(self.outil("lister_imports", etat="erreur")["fichiers_google_drive"]["refuses"], 1)
        # La personne le partage, Claude redonne le lien.
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.worker()
        self.assertEqual(self.suivi().etat, "recu")

    def test_un_echec_passager_est_retente_un_nombre_borne_de_fois(self):
        self.demander(self.google.limite)
        maintenant = timezone.now()
        for essai, attente in enumerate(liens.ATTENTES, start=1):
            self.assertEqual(len(self.worker(heure=maintenant)), 1)
            self.assertEqual(self.worker(heure=maintenant), [])  # le suivant attend son heure
            suivi = self.suivi()
            self.assertEqual((suivi.etat, suivi.essais), ("en_attente", essai))
            self.assertGreater(suivi.prochain_essai, timezone.now() + attente - timedelta(seconds=30))
            maintenant = suivi.prochain_essai
        vu = self.outil("lister_liens")["fichiers"][0]
        self.assertIn("limite les téléchargements", vu["message"])
        self.assertIn("nouvel_essai", vu)
        self.worker(heure=maintenant)
        suivi = self.suivi()
        self.assertEqual(suivi.etat, "refuse")
        self.assertIn("5 essais n'ont pas suffi", suivi.message)
        self.assertFalse(Tache.objects.filter(etat=Tache.Etat.ATTENTE).exists())
        self.assertEqual(self.temporaires(), [])

    def test_un_echec_passager_puis_la_reussite(self):
        self.demander(self.google.reponse(b"", statut=503))
        self.worker()
        self.en_ligne(1)
        self.worker(heure=self.suivi().prochain_essai)
        self.assertEqual(self.suivi().etat, "recu")

    def test_un_echec_de_l_appli_est_borne_aussi(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        with mock.patch.object(services, "recevoir", side_effect=OSError(28, "plein")), self.assertLogs("connecteur.liens", "ERROR"):
            self.worker()
        self.assertEqual((self.suivi().etat, self.suivi().essais), ("en_attente", 1))
        self.assertIn("détail n°", self.suivi().message)
        self.assertEqual(self.temporaires(), [])

    def test_arret_du_nas_pendant_un_telechargement(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        Tache.objects.update(etat=Tache.Etat.EN_COURS)
        execution.remettre_interrompues()
        self.worker()
        self.assertEqual(self.suivi().etat, "recu")

    def test_un_fichier_qui_fait_tomber_le_worker_est_refuse_au_bout_de_quatre_fois(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        for essai in range(1, 5):
            Tache.objects.filter(type="importer_lien").update(etat=Tache.Etat.EN_COURS)
            execution.remettre_interrompues(plantage=True)
            if essai == 4:
                break
            # L'attente réelle est montrée, comme pour un échec passager : à Claude et sur la page Import.
            suivi = self.suivi()
            self.assertEqual((suivi.etat, suivi.prochain_essai), ("en_attente", Tache.objects.get().pas_avant))
            self.assertGreater(suivi.prochain_essai, timezone.now())
            vu = self.outil("lister_liens")["fichiers"][0]
            self.assertIn("s'est arrêté", vu["message"])
            self.assertIn("nouvel_essai", vu)
            self.assertFalse(liens.pour_la_page_import()["bientot"])
        self.assertEqual(self.suivi().etat, "refuse")
        self.assertIn("s'arrêter", self.suivi().message)

    def test_compte_desactive(self):
        self.en_ligne(1)
        self.outil("importer_liens", fichiers=[{"lien": lien(1)}])
        self.compte.is_active = False
        self.compte.save()
        self.worker()
        self.assertEqual((self.suivi().etat, self.suivi().message), ("refuse", liens.MESSAGE_COMPTE))
        self.assertEqual(self.google.recues, [])

    def test_un_fichier_trop_gros(self):
        with self.settings(PARTITIONS_TAILLE_MAX_FICHIER=1024 * 1024):
            self.demander(self.google.fichier(b"%PDF-1.4\n" + b"0" * 2 * 1024 * 1024))
            self.worker()
        self.assertIn("plus de 1 Mo", self.suivi().message)
        self.assertEqual(self.temporaires(), [])

    def test_lien_disparu(self):
        tache = taches.planifier("importer_lien", {"lien": "00000000-0000-0000-0000-000000000000"})
        self.assertEqual(execution.executer(tache).resultat, {"introuvable": True})


class SuiviTests(BaseLiens):
    def test_les_refuses_d_abord_et_par_pages(self):
        for numero, etat in enumerate(["recu", "en_attente", "refuse"]):
            LienDrive.objects.create(identifiant=f"{ID}{numero}", utilisateur=self.compte, nom=f"{etat}.pdf", etat=etat)
        self.assertEqual([f["etat"] for f in self.outil("lister_liens")["fichiers"]], ["refuse", "en_attente", "recu"])
        with mock.patch("connecteur.outils_envois.LIENS_LISTES_MAX", 2):
            page = self.outil("lister_liens")
            self.assertEqual((page["total"], len(page["fichiers"])), (3, 2))
            self.assertIn("decalage=2", page["remarque"])
            self.assertEqual(self.outil("lister_liens", decalage=2)["fichiers"][0]["etat"], "recu")
        self.assertIn("positif", self.erreur("lister_liens", decalage=-1))

    def test_la_page_import_montre_ce_qui_arrive_de_google_drive(self):
        self.client.force_login(self.compte)
        adresse = reverse("importation:liste")
        self.assertNotContains(self.client.get(adresse), "Google Drive")
        LienDrive.objects.create(identifiant=f"{ID}1", utilisateur=self.compte, nom="AFRICA-FLUTE.pdf")
        LienDrive.objects.create(
            identifiant=f"{ID}2", utilisateur=self.compte, nom="AFRICA-BASSON.pdf", etat="refuse", message=drive.MESSAGE_NON_PARTAGE, fini_le=timezone.now()
        )
        page = self.client.get(adresse)
        self.assertContains(page, "1 fichier de Google Drive à télécharger")
        self.assertContains(page, "AFRICA-BASSON.pdf")
        self.assertContains(page, "pas partagé par lien")
