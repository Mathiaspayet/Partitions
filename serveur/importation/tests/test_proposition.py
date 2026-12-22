"""Rapprochement d'une proposition d'import avec la bibliothèque (architecture §5.2)."""
from django.test import TestCase

from bibliotheque.models import Oeuvre
from bibliotheque.tests.outils import creer_oeuvre, creer_partie
from importation import proposition
from importation.proposition import candidats_oeuvre, oeuvre_existante, partie_remplacee, score_oeuvre


def connue(uuid, titre, compositeur="", **champs):
    return dict({"uuid": uuid, "titre": titre, "compositeur": compositeur, "arrangeur": ""}, **champs)


class ScoreTests(TestCase):
    def test_casse_accents_et_ordre_des_mots(self):
        self.assertEqual(proposition._ressemblance("Marche des Volontaires", "MARCHE DES VOLONTAIRES"), 1.0)
        self.assertEqual(proposition._ressemblance("Élégie", "elegie"), 1.0)
        self.assertEqual(proposition._ressemblance("Nights Summer", "Summer Nights"), 1.0)
        self.assertEqual(proposition._ressemblance("", "Valse"), 0.0)

    def test_score_avec_et_sans_compositeur(self):
        oeuvre = connue("u1", "Marche des volontaires", "Ganne")
        self.assertEqual(score_oeuvre("Marche des Volontaires", "", oeuvre), 1.0)
        # Nom de famille seul : il compte comme le nom complet.
        self.assertEqual(score_oeuvre("Marche des Volontaires", "Louis Ganne", oeuvre), 1.0)
        # Un autre compositeur fait baisser le score.
        self.assertLess(score_oeuvre("Marche des Volontaires", "Jean Martin", oeuvre), 0.93)

    def test_sous_titre(self):
        oeuvre = connue("u1", "Suite", sous_titre="Danses anciennes")
        self.assertGreater(score_oeuvre("Suite Danses anciennes", "", oeuvre), 0.95)

    def test_objet_oeuvre(self):
        oeuvre = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")
        self.assertEqual(score_oeuvre("Marche des volontaires", "Ganne", oeuvre), 1.0)


class CandidatsTests(TestCase):
    def test_tri_seuil_et_limite(self):
        connues = [connue(f"u{n}", f"Marche numéro {n}") for n in range(8)] + [connue("v", "Valse")]
        candidats = candidats_oeuvre("Marche numéro 3", "", connues)
        self.assertEqual(len(candidats), proposition.NB_CANDIDATS)
        self.assertEqual(candidats[0]["uuid"], "u3")
        self.assertEqual(candidats[0]["score"], 1.0)
        self.assertNotIn("v", [c["uuid"] for c in candidats])
        self.assertEqual(set(candidats[0]), {"uuid", "titre", "compositeur", "score"})

    def test_ignore_supprimees_et_sans_uuid(self):
        connues = [connue("u1", "Valse", supprime=True), connue("", "Valse"), connue("u3", "Valse")]
        self.assertEqual([c["uuid"] for c in candidats_oeuvre("Valse", "", connues)], ["u3"])

    def test_rien_a_comparer(self):
        self.assertEqual(candidats_oeuvre("Valse", "", None), [])
        self.assertEqual(candidats_oeuvre("", "", [connue("u1", "Valse")]), [])

    def test_queryset(self):
        oeuvre = creer_oeuvre("Retraite aux flambeaux")
        creer_oeuvre("Autre chose")
        candidats = candidats_oeuvre("Retraite aux flambeaux", "", Oeuvre.objets_actifs.all())
        self.assertEqual([c["uuid"] for c in candidats], [str(oeuvre.uuid)])


class ExistanteTests(TestCase):
    def test_quasi_certaine_et_sans_rival(self):
        self.assertIsNone(oeuvre_existante([]))
        self.assertEqual(oeuvre_existante([{"uuid": "u1", "score": 0.97}]), "u1")
        self.assertIsNone(oeuvre_existante([{"uuid": "u1", "score": 0.9}]))
        # Deux œuvres presque pareilles : la personne choisit.
        self.assertIsNone(oeuvre_existante([{"uuid": "u1", "score": 1.0}, {"uuid": "u2", "score": 0.97}]))
        self.assertEqual(oeuvre_existante([{"uuid": "u1", "score": 1.0}, {"uuid": "u2", "score": 0.9}]), "u1")


