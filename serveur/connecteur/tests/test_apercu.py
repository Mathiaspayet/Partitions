"""Ce que Claude montre avant de valider plusieurs imports : la somme de ce que le worker fera, dans l'ordre."""
from django.test import TestCase

from bibliotheque.models import Oeuvre, Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, oeuvre_proposee, pdf_partie, proposition, segment_propose

from .aides import AppelOutils


class ApercuDuLotTests(ImportsDEssai, AppelOutils, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("camille")
        self.graine = 0

    def fichier(self, nom, instrument, *, titre="Africa", source=Import.Source.CLAUDE, pupitre="1", libelle="", cle="sol", **oeuvre):
        self.graine += 1
        return self.import_a_verifier(
            pdf_partie(1, graine=self.graine), nom.rpartition("/")[2], nom_origine=nom, source=source,
            proposition_=proposition(
                oeuvres=[oeuvre_proposee(titre=titre, **oeuvre)],
                segments=[segment_propose(0, 0, instrument=instrument, pupitre=pupitre, libelle=libelle, cle=cle)],
            ),
        )  # fmt: skip

    def apercu(self, imports):
        return self.outil("valider_imports", uuids=[str(imp.uuid) for imp in imports])

    def ranger(self, imports):
        """L'accord donné, le worker range dans l'ordre des demandes."""
        self.outil("valider_imports", uuids=[str(imp.uuid) for imp in imports], confirmer=True)
        for tache in Tache.objects.filter(type="valider_import", etat=Tache.Etat.ATTENTE).order_by("id"):
            services.executer_validation(Import.objects.get(uuid=tache.parametres["import"]), par=self.compte, via="claude")
            tache.etat = Tache.Etat.TERMINEE
            tache.save(update_fields=["etat"])

    def test_les_fichiers_d_un_dossier_font_une_seule_oeuvre(self):
        existante = creer_oeuvre("Valse")
        imports = [
            self.fichier("123-AFRICA/flute.pdf", "Flûte"),
            self.fichier("123-AFRICA/clarinette.pdf", "Clarinette"),
            self.fichier("124-AFRICA/tuba.pdf", "Tuba"),  # un autre dossier : un autre arrangement, peut-être
            self.fichier("123-AFRICA/tuba.pdf", "Tuba"),
            self.fichier("valse.pdf", "Tuba", titre="Valse", existante=str(existante.uuid), source=Import.Source.WEB),
        ]
        resultat = self.apercu(imports)
        self.assertTrue(resultat["a_confirmer"])
        actions = [resume["oeuvres"][0]["action"] for resume in resultat["imports"]]
        self.assertEqual(actions, [
            "crée l'œuvre", "complète l'œuvre créée par « flute.pdf »", "crée l'œuvre", "complète l'œuvre créée par « flute.pdf »",
            "complète l'œuvre existante",
        ])  # fmt: skip
        self.assertEqual(resultat["en_tout"], {"oeuvres_creees": 2, "oeuvres_existantes_completees": 1, "parties": 5})
        self.assertFalse(Tache.objects.exists())
        # Et c'est bien ce que le worker fait.
        self.ranger(imports)
        self.assertEqual((Oeuvre.objects.count(), Partie.objects.count()), (3, 5))

    def test_deux_fois_la_meme_partie_est_dit_avant(self):
        imports = [self.fichier("123-AFRICA/flute.pdf", "Flûte"), self.fichier("123-AFRICA/flute bis.pdf", "Flûte")]
        resultat = self.apercu(imports)
        self.assertNotIn("a_choisir", resultat["imports"][0])
        self.assertIn("« flute.pdf »", resultat["imports"][1]["a_choisir"])
        self.assertEqual(resultat["en_tout"], {"oeuvres_creees": 1, "oeuvres_existantes_completees": 0, "parties": 1})
        self.ranger(imports)
        self.assertEqual(Partie.objects.count(), 1)
        imports[1].refresh_from_db()
        self.assertEqual(imports[1].etat, Import.Etat.A_VERIFIER)
        # Le choix se fait ensuite avec la proposition à jour, et l'accord de la personne.
        lu = self.outil("voir_import", uuid=str(imports[1].uuid))
        self.assertIn("Flûte", lu["ce_que_ferait_la_validation"]["oeuvres"][0]["parties"][0]["nouvelle_version_de"])
        lu["proposition"]["segments"][0]["remplace"] = None
        corrige = self.outil("corriger_import", uuid=str(imports[1].uuid), proposition=lu["proposition"])
        self.assertNotIn("nouvelle_version_de", corrige["ce_que_ferait_la_validation"]["oeuvres"][0]["parties"][0])
        self.ranger(imports[1:])
        self.assertEqual((Oeuvre.objects.count(), Partie.objets_actifs.filter(remplacee_par__isnull=True).count()), (1, 2))

    def test_deux_libelles_differents_sont_deux_parties(self):
        imports = [
            self.fichier("123-AFRICA/cymbales.pdf", "Percussions", pupitre="", libelle="Percussions (cymbales)"),
            self.fichier("123-AFRICA/caisse.pdf", "Percussions", pupitre="", libelle="Percussions (caisse claire)"),
            self.fichier("123-AFRICA/cymbales bis.pdf", "Percussions", pupitre="", libelle="Percussions (cymbales)"),
        ]
        resultat = self.apercu(imports)
        self.assertNotIn("a_choisir", resultat["imports"][1])
        self.assertIn("« cymbales.pdf »", resultat["imports"][2]["a_choisir"])
        self.assertEqual(resultat["en_tout"]["parties"], 2)
        # Et c'est bien ce que le worker fait.
        self.ranger(imports)
        self.assertEqual(set(Partie.objects.values_list("libelle", flat=True)), {"Percussions (cymbales)", "Percussions (caisse claire)"})
        imports[2].refresh_from_db()
        self.assertEqual(imports[2].etat, Import.Etat.A_VERIFIER)

    def test_deux_cles_sont_deux_parties(self):
        imports = [
            self.fichier("123-AFRICA/trombone 1 sol.pdf", "Trombone", cle="sol"),
            self.fichier("123-AFRICA/trombone 1.pdf", "Trombone", cle="fa"),
            self.fichier("123-AFRICA/trombone 1 bis.pdf", "Trombone", cle="fa"),
        ]
        resultat = self.apercu(imports)
        self.assertNotIn("a_choisir", resultat["imports"][1])
        self.assertIn("« trombone 1.pdf »", resultat["imports"][2]["a_choisir"])
        self.assertEqual(resultat["en_tout"]["parties"], 2)
        # Et c'est bien ce que le worker fait.
        self.ranger(imports)
        self.assertEqual(set(Partie.objects.filter(remplacee_par__isnull=True).values_list("cle", flat=True)), {"sol", "fa"})
        imports[2].refresh_from_db()
        self.assertEqual(imports[2].etat, Import.Etat.A_VERIFIER)

    def test_une_oeuvre_detachee_reste_a_part(self):
        premier, second = self.fichier("123-AFRICA/flute.pdf", "Flûte"), self.fichier("123-AFRICA/tuba.pdf", "Tuba")
        second.proposition["oeuvres"][0]["existante_proposee"] = str(creer_oeuvre("Africa").uuid)
        second.save(update_fields=["proposition"])
        resultat = self.apercu([premier, second])
        self.assertEqual([resume["oeuvres"][0]["action"] for resume in resultat["imports"]], ["crée l'œuvre", "crée l'œuvre"])

    def test_deux_nouvelles_versions_de_la_meme_partie(self):
        oeuvre = creer_oeuvre("Africa", compositeur="Louis Ganne")
        ancienne = creer_partie(oeuvre, "Flûte")
        imports = [
            self.fichier(nom, "Flûte", existante=str(oeuvre.uuid), source=Import.Source.WEB) for nom in ("scan 1.pdf", "scan 2.pdf")
        ]
        for imp in imports:
            imp.proposition["segments"][0].update(remplace=str(ancienne.uuid), transposition="", pupitre="")
            imp.save(update_fields=["proposition"])
        resultat = self.apercu(imports)
        self.assertIn("Flûte", resultat["imports"][0]["oeuvres"][0]["parties"][0]["nouvelle_version_de"])
        self.assertIn("« scan 1.pdf »", resultat["imports"][1]["a_choisir"])
        self.assertEqual(resultat["en_tout"], {"oeuvres_creees": 0, "oeuvres_existantes_completees": 1, "parties": 1})
        self.ranger(imports)
        self.assertEqual(Partie.objects.count(), 2)
        # Le second, montré de nouveau : le choix reste à faire tant qu'il n'est pas enregistré.
        resultat = self.apercu([imports[1], self.fichier("tuba.pdf", "Tuba", titre="Valse")])
        self.assertIn("vient d'être rangée", resultat["imports"][0]["a_choisir"])
        self.assertEqual(resultat["en_tout"]["parties"], 1)
