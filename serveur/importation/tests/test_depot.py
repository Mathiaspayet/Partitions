"""
Tests du dossier de dépôt « À importer » (importation/depot.py, architecture §3.4).

Le temps est simulé : chaque passage reçoit « maintenant », et les dates des fichiers sont réglées
avec os.utime. Aucun test n'attend vraiment 10 secondes.
"""
import hashlib
import os
import time
from unittest import mock

from django.test import TestCase

from bibliotheque import fichiers
from bibliotheque.models import Historique, Tache

from importation import depot, services
from importation.models import Import
from importation.tests.test_services_outils import ImportsDEssai, jpeg, pdf_partie, pdf_protege


def empreinte(contenu):
    return hashlib.sha256(contenu).hexdigest()


class DepotTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.racine = self.bibliotheque / fichiers.DOSSIER_A_IMPORTER
        self.racine.mkdir(parents=True)
        self.surveillance = depot.Surveillance()
        self.maintenant = time.time()

    # -- outils --------------------------------------------------------------

    def deposer(self, relatif, contenu, *, age=60):
        """Écrit un fichier dans « À importer/ » comme une copie réseau finie il y a « age » secondes."""
        chemin = self.racine / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        date = self.maintenant - age
        os.utime(chemin, (date, date))
        return chemin

    def deux_passages(self):
        """Le premier passage mesure, le second prend les fichiers restés identiques."""
        premiers = self.surveillance.passage(self.maintenant)
        return premiers + self.surveillance.passage(self.maintenant)

    def originaux(self):
        dossier = self.bibliotheque / fichiers.DOSSIER_ORIGINAUX
        return sorted(chemin.relative_to(self.bibliotheque).as_posix() for chemin in dossier.rglob("*") if chemin.is_file())

    # -- fichier pris ---------------------------------------------------------

    def test_un_fichier_stable_est_range_dans_originaux_avec_son_import(self):
        contenu = pdf_partie(2)
        chemin = self.deposer("Marche.pdf", contenu)

        self.assertEqual(self.surveillance.passage(self.maintenant), [], "Premier passage : on mesure seulement.")
        self.assertTrue(chemin.exists())
        crees = self.surveillance.passage(self.maintenant)

        self.assertEqual(len(crees), 1)
        imp = crees[0]
        self.assertFalse(chemin.exists(), "Le fichier a quitté « À importer ».")
        self.assertEqual(imp.source, Import.Source.DEPOT)
        self.assertEqual(imp.nom_origine, "Marche.pdf")
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertEqual(imp.nb_pages, 2)
        # L'original est gardé tel quel (règle d'or n° 1).
        self.assertEqual(len(imp.originaux), 1)
        original = imp.originaux[0]
        self.assertTrue(original["chemin"].startswith(f"{fichiers.DOSSIER_ORIGINAUX}/"))
        self.assertEqual(original["sha256"], empreinte(contenu))
        self.assertEqual((self.bibliotheque / original["chemin"]).read_bytes(), contenu)
        self.assertEqual(imp.chemin_pdf, original["chemin"])
        # L'analyse est planifiée, la réception tracée.
        self.assertTrue(Tache.objects.filter(type="analyser_import", parametres__import=str(imp.uuid)).exists())
        trace = Historique.objects.get(action="recevoir_import", objet_uuid=imp.uuid)
        self.assertEqual(trace.via, "depot")

    def test_fichier_trop_recent_attend_dix_secondes(self):
        self.deposer("Marche.pdf", pdf_partie(1), age=0)
        self.assertEqual(self.surveillance.passage(self.maintenant), [])
        self.assertEqual(self.surveillance.passage(self.maintenant + 5), [], "Modifié il y a 5 s : trop tôt.")
        self.assertEqual(len(self.surveillance.passage(self.maintenant + depot.DELAI_STABILITE)), 1)

    def test_fichier_en_cours_de_copie_attend(self):
        chemin = self.deposer("Gros.pdf", pdf_partie(1))
        self.surveillance.passage(self.maintenant)
        # La copie continue : la taille change entre deux passages.
        with open(chemin, "ab") as flux:
            flux.write(b"\n% suite de la copie\n")
        date = self.maintenant - 30
        os.utime(chemin, (date, date))
        self.assertEqual(self.surveillance.passage(self.maintenant), [])
        self.assertTrue(chemin.exists())
        self.assertEqual(len(self.surveillance.passage(self.maintenant)), 1)

    def test_un_fichier_disparu_est_oublie(self):
        chemin = self.deposer("Marche.pdf", pdf_partie(1))
        self.surveillance.passage(self.maintenant)
        chemin.unlink()
        self.assertEqual(self.surveillance.passage(self.maintenant), [])
        self.assertEqual(self.surveillance.vus, {})

    def test_sous_dossier_garde_dans_le_nom_et_laisse_en_place(self):
        self.deposer("Marche des Volontaires/scan.pdf", pdf_partie(1))
        (imp,) = self.deux_passages()
        self.assertEqual(imp.nom_origine, "Marche des Volontaires/scan.pdf")
        self.assertEqual(services.sous_dossier(imp), "Marche des Volontaires")
        self.assertTrue((self.racine / "Marche des Volontaires").is_dir(), "Les sous-dossiers vides restent.")

    def test_deux_fichiers_de_meme_nom_ne_s_ecrasent_pas(self):
        premier, second = pdf_partie(1, graine=1), pdf_partie(1, graine=2)
        self.deposer("Harmonie/scan.pdf", premier)
        self.deposer("Groupe/scan.pdf", second)
        crees = self.deux_passages()
        self.assertEqual(len(crees), 2)
        chemins = self.originaux()
        self.assertEqual(len(chemins), 2)
        self.assertTrue(any(chemin.endswith("/scan.pdf") for chemin in chemins))
        self.assertTrue(any(chemin.endswith("/scan (2).pdf") for chemin in chemins))
        contenus = {(self.bibliotheque / chemin).read_bytes() for chemin in chemins}
        self.assertEqual(contenus, {premier, second})

    def test_une_photo_devient_un_pdf(self):
        contenu = jpeg(120, 160)
        self.deposer("photo.jpg", contenu)
        (imp,) = self.deux_passages()
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertTrue(imp.chemin_pdf.endswith(".pdf"))
        self.assertEqual(imp.nb_pages, 1)
        self.assertEqual((self.bibliotheque / imp.originaux[0]["chemin"]).read_bytes(), contenu, "La photo reçue reste telle quelle.")

    def test_un_doublon_est_range_puis_ecarte(self):
        contenu = pdf_partie(1)
        self.deposer("Marche.pdf", contenu)
        (premier,) = self.deux_passages()
        self.deposer("Marche encore.pdf", contenu)
        (second,) = self.deux_passages()
        self.assertEqual(second.etat, Import.Etat.ECARTE)
        self.assertIn("Marche.pdf", second.message)
        self.assertNotEqual(premier.pk, second.pk)
        # Rien n'est perdu : le second fichier est aussi gardé dans Originaux/.
        self.assertEqual(len(self.originaux()), 2)
        self.assertFalse(Tache.objects.filter(type="analyser_import", parametres__import=str(second.uuid)).exists())

    def test_examiner_depot_garde_sa_memoire_entre_deux_appels(self):
        self.deposer("Marche.pdf", pdf_partie(1))
        surveillance = depot.Surveillance()
        with mock.patch.object(depot, "_surveillance", surveillance):
            self.assertEqual(depot.examiner_depot(self.maintenant), [])
            self.assertEqual(len(depot.examiner_depot(self.maintenant)), 1)

    def test_sans_dossier_a_importer_rien_ne_se_passe(self):
        self.racine.rmdir()
        self.assertEqual(self.deux_passages(), [])

    # -- fichiers ignorés -----------------------------------------------------

    def test_fichiers_et_dossiers_parasites_ignores(self):
        contenu = pdf_partie(1)
        parasites = [
            "._Marche.pdf",
            ".DS_Store",
            "Thumbs.db",
            "desktop.ini",
            "Marche.pdf.part",
            "@eaDir/Marche.pdf",
            "#recycle/Marche.pdf",
            ".cache/Marche.pdf",
            "_erreurs/ancien.pdf",
        ]
        for relatif in parasites:
            self.deposer(relatif, contenu)
        self.assertEqual(self.deux_passages(), [])
        for relatif in parasites:
            self.assertTrue((self.racine / relatif).exists(), relatif)
        self.assertEqual(Import.objects.count(), 0)

    # -- fichiers mis de côté -------------------------------------------------

    def verifier_mis_de_cote(self, relatif, contenu, morceau_attendu):
        nom = relatif.rsplit("/", 1)[-1]
        mis_de_cote = self.racine / "_erreurs" / nom
        self.assertFalse((self.racine / relatif).exists())
        self.assertEqual(mis_de_cote.read_bytes(), contenu, "Le fichier est gardé sans modification.")
        note = (self.racine / "_erreurs" / f"{nom}.txt").read_text(encoding="utf-8")
        self.assertIn(relatif, note)
        self.assertIn(morceau_attendu, note)
        self.assertIn("déposez", note)
        trace = Historique.objects.get(action="depot_en_erreur")
        self.assertEqual(trace.via, "depot")
        self.assertEqual(trace.details["chemin"], f"{fichiers.DOSSIER_ERREURS}/{nom}")
        self.assertEqual(Import.objects.count(), 0)

    def test_type_non_pris_en_charge_mis_de_cote_avec_une_note(self):
        contenu = b"PK\x03\x04 document de traitement de texte"
        self.deposer("Concert/programme.docx", contenu)
        self.assertEqual(self.deux_passages(), [])
        self.verifier_mis_de_cote("Concert/programme.docx", contenu, "n'est ni un PDF ni une photo")

    def test_fichier_vide_mis_de_cote(self):
        self.deposer("vide.pdf", b"")
        self.assertEqual(self.deux_passages(), [])
        self.verifier_mis_de_cote("vide.pdf", b"", "vide")

    def test_pdf_abime_mis_de_cote(self):
        contenu = b"%PDF-1.4\n n'importe quoi"
        self.deposer("abime.pdf", contenu)
        self.assertEqual(self.deux_passages(), [])
        self.verifier_mis_de_cote("abime.pdf", contenu, "abîmé")

    def test_pdf_protege_mis_de_cote(self):
        contenu = pdf_protege()
        self.deposer("protege.pdf", contenu)
        self.assertEqual(self.deux_passages(), [])
        self.verifier_mis_de_cote("protege.pdf", contenu, "mot de passe")

    def test_photo_trop_grande_mise_de_cote_avec_un_message_clair(self):
        """Une photo au-delà de la limite de Pillow (200 Mpx) va dans _erreurs/ avec sa note (SEC-03)."""
        from PIL import Image

        contenu = jpeg(100, 100)
        self.deposer("IMG_200mpx.jpg", contenu)
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
            self.assertEqual(self.deux_passages(), [])
        self.verifier_mis_de_cote("IMG_200mpx.jpg", contenu, "trop grande")
        self.assertEqual(self.surveillance.ecartes, {}, "Pas une erreur imprévue : la photo n'est pas réessayée en boucle.")

    def test_meme_nom_deux_fois_dans_erreurs(self):
        self.deposer("abime.pdf", b"%PDF casse 1")
        self.deux_passages()
        self.deposer("abime.pdf", b"%PDF casse 2")
        self.deux_passages()
        erreurs = self.racine / "_erreurs"
        self.assertEqual((erreurs / "abime.pdf").read_bytes(), b"%PDF casse 1")
        self.assertEqual((erreurs / "abime (2).pdf").read_bytes(), b"%PDF casse 2")
        self.assertTrue((erreurs / "abime (2).pdf.txt").exists())

    # -- incidents ------------------------------------------------------------

    def test_fichier_verrouille_reessaye_au_passage_suivant(self):
        chemin = self.deposer("Marche.pdf", pdf_partie(1))
        vrai_deplacer = fichiers.deplacer
        essais = []

        def deplacer(*args, **kwargs):
            essais.append(args[0])
            if len(essais) == 1:
                raise PermissionError("fichier ouvert par un autre ordinateur")
            return vrai_deplacer(*args, **kwargs)

        with mock.patch.object(fichiers, "deplacer", side_effect=deplacer), self.assertLogs("importation.depot", "WARNING"):
            self.assertEqual(self.deux_passages(), [])
        self.assertTrue(chemin.exists())
        self.assertEqual(Import.objects.count(), 0)
        with mock.patch.object(fichiers, "deplacer", side_effect=deplacer):
            crees = self.surveillance.passage(self.maintenant)
        self.assertEqual(len(crees), 1)
        self.assertFalse(chemin.exists())

    def test_disque_plein_journalise_en_erreur_et_fichier_garde(self):
        """Disque plein (SFI-05) : une erreur au journal, pas un simple avertissement ; le fichier reste là."""
        import errno

        chemin = self.deposer("Marche.pdf", pdf_partie(1))
        plein = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(depot, "prendre", side_effect=plein), self.assertLogs("importation.depot", "ERROR") as journal:
            self.assertEqual(self.deux_passages(), [])
        self.assertTrue(any("plein" in ligne for ligne in journal.output), journal.output)
        self.assertTrue(chemin.exists())
        self.assertEqual(self.surveillance.ecartes, {}, "Réessayé au passage suivant, une fois la place libérée.")

    def test_une_erreur_imprevue_ne_bloque_pas_les_autres_fichiers(self):
        self.deposer("a.pdf", pdf_partie(1, graine=1))
        self.deposer("b.pdf", pdf_partie(1, graine=2))
        vrai_prendre = depot.prendre

        def prendre(chemin, relatif):
            if relatif == "a.pdf":
                raise ValueError("imprévu")
            return vrai_prendre(chemin, relatif)

        with mock.patch.object(depot, "prendre", side_effect=prendre), self.assertLogs("importation.depot", "ERROR"):
            crees = self.deux_passages()
        self.assertEqual([imp.nom_origine for imp in crees], ["b.pdf"])
        self.assertTrue((self.racine / "a.pdf").exists())

    def test_une_erreur_imprevue_met_le_fichier_de_cote_jusqu_a_ce_qu_il_change(self):
        chemin = self.deposer("a.pdf", pdf_partie(1, graine=1))
        essais = []

        def prendre(chemin, relatif):
            essais.append(relatif)
            raise ValueError("imprévu")

        with mock.patch.object(depot, "prendre", side_effect=prendre), self.assertLogs("importation.depot", "ERROR"):
            self.deux_passages()
            self.surveillance.passage(self.maintenant)
            self.surveillance.passage(self.maintenant)
        self.assertEqual(essais, ["a.pdf"], "Pas de nouvel essai toutes les 10 s sur le même fichier.")
        # Le fichier change (nouvelle version déposée) : il est de nouveau pris.
        chemin.write_bytes(pdf_partie(1, graine=3))
        date = self.maintenant - 60
        os.utime(chemin, (date, date))
        crees = self.deux_passages()
        self.assertEqual([imp.nom_origine for imp in crees], ["a.pdf"])

    def test_preparation_interrompue_confiee_au_worker(self):
        self.deposer("Marche.pdf", pdf_partie(1))
        with mock.patch.object(services, "preparer", side_effect=OSError("disque occupé")), self.assertLogs("importation.depot", "ERROR"):
            (imp,) = self.deux_passages()
        self.assertEqual(imp.etat, Import.Etat.RECU)
        self.assertEqual(len(self.originaux()), 1, "L'original est déjà en sécurité.")
        tache = Tache.objects.get(type="recevoir_arrivee", parametres__import=str(imp.uuid))
        # La tâche du worker reprend la préparation sans rien refaire de travers.
        from importation.taches import recevoir_arrivee

        recevoir_arrivee(tache)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertEqual(len(self.originaux()), 1)
