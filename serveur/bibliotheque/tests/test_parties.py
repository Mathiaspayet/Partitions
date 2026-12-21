"""Nouvelle version d'une partie (architecture §4.1, §9) : parties.remplacer_partie."""
import uuid

from django.test import TestCase

from bibliotheque import corbeille, parties
from bibliotheque.models import Annotation, ChoixPartie, Historique, Partie

from .outils import creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie


class RemplacerPartieTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.ancienne = creer_partie(
            self.oeuvre,
            "Trompette",
            fichier=creer_fichier(nb_pages=2),
            transposition="sib",
            pupitre="2",
            libelle="Trompette 2 (solo)",
            rognage_independant=True,
            pages=[{**parties.page_vierge(), "rotation": 90}, {**parties.page_vierge(), "coupure": 0.5}],
            ordre_lecture=[0, 1, 0, 1],
        )
        self.annotation = Annotation(utilisateur=self.camille, partie=self.ancienne, page=0, type="trait", donnees={})
        self.annotation.save()

    def remplacer(self, nb_pages=2, **options):
        return parties.remplacer_partie(self.ancienne, creer_fichier(nb_pages=nb_pages), par=self.camille, via="web", **options)

    def test_meme_nombre_de_pages(self):
        nouvelle = self.remplacer()
        self.ancienne.refresh_from_db()
        self.assertEqual(self.ancienne.remplacee_par, nouvelle)
        self.assertFalse(self.ancienne.supprime)
        for champ in ("oeuvre_id", "instrument_id", "transposition", "pupitre", "libelle", "rognage_independant"):
            self.assertEqual(getattr(nouvelle, champ), getattr(self.ancienne, champ), champ)
        self.assertEqual(nouvelle.pages, self.ancienne.pages)
        self.assertEqual(nouvelle.ordre_lecture, [0, 1, 0, 1])
        self.assertNotEqual(nouvelle.fichier_id, self.ancienne.fichier_id)
        # Les annotations restent sur l'ancienne version, intactes.
        self.annotation.refresh_from_db()
        self.assertEqual(self.annotation.partie, self.ancienne)
        ligne = Historique.objects.get(action="remplacer")
        self.assertEqual(ligne.objet_uuid, nouvelle.uuid)
        self.assertTrue(ligne.details["pages_recopiees"])

    def test_autre_nombre_de_pages(self):
        nouvelle = self.remplacer(nb_pages=3)
        self.assertEqual(nouvelle.pages, [parties.page_vierge()] * 3)
        self.assertIsNone(nouvelle.ordre_lecture)

    def test_uuid_et_pages_fournis(self):
        identifiant = uuid.uuid4()
        pages = [{**parties.page_vierge(), "rognage_auto": [0.1, 0.1, 0.9, 0.9]}] * 2
        nouvelle = self.remplacer(uuid=identifiant, pages=pages)
        self.assertEqual(nouvelle.uuid, identifiant)
        self.assertEqual(nouvelle.pages, pages)

    def test_les_choix_suivent_la_nouvelle_version(self):
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=creer_ensemble(), partie=self.ancienne)
        choix.save()
        revision = choix.revision
        nouvelle = self.remplacer()
        choix.refresh_from_db()
        self.assertEqual(choix.partie, nouvelle)
        self.assertGreater(choix.revision, revision)

    def test_refus(self):
        nouvelle = self.remplacer()
        with self.assertRaises(parties.RemplacementImpossible):
            self.remplacer()  # l'ancienne est déjà remplacée
        with self.assertRaises(parties.RemplacementImpossible):
            parties.remplacer_partie(nouvelle, nouvelle.fichier, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(nouvelle, par=self.camille, via="web")
        with self.assertRaises(parties.RemplacementImpossible):
            parties.remplacer_partie(nouvelle, creer_fichier(), par=self.camille, via="web")
        self.assertEqual(Partie.objects.filter(oeuvre=self.oeuvre).count(), 2)
