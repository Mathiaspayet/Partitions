"""
Corbeille par lot (architecture §4.0.5) : mise à la corbeille avec les dépendants, restauration du
lot entier, vidage (seul effacement réel), fichiers rangés dans Corbeille/ et jamais effacés.
Les cas croisés avec la synchro (annotations faites hors ligne pendant que l'œuvre est à la
corbeille...) sont dans contrats/synchro/corbeille.json.
"""
import datetime
from unittest import mock

from django.db.models import ProtectedError
from django.test import TestCase

from bibliotheque import corbeille, droits, parties, setlists, taches
from bibliotheque.models import (
    Annotation,
    ChoixPartie,
    Favori,
    Fichier,
    Historique,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Partie,
    Pupitre,
    Reglage,
    Repertoire,
    Setlist,
)

from .outils import (
    DossiersTemporaires,
    creer_compte,
    creer_ensemble,
    creer_fichier,
    creer_oeuvre,
    creer_partie,
    creer_pupitre,
)


def recharger(*objets):
    for objet in objets:
        objet.refresh_from_db()


class Bibliotheque:
    """Une œuvre avec deux parties, des annotations, un favori, un choix, une lecture, une formation, un archivage."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.ensemble = creer_ensemble("Harmonie")
        self.oeuvre = creer_oeuvre("Africa")
        self.trompette = creer_partie(self.oeuvre, "Trompette")
        self.grille = creer_partie(self.oeuvre, type="grille")
        self.annotation = self.annoter(self.trompette)
        self.repertoire = Repertoire(ensemble=self.ensemble, oeuvre=self.oeuvre)
        self.repertoire.save()
        self.favori = Favori(utilisateur=self.camille, oeuvre=self.oeuvre)
        self.favori.save()
        self.choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.ensemble, partie=self.trompette)
        self.choix.save()
        self.lecture = Lecture(utilisateur=self.camille, partie=self.trompette, derniere_position=2)
        self.lecture.save()
        self.archive = MorceauArchive(utilisateur=self.camille, ensemble=self.ensemble, oeuvre=self.oeuvre)
        self.archive.save()

    def annoter(self, partie, page=0):
        annotation = Annotation(utilisateur=self.camille, partie=partie, page=page, type="trait", donnees={"points": []})
        annotation.save()
        return annotation


class PhrasesTests(TestCase):
    def test_noms_et_accords(self):
        oeuvre = Oeuvre(titre="Africa")
        self.assertEqual(corbeille.nom_objet(oeuvre), "l'œuvre « Africa »")
        self.assertEqual(corbeille.nom_objet(Setlist(titre="Bal"), majuscule=True), "La setlist « Bal »")
        self.assertEqual(corbeille.nom_objet(Favori()), "le favori")
        self.assertEqual(corbeille.accord(oeuvre, "mis", "mise"), "mise")
        self.assertEqual(corbeille.accord(Favori(), "mis", "mise"), "mis")

    def test_compter(self):
        self.assertEqual(corbeille.compter({}), "")
        self.assertEqual(corbeille.compter({"annotation": 1}), "1 annotation")
        self.assertEqual(
            corbeille.compter({"annotation": 3, "partie": 2, "favori": 1}), "2 parties, 3 annotations et 1 favori"
        )


class MiseALaCorbeilleTests(Bibliotheque, TestCase):
    def test_oeuvre_et_tous_ses_dependants_dans_un_lot(self):
        gommee = self.annoter(self.grille)
        lot_gomme = corbeille.supprimer_directement(gommee)
        revision_avant = self.annotation.revision
        contenu_avant = Annotation.objects.get(pk=self.annotation.pk).modifie_le_contenu

        lot = corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")

        recharger(self.oeuvre, self.trompette, self.grille, self.annotation, self.repertoire, self.favori, self.choix,
                  self.lecture, self.archive, gommee)
        self.assertTrue(self.oeuvre.supprime and self.oeuvre.suppression_directe)
        for dependant in (self.trompette, self.grille, self.annotation, self.repertoire, self.favori, self.choix, self.lecture,
                          self.archive):
            with self.subTest(dependant=dependant.TYPE_SYNCHRO):
                self.assertTrue(dependant.supprime)
                self.assertFalse(dependant.suppression_directe)
                self.assertEqual(dependant.lot_suppression, lot)
        # L'annotation déjà gommée garde son lot à elle.
        self.assertEqual(gommee.lot_suppression, lot_gomme)
        # Nouvelle révision pour chacun (les tablettes la tireront), contenu inchangé pour une cascade.
        self.assertGreater(self.annotation.revision, revision_avant)
        self.assertEqual(self.annotation.modifie_le_contenu, contenu_avant)

        ligne = Historique.objects.get(action="corbeille")
        self.assertEqual(ligne.objet_uuid, self.oeuvre.uuid)
        self.assertEqual(
            ligne.resume,
            "L'œuvre « Africa » mise à la corbeille, avec 2 parties, 1 annotation, 1 ligne de répertoire, "
            "1 choix de partie, 1 reprise de lecture, 1 favori et 1 morceau archivé.",
        )
        self.assertEqual(ligne.details["lot"], str(lot))

    def test_deja_a_la_corbeille(self):
        lot = corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        revision = Oeuvre.objects.get(pk=self.oeuvre.pk).revision
        self.assertEqual(corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web"), lot)
        self.assertEqual(Oeuvre.objects.get(pk=self.oeuvre.pk).revision, revision)
        self.assertEqual(Historique.objects.filter(action="corbeille").count(), 1)

    def test_partie(self):
        lot = corbeille.mettre_a_la_corbeille(self.trompette, par=self.camille, via="web")
        recharger(self.oeuvre, self.grille, self.annotation, self.choix, self.lecture, self.favori, self.archive)
        self.assertFalse(self.oeuvre.supprime or self.grille.supprime or self.favori.supprime or self.archive.supprime)
        self.assertEqual({self.annotation.lot_suppression, self.choix.lot_suppression, self.lecture.lot_suppression}, {lot})

    def test_formation_sans_ses_setlists(self):
        pupitre = creer_pupitre(self.ensemble, self.camille, "Trompette")
        setlist = setlists.enregistrer_setlist({"titre": "Concert", "ensemble": self.ensemble}, par=self.camille, via="web")
        lot = corbeille.mettre_a_la_corbeille(self.ensemble, par=self.camille, via="web")
        recharger(pupitre, self.repertoire, self.choix, self.archive, setlist, self.oeuvre)
        self.assertEqual({o.lot_suppression for o in (pupitre, self.repertoire, self.choix, self.archive)}, {lot})
        self.assertFalse(setlist.supprime)
        self.assertFalse(self.oeuvre.supprime)

    def test_setlist_seule(self):
        setlist = setlists.enregistrer_setlist({"titre": "Concert", "ensemble": self.ensemble}, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(setlist, par=self.camille, via="web")
        recharger(setlist, self.ensemble)
        self.assertTrue(setlist.supprime and setlist.suppression_directe)
        self.assertFalse(self.ensemble.supprime)
        self.assertEqual(Historique.objects.get(action="corbeille").resume, "La setlist « Concert » mise à la corbeille.")


class RestaurationTests(Bibliotheque, TestCase):
    def test_tout_le_lot_revient(self):
        gommee = self.annoter(self.trompette, page=1)
        corbeille.supprimer_directement(gommee)
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        revisions_avant = {o.pk: o.revision for o in Annotation.objects.all()}

        nombre = corbeille.restaurer(self.oeuvre, par=self.camille, via="web")

        self.assertEqual(nombre, 9)  # l'œuvre et ses 8 dépendants
        for modele in (Oeuvre, Partie, Repertoire, Favori, ChoixPartie, Lecture, MorceauArchive):
            self.assertFalse(modele.objects.filter(supprime=True).exists(), modele)
        self.annotation.refresh_from_db()
        self.assertFalse(self.annotation.supprime)
        self.assertIsNone(self.annotation.lot_suppression)
        self.assertGreater(self.annotation.revision, revisions_avant[self.annotation.pk])
        gommee.refresh_from_db()
        self.assertTrue(gommee.supprime, "une annotation gommée avant ne revient pas")
        ligne = Historique.objects.get(action="restaurer")
        self.assertTrue(ligne.resume.startswith("L'œuvre « Africa » sortie de la corbeille, avec 2 parties"))

    def test_objet_pas_a_la_corbeille(self):
        self.assertEqual(corbeille.restaurer(self.oeuvre, par=self.camille, via="web"), 0)
        self.assertFalse(Historique.objects.filter(action="restaurer").exists())

    def test_la_partie_ramene_son_oeuvre(self):
        corbeille.mettre_a_la_corbeille(self.trompette, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        corbeille.restaurer(self.trompette, par=self.camille, via="web")
        recharger(self.trompette, self.oeuvre, self.grille, self.annotation)
        self.assertFalse(self.trompette.supprime or self.oeuvre.supprime or self.grille.supprime or self.annotation.supprime)

    def test_un_doublon_actif_reste_a_la_corbeille(self):
        """Contrainte d'unicité : le répertoire recréé entre-temps n'est pas écrasé."""
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        nouveau = Repertoire(ensemble=self.ensemble, oeuvre=self.oeuvre)
        nouveau.save()
        with self.assertLogs("partitions.corbeille", "WARNING"):
            corbeille.restaurer(self.oeuvre, par=self.camille, via="web")
        self.repertoire.refresh_from_db()
        self.assertTrue(self.repertoire.supprime)
        self.assertFalse(Oeuvre.objects.get(pk=self.oeuvre.pk).supprime)
        self.assertEqual(Repertoire.objets_actifs.filter(oeuvre=self.oeuvre).count(), 1)

    def test_le_fichier_redevient_present(self):
        corbeille.mettre_a_la_corbeille(self.trompette, par=self.camille, via="web")
        fichier = self.trompette.fichier
        fichier.etat = Fichier.Etat.CORBEILLE
        fichier.save()
        corbeille.restaurer(self.trompette, par=self.camille, via="web")
        fichier.refresh_from_db()
        self.assertEqual(fichier.etat, Fichier.Etat.OK)


class ViderTests(Bibliotheque, DossiersTemporaires, TestCase):
    def ecrire_fichier(self, partie, contenu=b"%PDF-1.4 essai"):
        chemin = self.bibliotheque / partie.fichier.chemin
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        return chemin

    def test_vide_sans_rien(self):
        self.assertEqual(corbeille.vider_corbeille(par=self.camille), {"lignes": {}, "fichiers": 0, "seuil": 0})
        self.assertFalse(Historique.objects.filter(action="vider_corbeille").exists())

    def test_efface_le_lot_et_range_le_fichier(self):
        chemin = self.ecrire_fichier(self.trompette)
        self.ecrire_fichier(self.grille, b"%PDF-1.4 grille")
        gommee_ailleurs = Annotation(
            utilisateur=self.camille, partie=creer_partie(creer_oeuvre("Autre")), page=0, type="trait", donnees={}
        )
        gommee_ailleurs.save()
        corbeille.supprimer_directement(gommee_ailleurs)
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        plus_haute = max(
            modele.objects.filter(supprime=True).exclude(pk=gommee_ailleurs.pk if modele is Annotation else None)
            .order_by("-revision").values_list("revision", flat=True).first() or 0
            for modele in (Oeuvre, Partie, Annotation, Repertoire, Favori, ChoixPartie, Lecture, MorceauArchive)
        )

        bilan = corbeille.vider_corbeille(par=self.camille)

        self.assertEqual(
            bilan["lignes"],
            {"oeuvre": 1, "repertoire": 1, "partie": 2, "choix_partie": 1, "lecture": 1, "annotation": 1, "favori": 1,
             "morceau_archive": 1},
        )
        self.assertEqual(bilan["fichiers"], 2)
        self.assertEqual(bilan["seuil"], plus_haute)
        self.assertEqual(int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE)), plus_haute)
        self.assertFalse(Oeuvre.objects.filter(pk=self.oeuvre.pk).exists())
        self.assertTrue(Annotation.objects.filter(pk=gommee_ailleurs.pk).exists(), "pierre tombale d'ailleurs gardée")
        # Le PDF n'est jamais effacé : il est rangé dans Corbeille/, sa ligne Fichier reste.
        self.assertFalse(chemin.exists())
        fichier = Fichier.objects.get(pk=self.trompette.fichier_id)
        self.assertEqual(fichier.etat, Fichier.Etat.CORBEILLE)
        self.assertTrue(fichier.chemin.startswith("Corbeille/"))
        self.assertEqual((self.bibliotheque / fichier.chemin).read_bytes(), b"%PDF-1.4 essai")
        ligne = Historique.objects.get(action="vider_corbeille")
        self.assertIn("2 fichiers PDF", ligne.resume)

    def test_le_dossier_vide_de_l_oeuvre_effacee_est_retire(self):
        """Vider la corbeille ne laisse pas un dossier vide dans Bibliothèque/ (SFI-06, §3.6 f)."""
        self.ecrire_fichier(self.trompette)
        self.ecrire_fichier(self.grille, b"%PDF-1.4 grille")
        dossier = self.bibliotheque / "Bibliothèque" / "Essai"
        self.assertTrue(dossier.is_dir())
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        bilan = corbeille.vider_corbeille(par=self.camille)
        self.assertEqual(bilan["fichiers"], 2)
        self.assertFalse(dossier.exists(), "Le dossier vide de l'œuvre effacée reste dans Bibliothèque/.")
        self.assertTrue((self.bibliotheque / "Bibliothèque").is_dir(), "Bibliothèque/ elle-même n'est jamais retirée.")

    def test_un_dossier_encore_occupe_reste(self):
        """Un dossier qui contient le PDF d'une autre partie, ou un fichier caché, n'est jamais retiré."""
        self.ecrire_fichier(self.trompette)
        self.ecrire_fichier(self.grille, b"%PDF-1.4 grille")
        autre = self.bibliotheque / "Bibliothèque" / "Essai" / "Autre - Flûte.pdf"
        autre.write_bytes(b"%PDF autre")
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        corbeille.vider_corbeille(par=self.camille)
        self.assertEqual(autre.read_bytes(), b"%PDF autre")

        oeuvre = creer_oeuvre("Bolero")
        partie = creer_partie(oeuvre, "Trompette")
        partie.fichier.chemin = "Bibliothèque/Bolero (Ravel)/Bolero - Trompette.pdf"
        partie.fichier.save()
        chemin = self.ecrire_fichier(partie)
        cache = chemin.parent / ".DS_Store"
        cache.write_bytes(b"mac")
        corbeille.mettre_a_la_corbeille(oeuvre, par=self.camille, via="web")
        corbeille.vider_corbeille(par=self.camille)
        self.assertFalse(chemin.exists())
        self.assertTrue(cache.exists(), "Un fichier caché garde son dossier (os.rmdir ne force jamais).")

    def test_fichier_a_la_racine_de_bibliotheque_deja_en_corbeille_ou_absent(self):
        """Ni Bibliothèque/ elle-même, ni Corbeille/ ne sont touchées ; un fichier absent ne fait aucune erreur."""
        self.trompette.fichier.chemin = "Bibliothèque/Africa - Trompette.pdf"
        self.trompette.fichier.save()
        self.ecrire_fichier(self.trompette)
        self.grille.fichier.chemin = "Corbeille/Africa - Grille.pdf"
        self.grille.fichier.save()
        self.ecrire_fichier(self.grille, b"%PDF-1.4 grille")
        absente = creer_partie(self.oeuvre, "Flûte")  # son fichier n'est pas sur le disque
        absente.fichier.chemin = "Bibliothèque/Absent/Africa - Flûte.pdf"
        absente.fichier.save()
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        with self.assertLogs("partitions.corbeille", "WARNING"):
            corbeille.vider_corbeille(par=self.camille)
        self.assertTrue((self.bibliotheque / "Bibliothèque").is_dir())
        self.assertTrue((self.bibliotheque / "Corbeille" / "Africa - Grille.pdf").is_file())
        self.assertTrue((self.bibliotheque / "Corbeille" / "Africa - Trompette.pdf").is_file())

    def test_fichier_encore_utilise_et_fichier_absent(self):
        partage = creer_partie(creer_oeuvre("Même fichier"), fichier=self.trompette.fichier)
        chemin = self.ecrire_fichier(self.trompette)
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        with self.assertLogs("partitions.corbeille", "WARNING"):
            bilan = corbeille.vider_corbeille(par=self.camille)
        self.assertEqual(bilan["fichiers"], 0, "le fichier de la grille manquait, celui de la trompette sert encore")
        self.assertTrue(chemin.exists())
        partage.refresh_from_db()
        self.assertEqual(partage.fichier.etat, Fichier.Etat.OK)
        self.assertEqual(Fichier.objects.get(pk=self.grille.fichier_id).etat, Fichier.Etat.CORBEILLE)

    def test_setlist_detachee_et_ancienne_version_redirigee(self):
        setlist = setlists.enregistrer_setlist(
            {"titre": "Concert", "ensemble": self.ensemble, "elements": [{"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid)}]},
            par=self.camille,
            via="web",
        )
        nouvelle = parties.remplacer_partie(self.trompette, creer_fichier(), par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(self.ensemble, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(nouvelle, par=self.camille, via="web")
        corbeille.vider_corbeille(par=self.camille)
        setlist.refresh_from_db()
        self.assertIsNone(setlist.ensemble)
        self.assertFalse(setlist.supprime)
        self.assertEqual(setlist.elements[0]["oeuvre"], str(self.oeuvre.uuid))
        self.trompette.refresh_from_db()
        self.assertIsNone(self.trompette.remplacee_par)
        self.assertFalse(self.trompette.supprime)
        self.assertTrue(Annotation.objets_actifs.filter(partie=self.trompette).exists())

    def test_le_seuil_ne_descend_jamais(self):
        Reglage.ecrire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE, 10**9)
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        self.assertEqual(corbeille.vider_corbeille(par=self.camille)["seuil"], 10**9)

    def test_un_blocage_annule_tout(self):
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        with mock.patch.object(corbeille, "_effacer", side_effect=ProtectedError("bloqué", set())):
            with self.assertRaises(corbeille.CorbeilleBloquee):
                corbeille.vider_corbeille(par=self.camille)
        self.assertTrue(Oeuvre.objects.filter(pk=self.oeuvre.pk).exists())
        self.assertEqual(int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE) or 0), 0)
        self.assertFalse(Historique.objects.filter(action="vider_corbeille").exists())

    def test_une_partie_restauree_pendant_le_rangement_garde_son_fichier(self):
        """Restaurée entre le rangement du fichier et la transaction : rien n'est effacé, fichier présent."""
        self.ecrire_fichier(self.trompette)
        corbeille.mettre_a_la_corbeille(self.trompette, par=self.camille, via="web")
        ranger = corbeille._ranger_fichiers

        def ranger_puis_restaurer(pks):
            resultat = ranger(pks)
            corbeille.restaurer(self.trompette, par=self.camille, via="web")
            return resultat

        with mock.patch.object(corbeille, "_ranger_fichiers", side_effect=ranger_puis_restaurer):
            bilan = corbeille.vider_corbeille(par=self.camille)
        self.assertEqual(bilan["lignes"], {})
        self.trompette.refresh_from_db()
        self.assertFalse(self.trompette.supprime)
        fichier = Fichier.objects.get(pk=self.trompette.fichier_id)
        self.assertEqual(fichier.etat, Fichier.Etat.OK)
        self.assertTrue((self.bibliotheque / fichier.chemin).exists())

    def test_pupitre_de_la_formation_efface(self):
        pupitre = creer_pupitre(self.ensemble, self.camille, "Trompette")
        sacha = creer_compte("sacha", administrateur=False)
        droits.ouvrir_formation(sacha, self.ensemble)
        corbeille.mettre_a_la_corbeille(self.ensemble, par=self.camille, via="web")
        self.assertEqual(sacha.etat_compte.formations.count(), 1)  # la case attend une restauration
        bilan = corbeille.vider_corbeille(par=self.camille)
        self.assertEqual(
            bilan["lignes"], {"ensemble": 1, "pupitre": 1, "repertoire": 1, "choix_partie": 1, "morceau_archive": 1}
        )
        self.assertEqual(sacha.etat_compte.formations.count(), 0)  # la case part avec la formation effacée
        self.assertFalse(Pupitre.objects.filter(pk=pupitre.pk).exists())
        self.assertTrue(Oeuvre.objects.filter(pk=self.oeuvre.pk).exists())
        self.assertTrue(Favori.objects.filter(pk=self.favori.pk).exists())


