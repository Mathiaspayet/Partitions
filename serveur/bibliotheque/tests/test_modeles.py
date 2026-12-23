"""Modèles (§4) : règles des objets synchronisables, contraintes, uuid déterministes, données initiales."""
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.test import TestCase

from bibliotheque import identifiants
from bibliotheque.models import (
    MODELES_PAR_TYPE,
    MODELES_SYNCHRONISABLES,
    ChoixPartie,
    Compteur,
    Favori,
    Instrument,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Profil,
    Reglage,
    Repertoire,
    Synchronisable,
)
from bibliotheque.normalisation import normaliser
from bibliotheque.revisions import effacement_autorise

from .outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre, creer_fichier


class DonneesInitialesTests(TestCase):
    def test_au_moins_soixante_instruments(self):
        self.assertGreaterEqual(Instrument.objets_actifs.count(), 60)

    def test_instruments_des_trois_mondes(self):
        noms = set(Instrument.objects.values_list("nom", flat=True))
        for nom in ("Clarinette", "Trompette", "Tuba", "Saxophone alto", "Batterie", "Guitare basse", "Clavier",
                    "Chant", "Contrebasse", "Euphonium", "Percussions", "Piano"):
            with self.subTest(nom=nom):
                self.assertIn(nom, noms)

    def test_synonymes_normalises_et_sans_conflit(self):
        vus = {}
        for instrument in Instrument.objects.all():
            self.assertTrue(instrument.synonymes, instrument.nom)
            for synonyme in instrument.synonymes:
                with self.subTest(instrument=instrument.nom, synonyme=synonyme):
                    self.assertEqual(synonyme, normaliser(synonyme))
                    self.assertNotIn(synonyme, vus, f"« {synonyme} » est aussi un synonyme de {vus.get(synonyme)}")
                vus[synonyme] = instrument.nom

    def test_synonymes_en_plusieurs_langues(self):
        clarinette = Instrument.objects.get(nom="Clarinette")
        for synonyme in ("clarinette", "clarinet", "klarinette", "clarinetto", "clarinete", "cl"):
            with self.subTest(synonyme=synonyme):
                self.assertIn(synonyme, clarinette.synonymes)

    def test_transpositions_par_defaut(self):
        attendu = {"Clarinette": "sib", "Saxophone alto": "mib", "Cor": "fa", "Trombone": "ut", "Batterie": ""}
        for nom, transposition in attendu.items():
            with self.subTest(nom=nom):
                self.assertEqual(Instrument.objects.get(nom=nom).transposition_defaut, transposition)

    def test_aucune_revision_zero_et_compteur_a_jour(self):
        for modele in MODELES_SYNCHRONISABLES:
            with self.subTest(modele=modele.__name__):
                self.assertFalse(modele.objects.filter(revision__lte=0).exists())
        plus_haute = Instrument.objects.aggregate(Max("revision"))["revision__max"]
        self.assertEqual(Compteur.objects.get(pk=1).valeur, plus_haute)
        self.assertEqual(Instrument.objects.values("revision").distinct().count(), Instrument.objects.count())

    def test_reglages_reserves(self):
        self.assertEqual(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE), 0)
        self.assertEqual(Reglage.lire(Reglage.SEUIL_VALIDATION_MASSE), 0.9)
        epoque = Reglage.lire(Reglage.EPOQUE)
        self.assertEqual(str(uuid.UUID(epoque)), epoque)
        self.assertEqual(Reglage.lire(Reglage.EPOQUE), epoque)  # stable
        Reglage.ecrire("essai", {"a": 1})
        self.assertEqual(Reglage.lire("essai"), {"a": 1})
        self.assertEqual(Reglage.lire("inconnu", "défaut"), "défaut")


