"""
bibliotheque.fiches (architecture §8.2 et §9) : la façon commune d'écrire une fiche corrigée sur une
page restée ouverte (œuvre, formation, partie...) sans remettre ce qui a changé ailleurs entre-temps.
"""
from django.test import TestCase

from bibliotheque import corbeille, fiches
from bibliotheque.models import Historique, Oeuvre
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre


class ModifierUneFicheTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Libertango", compositeur="Piazzola", arrangeur="")

    def ailleurs(self, **champs):
        """Une autre écriture (Claude, l'autre compte) sur la même ligne, faite après la lecture de la page."""
        autre = Oeuvre.objects.get(pk=self.oeuvre.pk)
        for nom, valeur in champs.items():
            setattr(autre, nom, valeur)
        autre.save()

    def test_seuls_les_champs_modifies_sont_ecrits(self):
        """Un objet lu avant une autre écriture ne la remet pas à l'ancienne valeur (save() complet évité)."""
        perime = Oeuvre.objects.get(pk=self.oeuvre.pk)
        self.ailleurs(compositeur="Piazzolla")
        champs = fiches.modifier(perime, {"arrangeur": "J. Dupont"}, par=self.camille, via="web", resume="Fiche modifiée ({champs}).")
        self.assertEqual(list(champs), ["arrangeur"])
        self.assertEqual(champs.conflits, [])
        self.oeuvre.refresh_from_db()
        self.assertEqual((self.oeuvre.compositeur, self.oeuvre.arrangeur), ("Piazzolla", "J. Dupont"))
        # L'objet reçu est remis à l'état écrit sur le NAS.
        self.assertEqual((perime.compositeur, perime.revision), ("Piazzolla", self.oeuvre.revision))

    def test_un_champ_non_touche_n_est_pas_ecrit(self):
        self.ailleurs(compositeur="Piazzolla")
        base = {"titre": "Libertango", "compositeur": "Piazzola"}
        champs = fiches.modifier(
            self.oeuvre, {"titre": "Libertango !", "compositeur": "Piazzola"}, base=base, par=self.camille, via="web",
            resume="Fiche modifiée ({champs}).",
        )
        self.assertEqual(list(champs), ["titre"])
        self.oeuvre.refresh_from_db()
        self.assertEqual((self.oeuvre.titre, self.oeuvre.compositeur), ("Libertango !", "Piazzolla"))
        ligne = Historique.objects.get(objet_uuid=self.oeuvre.uuid, action="modifier")
        self.assertEqual(ligne.resume, "Fiche modifiée (titre).")
        self.assertEqual(ligne.details, {"avant": {"titre": "Libertango"}, "apres": {"titre": "Libertango !"}})

    def test_conflit_trace(self):
        self.ailleurs(compositeur="Piazzolla")
        champs = fiches.modifier(
            self.oeuvre, {"compositeur": "Astor Piazzolla"}, base={"compositeur": "Piazzola"}, par=self.camille,
            via="web", resume="Fiche modifiée ({champs}).", quoi="la fiche de « Libertango »",
        )
        self.assertEqual(champs.conflits, ["compositeur"])
        conflit = Historique.objects.get(objet_uuid=self.oeuvre.uuid, action="conflit")
        self.assertIn("la fiche de « Libertango »", conflit.resume)
        # La page Historique ne montre que la phrase : l'ancienne valeur y est écrite en clair.
        self.assertIn("Valeur remplacée : compositeur « Piazzolla »", conflit.resume)
        self.assertEqual(conflit.details["serveur"], {"compositeur": "Piazzolla"})
        self.assertEqual(conflit.details["recu"], {"compositeur": "Astor Piazzolla"})

    def test_rien_ne_change(self):
        revision = self.oeuvre.revision
        champs = fiches.modifier(self.oeuvre, {"titre": "Libertango"}, par=self.camille, via="web", resume="{champs}")
        self.assertEqual(list(champs), [])
        self.oeuvre.refresh_from_db()
        self.assertEqual(self.oeuvre.revision, revision)
        self.assertFalse(Historique.objects.exists())

    def test_un_titre_avec_accolades(self):
        """« {champs} » est remplacé sans interpréter le reste du texte (un titre peut contenir « { »)."""
        fiches.modifier(self.oeuvre, {"notes": "x"}, par=self.camille, via="web", resume="Fiche de « Suite {n° 2} » ({champs}).")
        self.assertEqual(Historique.objects.get().resume, "Fiche de « Suite {n° 2} » (notes).")

    def test_a_la_corbeille(self):
        harmonie = creer_ensemble("Harmonie")
        perime = type(harmonie).objects.get(pk=harmonie.pk)
        corbeille.mettre_a_la_corbeille(harmonie, par=self.camille, via="web")
        with self.assertRaises(fiches.ModificationImpossible) as refus:
            fiches.modifier(perime, {"description": "x"}, par=self.camille, via="web", resume="{champs}")
        self.assertIn("corbeille", str(refus.exception))
