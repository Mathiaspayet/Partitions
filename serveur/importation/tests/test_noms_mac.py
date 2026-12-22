"""
Noms écrits depuis un Mac (forme Unicode NFD, architecture §3.1).

Sous Linux, « é » en un seul caractère (NFC) et « e » suivi de l'accent (NFD) sont deux noms
différents : un chemin RÉEL du disque ne doit jamais être remis en NFC avant d'être relu. La base garde
les chemins en NFC ; fichiers.chemin_absolu() retrouve sur le disque chaque élément, quelle que soit sa
forme. Ces tests reprennent les cas trouvés par la relecture : dépôt d'un fichier ou d'un sous-dossier
NFD, validation vers un dossier d'œuvre NFD déjà là, fichier rangé à la main dans un dossier NFD.
"""
import os
import time
import unicodedata
from unittest import mock

from django.test import TestCase

from bibliotheque import fichiers
from bibliotheque.models import Fichier, Historique, Partie
from bibliotheque.tests.outils import DossiersTemporaires
from exploitation import rangement, verification
from importation import depot, services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)


def nfd(texte):
    return unicodedata.normalize("NFD", texte)


class CheminsNFDTests(DossiersTemporaires, TestCase):
    def test_chemin_absolu_retrouve_un_dossier_ecrit_en_nfd(self):
        dossier = self.bibliotheque / "Bibliothèque" / nfd("Été (Vivaldi)")
        dossier.mkdir(parents=True)
        (dossier / nfd("Été - Flûte.pdf")).write_bytes(b"%PDF mac")
        absolu = fichiers.chemin_absolu("Bibliothèque/Été (Vivaldi)/Été - Flûte.pdf")
        self.assertTrue(absolu.is_file())
        self.assertEqual(absolu.read_bytes(), b"%PDF mac")
        # Un élément qui n'existe pas encore est donné en NFC (c'est ainsi qu'il sera créé).
        nouveau = fichiers.chemin_absolu("Bibliothèque/Été (Vivaldi)/Été - Hautbois.pdf")
        self.assertEqual(nouveau.parent, dossier)
        self.assertEqual(nouveau.name, "Été - Hautbois.pdf")
        self.assertFalse(nouveau.exists())

    def test_le_modele_fichier_suit_le_meme_chemin(self):
        dossier = self.bibliotheque / "Bibliothèque" / nfd("Rangé à la main")
        dossier.mkdir(parents=True)
        (dossier / "a.pdf").write_bytes(b"%PDF a")
        fichier = Fichier(sha256="0" * 64, chemin="Bibliothèque/Rangé à la main/a.pdf", taille=6, mtime=0, nb_pages=1)
        self.assertTrue(fichier.chemin_absolu.is_file())

    def test_ecrire_dans_un_dossier_nfd_rend_un_chemin_nfc_relisible(self):
        dossier = self.bibliotheque / "Bibliothèque" / nfd("Été (Vivaldi)")
        dossier.mkdir(parents=True)
        final = fichiers.ecrire_nouveau("Bibliothèque/Été (Vivaldi)/Été - Flûte.pdf", b"%PDF")
        self.assertEqual(final, "Bibliothèque/Été (Vivaldi)/Été - Flûte.pdf")
        self.assertEqual(final, fichiers.nfc(final), "La base garde les chemins en NFC.")
        self.assertEqual(os.listdir(dossier), ["Été - Flûte.pdf"], "Le dossier NFD existant est réutilisé.")
        self.assertEqual(fichiers.chemin_absolu(final).read_bytes(), b"%PDF")

    def test_deplacer_un_chemin_absolu_nfd(self):
        source = self.bibliotheque / "Bibliothèque" / nfd("Fête") / nfd("Hymne à la joie.pdf")
        source.parent.mkdir(parents=True)
        source.write_bytes(b"%PDF hymne")
        final = fichiers.deplacer(source, "Bibliothèque/Rangé/Hymne à la joie.pdf")
        self.assertEqual(final, "Bibliothèque/Rangé/Hymne à la joie.pdf")
        self.assertFalse(source.exists())
        self.assertEqual(fichiers.chemin_absolu(final).read_bytes(), b"%PDF hymne")

    def test_deplacer_un_chemin_relatif_dont_le_disque_est_en_nfd(self):
        source = self.bibliotheque / "Bibliothèque" / nfd("Été (Vivaldi)") / "a.pdf"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"%PDF a")
        final = fichiers.deplacer("Bibliothèque/Été (Vivaldi)/a.pdf", "Bibliothèque/B/a.pdf")
        self.assertEqual(final, "Bibliothèque/B/a.pdf")
        self.assertFalse(source.exists())


class DepotNFDTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.racine = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER
        self.racine.mkdir(parents=True)
        self.surveillance = depot.Surveillance()
        self.maintenant = time.time()

    def deposer(self, relatif, contenu):
        chemin = self.racine / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        date = self.maintenant - 60
        os.utime(chemin, (date, date))
        return chemin

    def deux_passages(self):
        return self.surveillance.passage(self.maintenant) + self.surveillance.passage(self.maintenant)

    def test_fichier_au_nom_nfd_importe(self):
        chemin = self.deposer(nfd("Hymne à la joie.pdf"), pdf_partie(1))
        crees = self.deux_passages()
        self.assertEqual(len(crees), 1)
        imp = crees[0]
        self.assertFalse(chemin.exists(), "Le fichier a quitté « À importer ».")
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertEqual(imp.nom_origine, "Hymne à la joie.pdf", "Nom gardé en NFC.")
        self.assertTrue(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).is_file())
        self.assertEqual(self.surveillance.ecartes, {})

    def test_sous_dossier_nfd_importe_et_propose_comme_titre(self):
        chemin = self.deposer(nfd("Fête de la musique") + "/scan.pdf", pdf_partie(1))
        crees = self.deux_passages()
        self.assertEqual(len(crees), 1)
        self.assertFalse(chemin.exists())
        self.assertEqual(crees[0].nom_origine, "Fête de la musique/scan.pdf")
        self.assertEqual(services.sous_dossier(crees[0]), "Fête de la musique")


class ValidationNFDTests(ImportsDEssai, TestCase):
    def test_validation_vers_un_dossier_d_oeuvre_nfd_existant(self):
        dossier = self.bibliotheque / fichiers.DOSSIER_BIBLIOTHEQUE / nfd("Été (Vivaldi)")
        dossier.mkdir(parents=True)
        prop = proposition(
            oeuvres=[oeuvre_proposee("o1", titre="Été", compositeur="Vivaldi")],
            segments=[segment_propose(0, 1)],
        )
        imp = self.import_a_verifier(pdf_partie(2), "ete.pdf", analyse=analyse_ecrite(2), proposition_=prop)
        resultat = services.valider(imp, None, par=None, via="web")
        self.assertEqual(len(resultat["parties"]), 1)
        # Relancée (tâche rejouée), elle ne réécrit rien.
        services.valider(Import.objects.get(pk=imp.pk), None, par=None, via="web")
        self.assertEqual(os.listdir(dossier), ["Été - Clarinette en Sib 1.pdf"], "Un seul fichier écrit.")
        partie = Partie.objects.get()
        self.assertEqual(partie.fichier.chemin, "Bibliothèque/Été (Vivaldi)/Été - Clarinette en Sib 1.pdf")
        self.assertTrue(partie.fichier.chemin_absolu.is_file())

    def test_validation_d_un_import_depose_en_nfd(self):
        racine = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER
        racine.mkdir(parents=True)
        chemin = racine / nfd("Fête") / "scan.pdf"
        chemin.parent.mkdir()
        chemin.write_bytes(pdf_partie(2))
        imp = depot.prendre(chemin, nfd("Fête") + "/scan.pdf")
        imp.analyse = analyse_ecrite(2)
        imp.proposition = proposition(segments=[segment_propose(0, 1)])
        imp.etat = Import.Etat.A_VERIFIER
        imp.save()
        services.valider(imp, None, par=None, via="web")
        self.assertEqual(Partie.objects.count(), 1)


