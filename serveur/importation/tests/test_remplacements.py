"""
« Nouvelle version d'une partie existante » (cahier des charges I8, architecture §5.2) : c'est une
option que la personne choisit, sur la page de vérification, pour une partie de l'œuvre existante
rattachée. Jamais un remplacement caché (œuvre détachée), jamais une partie d'une autre œuvre, jamais
un remplacement par « Valider les imports sûrs », jamais un autre arrangement rattaché tout seul.
"""
import json

from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import Oeuvre, Partie
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie

from importation import services
from importation.decoupage import proposer
from importation.models import Import
from importation.tests.test_decoupage import CLARINETTE_1, analyse, page
from importation.tests.test_services_outils import (
    ImportsDEssai,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)

JSON = {"HTTP_ACCEPT": "application/json"}


class RemplacementCacheTests(ImportsDEssai, TestCase):
    """« Créer plutôt une nouvelle œuvre » après un rattachement : la partie P ne doit pas être remplacée."""

    def setUp(self):
        super().setUp()
        self.defile = creer_oeuvre("Défilé de printemps", compositeur="Jean Martin")
        self.p = creer_partie(self.defile, "Clarinette", transposition="sib", pupitre="1")

    def proposition_envoyee(self, existante, remplace):
        """Ce que la page envoie : œuvre détachée (existante=None) mais remplace resté dans le segment."""
        return proposition(
            oeuvres=[oeuvre_proposee("o1", titre="Marche (édition 2026)", compositeur="", existante=existante)],
            segments=[segment_propose(0, 1, remplace=remplace)],
        )

    def test_nouvelle_oeuvre_ne_remplace_aucune_partie(self):
        imp = self.import_a_verifier(pdf_partie(2, graine=31), "Marche 2026.pdf",
                                     proposition_=self.proposition_envoyee(None, str(self.p.uuid)))
        services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE, imp.message)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.remplacee_par, "P n'est pas remplacée.")
        nouvelle_oeuvre = Oeuvre.objets_actifs.get(titre="Marche (édition 2026)")
        self.assertEqual(Partie.objets_actifs.filter(oeuvre=nouvelle_oeuvre).count(), 1, "La partie est dans la nouvelle œuvre.")
        self.assertEqual(list(Partie.objets_actifs.filter(oeuvre=self.defile)), [self.p])

    def test_partie_d_une_autre_oeuvre_refusee(self):
        autre = creer_partie(creer_oeuvre("Valse"), "Clarinette", transposition="sib", pupitre="1")
        imp = self.import_a_verifier(pdf_partie(2, graine=32), "Defile.pdf",
                                     proposition_=self.proposition_envoyee(str(self.defile.uuid), str(autre.uuid)))
        self.client.force_login(creer_compte())
        reponse = self.client.post(
            reverse("importation:enregistrer", args=[imp.uuid]),
            data=json.dumps({"proposition": imp.proposition}),
            content_type="application/json",
            **JSON,
        )
        self.assertEqual(reponse.status_code, 422)
        self.assertIn("n'appartient pas au morceau choisi", reponse.json()["message"])
        autre.refresh_from_db()
        self.assertIsNone(autre.remplacee_par)

    def test_nouvelle_version_choisie_dans_l_oeuvre_rattachee(self):
        imp = self.import_a_verifier(pdf_partie(2, graine=33), "Defile v2.pdf",
                                     proposition_=self.proposition_envoyee(str(self.defile.uuid), str(self.p.uuid)))
        services.executer_validation(imp, par=None, via="web")
        self.p.refresh_from_db()
        self.assertIsNotNone(self.p.remplacee_par, "Le choix explicite de la personne reste possible.")


class ValidationEnMasseTests(ImportsDEssai, TestCase):
    def test_un_remplacement_n_est_jamais_sur(self):
        oeuvre = creer_oeuvre("Défilé de printemps")
        ancienne = creer_partie(oeuvre, "Clarinette", transposition="sib", pupitre="1")
        sure = proposition(
            oeuvres=[oeuvre_proposee("o1", existante=str(oeuvre.uuid))],
            segments=[segment_propose(0, 1, confiance=1.0)],
        )
        imp = self.import_a_verifier(pdf_partie(2, graine=34), "Defile.pdf", proposition_=sure)
        self.assertTrue(services.est_sur(imp, 0.9))
        imp.proposition["segments"][0]["remplace"] = str(ancienne.uuid)
        imp.save(update_fields=["proposition"])
        self.assertFalse(services.est_sur(imp, 0.9), "Un remplacement se confirme à l'œil.")
        self.assertNotIn(imp, services.imports_surs(0.9))
        imp.proposition["segments"][0]["ecarte"] = True
        imp.proposition["segments"].append(segment_propose(1, 1, confiance=1.0))
        imp.proposition["segments"][0]["fin"] = 0
        self.assertTrue(services.est_sur(imp, 0.9), "Une partie écartée ne remplace rien.")


class AutreArrangementTests(TestCase):
    def setUp(self):
        self.africa = creer_oeuvre("Africa", compositeur="David Paich", arrangeur="Jean Martin")
        self.ancienne = creer_partie(self.africa, "Clarinette", transposition="sib", pupitre="1")

    def proposer_avec_arrangeur(self, arrangeur):
        return proposer(
            analyse(page(instrument=CLARINETTE_1, titre="Africa", compositeur="David Paich", arrangeur=arrangeur, debut=0.9)),
            "africa.pdf",
            oeuvres_connues=services.oeuvres_connues(),
        )

    def test_autre_arrangeur_pas_de_rattachement_automatique(self):
        resultat = self.proposer_avec_arrangeur("Paul Durand")
        oeuvre = resultat["oeuvres"][0]
        self.assertIsNone(oeuvre["existante"])
        self.assertEqual([c["uuid"] for c in oeuvre["candidats"]], [str(self.africa.uuid)], "Reste proposée comme candidat.")
        self.assertIsNone(resultat["segments"][0]["remplace"])

    def test_meme_arrangeur_ou_aucun_lu_rattache(self):
        for arrangeur in ("Jean Martin", "J. Martin", None):
            with self.subTest(arrangeur=arrangeur):
                resultat = self.proposer_avec_arrangeur(arrangeur)
                self.assertEqual(resultat["oeuvres"][0]["existante"], str(self.africa.uuid))
                self.assertEqual(resultat["segments"][0]["remplace"], str(self.ancienne.uuid))

    def test_arrangeur_lu_mais_inconnu_de_l_oeuvre(self):
        self.africa.arrangeur = ""
        self.africa.save()
        resultat = self.proposer_avec_arrangeur("Paul Durand")
        self.assertIsNone(resultat["oeuvres"][0]["existante"], "Peut-être un autre arrangement : la personne choisit.")
