"""Écritures partagées du site et de Claude : qui a ajouté quoi (cree_par), formations ouvertes, archivage personnel."""
from django.test import TestCase

from bibliotheque import corbeille, droits
from bibliotheque.models import Ensemble, Historique, MorceauArchive, Repertoire
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, instrument
from comptes.models import EtatCompte
from web import ecritures


class Ecritures(TestCase):
    def setUp(self):
        self.admin = creer_compte("administrateur")
        self.camille = creer_compte("camille", administrateur=False)
        self.sacha = creer_compte("sacha", administrateur=False)
        self.harmonie = creer_ensemble("Harmonie")
        self.africa = creer_oeuvre("Africa")

    def revision_droits(self, compte):
        return EtatCompte.objects.get(utilisateur=compte).revision_droits


class AuteursTests(Ecritures):
    def test_oeuvre_et_formation(self):
        oeuvre = ecritures.creer_oeuvre({"titre": "Libertango"}, par=self.camille)
        self.assertEqual(oeuvre.cree_par, self.camille)
        self.assertIsNone(ecritures.creer_oeuvre({"titre": "Sans auteur"}, par=None).cree_par)
        avant = self.revision_droits(self.camille)
        quatuor = ecritures.creer_ensemble({"nom": "Quatuor"}, par=self.camille)
        self.assertEqual(quatuor.cree_par, self.camille)
        # Visible aussitôt par elle et par l'administrateur, pas par les autres ; rien à retélécharger.
        self.assertTrue(droits.est_visible(self.camille, quatuor))
        self.assertTrue(droits.est_visible(self.admin, quatuor))
        self.assertFalse(droits.est_visible(self.sacha, quatuor))
        self.assertEqual(self.revision_droits(self.camille), avant)
        self.assertIsNone(ecritures.creer_ensemble({"nom": "Du système"}, par=None).cree_par)

    def test_modifier_ne_change_pas_l_auteur(self):
        oeuvre = ecritures.creer_oeuvre({"titre": "Libertango"}, par=self.camille)
        ecritures.modifier(oeuvre, {"titre": "Libertango (arr.)"}, par=self.sacha, resume="Modifiée ({champs}).")
        oeuvre.refresh_from_db()
        self.assertEqual((oeuvre.titre, oeuvre.cree_par), ("Libertango (arr.)", self.camille))

    def test_ligne_de_repertoire_remise_par_un_autre(self):
        """Sinon Sacha, qui l'a mise la première fois, pourrait retirer ce que Camille vient de remettre."""
        for compte in (self.camille, self.sacha):
            droits.ouvrir_formation(compte, self.harmonie)
        ligne = ecritures.mettre_au_repertoire(self.harmonie, self.africa, "actuel", par=self.sacha)
        self.assertEqual(ligne.cree_par, self.sacha)
        ecritures.mettre_au_repertoire(self.harmonie, self.africa, "a_travailler", par=self.camille)
        ligne.refresh_from_db()
        self.assertEqual(ligne.cree_par, self.sacha)  # changer le statut n'est pas la remettre
        ecritures.retirer_du_repertoire(ligne, par=self.sacha)
        remise = ecritures.mettre_au_repertoire(self.harmonie, self.africa, "actuel", par=self.camille)
        self.assertEqual((remise.pk, remise.cree_par), (ligne.pk, self.camille))
        self.assertTrue(droits.peut_supprimer(self.camille, remise))
        self.assertFalse(droits.peut_supprimer(self.sacha, remise))


class PupitresTests(Ecritures):
    def test_recevoir_un_pupitre_ouvre_la_formation(self):
        avant = self.revision_droits(self.camille)
        pupitre = ecritures.ajouter_pupitre(self.harmonie, self.camille, instrument("Tuba"), par=self.admin)
        self.assertTrue(droits.est_visible(self.camille, self.harmonie))
        self.assertGreater(self.revision_droits(self.camille), avant)
        # Retirer le pupitre ne ferme pas la formation : seul l'administrateur la décoche.
        ecritures.retirer_pupitre(pupitre, par=self.admin)
        self.assertTrue(droits.est_visible(self.camille, self.harmonie))


class ArchiverTests(Ecritures):
    def archives(self):
        return {(a.utilisateur.username, a.ensemble.nom, a.oeuvre.titre) for a in MorceauArchive.objets_actifs.all()}

    def test_pour_moi_seulement_et_dans_cette_formation(self):
        ligne = ecritures.mettre_au_repertoire(self.harmonie, self.africa, "actuel", par=self.admin)
        revision = ligne.revision
        self.assertTrue(ecritures.archiver_morceau(self.camille, self.harmonie, self.africa, True, par=self.camille))
        self.assertEqual(self.archives(), {("camille", "Harmonie", "Africa")})
        ligne.refresh_from_db()
        self.assertEqual((ligne.revision, ligne.supprime, ligne.statut), (revision, False, "actuel"))
        trace = Historique.objects.get(action="archiver_morceau")
        self.assertEqual((trace.resume, trace.objet_uuid), ("« Africa » (Harmonie) archivé pour camille.", self.africa.uuid))

    def test_aller_et_retour(self):
        def archiver(archive):
            return ecritures.archiver_morceau(self.camille, self.harmonie, self.africa, archive, par=self.camille)

        self.assertFalse(archiver(False))  # rien à faire
        self.assertFalse(MorceauArchive.objects.exists())
        self.assertTrue(archiver(True))
        premiere = MorceauArchive.objects.get()
        self.assertTrue(archiver(True))  # déjà fait : ni ligne ni révision de plus
        self.assertEqual(MorceauArchive.objects.get().revision, premiere.revision)
        self.assertFalse(archiver(False))
        self.assertEqual(self.archives(), set())
        self.assertTrue(archiver(True))
        # La même ligne, donc le même uuid, sert à chaque aller et retour (§4.0.4).
        derniere = MorceauArchive.objects.get()
        self.assertEqual((derniere.pk, derniere.supprime, derniere.lot_suppression), (premiere.pk, False, None))
        self.assertGreater(derniere.revision, premiere.revision)
        self.assertEqual(
            list(Historique.objects.order_by("id").values_list("resume", flat=True)),
            ["« Africa » (Harmonie) archivé pour camille.", "« Africa » (Harmonie) remis en cours pour camille.",
             "« Africa » (Harmonie) archivé pour camille."],
        )

    def test_refuse_a_la_corbeille(self):
        for objet in (self.africa, self.harmonie):
            with self.subTest(objet=objet):
                corbeille.mettre_a_la_corbeille(objet, par=self.admin, via="web")
                with self.assertRaisesMessage(ecritures.EcritureRefusee, "corbeille"):
                    ecritures.archiver_morceau(self.camille, self.harmonie, self.africa, True, par=self.camille)
                corbeille.restaurer(type(objet).objects.get(pk=objet.pk), par=self.admin, via="web")
        self.assertFalse(MorceauArchive.objects.exists())
        self.assertFalse(Ensemble.objects.filter(supprime=True).exists() or Repertoire.objects.exists())