class TacheViderTests(Bibliotheque, TestCase):
    """Le site (lecture seule sur la bibliothèque) confie le vidage au worker, avec les lots vus."""

    def test_seulement_les_lots_vus_par_la_personne(self):
        corbeille.mettre_a_la_corbeille(self.trompette, par=self.camille, via="web")
        vus = corbeille.lots_a_vider()
        self.assertEqual(len(vus), 1)
        tache = taches.planifier("vider_corbeille", {"par": self.camille.pk, "lots": vus})
        # Mise à la corbeille après le clic : pas effacée par cette tâche.
        setlist = setlists.enregistrer_setlist({"titre": "Bal"}, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(setlist, par=self.camille, via="web")

        bilan = taches.gestionnaire_de("vider_corbeille")(tache)

        self.assertEqual(bilan["lignes"], {"partie": 1, "annotation": 1, "choix_partie": 1, "lecture": 1})
        self.assertTrue(Setlist.objects.filter(pk=setlist.pk).exists())
        self.assertEqual(Historique.objects.get(action="vider_corbeille").utilisateur, self.camille)
        setlist.refresh_from_db()
        self.assertEqual(corbeille.lots_a_vider(), [str(setlist.lot_suppression)])

    def test_lot_restaure_entre_temps(self):
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        vus = corbeille.lots_a_vider()
        corbeille.restaurer(self.oeuvre, par=self.camille, via="web")
        self.assertEqual(corbeille.vider_corbeille(par=self.camille, lots=vus)["lignes"], {})
        self.assertTrue(Oeuvre.objects.filter(pk=self.oeuvre.pk).exists())


class DatesDeSuppressionTests(Bibliotheque, TestCase):
    def test_supprime_le_et_lot_communs(self):
        quand = datetime.datetime(2026, 12, 22, 19, 0, tzinfo=datetime.timezone.utc)
        lot, nombres = corbeille.deplacer_dans_la_corbeille(self.trompette, quand=quand)
        self.assertEqual(nombres, {"annotation": 1, "choix_partie": 1, "lecture": 1})
        for ligne in corbeille.lignes_du_lot(lot):
            self.assertEqual(ligne.supprime_le, quand)