class SynchronisableTests(TestCase):
    def test_tous_les_modeles_ont_les_champs_communs(self):
        champs = {"uuid", "revision", "modifie_le", "modifie_le_contenu", "supprime", "supprime_le",
                  "lot_suppression", "suppression_directe", "dernier_changement"}
        for modele in MODELES_SYNCHRONISABLES:
            with self.subTest(modele=modele.__name__):
                self.assertTrue(issubclass(modele, Synchronisable))
                self.assertLessEqual(champs, {champ.name for champ in modele._meta.get_fields()})
                self.assertIs(MODELES_PAR_TYPE[modele.TYPE_SYNCHRO], modele)

    def test_chaque_ecriture_recoit_une_revision_plus_grande(self):
        oeuvre = creer_oeuvre("Africa")
        premiere = oeuvre.revision
        self.assertGreater(premiere, 0)
        oeuvre.compositeur = "David Paich"
        oeuvre.save()
        self.assertGreater(oeuvre.revision, premiere)
        oeuvre.refresh_from_db()
        self.assertEqual(oeuvre.revision, Compteur.objects.get(pk=1).valeur)

    def test_update_fields_emporte_revision_et_champs_calcules(self):
        oeuvre = creer_oeuvre("The Girl from Ipanema")
        avant = oeuvre.revision
        oeuvre.titre = "Le Beau Danube bleu"
        oeuvre.save(update_fields=["titre"])
        oeuvre.refresh_from_db()
        self.assertGreater(oeuvre.revision, avant)
        self.assertEqual(oeuvre.titre_tri, "beau danube bleu")

    def test_contenu_false_garde_la_date_de_contenu(self):
        oeuvre = creer_oeuvre("Take Five")
        date = oeuvre.modifie_le_contenu
        self.assertIsNotNone(date)
        oeuvre.save(contenu=False)
        oeuvre.refresh_from_db()
        self.assertEqual(oeuvre.modifie_le_contenu, date)

    def test_echec_d_ecriture_rend_la_revision(self):
        oeuvre = creer_oeuvre("Spain")
        avant = oeuvre.revision
        oeuvre.titre = None  # NOT NULL : l'écriture échoue
        with self.assertRaises(IntegrityError):
            oeuvre.save()
        self.assertEqual(oeuvre.revision, avant)

    def test_operations_en_masse_interdites(self):
        creer_oeuvre("Caravan")
        with self.assertRaises(NotImplementedError):
            Oeuvre.objects.update(titre="x")
        with self.assertRaises(NotImplementedError):
            Oeuvre.objects.filter(titre="Caravan").update(titre="x")
        with self.assertRaises(NotImplementedError):
            Oeuvre.objects.bulk_create([Oeuvre(titre="a")])
        with self.assertRaises(NotImplementedError):
            Oeuvre.objects.bulk_update(list(Oeuvre.objects.all()), ["titre"])
        with self.assertRaises(NotImplementedError):
            Oeuvre.objets_actifs.all().delete()
        with self.assertRaises(NotImplementedError):
            Oeuvre.objects.get(titre="Caravan").delete()
        self.assertTrue(Oeuvre.objects.filter(titre="Caravan").exists())

    def test_effacement_seulement_dans_le_bloc_autorise(self):
        oeuvre = creer_oeuvre("Effacée")
        with effacement_autorise():
            oeuvre.delete()
        self.assertFalse(Oeuvre.objects.filter(titre="Effacée").exists())
        autre = creer_oeuvre("Gardée")
        with self.assertRaises(NotImplementedError):
            autre.delete()

    def test_protect_entre_objets(self):
        from django.db.models import ProtectedError

        oeuvre = creer_oeuvre("Protégée")
        creer_partie(oeuvre, "Flûte")
        with effacement_autorise(), self.assertRaises(ProtectedError):
            oeuvre.delete()

    def test_profil_cree_avec_le_compte(self):
        premier = creer_compte("camille")
        second = creer_compte("sacha")
        self.assertEqual(premier.profil.nom_affiche, "camille")
        self.assertNotEqual(premier.profil.couleur, second.profil.couleur)
        self.assertGreater(premier.profil.revision, 0)
        self.assertEqual(Profil.objects.count(), 2)


