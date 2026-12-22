"""
Ce qui change dans la bibliothèque entre l'analyse d'un import et sa validation (importation/actualisation.py) :
instrument renommé, œuvre ou partie rangée entre-temps par un autre fichier. La proposition montrée en tient
compte, et ce que la personne a choisi n'est jamais refait à sa place.
"""
import json

from django.test import TestCase
from django.urls import reverse

from bibliotheque import instruments
from bibliotheque.models import Instrument, Oeuvre, Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from importation import services
from importation.models import Import

from .test_indications import EnvoisDeClaude, etiquette, oeuvre_du_fichier, segment_vide
from .test_services_outils import oeuvre_proposee, pdf_partie, proposition, segment_propose


class ActualisationTests(EnvoisDeClaude, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("lea")
        self.client.force_login(self.compte)

    # -- aides -------------------------------------------------------------------------------

    def envoyer(self, instrument, *, titre="Marche", dossier="Divers", graine=1, **valeurs):
        """Un fichier envoyé par Claude, lu sans hésitation sur la page (donc « sûr »)."""
        imp = self.recevoir_avec({}, f"{instrument}-{graine}.pdf", dossier=dossier, graine=graine)
        return self.analyser(
            imp, [oeuvre_proposee(titre=titre)], [segment_propose(0, 0, instrument=instrument, **valeurs)],
            {0: etiquette(instrument, 0.97)},
        )  # fmt: skip

    def page(self, imp):
        return self.client.get(reverse("importation:verifier", args=[imp.uuid])).context["donnees"]

    def poster(self, nom, imp, donnees):
        return self.client.post(
            reverse(f"importation:{nom}", args=[imp.uuid]), json.dumps({"proposition": donnees}),
            content_type="application/json", HTTP_ACCEPT="application/json",
        )  # fmt: skip

    def worker(self, imp):
        """Ce que fait la tâche « valider_import » planifiée par la page."""
        self.assertTrue(Tache.objects.filter(type="valider_import", parametres__import=str(imp.uuid)).exists())
        services.executer_validation(Import.objects.get(pk=imp.pk), par=self.compte, via="web")
        imp.refresh_from_db()

    # -- « Créer plutôt une nouvelle œuvre » ---------------------------------------------------

    def test_creer_plutot_une_nouvelle_oeuvre_est_respecte(self):
        premier, second = self.envoyer("Clarinette"), self.envoyer("Tuba", graine=2)
        services.valider(premier, None, par=self.compte, via="web")
        propose = self.page(second)["proposition"]
        self.assertEqual(propose["oeuvres"][0]["existante"], str(Oeuvre.objects.get().uuid))
        # Le bouton de la page : l'œuvre est détachée, tout le reste est renvoyé tel quel.
        propose["oeuvres"][0]["existante"] = None
        self.assertEqual(self.poster("enregistrer", second, propose).status_code, 200)
        self.assertIsNone(self.page(second)["proposition"]["oeuvres"][0]["existante"])  # toujours là en rouvrant la page
        self.assertEqual(self.poster("valider", second, propose).status_code, 200)
        self.worker(second)
        self.assertEqual(second.etat, Import.Etat.VALIDE, second.message)
        self.assertEqual(Oeuvre.objects.count(), 2)

    def test_une_oeuvre_proposee_des_l_analyse_se_detache_aussi(self):
        premier = self.envoyer("Clarinette")
        services.valider(premier, None, par=self.compte, via="web")
        existante = str(Oeuvre.objects.get().uuid)
        second = self.recevoir_avec({}, "Tuba.pdf", dossier="Divers", graine=2)
        Import.objects.filter(pk=premier.pk).update(valide_le=second.cree_le)  # validé juste après son arrivée
        self.analyser(second, [oeuvre_proposee(titre="Marche", existante=existante)], [segment_propose(0, 0, instrument="Tuba")])
        propose = self.page(second)["proposition"]
        propose["oeuvres"][0]["existante"] = None
        self.poster("valider", second, propose)
        self.worker(second)
        self.assertEqual(Oeuvre.objects.count(), 2)

    def test_une_page_ouverte_avant_la_premiere_validation(self):
        """La page montrait « Nouvelle œuvre » faute de mieux : ce n'est pas un choix, les fichiers se rejoignent."""
        premier, second = self.envoyer("Clarinette"), self.envoyer("Tuba", graine=2)
        propose = self.page(second)["proposition"]
        services.valider(premier, None, par=self.compte, via="web")
        self.poster("valider", second, propose)
        self.worker(second)
        self.assertEqual(Oeuvre.objects.count(), 1)
        self.assertEqual(Partie.objects.count(), 2)

    # -- Deux scans de la même partie ----------------------------------------------------------

    def test_deux_scans_de_la_meme_partie_meme_resultat_dans_les_deux_ordres(self):
        premier, second = self.envoyer("Clarinette"), self.envoyer("Clarinette", graine=2)
        self.assertTrue(services.est_sur(second))
        services.valider(premier, None, par=self.compte, via="web")
        partie = Partie.objects.get()
        apres = self.recevoir_avec({}, "Clarinette-3.pdf", dossier="Divers", graine=3)
        self.analyser(
            apres, [oeuvre_proposee(titre="Marche", existante=str(partie.oeuvre.uuid))], [segment_propose(0, 0, remplace=str(partie.uuid))]
        )
        for imp in (second, apres):
            segment = self.page(imp)["proposition"]["segments"][0]
            self.assertEqual(segment["remplace"], str(partie.uuid))
            self.assertFalse(services.est_sur(imp))
        self.assertEqual(services.imports_surs(), [])
        # La personne confirme : c'est une nouvelle version, pas une partie de plus.
        self.assertEqual(self.poster("valider", second, self.page(second)["proposition"]).status_code, 200)
        self.worker(second)
        self.assertEqual(Partie.objets_actifs.filter(remplacee_par__isnull=True).count(), 1)
        self.assertEqual(Partie.objects.count(), 2)

    def test_une_partie_de_plus_est_respectee(self):
        premier, second = self.envoyer("Clarinette"), self.envoyer("Clarinette", graine=2)
        services.valider(premier, None, par=self.compte, via="web")
        propose = self.page(second)["proposition"]
        propose["segments"][0]["remplace"] = None  # « Non : une partie de plus »
        self.poster("enregistrer", second, propose)
        self.assertIsNone(self.page(second)["proposition"]["segments"][0]["remplace"])
        self.poster("valider", second, propose)
        self.worker(second)
        self.assertEqual((Oeuvre.objects.count(), Partie.objets_actifs.filter(remplacee_par__isnull=True).count()), (1, 2))

    def test_un_remplacement_que_personne_n_a_vu_attend_un_choix(self):
        """La page était ouverte avant : ni remplacement caché, ni seconde partie identique."""
        premier, second = self.envoyer("Clarinette"), self.envoyer("Clarinette", graine=2)
        ancienne_page = self.page(second)["proposition"]
        services.valider(premier, None, par=self.compte, via="web")
        reponse = self.poster("valider", second, ancienne_page)
        self.assertEqual(reponse.status_code, 422)
        self.assertIn("une partie de plus", reponse.json()["message"])
        with self.assertRaisesMessage(services.PropositionInvalide, "une partie de plus"):
            services.demander_validation(second, None, par=self.compte, via="claude")
        self.assertFalse(Tache.objects.filter(type="valider_import").exists())
        # Même chose dans le worker, quand les deux ont été demandées à la suite.
        services.executer_validation(second, par=self.compte, via="web")
        second.refresh_from_db()
        self.assertEqual(second.etat, Import.Etat.A_VERIFIER)
        self.assertIn("une partie de plus", second.message)
        self.assertEqual(Partie.objects.count(), 1)

    def test_deux_scans_pour_une_oeuvre_qui_existait_deja(self):
        """Sans dossier commun : l'œuvre était connue des deux analyses, pas la partie."""
        oeuvre = creer_oeuvre("Marche", compositeur="Louis Ganne")
        ancienne = creer_partie(oeuvre, "Tuba")  # déjà là à l'analyse : « une partie de plus » a pu être choisi
        imports = [
            self.import_a_verifier(
                pdf_partie(1, graine=graine), f"scan-{graine}.pdf",
                proposition_=proposition(
                    oeuvres=[oeuvre_proposee(existante=str(oeuvre.uuid))],
                    segments=[segment_propose(0, 0, instrument=instrument, transposition=transposition, pupitre="")],
                ),
            )
            for graine, instrument, transposition in ((1, "Clarinette", "sib"), (2, "Clarinette", "sib"), (3, "Tuba", ""))
        ]  # fmt: skip
        self.assertTrue(all(services.est_sur(imp) for imp in imports))
        services.valider(imports[0], None, par=self.compte, via="web")
        clarinette = Partie.objects.get(instrument__nom="Clarinette")
        self.assertEqual(self.page(imports[1])["proposition"]["segments"][0]["remplace"], str(clarinette.uuid))
        self.assertFalse(services.est_sur(imports[1]))
        self.assertIsNone(self.page(imports[2])["proposition"]["segments"][0]["remplace"], ancienne)
        self.assertTrue(services.est_sur(imports[2]))

    def test_trois_scans_le_troisieme_remplace_le_deuxieme(self):
        premier, second, troisieme = (self.envoyer("Clarinette", graine=graine) for graine in (1, 2, 3))
        services.valider(premier, None, par=self.compte, via="web")
        propose = self.page(troisieme)["proposition"]
        self.poster("enregistrer", troisieme, propose)
        self.poster("valider", second, self.page(second)["proposition"])
        self.worker(second)
        actuelle = Partie.objets_actifs.get(remplacee_par__isnull=True)
        self.assertEqual(self.page(troisieme)["proposition"]["segments"][0]["remplace"], str(actuelle.uuid))
        self.assertEqual(self.poster("valider", troisieme, propose).status_code, 422)  # l'ancienne page : à revoir
        self.poster("valider", troisieme, self.page(troisieme)["proposition"])
        self.worker(troisieme)
        self.assertEqual(troisieme.etat, Import.Etat.VALIDE, troisieme.message)

    # -- Instrument renommé --------------------------------------------------------------------

    def renommer(self, ancien, nouveau, **valeurs):
        instruments.enregistrer(Instrument.objects.get(nom=ancien), par=self.compte, via="claude", nom=nouveau, **valeurs)

    def test_un_instrument_renomme_ne_bloque_pas_les_imports_en_attente(self):
        imp = self.envoyer("Clarinette")
        propose = self.page(imp)["proposition"]
        self.renommer("Clarinette", "Clarinette en si♭")
        donnees = self.page(imp)
        self.assertEqual(donnees["proposition"]["segments"][0]["instrument"], "Clarinette en si♭")
        self.assertIn("Clarinette en si♭", [instrument["nom"] for instrument in donnees["instruments"]])
        self.assertTrue(services.est_sur(imp))
        # Même une page ouverte avant le changement de nom s'enregistre et se valide.
        self.assertEqual(self.poster("enregistrer", imp, propose).status_code, 200)
        self.assertEqual(self.poster("valider", imp, propose).status_code, 200)
        self.worker(imp)
        self.assertEqual(Partie.objects.get().instrument.nom, "Clarinette en si♭")

    def test_renomme_avec_de_nouveaux_synonymes(self):
        imp = self.envoyer("Clarinette")
        self.renommer("Clarinette", "Clarinette en si♭", synonymes=["cl", "klarinette"])
        self.assertIn("clarinette", Instrument.objects.get(nom="Clarinette en si♭").synonymes)
        services.valider(imp, None, par=self.compte, via="web")
        # Un second appel sans changer le nom remplace bien toute la liste.
        instruments.enregistrer(Instrument.objects.get(nom="Clarinette en si♭"), par=self.compte, via="claude", synonymes=["cl"])
        self.assertEqual(Instrument.objects.get(nom="Clarinette en si♭").synonymes, ["cl"])

    def test_une_indication_d_avant_le_changement_de_nom(self):
        imp = self.recevoir_avec({"titre": "Africa", "instrument": "Saxophone alto"})
        self.renommer("Saxophone alto", "Sax. alto mi♭")
        self.analyser(imp, [oeuvre_du_fichier()], [segment_vide(0, 0)])
        self.assertEqual(imp.proposition["segments"][0]["instrument"], "Sax. alto mi♭")
        services.valider(imp, None, par=self.compte, via="web")
        self.assertEqual(Partie.objects.get().instrument.nom, "Sax. alto mi♭")

    def test_un_instrument_desactive_n_est_plus_sur(self):
        imp = self.envoyer("Clarinette")
        instruments.enregistrer(Instrument.objects.get(nom="Clarinette"), par=self.compte, via="claude", actif=False)
        self.assertFalse(services.est_sur(imp))
        with self.assertRaisesMessage(services.PropositionInvalide, "Choisissez-le dans la liste"):
            services.demander_validation(imp, None, par=self.compte, via="web")
