"""
SFI-04 : une validation qui échoue en cours de route ne laisse aucun PDF sous Bibliothèque/.

valider() extrait et rend TOUTES les parties (dans <DONNEES>/tmp/validation-<n>/, effaçable §3.6 b,
pas en mémoire pour ne pas recréer SFI-01) avant d'écrire la première dans Bibliothèque/. Sinon le
PDF de la partie 1 restait sans ligne Fichier, gardait le nom standard, et la bonne copie déposée
ensuite prenait « (2) ».
"""
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase

from bibliotheque import fichiers
from bibliotheque.models import Fichier
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie, proposition, segment_propose


def pdf_de_bibliotheque(racine):
    dossier = Path(racine) / fichiers.DOSSIER_BIBLIOTHEQUE
    return sorted(str(chemin.relative_to(racine)) for chemin in dossier.rglob("*.pdf")) if dossier.is_dir() else []


def temporaires_de_validation():
    dossier = Path(settings.PARTITIONS_DONNEES) / "tmp"
    return sorted(chemin.name for chemin in dossier.glob("validation-*")) if dossier.is_dir() else []


class ValidationSansOrphelinTests(ImportsDEssai, TestCase):
    def deux_parties(self):
        return self.import_a_verifier(
            pdf_partie(4, graine=71),
            "Marche.pdf",
            proposition_=proposition(
                segments=[
                    segment_propose(0, 1, pupitre="1"),
                    segment_propose(2, 3, pupitre="2"),
                ]
            ),
        )

    def test_rendu_qui_echoue_sur_la_partie_2_rien_sous_bibliotheque(self):
        imp = self.deux_parties()
        vrai_rendu = services.verifier_rendu
        appels = []

        def rendu(contenu, description):
            appels.append(description)
            if len(appels) == 2:
                raise services.ValidationImpossible(f"La page 1 de {description} ne s'affiche pas.")
            return vrai_rendu(contenu, description)

        with mock.patch("importation.services.verifier_rendu", side_effect=rendu):
            with self.assertRaises(services.ValidationImpossible):
                services.valider(imp, None, par=None, via="web")
        self.assertEqual(len(appels), 2)
        self.assertEqual(pdf_de_bibliotheque(self.bibliotheque), [], "Aucun PDF orphelin sous Bibliothèque/.")
        self.assertEqual(Fichier.objects.count(), 0)
        self.assertEqual(temporaires_de_validation(), [], "Le dossier temporaire est retiré.")

        # L'import est écarté, une copie réimprimée est validée : elle prend le nom standard.
        services.ecarter(imp, par=None, via="web")
        bonne = self.deux_parties()
        services.valider(bonne, None, par=None, via="web")
        self.assertEqual(
            pdf_de_bibliotheque(self.bibliotheque),
            [
                "Bibliothèque/Marche des Volontaires (Louis Ganne)/Marche des Volontaires - Clarinette en Sib 1.pdf",
                "Bibliothèque/Marche des Volontaires (Louis Ganne)/Marche des Volontaires - Clarinette en Sib 2.pdf",
            ],
        )

    def test_validation_reussie_ne_laisse_pas_de_temporaire(self):
        imp = self.deux_parties()
        services.valider(imp, None, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual(len(pdf_de_bibliotheque(self.bibliotheque)), 2)
        self.assertEqual(temporaires_de_validation(), [])
        # Les PDF rangés sont exactement ceux que la base décrit (empreinte, taille).
        for fichier in Fichier.objects.all():
            absolu = fichiers.chemin_absolu(fichier.chemin)
            self.assertEqual(absolu.stat().st_size, fichier.taille)
            self.assertEqual(fichiers.sha256_fichier(absolu), fichier.sha256)

    def test_relancee_apres_un_arret_reprend_les_fichiers_deja_ecrits(self):
        """Arrêt brutal pendant l'écriture (après la partie 1) : la relance ne crée pas de « (2) »."""
        imp = self.deux_parties()
        vrai = services._ranger_fichier
        appels = []

        def ranger(*args, **kwargs):
            appels.append(1)
            if len(appels) == 2:
                raise OSError("arrêt simulé")
            return vrai(*args, **kwargs)

        with mock.patch("importation.services._ranger_fichier", side_effect=ranger):
            with self.assertRaises(OSError):
                services.valider(imp, None, par=None, via="web")
        self.assertEqual(len(pdf_de_bibliotheque(self.bibliotheque)), 1)
        self.assertEqual(temporaires_de_validation(), [])
        imp.refresh_from_db()
        services.valider(imp, None, par=None, via="web")
        self.assertEqual(len(pdf_de_bibliotheque(self.bibliotheque)), 2)
        self.assertFalse(any("(2)" in chemin for chemin in pdf_de_bibliotheque(self.bibliotheque)))