class ContraintesTests(TestCase):
    def test_repertoire_unique_hors_corbeille(self):
        ensemble, oeuvre = creer_ensemble(), creer_oeuvre()
        premier = Repertoire(ensemble=ensemble, oeuvre=oeuvre)
        premier.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Repertoire(ensemble=ensemble, oeuvre=oeuvre).save()
        premier.supprime = True
        premier.save()
        Repertoire(ensemble=ensemble, oeuvre=oeuvre).save()  # permis : l'autre est à la corbeille
        self.assertEqual(Repertoire.objects.filter(ensemble=ensemble, oeuvre=oeuvre).count(), 2)

    def test_nom_d_instrument_unique_hors_corbeille(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Instrument(nom="Clarinette").save()

    def test_un_seul_choix_partout(self):
        compte, oeuvre = creer_compte(), creer_oeuvre()
        ChoixPartie(utilisateur=compte, oeuvre=oeuvre, partie=None).save()
        # Même avec un uuid différent, la base refuse un second choix « partout » actif.
        doublon = ChoixPartie(utilisateur=compte, oeuvre=oeuvre, partie=None)
        doublon.preparer_creation = lambda: None
        with self.assertRaises(IntegrityError), transaction.atomic():
            doublon.save()

    def test_un_seul_choix_par_ensemble(self):
        compte, oeuvre, ensemble = creer_compte(), creer_oeuvre(), creer_ensemble()
        ChoixPartie(utilisateur=compte, oeuvre=oeuvre, ensemble=ensemble).save()
        doublon = ChoixPartie(utilisateur=compte, oeuvre=oeuvre, ensemble=ensemble)
        doublon.preparer_creation = lambda: None
        with self.assertRaises(IntegrityError), transaction.atomic():
            doublon.save()
        # Un choix « partout » et un choix pour l'ensemble coexistent.
        ChoixPartie(utilisateur=compte, oeuvre=oeuvre).save()


class UuidDeterministesTests(TestCase):
    def setUp(self):
        self.compte = creer_compte()
        self.oeuvre = creer_oeuvre()
        self.profil = self.compte.profil.uuid

    def test_favori(self):
        favori = Favori(utilisateur=self.compte, oeuvre=self.oeuvre)
        favori.save()
        self.assertEqual(favori.uuid, identifiants.uuid_favori(self.profil, self.oeuvre.uuid))
        self.assertEqual(favori.uuid.version, 5)
        # Le même favori créé ailleurs (autre tablette) a le même uuid : la base refuse le doublon.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Favori(utilisateur=self.compte, oeuvre=self.oeuvre).save()

    def test_choix_partie(self):
        ensemble = creer_ensemble()
        partout = ChoixPartie(utilisateur=self.compte, oeuvre=self.oeuvre)
        partout.save()
        contexte = ChoixPartie(utilisateur=self.compte, oeuvre=self.oeuvre, ensemble=ensemble)
        contexte.save()
        self.assertEqual(partout.uuid, identifiants.uuid_choix_partie(self.profil, self.oeuvre.uuid, None))
        self.assertEqual(contexte.uuid, identifiants.uuid_choix_partie(self.profil, self.oeuvre.uuid, ensemble.uuid))
        self.assertNotEqual(partout.uuid, contexte.uuid)

    def test_lecture(self):
        partie = creer_partie(self.oeuvre, "Trompette")
        lecture = Lecture(utilisateur=self.compte, partie=partie)
        lecture.save()
        self.assertEqual(lecture.uuid, identifiants.uuid_lecture(self.profil, partie.uuid))

    def test_morceau_archive(self):
        harmonie, big_band = creer_ensemble(), creer_ensemble()
        archive = MorceauArchive(utilisateur=self.compte, ensemble=harmonie, oeuvre=self.oeuvre)
        archive.save()
        self.assertEqual(archive.uuid, identifiants.uuid_morceau_archive(self.profil, harmonie.uuid, self.oeuvre.uuid))
        MorceauArchive(utilisateur=self.compte, ensemble=big_band, oeuvre=self.oeuvre).save()  # une autre formation
        MorceauArchive(utilisateur=creer_compte(), ensemble=harmonie, oeuvre=self.oeuvre).save()  # une autre personne
        doublon = MorceauArchive(utilisateur=self.compte, ensemble=harmonie, oeuvre=self.oeuvre)
        doublon.preparer_creation = lambda: None
        with self.assertRaises(IntegrityError), transaction.atomic():
            doublon.save()

    def test_uuid_garde_apres_modification(self):
        lecture = Lecture(utilisateur=self.compte, partie=creer_partie(self.oeuvre))
        lecture.save()
        avant = lecture.uuid
        lecture.derniere_position = 3
        lecture.save()
        self.assertEqual(lecture.uuid, avant)


class PartieTests(TestCase):
    def test_le_fichier_ne_change_jamais(self):
        partie = creer_partie(creer_oeuvre(), "Clarinette", pupitre="1")
        partie.refresh_from_db()
        partie.fichier = creer_fichier()
        with self.assertRaises(ValueError):
            partie.save()
        partie.refresh_from_db()
        partie.pupitre = "2"
        partie.save()  # les autres champs se modifient librement

    def test_libelle_automatique_ou_saisi(self):
        partie = creer_partie(creer_oeuvre(), "Clarinette", transposition="sib", pupitre="1")
        self.assertEqual(partie.libelle_affiche, "Clarinette en Si♭ 1")
        partie.libelle = "Clarinette solo"
        self.assertEqual(partie.libelle_affiche, "Clarinette solo")

    def test_titre_de_tri(self):
        self.assertEqual(creer_oeuvre("Symphonie n° 9").titre_tri, "symphonie n 000009")

    def test_pupitre_affiche_son_libelle(self):
        pupitre = creer_pupitre(creer_ensemble(), creer_compte(), "Trompette", transposition="sib", pupitre="2")
        self.assertEqual(str(pupitre), "Trompette en Si♭ 2")
