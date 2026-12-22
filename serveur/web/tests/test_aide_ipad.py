"""
Aide « Sur iPad » (constat WL-07) : à la maison, l'adresse est en http et le navigateur ne peut pas
garder l'écran allumé (Wake Lock : HTTPS seulement). L'aide doit dire quoi régler sur l'iPad.
"""
from django.test import TestCase

from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte


class AideIpad(TestCase):
    def test_l_aide_dit_comment_garder_l_ecran_allume(self):
        creer_compte("camille")
        self.client.login(username="camille", password=MOT_DE_PASSE)
        reponse = self.client.get("/aide/ipad/")
        self.assertContains(reponse, "Verrouillage automatique")
        self.assertContains(reponse, "http://")
        self.assertContains(reponse, "https://")
