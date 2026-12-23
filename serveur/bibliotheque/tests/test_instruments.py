"""Famille de pupitres d'un instrument (Instrument.groupe, §4.2) : la seule écriture est instruments.enregistrer."""
from django.test import TestCase

from bibliotheque import instruments
from bibliotheque.models import Historique, Instrument

from .outils import creer_compte, instrument


class GroupeTests(TestCase):
    def setUp(self):
        self.admin = creer_compte("administrateur")

    def enregistrer(self, objet, **valeurs):
        return instruments.enregistrer(objet, par=self.admin, via="web", **valeurs)

    def test_liste_de_depart(self):
        groupes = set(Instrument.objets_actifs.values_list("groupe", flat=True))
        self.assertIn("Saxophones", groupes)
        saxophones = Instrument.objets_actifs.filter(groupe="Saxophones")
        self.assertEqual(set(saxophones), set(Instrument.objets_actifs.filter(nom__startswith="Saxophone")))
        self.assertEqual(instrument("Piano").groupe, "")

    def test_un_seul_groupe_par_nom(self):
        piano = instrument("Piano")
        revision = piano.revision
        self.enregistrer(piano, groupe="  saxophones ")
        piano.refresh_from_db()
        self.assertEqual(piano.groupe, "Saxophones")  # rejoint l'écriture déjà connue
        self.assertGreater(piano.revision, revision)
        self.assertTrue(Historique.objects.filter(objet_uuid=piano.uuid).exists())
        self.enregistrer(piano, groupe="Claviers")
        self.enregistrer(instrument("Accordéon"), groupe="CLAVIERS")
        self.assertEqual(instrument("Accordéon").groupe, "Claviers")
        self.enregistrer(piano, groupe="")
        piano.refresh_from_db()
        self.assertEqual(piano.groupe, "")

    def test_noms_refuses(self):
        for groupe in ("x" * 51, "!!!"):
            with self.assertRaises(instruments.InstrumentRefuse):
                self.enregistrer(instrument("Piano"), groupe=groupe)
        self.assertEqual(instrument("Piano").groupe, "")