class VerificationNFDTests(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        fichiers.creer_arborescence()

    def fichier(self, chemin_rel, contenu):
        chemin_rel = fichiers.ecrire_nouveau(chemin_rel, contenu)
        return Fichier.objects.create(
            sha256=fichiers.sha256_fichier(fichiers.chemin_absolu(chemin_rel)),
            chemin=chemin_rel,
            taille=len(contenu),
            mtime=0.0,
            nb_pages=1,
        )

    def test_fichier_range_a_la_main_dans_un_dossier_nfd_retrouve_puis_remis_en_place(self):
        fichier = self.fichier("Bibliothèque/Marche (Ganne)/Marche - Clarinette.pdf", pdf_partie(1))
        rangement_mac = self.bibliotheque / fichiers.DOSSIER_BIBLIOTHEQUE / nfd("À trier été")
        rangement_mac.mkdir()
        os.link(fichiers.chemin_absolu(fichier.chemin), rangement_mac / "Marche - Clarinette.pdf")
        os.unlink(fichiers.chemin_absolu(fichier.chemin))

        resultat = verification.verifier_bibliotheque()
        self.assertEqual(len(resultat["retrouves"]), 1)
        fichier.refresh_from_db()
        self.assertEqual(fichier.etat, Fichier.Etat.OK)
        self.assertEqual(fichier.chemin, "Bibliothèque/À trier été/Marche - Clarinette.pdf", "Chemin noté en NFC.")
        self.assertTrue((self.bibliotheque / fichiers.NOM_INDEX).is_file(), "L'index CSV est régénéré.")
        # Le lendemain : « ok », sans nouvelle trace.
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["ok"], 1)
        self.assertEqual(Historique.objects.filter(action="fichier_retrouve").count(), 1)

    def test_le_rangement_remet_a_sa_place_un_fichier_d_un_dossier_nfd(self):
        from bibliotheque.tests.outils import creer_oeuvre, creer_partie

        fichier = self.fichier("Bibliothèque/Marche (Ganne)/Marche - Clarinette.pdf", pdf_partie(1))
        oeuvre = creer_oeuvre("Marche", compositeur="Ganne")
        creer_partie(oeuvre, "Clarinette", fichier=fichier, libelle="Clarinette")
        dossier_mac = self.bibliotheque / fichiers.DOSSIER_BIBLIOTHEQUE / nfd("À trier été")
        dossier_mac.mkdir()
        os.link(fichiers.chemin_absolu(fichier.chemin), dossier_mac / "Marche - Clarinette.pdf")
        os.unlink(fichiers.chemin_absolu(fichier.chemin))
        verification.verifier_bibliotheque()

        resultat = rangement.ranger_fichiers()
        self.assertEqual(resultat["deplaces"], 1)
        fichier.refresh_from_db()
        self.assertEqual(fichier.chemin, "Bibliothèque/Marche (Ganne)/Marche - Clarinette.pdf")
        self.assertTrue(fichiers.chemin_absolu(fichier.chemin).is_file())
        # Le dossier écrit en NFD, vidé par le déplacement, est retiré (§3.6 f), noté en NFC.
        self.assertFalse(dossier_mac.exists())
        self.assertEqual(resultat["dossiers_retires"], ["Bibliothèque/À trier été"])

    def test_original_dans_un_dossier_nfd_verifie(self):
        dossier = self.bibliotheque / fichiers.DOSSIER_ORIGINAUX / nfd("Reçus été")
        dossier.mkdir(parents=True)
        (dossier / "scan.pdf").write_bytes(b"%PDF scan")
        Import.objects.create(
            source=Import.Source.DEPOT,
            nom_origine="scan.pdf",
            originaux=[{"chemin": "Originaux/Reçus été/scan.pdf", "sha256": fichiers.sha256_fichier(dossier / "scan.pdf"), "taille": 9}],
            etat=Import.Etat.ANALYSE,
        )
        resultat = verification.verifier_bibliotheque()
        self.assertEqual(resultat["originaux"]["verifies"], 1)
        self.assertEqual(resultat["originaux"]["manquants"], [])

    def test_une_erreur_sur_un_fichier_n_arrete_pas_la_verification(self):
        premier = self.fichier("Bibliothèque/A/a.pdf", b"%PDF a")
        second = self.fichier("Bibliothèque/B/b.pdf", b"%PDF bb")
        os.link(fichiers.chemin_absolu(premier.chemin), self.bibliotheque / "Bibliothèque" / "a.pdf")
        os.unlink(fichiers.chemin_absolu(premier.chemin))

        # Le fichier retrouvé disparaît juste avant d'être relu (déplacé de nouveau, disque occupé...).
        with mock.patch.object(verification, "_noter_retrouve", side_effect=FileNotFoundError(2, "disparu")):
            with self.assertLogs("exploitation.verification", level="WARNING"):
                resultat = verification.verifier_bibliotheque()
        self.assertTrue((self.bibliotheque / fichiers.NOM_INDEX).is_file(), "L'index est quand même régénéré.")
        second.refresh_from_db()
        self.assertEqual(second.etat, Fichier.Etat.OK, "Les fichiers suivants sont contrôlés.")
        self.assertIn(premier.chemin, resultat["manquants"])
