"""
Réimporter une partition qui a quitté la bibliothèque (architecture §4.0.5 et §4.2).

- Une partie dont la corbeille a été vidée : son PDF reste dans Corbeille/ (aide « En cas de
  problème »). Le redéposer (déplacé ou copié) doit la faire revenir sous Bibliothèque/, avec un
  Fichier « présent » : la validation ne reprend jamais tel quel un Fichier « corbeille ».
- Le fichier d'origine d'une œuvre supprimée puis purgée (corbeille vidée) peut être réimporté : c'est
  le seul moyen de redécouper une partition validée par erreur.
- « Reprendre » un doublon dit où est vraiment le fichier.
"""
import os

from django.test import TestCase

from bibliotheque import corbeille, fichiers
from bibliotheque.models import Fichier, Historique, Partie
from exploitation import verification
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    pdf_partie,
    proposition,
    segment_propose,
)


class ReimportApresCorbeilleTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        fichiers.creer_arborescence()

    def valider_puis_purger(self, contenu=None, nom="marche.pdf"):
        """Un import validé (1 partie de 2 pages), son œuvre mise à la corbeille, la corbeille vidée."""
        imp = self.import_a_verifier(contenu or pdf_partie(2), nom)
        services.valider(imp, None, par=None, via="web")
        partie = Partie.objets_actifs.get()
        fichier = partie.fichier
        corbeille.mettre_a_la_corbeille(partie.oeuvre, par=None, via="web")
        corbeille.vider_corbeille(par=None)
        fichier.refresh_from_db()
        self.assertEqual(fichier.etat, Fichier.Etat.CORBEILLE)
        self.assertTrue(fichier.chemin.startswith(f"{fichiers.DOSSIER_CORBEILLE}/"))
        imp.refresh_from_db()
        return imp, fichier

    def reimporter(self, contenu, nom):
        """Comme un envoi web ; la reconnaissance proposerait la même partie (écrite à la main ici)."""
        imp = self.recevoir_et_ranger(contenu, nom)
        self.assertEqual(imp.etat, Import.Etat.ANALYSE, imp.message)
        imp.analyse = analyse_ecrite(imp.nb_pages)
        imp.proposition = proposition(segments=[segment_propose(0, imp.nb_pages - 1)])
        imp.etat = Import.Etat.A_VERIFIER
        imp.save()
        return imp

    def verifier_partie_revenue(self, fichier):
        partie = Partie.objets_actifs.get()
        self.assertEqual(partie.fichier_id, fichier.pk, "Même empreinte : la même ligne Fichier est reprise.")
        fichier.refresh_from_db()
        self.assertEqual(fichier.etat, Fichier.Etat.OK)
        self.assertTrue(fichier.chemin.startswith(f"{fichiers.DOSSIER_BIBLIOTHEQUE}/"), fichier.chemin)
        self.assertTrue(fichiers.chemin_absolu(fichier.chemin).is_file())
        self.assertEqual(fichiers.sha256_fichier(fichiers.chemin_absolu(fichier.chemin)), fichier.sha256)
        self.assertTrue(Historique.objects.filter(action="fichier_retabli").exists(), "Le retour est tracé.")
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["ok"], 1, resultat["resume"])
        return partie

    def test_pdf_deplace_hors_de_la_corbeille_puis_redepose(self):
        _imp, fichier = self.valider_puis_purger()
        dans_la_corbeille = fichiers.chemin_absolu(fichier.chemin)
        octets = dans_la_corbeille.read_bytes()
        os.unlink(dans_la_corbeille)  # la personne le DÉPLACE vers son ordinateur
        imp2 = self.reimporter(octets, dans_la_corbeille.name)
        services.valider(imp2, None, par=None, via="web")
        self.verifier_partie_revenue(fichier)

    def test_copie_du_pdf_de_la_corbeille_redeposee(self):
        _imp, fichier = self.valider_puis_purger()
        dans_la_corbeille = fichiers.chemin_absolu(fichier.chemin)
        imp2 = self.reimporter(dans_la_corbeille.read_bytes(), dans_la_corbeille.name)
        services.valider(imp2, None, par=None, via="web")
        self.verifier_partie_revenue(fichier)
        self.assertTrue(dans_la_corbeille.is_file(), "Le PDF de Corbeille/ n'est jamais effacé.")
        trace = Historique.objects.filter(action="fichier_retabli").latest("id")
        self.assertIn("Bibliothèque/", trace.resume)

    def test_validation_relancee_ne_cree_pas_de_second_fichier(self):
        _imp, fichier = self.valider_puis_purger()
        dans_la_corbeille = fichiers.chemin_absolu(fichier.chemin)
        imp2 = self.reimporter(dans_la_corbeille.read_bytes(), dans_la_corbeille.name)
        services.valider(imp2, None, par=None, via="web")
        services.valider(Import.objects.get(pk=imp2.pk), None, par=None, via="web")
        dossier = fichiers.chemin_absolu(Partie.objets_actifs.get().fichier.chemin).parent
        self.assertEqual(len([nom for nom in os.listdir(dossier) if nom.endswith(".pdf")]), 1)

    def test_original_d_une_oeuvre_purgee_peut_etre_reimporte(self):
        imp, _fichier = self.valider_puis_purger()
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes()
        imp2 = self.recevoir_et_ranger(original, "marche-a-redecouper.pdf")
        self.assertEqual(imp2.etat, Import.Etat.ANALYSE, imp2.message)

    def test_original_d_une_oeuvre_a_la_corbeille_reste_un_doublon(self):
        imp = self.import_a_verifier(pdf_partie(2), "marche.pdf")
        services.valider(imp, None, par=None, via="web")
        corbeille.mettre_a_la_corbeille(Partie.objets_actifs.get().oeuvre, par=None, via="web")
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes()
        imp2 = self.recevoir_et_ranger(original, "marche-encore.pdf")
        self.assertEqual(imp2.etat, Import.Etat.ECARTE)
        self.assertIn("corbeille", imp2.message)
        self.assertIn("restaur", imp2.message)

    def test_original_d_une_oeuvre_active_reste_un_doublon(self):
        imp = self.import_a_verifier(pdf_partie(2), "marche.pdf")
        services.valider(imp, None, par=None, via="web")
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes()
        imp2 = self.recevoir_et_ranger(original, "marche-encore.pdf")
        self.assertEqual(imp2.etat, Import.Etat.ECARTE)
        self.assertIn("déjà dans la bibliothèque", imp2.message)
        self.assertIn("Marche des Volontaires", imp2.message)


