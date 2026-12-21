"""
Arrêt brutal pendant la réception d'un fichier (architecture §3.4, §10.1) : un import pris par le
worker lui-même (dépôt « À importer » ou dossier du NAS) ne reste jamais « reçu » sans suite, et un
envoi repris après la copie de son original n'est ni copié ni noté deux fois.

La coupure est simulée par une exception qui n'est pas une Exception (comme un SIGKILL, rien ne la
rattrape) : seul ce qui a été validé en base avant elle existe encore au « redémarrage ».
"""
import os
import time
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings

from bibliotheque import fichiers
from bibliotheque.models import Tache
from exploitation import execution
from exploitation.tests.test_worker import AvecSigneDeVie, SurveillanceMuette
from exploitation.worker import Worker

from importation import depot, dossier, services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    oeuvre_proposee,
    pdf_partie,
    reconnaissance_simulee,
    segment_propose,
)


class Coupure(BaseException):
    """Le processus est tué : aucune ligne de code ne rattrape cette « exception »."""


def taches_de_reception(imp):
    return Tache.objects.filter(type="recevoir_arrivee", parametres__import=str(imp.uuid))


class CoupureDansLaPreparationTests(AvecSigneDeVie, ImportsDEssai, TestCase):
    def redemarrer_et_vider_la_file(self):
        """Ce que fait le worker relancé : démarrage, puis toutes les tâches de la file."""
        Worker(surveillance=SurveillanceMuette(), serveur_interne=False).demarrer()
        analyse = analyse_ecrite(1)
        rendue = {"oeuvres": [oeuvre_proposee()], "segments": [segment_propose(0, 0, instrument="Trompette", confiance=0.9)]}
        with reconnaissance_simulee(analyse, rendue):
            for _tour in range(10):
                tache = execution.prendre_prochaine()
                if tache is None:
                    break
                execution.executer(tache)

    def test_depot_tue_pendant_la_preparation(self):
        a_importer = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER / "Marche"
        a_importer.mkdir(parents=True)
        chemin = a_importer / "scan.pdf"
        contenu = pdf_partie(1)
        chemin.write_bytes(contenu)
        vieux = time.time() - 60
        os.utime(chemin, (vieux, vieux))

        with mock.patch.object(services, "preparer", side_effect=Coupure), self.assertRaises(Coupure):
            depot.prendre(chemin, "Marche/scan.pdf")
        imp = Import.objects.get()
        self.assertEqual(imp.etat, Import.Etat.RECU)
        self.assertFalse(chemin.exists(), "Le fichier est déjà rangé dans Originaux/.")
        self.assertEqual(taches_de_reception(imp).get().etat, Tache.Etat.ATTENTE, "La reprise est prévue avec l'Import.")

        self.redemarrer_et_vider_la_file()
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER, imp.message)
        self.assertEqual(len(imp.originaux), 1)
        self.assertEqual(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes(), contenu)

    def test_dossier_tue_pendant_la_preparation(self):
        nas = self.dossier_temporaire / "nas"
        harmonie = nas / "volume1" / "musique" / "Harmonie"
        harmonie.mkdir(parents=True)
        (harmonie / "Valse.pdf").write_bytes(pdf_partie(1, graine=4))
        with override_settings(PARTITIONS_RACINE_NAS=nas, PARTITIONS_PARTAGES=["/volume1/musique"]):
            with mock.patch.object(services, "preparer", side_effect=Coupure), self.assertRaises(Coupure):
                dossier.importer("/volume1/musique/Harmonie")
            imp = Import.objects.get()
            self.assertEqual(taches_de_reception(imp).get().etat, Tache.Etat.ATTENTE)
            # L'import du dossier relancé saute ce fichier (déjà connu) : c'est la tâche qui le reprend.
            self.assertEqual(dossier.importer("/volume1/musique/Harmonie")["deja_connus"], 1)
        self.redemarrer_et_vider_la_file()
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER, imp.message)

    def test_preparation_normale_close_la_tache_de_reception(self):
        chemin = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER / "Marche.pdf"
        chemin.parent.mkdir(parents=True)
        chemin.write_bytes(pdf_partie(1))
        imp = depot.prendre(chemin, "Marche.pdf")
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        tache = taches_de_reception(imp).get()
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, "Rien ne reste en attente dans la file.")
        self.assertEqual(tache.resultat, {"deja_fait": True})

    def test_filet_au_demarrage_pour_un_import_recu_sans_tache(self):
        # Import laissé « reçu » sans tâche par une version précédente (le cas du rapport).
        orphelin = self.recevoir_et_ranger(pdf_partie(1, graine=7), "Orphelin.pdf")
        Import.objects.filter(pk=orphelin.pk).update(etat=Import.Etat.RECU)
        Tache.objects.all().delete()
        # Un groupe de photos encore ouvert (aucun original) n'est pas touché.
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        # Un import dont la tâche de réception est en erreur attend qu'on la relance (page État).
        en_erreur = self.recevoir_et_ranger(pdf_partie(1, graine=8), "Erreur.pdf")
        Import.objects.filter(pk=en_erreur.pk).update(etat=Import.Etat.RECU)
        taches_de_reception(en_erreur).update(etat=Tache.Etat.ERREUR)

        with self.assertLogs("importation.services", "WARNING"):
            self.assertEqual(services.reprendre_receptions_interrompues(), 1)
        self.assertEqual(taches_de_reception(orphelin).get().etat, Tache.Etat.ATTENTE)
        self.assertFalse(taches_de_reception(groupe).exists())
        self.assertEqual(taches_de_reception(en_erreur).count(), 1)
        self.assertEqual(services.reprendre_receptions_interrompues(), 0, "Pas de seconde tâche.")

        self.redemarrer_et_vider_la_file()
        orphelin.refresh_from_db()
        self.assertEqual(orphelin.etat, Import.Etat.A_VERIFIER)
        self.assertEqual(taches_de_reception(orphelin).count(), 1)


