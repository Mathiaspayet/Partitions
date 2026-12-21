"""
PDF protégés contre la modification (architecture §3.5) : chiffrés en AES avec un mot de passe
propriétaire seulement, ils s'ouvrent sans mot de passe. C'est le cas de beaucoup de PDF achetés chez
les éditeurs : ils doivent aller jusqu'à la bibliothèque. Et une validation qui échoue pour une raison
imprévue le dit sur l'import, au lieu de le laisser « à vérifier » sans un mot.
"""
import io
from unittest import mock

import pikepdf
from django.test import TestCase

from bibliotheque import fichiers
from bibliotheque.models import Partie

from importation import services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie


def pdf_proprietaire(contenu, *, aes256):
    """Le même PDF, chiffré en AES-128 (R=4) ou AES-256 (R=6), mot de passe propriétaire seul."""
    tampon = io.BytesIO()
    with pikepdf.open(io.BytesIO(contenu)) as pdf:
        permissions = pikepdf.Permissions(modify_other=False, extract=False)
        chiffrement = pikepdf.Encryption(owner="editeur", user="", R=6 if aes256 else 4, aes=True, allow=permissions)
        pdf.save(tampon, encryption=chiffrement)
    return tampon.getvalue()


class PdfProprietaireAesTests(ImportsDEssai, TestCase):
    def test_valide_jusqu_a_la_bibliotheque(self):
        for aes256 in (False, True):
            with self.subTest(aes256=aes256):
                contenu = pdf_proprietaire(pdf_partie(2, graine=20 + aes256), aes256=aes256)
                with pikepdf.open(io.BytesIO(contenu)) as pdf:
                    self.assertTrue(pdf.is_encrypted)
                imp = self.import_a_verifier(contenu, f"Editeur-{aes256}.pdf")
                self.assertEqual(imp.nb_pages, 2)

                resultat = services.executer_validation(imp, par=None, via="web")

                imp.refresh_from_db()
                self.assertEqual(imp.etat, Import.Etat.VALIDE, (resultat, imp.message))
                partie = Partie.objets_actifs.get(fichier__import_origine=imp)
                with pikepdf.open(fichiers.chemin_absolu(partie.fichier.chemin)) as extrait:
                    self.assertEqual(len(extrait.pages), 2)
                # L'original chiffré reste tel quel dans Originaux/ (règle d'or n° 1).
                self.assertEqual(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes(), contenu)

    def test_lecture_par_pypdf_controlee_des_la_reception(self):
        """Un PDF que PDFium ouvre mais que pypdf ne sait pas lire est refusé tout de suite, avec un message clair."""
        from pypdf.errors import DependencyError

        chemin = fichiers.chemin_absolu(fichiers.ecrire_nouveau(fichiers.chemin_original("Edite.pdf"), pdf_partie(1)))
        with mock.patch("pypdf.PdfReader", side_effect=DependencyError("cryptography>=3.1 is required for AES algorithm")):
            with self.assertRaises(services.FichierIllisible) as erreur:
                services.verifier_lisible(chemin)
        self.assertIn("Enregistrer en PDF", str(erreur.exception))
        self.assertNotIn("cryptography", str(erreur.exception))


class ValidationImpreviseTests(ImportsDEssai, TestCase):
    def test_erreur_imprevue_notee_sur_l_import_puis_relancee(self):
        imp = self.import_a_verifier()
        with mock.patch.object(services, "extraire_pages", side_effect=RuntimeError("boum")):
            with self.assertRaises(RuntimeError), self.assertLogs("importation.services", "ERROR") as journal:
                services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("La validation n'a pas pu se faire (détail n° ", imp.message)
        self.assertIn("réessayée", imp.message)
        numero = imp.message.split("détail n° ")[1][:4]
        self.assertIn(numero, "\n".join(journal.output), "Le même numéro relie le message au journal.")
        self.assertFalse(Partie.objets_actifs.exists())

        # Le nouvel essai réussit : le message disparaît.
        services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual(imp.message, "")