class ReprendreUnDoublonTests(ImportsDEssai, TestCase):
    def test_reprendre_dit_ou_est_le_fichier(self):
        premier = self.recevoir_et_ranger(pdf_partie(2), "marche.pdf")
        self.assertEqual(premier.etat, Import.Etat.ANALYSE)
        second = self.recevoir_et_ranger(pdf_partie(2), "marche (copie).pdf")
        self.assertEqual(second.etat, Import.Etat.ECARTE)
        with self.assertRaises(services.PropositionInvalide) as contexte:
            services.reprendre(second, par=None, via="web")
        self.assertIn("déjà été reçu", str(contexte.exception))
        self.assertIn("marche.pdf", str(contexte.exception))
        self.assertNotIn("déjà dans la bibliothèque", str(contexte.exception))

    def test_un_doublon_dont_l_original_a_ete_purge_peut_etre_repris(self):
        fichiers.creer_arborescence()
        imp = self.import_a_verifier(pdf_partie(2), "marche.pdf")
        services.valider(imp, None, par=None, via="web")
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes()
        second = self.recevoir_et_ranger(original, "marche (copie).pdf")
        self.assertEqual(second.etat, Import.Etat.ECARTE)
        corbeille.mettre_a_la_corbeille(Partie.objets_actifs.get().oeuvre, par=None, via="web")
        corbeille.vider_corbeille(par=None)
        services.reprendre(second, par=None, via="web")
        second.refresh_from_db()
        self.assertEqual(second.etat, Import.Etat.ANALYSE)


