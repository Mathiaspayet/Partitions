"""
Pages introuvables et erreurs (constat WL-06) : en production (DEBUG désactivé, comme dans les tests),
une adresse inconnue ou un élément mis à la corbeille donnait la page brute de Django, en anglais et
sans menu. Désormais : une page en français, avec le menu, qui dit quoi faire ; l'historique ne mène
plus vers la fiche d'un élément à la corbeille, mais vers la corbeille. Les API restent en JSON.
"""
import uuid

from django.test import RequestFactory, TestCase
from django.views.defaults import server_error

from bibliotheque import corbeille, historique
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte, creer_oeuvre


class PagesIntrouvables(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")

    def test_setlist_inconnue_en_francais_avec_le_menu(self):
        self.client.login(username="camille", password=MOT_DE_PASSE)
        reponse = self.client.get(f"/setlists/{uuid.uuid4()}/")
        self.assertEqual(reponse.status_code, 404)
        self.assertNotContains(reponse, "Not Found", status_code=404)
        self.assertContains(reponse, "Cette page n'existe pas, ou plus", status_code=404)
        self.assertContains(reponse, '<html lang="fr">', status_code=404)
        # Le menu du site, et les deux issues proposées.
        self.assertContains(reponse, 'class="navigation-principale"', status_code=404)
        self.assertContains(reponse, 'href="/bibliotheque/"', status_code=404)
        self.assertContains(reponse, 'href="/corbeille/"', status_code=404)

    def test_adresse_inconnue_sans_session(self):
        reponse = self.client.get("/nexistepas/")
        self.assertEqual(reponse.status_code, 404)
        self.assertContains(reponse, "Cette page n'existe pas, ou plus", status_code=404)

    def test_erreur_500_en_francais_sans_le_gabarit_de_base(self):
        reponse = server_error(RequestFactory().get("/"))
        self.assertEqual(reponse.status_code, 500)
        texte = reponse.content.decode()
        self.assertNotIn("Server Error", texte)
        self.assertIn("Une erreur est survenue sur le NAS", texte)
        self.assertIn("Réessayez dans un instant", texte)

    def test_les_api_restent_en_json(self):
        self.client.login(username="camille", password=MOT_DE_PASSE)
        reponse = self.client.get(f"/lecteur/api/annotations?partie={uuid.uuid4()}")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse["Content-Type"], "application/json")
        reponse = self.client.get(f"/fichiers/{'f' * 64}.pdf")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse["Content-Type"], "application/json")


class HistoriqueVersLaCorbeille(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.client.login(username="camille", password=MOT_DE_PASSE)

    def test_element_a_la_corbeille_mene_a_la_corbeille(self):
        setlist = enregistrer_setlist({"titre": "Concert annulé", "elements": []}, par=self.camille, via="web")
        oeuvre = creer_oeuvre("Amazing Grace")
        gardee = creer_oeuvre("Libertango")
        corbeille.mettre_a_la_corbeille(setlist, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(oeuvre, par=self.camille, via="web")
        historique.tracer("modifier", gardee, par=self.camille, via="web", resume="Œuvre « Libertango » modifiée.")
        reponse = self.client.get("/historique/")
        self.assertEqual(reponse.status_code, 200)
        page = reponse.content.decode()
        self.assertNotIn(f'href="/setlists/{setlist.uuid}/"', page)
        self.assertNotIn(f'href="/oeuvres/{oeuvre.uuid}/"', page)
        self.assertIn("(à la corbeille)", page)
        self.assertIn('href="/corbeille/"', page.split('class="liste section"')[1])
        # Un élément toujours là garde son lien.
        self.assertIn(f'href="/oeuvres/{gardee.uuid}/"', page)
