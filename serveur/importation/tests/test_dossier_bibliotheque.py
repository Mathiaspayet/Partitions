"""
« Importer un dossier » avec la disposition que donne le guide d'installation : bibliothèque dans
/volume1/musique/Partitions, dossier partagé ouvert /volume1/musique (architecture §3.4, §10.1).

Le dossier de Partitions lui-même ne doit jamais être réimporté : ni ses livrets et PDF annotés
(Exports/), ni sa Corbeille/, ni ses originaux. L'explorateur le montre comme non importable,
l'import d'un dossier parent le saute, et le choisir directement est refusé.
"""
from django.test import TestCase, override_settings
from django.urls import reverse

from bibliotheque import fichiers
from bibliotheque.tests.outils import creer_compte
from importation import dossier
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, pdf_partie


class DossierQuiContientLaBibliothequeTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.nas = self.dossier_temporaire / "nas"
        self.musique = self.nas / "volume1" / "musique"
        self.partitions = self.musique / "Partitions"
        self.partitions.mkdir(parents=True)
        reglages = override_settings(
            PARTITIONS_BIBLIOTHEQUE=self.partitions,
            PARTITIONS_RACINE_NAS=self.nas,
            PARTITIONS_PARTAGES=["/volume1/musique"],
            PARTITIONS_BIBLIOTHEQUE_NAS="/volume1/musique/Partitions",
        )
        reglages.enable()
        self.addCleanup(reglages.disable)
        fichiers.creer_arborescence()
        graine = iter(range(10, 100))
        for relatif in (
            "Partitions/Bibliothèque/Marche (Ganne)/Marche - Trompette 1.pdf",
            "Partitions/Corbeille/Valse - Trompette 1.pdf",
            "Partitions/Exports/Livrets/2026-12-24 Concert de Noël - camille.pdf",
            "Partitions/Exports/Annotés/Greensleeves - Flûte - camille.pdf",
            "Partitions/Originaux/2026-12/scan-ecarte.pdf",
        ):
            self.ecrire(relatif, pdf_partie(1, graine=next(graine)))
        self.ecrire("Harmonie anciennes/Nouvelle marche.pdf", pdf_partie(1, graine=5))

    def ecrire(self, relatif, contenu):
        chemin = self.musique / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        return chemin

    def test_importer_le_partage_saute_la_bibliotheque(self):
        resultat = dossier.importer("/volume1/musique")
        self.assertEqual((resultat["total"], resultat["importes"]), (1, 1), resultat)
        self.assertEqual(list(Import.objects.values_list("nom_origine", flat=True)), ["Harmonie anciennes/Nouvelle marche.pdf"])

    def test_l_explorateur_montre_la_bibliotheque_comme_non_importable(self):
        reponse = dossier.explorer("/volume1/musique")
        par_nom = {entree["nom"]: entree for entree in reponse["dossiers"]}
        self.assertTrue(par_nom["Partitions"]["bibliotheque"])
        self.assertEqual(par_nom["Partitions"]["nb_fichiers"], 0)
        self.assertFalse(par_nom["Harmonie anciennes"].get("bibliotheque", False))
        self.assertEqual(reponse["nb_fichiers_total"], 1, "Les fichiers de Partitions ne sont pas comptés.")
        racine = dossier.explorer("")
        self.assertEqual(racine["dossiers"][0]["nb_fichiers"], 1)

    def test_choisir_la_bibliotheque_ou_un_de_ses_dossiers_est_refuse(self):
        for chemin in ("/volume1/musique/Partitions", "/volume1/musique/Partitions/Exports/Livrets"):
            with self.subTest(chemin=chemin):
                with self.assertRaisesMessage(dossier.CheminRefuse, "dossier de Partitions"):
                    dossier.importer(chemin)
                with self.assertRaises(dossier.CheminRefuse):
                    dossier.explorer(chemin)
        self.assertEqual(Import.objects.count(), 0)

    def test_reconnue_meme_sans_son_chemin_du_nas(self):
        # Poste de développement ou ancien .env : la bibliothèque est reconnue à son identité sur le disque.
        with override_settings(PARTITIONS_BIBLIOTHEQUE_NAS=None):
            resultat = dossier.importer("/volume1/musique")
            self.assertEqual(resultat["importes"], 1)
            self.assertTrue({e["nom"]: e for e in dossier.explorer("/volume1/musique")["dossiers"]}["Partitions"]["bibliotheque"])


    def test_page_du_partage(self):
        """La page « Importer un dossier » montre le dossier de Partitions sans lien pour y entrer."""
        self.client.force_login(creer_compte())
        with override_settings(PARTITIONS_JETON_INTERNE="", MODE_DEVELOPPEMENT=True):
            page = self.client.get(reverse("importation:explorer"), {"chemin": "/volume1/musique"})
            self.assertContains(page, "Bibliothèque de Partitions (non importable)")
            self.assertNotContains(page, "chemin=/volume1/musique/Partitions")
            self.assertContains(page, "chemin=/volume1/musique/Harmonie%20anciennes")
            refus = self.client.get(reverse("importation:explorer"), {"chemin": "/volume1/musique/Partitions"})
            self.assertContains(refus, "fait partie du dossier de Partitions lui-même")