class PartieRemplaceeTests(TestCase):
    def setUp(self):
        self.oeuvre = creer_oeuvre("Marche")

    def segment(self, **champs):
        return dict({"type": "partie", "instrument": "Clarinette", "transposition": "sib", "pupitre": "1",
                     "ecarte": False}, **champs)

    def test_une_seule_partie_pareille(self):
        partie = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="2")
        self.assertEqual(partie_remplacee(str(self.oeuvre.uuid), self.segment()), str(partie.uuid))
        self.assertIsNone(partie_remplacee(str(self.oeuvre.uuid), self.segment(pupitre="3")))
        self.assertIsNone(partie_remplacee(str(self.oeuvre.uuid), self.segment(type="conducteur")))
        # Un exemplaire écarté ne remplace rien ; sans œuvre existante non plus.
        self.assertIsNone(partie_remplacee(str(self.oeuvre.uuid), self.segment(ecarte=True)))
        self.assertIsNone(partie_remplacee(None, self.segment()))

    def test_deux_parties_pareilles_ambigu(self):
        creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        self.assertIsNone(partie_remplacee(str(self.oeuvre.uuid), self.segment()))

    def test_partie_deja_remplacee_ignoree(self):
        ancienne = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        nouvelle = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        ancienne.remplacee_par = nouvelle
        ancienne.save()
        self.assertEqual(partie_remplacee(str(self.oeuvre.uuid), self.segment()), str(nouvelle.uuid))

    def test_un_libelle_donne_distingue_deux_parties(self):
        """Trois feuilles de percussions d'un même morceau : seul le libellé les distingue."""
        cymbales = creer_partie(self.oeuvre, "Percussions", libelle="Percussions (cymbales)")
        segment = self.segment(instrument="Percussions", transposition="", pupitre="")
        oeuvre = str(self.oeuvre.uuid)
        self.assertEqual(partie_remplacee(oeuvre, {**segment, "libelle": "percussions (Cymbales)"}), str(cymbales.uuid))
        self.assertIsNone(partie_remplacee(oeuvre, {**segment, "libelle": "Percussions (caisse claire)"}))
        # Sans libellé, la question se pose toujours.
        self.assertEqual(partie_remplacee(oeuvre, {**segment, "libelle": ""}), str(cymbales.uuid))
        # Comparé à ce qui est affiché : une partie sans libellé saisi porte celui de l'appli.
        partie = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1")
        self.assertEqual(partie_remplacee(oeuvre, self.segment(libelle="Clarinette en Si♭ 1")), str(partie.uuid))
        # Le même pupitre écrit autrement : la même partie. Sans pupitre, seul le nom peut les distinguer.
        self.assertEqual(partie_remplacee(oeuvre, self.segment(libelle="1re clarinette")), str(partie.uuid))
        creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="", libelle="Clarinette solo")
        self.assertIsNone(partie_remplacee(oeuvre, self.segment(pupitre="", libelle="Clarinette d'écho")))

    def test_deux_cles_sont_deux_parties(self):
        """L'éditeur donne souvent l'euphonium en clé de sol et en clé de fa : deux parties, pas deux versions."""
        oeuvre = str(self.oeuvre.uuid)
        sol = creer_partie(self.oeuvre, "Euphonium", transposition="sib", cle="sol")
        segment = self.segment(instrument="Euphonium", pupitre="")
        self.assertIsNone(partie_remplacee(oeuvre, {**segment, "cle": "fa"}))
        self.assertEqual(partie_remplacee(oeuvre, {**segment, "cle": "sol"}), str(sol.uuid))
        # Une clé inconnue ne distingue rien : la question se pose.
        self.assertEqual(partie_remplacee(oeuvre, {**segment, "cle": ""}), str(sol.uuid))
        fa = creer_partie(self.oeuvre, "Euphonium", transposition="sib", cle="fa")
        self.assertEqual(partie_remplacee(oeuvre, {**segment, "cle": "fa"}), str(fa.uuid))
        self.assertIsNone(partie_remplacee(oeuvre, {**segment, "cle": ""}))

    def test_sans_instrument(self):
        grille = creer_partie(self.oeuvre, None, type="grille")
        segment = self.segment(type="grille", instrument=None, transposition="", pupitre="")
        self.assertEqual(partie_remplacee(str(self.oeuvre.uuid), segment), str(grille.uuid))
