"""
Mémoire du worker pendant la validation et la réception (SFI-01, architecture §3.5).

Le worker est limité à 1,5 Go. pypdf, ouvert sur un CHEMIN, copie tout le fichier en mémoire, et son
lecteur n'est libéré qu'au passage du ramasse-miettes cyclique : un scan de 234 Mo coupé en 40 parties
montait à 3 Go pendant la validation (une copie du fichier par partie), et 6 gros scans déposés ensemble
dépassaient la limite pendant la réception. extraire_pages() passe désormais à pypdf un fichier ouvert,
lu à la demande : la mémoire ne dépend plus de la taille du fichier.

Le test est déterministe et rapide (un PDF de quelques Mo, ramasse-miettes coupé) ; la mesure sur un vrai
scan de 234 Mo est faite à part (sonde manuelle, voir le compte rendu du correctif).

Si la validation fait quand même tomber le worker, l'import le dit (apres_plantage « valider_import »).
"""
import gc
import io
import os
import shutil
import tempfile
import tracemalloc
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from PIL import Image

from bibliotheque.models import Tache
from exploitation import execution
from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, texte_des_pages


def gros_pdf(nb_pages=24, largeur=640, hauteur=480):
    """
    Un PDF de scan (bruit en niveaux de gris, peu compressible) d'environ 6 Mo : beaucoup de pages
    (250 Ko chacune), pour que la copie du FICHIER entier se distingue nettement des pages extraites.
    """
    import img2pdf

    pages = []
    for _ in range(nb_pages):
        image = Image.frombytes("L", (largeur, hauteur), os.urandom(largeur * hauteur))
        tampon = io.BytesIO()
        image.save(tampon, "JPEG", quality=92)
        pages.append(tampon.getvalue())
    return img2pdf.convert(pages)


class ExtrairePagesMemoireTests(SimpleTestCase):
    def setUp(self):
        dossier = Path(tempfile.mkdtemp(prefix="partitions-memoire-"))
        self.addCleanup(shutil.rmtree, dossier, ignore_errors=True)
        self.chemin = dossier / "scan.pdf"
        self.chemin.write_bytes(gros_pdf())
        self.taille = self.chemin.stat().st_size

    def memoire_tenue_apres(self, appels):
        """Mémoire Python encore tenue après ces appels, sans passage du ramasse-miettes cyclique."""
        gc.collect()
        gc.disable()
        tracemalloc.start()
        try:
            for appel in appels:
                appel()
            tenue, _pic = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
            gc.enable()
            gc.collect()
        return tenue

    def test_dix_parties_ne_gardent_pas_dix_copies_du_fichier(self):
        self.assertGreater(self.taille, 5_000_000)
        tenue = self.memoire_tenue_apres([lambda: services.extraire_pages(self.chemin, 0, 0)] * 10)
        self.assertLess(
            tenue,
            2 * self.taille,
            f"{tenue / 1e6:.0f} Mo encore tenus après 10 parties d'un PDF de {self.taille / 1e6:.0f} Mo : "
            "chaque partie garde une copie du fichier.",
        )

    def test_verifier_lisible_ne_garde_pas_de_copie(self):
        tenue = self.memoire_tenue_apres([lambda: services.verifier_lisible(self.chemin)] * 6)
        self.assertLess(tenue, 2 * self.taille)

    def test_les_pages_sont_toujours_copiees_sans_perte(self):
        from pypdf import PdfReader

        contenu = services.extraire_pages(self.chemin, 1, 2)
        source = PdfReader(str(self.chemin))
        copie = PdfReader(io.BytesIO(contenu))
        self.assertEqual(len(copie.pages), 2)
        for index, page in enumerate(copie.pages, start=1):
            (image,) = [objet.get_object() for objet in page["/Resources"]["/XObject"].values()]
            (originale,) = [objet.get_object() for objet in source.pages[index]["/Resources"]["/XObject"].values()]
            self.assertEqual(image._data, originale._data)  # le JPEG lui-même, pas ré-encodé

    def test_extraire_pages_d_un_pdf_a_texte(self):
        from importation.tests.test_services_outils import pdf_pages_texte

        self.chemin.write_bytes(pdf_pages_texte(["Un", "Deux", "Trois"]))
        self.assertEqual(texte_des_pages(services.extraire_pages(self.chemin, 1, 2)), ["Deux", "Trois"])


class ValidationQuiFaitTomberLeWorkerTests(ImportsDEssai, TestCase):
    """Validation coupée net (processus tué pour mémoire dépassée) : l'import le dit au lieu de rester muet."""

    def tache_coupee(self, imp, tentatives=0):
        return Tache.objects.create(
            type="valider_import",
            parametres={"import": str(imp.uuid), "via": "web"},
            etat=Tache.Etat.EN_COURS,
            tentatives=tentatives,
            cree_le=timezone.now(),
            debut=timezone.now(),
        )

    def test_premier_plantage_message_et_nouvel_essai(self):
        imp = self.import_a_verifier()
        tache = self.tache_coupee(imp)
        execution.remettre_interrompues(plantage=True)
        imp.refresh_from_db()
        tache.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER, "L'import reste à vérifier : on peut corriger et revalider.")
        self.assertIn("mémoire", imp.message)
        self.assertIn("réessayée", imp.message)
        self.assertEqual(tache.etat, Tache.Etat.ATTENTE)

    def test_dernier_essai_conseille_de_couper_le_pdf(self):
        imp = self.import_a_verifier()
        tache = self.tache_coupee(imp, tentatives=3)
        execution.remettre_interrompues(plantage=True)
        imp.refresh_from_db()
        tache.refresh_from_db()
        self.assertEqual(tache.etat, Tache.Etat.ERREUR)
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("mémoire", imp.message)
        self.assertIn("à chaque essai", imp.message)
        self.assertIn("Coupez le PDF", imp.message)
        self.assertNotIn("réessayée", imp.message)

    def test_import_deja_valide_pas_touche(self):
        imp = self.import_a_verifier(etat=Import.Etat.VALIDE, message="")
        self.tache_coupee(imp)
        execution.remettre_interrompues(plantage=True)
        imp.refresh_from_db()
        self.assertEqual(imp.message, "")