class PdfDeLaBibliothequeGlisseDansAImporterTests(ImportsDEssai, TestCase):
    """
    Le PDF d'une partie est glissé de Bibliothèque/ vers « À importer » (pour le réimporter, ou par
    erreur). Le dépôt le range dans Originaux/ (règle d'or n° 1) et l'écarte comme doublon : la copie
    de la bibliothèque, qui manque maintenant, est aussitôt remise à sa place depuis cet original.
    """

    def setUp(self):
        super().setUp()
        fichiers.creer_arborescence()
        imp = self.import_a_verifier(pdf_partie(2), "marche.pdf")
        services.valider(imp, None, par=None, via="web")
        self.partie = Partie.objets_actifs.get()
        self.fichier = self.partie.fichier
        self.chemin_avant = self.fichier.chemin

    def glisser_dans_a_importer(self):
        import time

        from importation import depot

        source = fichiers.chemin_absolu(self.fichier.chemin)
        cible = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER / source.name
        os.rename(source, cible)  # glisser-déposer dans File Station (même partage : un déplacement)
        maintenant = time.time()
        os.utime(cible, (maintenant - 60, maintenant - 60))
        surveillance = depot.Surveillance()
        crees = surveillance.passage(maintenant) + surveillance.passage(maintenant)
        self.assertEqual(len(crees), 1)
        return crees[0]

    def test_la_copie_de_la_bibliotheque_est_remise_a_sa_place(self):
        imp = self.glisser_dans_a_importer()
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertIn("remise à sa place", imp.message)
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.etat, Fichier.Etat.OK)
        self.assertEqual(self.fichier.chemin, self.chemin_avant)
        self.assertEqual(fichiers.sha256_fichier(fichiers.chemin_absolu(self.fichier.chemin)), self.fichier.sha256)
        # L'original reçu reste tel quel dans Originaux/.
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"])
        self.assertEqual(fichiers.sha256_fichier(original), self.fichier.sha256)
        self.assertTrue(Historique.objects.filter(action="fichier_retrouve").exists())
        # La vérification et la tablette le trouvent.
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["manquants"], [])
        from synchro import fichiers as synchro_fichiers

        flux, _taille, _fichier = synchro_fichiers.ouvrir_fichier(self.fichier.sha256)
        flux.close()

    def test_la_verification_recopie_un_fichier_parti_dans_originaux(self):
        # État laissé par une version précédente : le PDF n'est plus que dans Originaux/.
        original_rel = fichiers.deplacer(
            self.fichier.chemin, fichiers.chemin_original("Marche des Volontaires - Clarinette en Sib 1.pdf")
        )
        Import.objects.create(
            source=Import.Source.DEPOT,
            nom_origine="Marche des Volontaires - Clarinette en Sib 1.pdf",
            originaux=[{"chemin": original_rel, "sha256": self.fichier.sha256, "taille": self.fichier.taille}],
            etat=Import.Etat.ECARTE,
        )
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["manquants"], [], resultat["resume"])
        self.fichier.refresh_from_db()
        self.assertEqual(self.fichier.etat, Fichier.Etat.OK)
        self.assertTrue(self.fichier.chemin.startswith(f"{fichiers.DOSSIER_BIBLIOTHEQUE}/"))
        self.assertTrue(fichiers.chemin_absolu(self.fichier.chemin).is_file())
        self.assertTrue(fichiers.chemin_absolu(original_rel).is_file(), "L'original n'est jamais touché.")
        # Le lendemain, tout est en ordre.
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["ok"], 1)
        self.assertEqual(resultat["retrouves"], [])
