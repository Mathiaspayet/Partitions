"""Les pages HTML partent compressées ; les fichiers et l'API des tablettes, jamais (web/compression.py)."""
import gzip

from django.http import FileResponse, HttpResponse, JsonResponse, StreamingHttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase

from bibliotheque.tests.outils import MOT_DE_PASSE, creer_compte
from web.compression import CompressionPagesMiddleware

LONG = "Harmonie de démonstration " * 200


class CompressionDesPages(SimpleTestCase):
    def _passer(self, reponse, accepte="gzip, deflate, br"):
        requete = RequestFactory().get("/", headers={"accept-encoding": accepte})
        return CompressionPagesMiddleware(lambda _requete: reponse)(requete)

    def test_une_page_est_compressee_et_se_relit(self):
        reponse = self._passer(HttpResponse(LONG))
        self.assertEqual(reponse["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(reponse.content).decode(), LONG)
        self.assertLess(len(reponse.content), len(LONG.encode()) / 5)
        self.assertEqual(int(reponse["Content-Length"]), len(reponse.content))
        self.assertIn("Accept-Encoding", reponse["Vary"])

    def test_un_navigateur_qui_n_accepte_pas_gzip_recoit_la_page_telle_quelle(self):
        reponse = self._passer(HttpResponse(LONG), accepte="identity")
        self.assertNotIn("Content-Encoding", reponse)
        self.assertEqual(reponse.content.decode(), LONG)

    def test_ni_fichier_ni_json_ni_flux_ni_morceau(self):
        octets = LONG.encode()
        cas = {
            "pdf": HttpResponse(octets, content_type="application/pdf"),
            "image": HttpResponse(octets, content_type="image/jpeg"),
            "json": JsonResponse({"texte": LONG}),
            "flux html": StreamingHttpResponse([octets], content_type="text/html"),
            "fichier": FileResponse([octets], content_type="application/pdf"),
            "morceau": HttpResponse(octets, status=206),
        }
        for nom, reponse in cas.items():
            with self.subTest(nom):
                self.assertNotIn("Content-Encoding", self._passer(reponse))


class CompressionDuSite(TestCase):
    def test_l_accueil_est_compresse(self):
        creer_compte("camille")
        self.client.login(username="camille", password=MOT_DE_PASSE)
        page = self.client.get("/", headers={"accept-encoding": "gzip"})
        self.assertEqual((page.status_code, page["Content-Encoding"]), (200, "gzip"))
        self.assertIn('<html lang="fr">', gzip.decompress(page.content).decode())
