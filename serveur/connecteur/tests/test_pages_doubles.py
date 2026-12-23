"""Outil couper_pages_doubles, et « couper » dans voir_import et corriger_import (architecture §5.6.8, §14)."""
import re

from django.test import TestCase

from bibliotheque import corbeille
from bibliotheque.models import Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from exploitation import execution
from importation import services
from importation.models import Import
from importation.tests.outils_pages_doubles import pdf_feuilles
from importation.tests.test_services_outils import ImportsDEssai, analyse_ecrite, oeuvre_proposee, proposition, segment_propose

from .aides import AppelOutils


class CouperPagesDoublesTests(AppelOutils, ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.compte = creer_compte("camille")
        self.flute = self.ranger("Flûte", [(1, 2), (3, 4)], [0, 1])
        self.oeuvre = self.flute.oeuvre

    def importer(self, instrument, feuilles, doubles, *, couper=None, **options):
        existante = getattr(self, "oeuvre", None)
        segment = segment_propose(0, len(feuilles) - 1, instrument=instrument, transposition="", cle="", pupitre="")
        if couper is not None:
            segment["couper"] = couper
        return self.import_a_verifier(
            pdf_feuilles(feuilles, **options), f"{instrument}.pdf",
            analyse=analyse_ecrite(len(feuilles), {i: {"page_double": True} for i in doubles}),
            proposition_=proposition(
                oeuvres=[oeuvre_proposee(titre="Marche", existante=str(existante.uuid) if existante else None)], segments=[segment]
            ),
        )  # fmt: skip

    def ranger(self, instrument, feuilles, doubles, **options):
        imp = self.importer(instrument, feuilles, doubles, couper=False, **options)
        services.valider(imp, None, par=self.compte, via="web")
        imp.refresh_from_db()
        return Partie.objects.select_related("oeuvre").get(uuid=imp.parties[0])

    def couper(self, **arguments):
        return self.outil("couper_pages_doubles", oeuvre=str(self.oeuvre.uuid), **arguments)

    def tourner(self):
        with self.assertLogs("exploitation.execution"):
            execution.executer(Tache.objects.get(type="couper_pages_doubles", etat="attente"))

    def test_une_partie_sans_confirmation(self):
        fiche = self.outil("voir_oeuvre", uuid=str(self.oeuvre.uuid))
        self.assertEqual(fiche["pages_doubles"]["a_couper"], ["Flûte"])
        reponse = self.couper()
        self.assertIn("Découpe des pages doubles de « Flûte » (« Marche ») confiée au worker", reponse["fait"])
        self.assertEqual(self.outil("voir_oeuvre", uuid=str(self.oeuvre.uuid))["pages_doubles"]["decoupe"]["etat"], "En attente")
        self.tourner()
        fiche = self.outil("voir_oeuvre", uuid=str(self.oeuvre.uuid))
        self.assertEqual(
            fiche["pages_doubles"], {"decoupe": {"etat": "Terminée", "message": "1 partie coupée en deux : 2 feuilles, 4 pages."}}
        )
        self.assertEqual(self.couper()["fait"], "Rien à couper.")
        self.flute.refresh_from_db()
        ligne = self.outil("historique", objet=str(self.flute.remplacee_par.uuid))["actions"][0]
        self.assertEqual((ligne["qui"], ligne["via"]), (self.compte.profil.nom_affiche or self.compte.username, "Claude"))

    def test_le_texte_d_une_page_coupee_est_le_sien(self):
        """Le contenu du PDF garde le texte de toute la feuille : seulement celui que la page montre est lu."""
        entiere = self.outil("lire_texte_page", uuid=str(self.flute.uuid), page=0)
        self.assertIn("Page 1", entiere["texte"])
        self.assertIn("Page 2", entiere["texte"])
        self.couper()
        self.tourner()
        self.flute.refresh_from_db()
        for page in range(4):
            lu = self.outil("lire_texte_page", uuid=str(self.flute.remplacee_par.uuid), page=page)
            self.assertEqual((lu["source_texte"], re.findall(r"Page \d", lu["texte"])), ("pdf", [f"Page {page + 1}"]))

    def test_une_partie_nommee_que_l_analyse_n_a_pas_reconnue(self):
        """Nommées ensemble, une partie reconnue et une autre d'un autre format : les deux sont coupées."""
        tuba = self.ranger("Tuba", [(5, 6)], [], taille=(842, 595))
        nommees = [str(self.flute.uuid), str(tuba.uuid)]
        self.assertTrue(self.couper(parties=nommees)["a_confirmer"])
        self.couper(parties=nommees, confirmer=True)
        self.tourner()
        message = self.outil("voir_oeuvre", uuid=str(self.oeuvre.uuid))["pages_doubles"]["decoupe"]["message"]
        self.assertEqual(message, "2 parties coupées en deux : 3 feuilles, 6 pages.")

    def test_plusieurs_parties_demandent_l_accord(self):
        self.ranger("Hautbois", [(1, 2)], [])
        reponse = self.couper()
        self.assertTrue(reponse["a_confirmer"])
        self.assertEqual([(p["libelle"], p["feuilles"]) for p in reponse["parties"]], [("Flûte", 2), ("Hautbois", 1)])
        self.assertFalse(Tache.objects.filter(type="couper_pages_doubles").exists())
        self.assertEqual(len(self.couper(confirmer=True)["parties"]), 2)
        self.couper(confirmer=True)  # rappelé : la même tâche
        self.assertEqual(Tache.objects.filter(type="couper_pages_doubles").count(), 1)

    def test_parties_nommees(self):
        """La personne voit des pages doubles que l'appli n'a pas reconnues : elle peut nommer la partie."""
        seule = creer_oeuvre("Valse")
        basson = creer_partie(seule, "Basson")
        reponse = self.outil("couper_pages_doubles", oeuvre=str(seule.uuid))
        self.assertIn("rappeler avec « parties »", reponse["remarque"])
        reponse = self.outil("couper_pages_doubles", oeuvre=str(seule.uuid), parties=[str(basson.uuid)])
        self.assertIn("Basson", reponse["fait"])
        self.assertIn("n'est pas une partie de", self.erreur("couper_pages_doubles", oeuvre=str(self.oeuvre.uuid), parties=[str(basson.uuid)]))
        corbeille.mettre_a_la_corbeille(basson, par=self.compte, via="web")
        reponse = self.outil("couper_pages_doubles", oeuvre=str(seule.uuid), parties=[str(basson.uuid)])
        self.assertIn("à la corbeille", reponse["refusees"][0]["raison"])

    def test_couper_dans_un_import(self):
        imp = self.importer("Hautbois", [(1, 2), (3, 4)], [0])
        vu = self.outil("voir_import", uuid=str(imp.uuid))
        self.assertIs(vu["proposition"]["segments"][0]["couper"], True)
        self.assertEqual(vu["ce_que_ferait_la_validation"]["oeuvres"][0]["parties"][0]["pages_doubles"], "coupées en deux")
        self.assertIn("deux pages côte à côte", vu["lecture_des_pages"][0]["page_double"])
        proposee = vu["proposition"]
        proposee["segments"][0]["couper"] = False
        fait = self.outil("corriger_import", uuid=str(imp.uuid), proposition=proposee)
        self.assertNotIn("pages_doubles", fait["ce_que_ferait_la_validation"]["oeuvres"][0]["parties"][0])
        self.assertIs(Import.objects.get(pk=imp.pk).proposition["segments"][0]["couper"], False)
        self.assertIs(self.outil("voir_import", uuid=str(imp.uuid))["proposition"]["segments"][0]["couper"], False)
        # Un import ordinaire n'en parle pas.
        ordinaire = self.importer("Cor", [7], [])
        self.assertNotIn("couper", self.outil("voir_import", uuid=str(ordinaire.uuid))["proposition"]["segments"][0])
