"""La balise {% vignette_titre %} : l'adresse du haut de la première page que montre une partie (architecture §8.4)."""
from django.template import engines
from django.test import TestCase

from bibliotheque.models import Partie
from bibliotheque.tests.outils import creer_oeuvre, creer_partie


def adresse(partie):
    return engines["django"].from_string("{% autoescape off %}{% vignette_titre partie %}{% endautoescape %}").render({"partie": partie})


class VignetteTitreTests(TestCase):
    def test_la_premiere_page_montree_a_l_endroit(self):
        partie = creer_partie(creer_oeuvre("Essai"))
        base = f"/fichiers/{partie.fichier.sha256}/pages"
        self.assertEqual(adresse(partie), f"{base}/0.jpg?cadre=titre")
        partie.pages, partie.ordre_lecture = [{"rotation": 0}, {"rotation": 90}], [1, 0]
        partie.save()
        partie = Partie.objects.select_related("fichier").get(pk=partie.pk)
        with self.assertNumQueries(0):
            self.assertEqual(adresse(partie), f"{base}/1.jpg?cadre=titre&rotation=90")

    def test_une_page_deja_coupee_n_a_pas_de_zone(self):
        """Le PDF ne montre déjà que la moitié (§5.6.8) : la couper encore ne garderait qu'un quart de la feuille."""
        pages = [{"rotation": 0, "decoupe": {"page": 0, "boite": [0.5, 0, 1, 1]}}]
        self.assertEqual(adresse({"sha256": "ab" * 32, "pages": pages}), f"/fichiers/{'ab' * 32}/pages/0.jpg?cadre=titre")

    def test_un_dictionnaire_ou_rien(self):
        self.assertEqual(
            adresse({"sha256": "ab" * 32, "pages": [{"rotation": 270}], "ordre_lecture": None}),
            f"/fichiers/{'ab' * 32}/pages/0.jpg?cadre=titre&rotation=270",
        )
        self.assertEqual(adresse({"sha256": "ab" * 32}), f"/fichiers/{'ab' * 32}/pages/0.jpg?cadre=titre")
        for rien in (None, "", {}, {"sha256": None}):
            with self.subTest(rien):
                self.assertEqual(adresse(rien), "")