class CoupureAvantLEffacementDeLArriveeTests(ImportsDEssai, TestCase):
    """Défaut : la copie est notée, mais le processus est tué avant d'effacer l'arrivée (§3.6 c)."""

    def originaux_sur_le_disque(self):
        dossier = self.bibliotheque / fichiers.DOSSIER_ORIGINAUX
        return sorted(chemin.name for chemin in dossier.rglob("*") if chemin.is_file())

    def test_envoi_repris_sans_seconde_copie(self):
        imp = services.recevoir(pdf_partie(2), "Africa.pdf", source=Import.Source.WEB, utilisateur=None)
        with mock.patch.object(fichiers, "supprimer_arrivee", side_effect=Coupure), self.assertRaises(Coupure):
            services.traiter_arrivee(imp)
        imp.refresh_from_db()
        self.assertEqual(len(imp.originaux), 1)
        self.assertEqual(len(services.fichiers_arrives(imp)), 1, "L'arrivée est restée.")

        services.traiter_arrivee(imp)  # la tâche reprise par le worker
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ANALYSE, imp.message)
        self.assertEqual(len(imp.originaux), 1, "Un seul original noté.")
        self.assertEqual(self.originaux_sur_le_disque(), ["Africa.pdf"], "Pas de « Africa (2).pdf ».")
        self.assertEqual(services.fichiers_arrives(imp), [])

    def test_groupe_de_photos_repris_sans_page_en_double(self):
        from importation.tests.test_services_outils import jpeg

        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        for numero, couleur in ((1, (10, 10, 10)), (2, (200, 200, 200))):
            services.recevoir(jpeg(couleur=couleur), f"IMG_{numero}.jpg", source=Import.Source.WEB, utilisateur=None, groupe=groupe.uuid)
        services.terminer_groupe(groupe, par=None)
        vrai = fichiers.supprimer_arrivee
        appels = []

        def tuer_au_premier(chemin, **options):
            appels.append(chemin)
            if len(appels) == 1:
                raise Coupure
            return vrai(chemin, **options)

        with mock.patch.object(fichiers, "supprimer_arrivee", side_effect=tuer_au_premier), self.assertRaises(Coupure):
            services.traiter_arrivee(groupe)
        services.traiter_arrivee(groupe)
        groupe.refresh_from_db()
        self.assertEqual(groupe.etat, Import.Etat.ANALYSE, groupe.message)
        self.assertEqual([Path(o["chemin"]).name for o in groupe.originaux], ["IMG_1.jpg", "IMG_2.jpg"])
        self.assertEqual(groupe.nb_pages, 2)

    def test_meme_photo_envoyee_deux_fois_dans_un_groupe(self):
        from importation.tests.test_services_outils import jpeg

        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        photo = jpeg()
        for nom in ("IMG_1.jpg", "IMG_1 copie.jpg"):
            services.recevoir(photo, nom, source=Import.Source.WEB, utilisateur=None, groupe=groupe.uuid)
        services.terminer_groupe(groupe, par=None)
        services.traiter_arrivee(groupe)
        groupe.refresh_from_db()
        self.assertEqual(groupe.etat, Import.Etat.ANALYSE, groupe.message)
        self.assertEqual(len(groupe.originaux), 1)
        self.assertEqual(groupe.nb_pages, 1)
        self.assertEqual(services.fichiers_arrives(groupe), [])
