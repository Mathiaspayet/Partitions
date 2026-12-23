"""
Services de l'import (architecture §3.4, §3.5, §4.2, §5.2, §9) : réception, passage dans
Originaux/, fabrication des PDF, doublons, analyse (avec des doublures de la reconnaissance),
contrôle de la proposition, validation, écart et reprise.
"""
import hashlib
import io
import uuid
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from bibliotheque import fichiers
from bibliotheque.models import Fichier, Historique, Oeuvre, Partie, Reglage, Repertoire, Setlist, Tache
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie

from importation import services
from importation.models import Import
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    heic,
    jpeg,
    oeuvre_proposee,
    page_analyse,
    pdf_pages_texte,
    pdf_partie,
    pdf_protege,
    pdf_ressources_partagees,
    png_transparent,
    proposition,
    reconnaissance_simulee,
    segment_propose,
    texte_des_pages,
)


def sha(contenu):
    return hashlib.sha256(contenu).hexdigest()


def fichiers_sous(dossier):
    return sorted(chemin for chemin in Path(dossier).rglob("*") if chemin.is_file())


# ---------------------------------------------------------------------------
# 1. Réception (conteneur « app »)
# ---------------------------------------------------------------------------


class ReceptionTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def test_recevoir_ecrit_l_arrivee_et_prevoit_le_worker(self):
        contenu = pdf_partie(2)
        imp = services.recevoir(contenu, "Marche.pdf", source=Import.Source.WEB, utilisateur=self.camille)
        self.assertFalse(imp.deja_recu)
        self.assertEqual(imp.etat, Import.Etat.RECU)
        self.assertEqual(imp.utilisateur, self.camille)
        arrivee = self.donnees / "arrivees" / str(imp.uuid) / "Marche.pdf"
        self.assertEqual(arrivee.read_bytes(), contenu)
        tache = Tache.objects.get(type="recevoir_arrivee")
        self.assertEqual(tache.parametres, {"import": str(imp.uuid)})
        self.assertEqual(tache.priorite, services.PRIORITE_RECEPTION)
        self.assertTrue(Historique.objects.filter(action="recevoir_import", objet_uuid=imp.uuid, via="web").exists())
        # Rien ne traîne dans le dossier temporaire, rien n'est écrit dans la bibliothèque.
        self.assertEqual(fichiers_sous(self.donnees / "tmp"), [])
        self.assertEqual(fichiers_sous(self.bibliotheque), [])

    def test_un_envoi_rejoue_ne_cree_pas_de_doublon(self):
        identifiant = uuid.uuid4()
        premier = services.recevoir(pdf_partie(1), "a.pdf", source=Import.Source.APPLI, utilisateur=self.camille, uuid=identifiant)
        second = services.recevoir(pdf_partie(1), "a.pdf", source=Import.Source.APPLI, utilisateur=self.camille, uuid=str(identifiant))
        self.assertEqual(premier.pk, second.pk)
        self.assertTrue(second.deja_recu)
        self.assertEqual(Import.objects.count(), 1)
        self.assertEqual(Tache.objects.filter(type="recevoir_arrivee").count(), 1)
        self.assertEqual(len(fichiers_sous(self.donnees / "arrivees")), 1)

    def test_nom_de_fichier_nettoye(self):
        imp = services.recevoir(pdf_partie(1), "../../etc/scan:1.PDF", source=Import.Source.WEB, utilisateur=self.camille)
        (arrivee,) = fichiers_sous(self.donnees / "arrivees")
        self.assertEqual(arrivee.parent, self.donnees / "arrivees" / str(imp.uuid))
        self.assertNotIn(":", arrivee.name)
        self.assertTrue(arrivee.name.endswith(".PDF"))

    def test_type_de_fichier_refuse(self):
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(b"bonjour", "notes.docx", source=Import.Source.WEB, utilisateur=self.camille)
        self.assertEqual(refus.exception.statut, 415)
        self.assertIn("PDF", refus.exception.message)
        self.assertFalse(Import.objects.exists())

    @override_settings(PARTITIONS_TAILLE_MAX_FICHIER=100)
    def test_fichier_trop_gros(self):
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(b"x" * 500, "gros.pdf", source=Import.Source.WEB, utilisateur=self.camille)
        self.assertEqual(refus.exception.code, "fichier_trop_gros")
        self.assertEqual(refus.exception.statut, 413)
        self.assertFalse(Import.objects.exists())
        self.assertEqual(fichiers_sous(self.donnees / "tmp"), [])

    def test_identifiant_incorrect(self):
        with self.assertRaises(services.ImportRefuse):
            services.recevoir(pdf_partie(1), "a.pdf", source=Import.Source.APPLI, utilisateur=self.camille, uuid="pas-un-uuid")

    def test_groupe_de_photos(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=self.camille)
        for nom in ("IMG_10.jpg", "IMG_2.jpg", "IMG_1.jpg"):
            imp = services.recevoir(jpeg(), nom, source=Import.Source.WEB, utilisateur=self.camille, groupe=str(groupe.uuid))
            self.assertEqual(imp.pk, groupe.pk)
        # Rien n'est planifié tant que le groupe est ouvert.
        self.assertFalse(Tache.objects.filter(type="recevoir_arrivee").exists())
        self.assertEqual(services.progression(groupe)["etape"], "envoi")
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(pdf_partie(1), "a.pdf", source=Import.Source.WEB, utilisateur=self.camille, groupe=str(groupe.uuid))
        self.assertEqual(refus.exception.statut, 422)
        self.assertEqual([chemin.name for chemin in services.fichiers_arrives(groupe)], ["IMG_1.jpg", "IMG_2.jpg", "IMG_10.jpg"])

        services.terminer_groupe(groupe, par=self.camille)
        groupe.refresh_from_db()
        self.assertEqual(groupe.nom_origine, "IMG_1.jpg (+ 2 photos)")
        self.assertEqual(Tache.objects.filter(type="recevoir_arrivee").count(), 1)
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(jpeg(), "IMG_3.jpg", source=Import.Source.WEB, utilisateur=self.camille, groupe=str(groupe.uuid))
        self.assertEqual(refus.exception.statut, 409)
        with self.assertRaises(services.ImportRefuse):
            services.terminer_groupe(groupe, par=self.camille)

    def test_deux_photos_de_meme_nom_dans_un_groupe(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=self.camille)
        for couleur in ((10, 10, 10), (200, 200, 200)):
            services.recevoir(jpeg(couleur=couleur), "photo.jpg", source=Import.Source.WEB, utilisateur=self.camille, groupe=str(groupe.uuid))
        self.assertEqual(len(services.fichiers_arrives(groupe)), 2)

    def test_groupe_vide_ou_d_un_autre_compte(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=self.camille)
        with self.assertRaises(services.ImportRefuse) as refus:
            services.terminer_groupe(groupe, par=self.camille)
        self.assertEqual(refus.exception.statut, 422)
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(jpeg(), "a.jpg", source=Import.Source.WEB, utilisateur=creer_compte("sacha"), groupe=str(groupe.uuid))
        self.assertEqual(refus.exception.statut, 403)
        with self.assertRaises(services.ImportRefuse) as refus:
            services.recevoir(jpeg(), "a.jpg", source=Import.Source.WEB, utilisateur=self.camille, groupe=str(uuid.uuid4()))
        self.assertEqual(refus.exception.statut, 404)


# ---------------------------------------------------------------------------
# 2. Worker : Originaux/, fabrication du PDF, fichiers illisibles, doublons
# ---------------------------------------------------------------------------


class ArriveeTests(ImportsDEssai, TestCase):
    def test_pdf_copie_dans_originaux_puis_analyse_prevue(self):
        contenu = pdf_partie(2)
        imp = self.recevoir_et_ranger(contenu, "Marche.pdf")
        mois = timezone.localtime(imp.cree_le).strftime("%Y-%m")
        self.assertEqual(imp.originaux, [{"chemin": f"Originaux/{mois}/Marche.pdf", "sha256": sha(contenu), "taille": len(contenu)}])
        self.assertEqual((self.bibliotheque / "Originaux" / mois / "Marche.pdf").read_bytes(), contenu)
        self.assertFalse((self.donnees / "arrivees" / str(imp.uuid)).exists())
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertEqual(imp.chemin_pdf, f"Originaux/{mois}/Marche.pdf")
        self.assertEqual(imp.nb_pages, 2)
        tache = Tache.objects.get(type="analyser_import")
        self.assertEqual(tache.parametres, {"import": str(imp.uuid)})

    def test_relancer_la_reception_ne_fait_rien_de_plus(self):
        imp = self.recevoir_et_ranger(pdf_partie(1))
        self.assertEqual(services.traiter_arrivee(imp), {"deja_fait": True})
        self.assertEqual(len(fichiers_sous(self.bibliotheque / "Originaux")), 1)

    def test_meme_nom_jamais_ecrase(self):
        premier = self.recevoir_et_ranger(pdf_partie(1, graine=1), "scan.pdf")
        second = self.recevoir_et_ranger(pdf_partie(1, graine=2), "scan.pdf")
        self.assertTrue(premier.originaux[0]["chemin"].endswith("/scan.pdf"))
        self.assertTrue(second.originaux[0]["chemin"].endswith("/scan (2).pdf"))
        self.assertEqual(fichiers.sha256_fichier(fichiers.chemin_absolu(premier.originaux[0]["chemin"])), premier.originaux[0]["sha256"])

    def test_photos_d_un_groupe_reunies_dans_l_ordre_des_noms(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        photos = {"IMG_10.jpg": jpeg(30, 30), "IMG_2.jpg": jpeg(20, 20), "IMG_1.jpg": jpeg(10, 10)}
        for nom, contenu in photos.items():
            services.recevoir(contenu, nom, source=Import.Source.WEB, utilisateur=None, groupe=str(groupe.uuid))
        services.terminer_groupe(groupe, par=None)
        services.traiter_arrivee(groupe)
        groupe.refresh_from_db()
        self.assertEqual(groupe.etat, Import.Etat.ANALYSE)
        self.assertEqual(len(groupe.originaux), 3)
        self.assertTrue(groupe.chemin_pdf.endswith("/IMG_1.pdf"))
        from pypdf import PdfReader

        lecteur = PdfReader(str(fichiers.chemin_absolu(groupe.chemin_pdf)))
        # Chaque photo est posée sur une page A4 (§3.5) : l'ordre se lit à la taille de l'image insérée.
        largeurs = [
            int(next(iter(page["/Resources"]["/XObject"].values())).get_object()["/Width"]) for page in lecteur.pages
        ]
        self.assertEqual(largeurs, [10, 20, 30])
        # Les photos d'origine sont gardées telles quelles.
        for original in groupe.originaux:
            nom = Path(original["chemin"]).name
            self.assertEqual(fichiers.chemin_absolu(original["chemin"]).read_bytes(), photos[nom])

    def test_jpeg_insere_sans_perte_avec_son_orientation(self):
        contenu = jpeg(60, 40, orientation=6)
        imp = self.recevoir_et_ranger(contenu, "photo.jpg")
        from pypdf import PdfReader

        page = PdfReader(str(fichiers.chemin_absolu(imp.chemin_pdf))).pages[0]
        self.assertEqual(page.get("/Rotate"), 90)
        (image,) = [objet.get_object() for objet in page["/Resources"]["/XObject"].values()]
        self.assertEqual(image["/Filter"], "/DCTDecode")
        self.assertEqual(image._data, contenu)  # les octets JPEG eux-mêmes, pas une copie ré-encodée

    def test_png_transparent_aplati_sur_blanc(self):
        imp = self.recevoir_et_ranger(png_transparent(), "scan.png")
        import pypdfium2 as pdfium

        document = pdfium.PdfDocument(str(fichiers.chemin_absolu(imp.chemin_pdf)))
        image = document[0].render(scale=1).to_pil().convert("RGB")
        self.assertEqual(image.getpixel((1, 1)), (255, 255, 255))
        self.assertEqual(image.getpixel((image.width // 2, image.height // 2)), (0, 0, 0))
        document.close()

    def test_heic_converti_en_jpeg_et_original_garde(self):
        contenu = heic()
        imp = self.recevoir_et_ranger(contenu, "IMG_0001.HEIC")
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertEqual(imp.nb_pages, 1)
        self.assertTrue(imp.chemin_pdf.endswith("IMG_0001.pdf"))
        self.assertEqual(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes(), contenu)

    def test_fichiers_illisibles_en_erreur_avec_message_clair(self):
        cas = {
            "vide.pdf": (b"", "vide"),
            "protege.pdf": (pdf_protege(), "mot de passe"),
            "abime.pdf": (b"%PDF-1.4 ceci n'est pas un vrai PDF", "abîmé"),
            "photo.jpg": (b"\xff\xd8\xff pas une photo", "abîmée"),
        }
        for nom, (contenu, attendu) in cas.items():
            with self.subTest(nom=nom):
                imp = self.recevoir_et_ranger(contenu, nom)
                self.assertEqual(imp.etat, Import.Etat.ERREUR)
                self.assertIn(attendu, imp.message)
                # L'original reste dans Originaux/, intact.
                self.assertEqual(fichiers.chemin_absolu(imp.originaux[0]["chemin"]).read_bytes(), contenu)
                self.assertTrue(Historique.objects.filter(action="import_en_erreur", objet_uuid=imp.uuid).exists())

    def test_doublon_d_un_fichier_de_la_bibliotheque(self):
        contenu = pdf_partie(1)
        fichier = Fichier.objects.create(sha256=sha(contenu), chemin="Bibliothèque/X/X.pdf", taille=len(contenu), mtime=0, nb_pages=1)
        partie = creer_partie(creer_oeuvre("Africa"), "Clarinette", fichier=fichier)
        imp = self.recevoir_et_ranger(contenu)
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertEqual(imp.doublon_de, fichier)
        self.assertIn("déjà dans la bibliothèque", imp.message)
        self.assertIn("Africa", imp.message)
        self.assertIn(partie.libelle_affiche, imp.message)
        self.assertFalse(Tache.objects.filter(type="analyser_import").exists())
        self.assertTrue(Historique.objects.filter(action="import_doublon", objet_uuid=imp.uuid).exists())

    def test_doublon_d_un_autre_import(self):
        contenu = pdf_partie(1)
        premier = self.recevoir_et_ranger(contenu, "a.pdf")
        second = self.recevoir_et_ranger(contenu, "b.pdf")
        self.assertEqual(premier.etat, Import.Etat.ANALYSE)
        self.assertEqual(second.etat, Import.Etat.ECARTE)
        self.assertIsNone(second.doublon_de)
        self.assertIn("déjà été reçu", second.message)

    def test_un_import_ecarte_ne_fait_pas_doublon(self):
        contenu = pdf_partie(1)
        premier = self.recevoir_et_ranger(contenu, "a.pdf")
        services.ecarter(premier, par=None, via="web")
        second = self.recevoir_et_ranger(contenu, "b.pdf")
        self.assertEqual(second.etat, Import.Etat.ANALYSE)


class PhotoTropGrandeTests(ImportsDEssai, TestCase):
    """
    Une photo au-delà de la limite de Pillow (2 × MAX_IMAGE_PIXELS, environ 179 millions de pixels :
    mode 200 Mpx des Galaxy Ultra) n'est jamais décodée. L'import passe en erreur avec un message clair,
    au lieu de rester « reçu » sans un mot pendant que la tâche échoue en anglais (SEC-03). La limite
    est abaissée le temps du test : une photo de 100 × 100 joue le rôle d'une photo de 200 Mpx.
    """

    def setUp(self):
        super().setUp()
        from PIL import Image

        correctif = mock.patch.object(Image, "MAX_IMAGE_PIXELS", 1000)
        correctif.start()
        self.addCleanup(correctif.stop)

    def executer_la_reception(self):
        from exploitation import execution

        tache = execution.prendre_prochaine()
        self.assertEqual(tache.type, "recevoir_arrivee")
        execution.executer(tache)
        tache.refresh_from_db()
        return tache

    def verifier_erreur_claire(self, imp, tache, nom):
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ERREUR)
        self.assertIn("trop grande", imp.message)
        self.assertIn(nom, imp.message)
        self.assertIn("Mpx", imp.message)
        self.assertNotIn("decompression", imp.message.lower())
        # La tâche s'est bien terminée : pas de nouvel essai, pas de message anglais.
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE)
        self.assertEqual(tache.tentatives, 0)
        # L'original est gardé tel quel.
        for original in imp.originaux:
            self.assertEqual(fichiers.sha256_fichier(fichiers.chemin_absolu(original["chemin"])), original["sha256"])

    def test_photo_seule_trop_grande(self):
        imp = services.recevoir(jpeg(100, 100), "IMG_200mpx.jpg", source=Import.Source.WEB, utilisateur=None)
        tache = self.executer_la_reception()
        self.verifier_erreur_claire(imp, tache, "IMG_200mpx.jpg")

    def test_groupe_dont_une_photo_est_trop_grande(self):
        groupe = services.creer_groupe(source=Import.Source.WEB, utilisateur=None)
        services.recevoir(jpeg(10, 10), "IMG_1.jpg", source=Import.Source.WEB, utilisateur=None, groupe=str(groupe.uuid))
        services.recevoir(jpeg(100, 100), "IMG_2.jpg", source=Import.Source.WEB, utilisateur=None, groupe=str(groupe.uuid))
        services.terminer_groupe(groupe, par=None)
        tache = self.executer_la_reception()
        self.verifier_erreur_claire(groupe, tache, "IMG_2.jpg")
        self.assertEqual(len(groupe.originaux), 2)


# ---------------------------------------------------------------------------
# 3. Analyse (doublures de importation.analyse et importation.decoupage)
# ---------------------------------------------------------------------------


class AnalyseTests(ImportsDEssai, TestCase):
    def import_en_analyse(self, nom="Marche.pdf", nb_pages=3, marque=""):
        textes = [f"Page {numero} {marque}" for numero in range(1, nb_pages + 1)]
        imp = self.recevoir_et_ranger(pdf_pages_texte(textes), nom)
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        return imp

    def test_analyse_puis_proposition_puis_a_verifier(self):
        imp = self.import_en_analyse()
        analyse = analyse_ecrite(3, {2: {"instrument": {"nom": "Trompette", "transposition": "sib", "pupitre": "2", "cle": "sol", "texte": "Trompette Sib 2", "confiance": 0.9}}})
        rendue = {"oeuvres": [{"cle": "o1", "titre": "Marche des Volontaires"}], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1", "instrument": "Clarinette", "confiance": 0.8}, {"debut": 2, "fin": 2, "oeuvre": "o1"}]}
        tache = Tache.objects.get(type="analyser_import")
        with reconnaissance_simulee(analyse, rendue) as (faux_analyse, faux_decoupage):
            resultat = services.analyser(imp, tache=tache)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertEqual(imp.analyse, analyse)
        self.assertIsNotNone(imp.analyse_le)
        self.assertEqual(resultat["segments"], 2)
        # Appels conformes aux contrats de la reconnaissance.
        chemin_appele = faux_analyse.analyser.call_args.args[0]
        self.assertEqual(Path(chemin_appele), fichiers.chemin_absolu(imp.chemin_pdf))
        self.assertEqual(faux_decoupage.proposer.call_args.args[1], "Marche.pdf")
        self.assertIn("oeuvres_connues", faux_decoupage.proposer.call_args.kwargs)
        # La proposition est complétée (§5.2) : toutes les clés, valeurs par défaut.
        segment = imp.proposition["segments"][1]
        for cle in ("type", "instrument", "transposition", "cle", "pupitre", "tonalite", "libelle", "copie_de", "ecarte", "remplace", "confiance"):
            self.assertIn(cle, segment)
        self.assertEqual(segment["type"], "partie")
        self.assertEqual(imp.proposition["oeuvres"][0]["existante"], None)
        # Avancement écrit dans la tâche, miniatures prêtes.
        tache.refresh_from_db()
        self.assertEqual(tache.resultat, {"fait": 3, "total": 3})
        cache = self.donnees / "cache" / "imports" / str(imp.uuid)
        noms = {chemin.name for chemin in cache.iterdir()}
        self.assertTrue({"0-200-r0.jpg", "1-200-r0.jpg", "2-200-r0.jpg"} <= noms)
        self.assertTrue(any(nom.startswith("2-800-r0-entete") for nom in noms))

    def test_titre_tire_du_sous_dossier(self):
        cas = [("", "Marche des Volontaires"), ("scan 003", "Marche des Volontaires"), ("Ave Maria", "Ave Maria")]
        for titre_lu, attendu in cas:
            with self.subTest(titre_lu=titre_lu):
                imp = self.import_en_analyse(nom="scan_003.pdf", marque=titre_lu or "vide")
                Import.objects.filter(pk=imp.pk).update(nom_origine="Marche des Volontaires/scan_003.pdf")
                imp.refresh_from_db()
                with reconnaissance_simulee(analyse_ecrite(3), {"oeuvres": [{"cle": "o1", "titre": titre_lu}], "segments": [{"debut": 0, "fin": 2, "oeuvre": "o1"}]}):
                    services.analyser(imp)
                imp.refresh_from_db()
                self.assertEqual(imp.proposition["oeuvres"][0]["titre"], attendu)

    def test_oeuvre_existante_proposee(self):
        existante = creer_oeuvre("Marche des volontaires", compositeur="Ganne")
        creer_oeuvre("Ave Maria")
        imp = self.import_en_analyse()
        with reconnaissance_simulee(analyse_ecrite(3), {"oeuvres": [{"cle": "o1", "titre": "Marche des Volontaires", "compositeur": "Louis Ganne"}], "segments": [{"debut": 0, "fin": 2, "oeuvre": "o1"}]}):
            services.analyser(imp)
        imp.refresh_from_db()
        candidats = imp.proposition["oeuvres"][0]["candidats"]
        self.assertEqual(candidats[0]["uuid"], str(existante.uuid))
        self.assertGreaterEqual(candidats[0]["score"], 0.75)
        self.assertEqual(len(candidats), 1)

    def test_sans_proposition_une_partie_de_toutes_les_pages(self):
        imp = self.import_en_analyse()
        with reconnaissance_simulee(analyse_ecrite(3), {"oeuvres": [], "segments": []}):
            services.analyser(imp)
        imp.refresh_from_db()
        self.assertEqual([(s["debut"], s["fin"]) for s in imp.proposition["segments"]], [(0, 2)])
        self.assertEqual(imp.proposition["oeuvres"][0]["titre"], "Marche")

    def test_echec_de_l_analyse(self):
        imp = self.import_en_analyse()
        with reconnaissance_simulee(analyse_ecrite(3), {}, erreur=RuntimeError("tesseract a planté")):
            with self.assertLogs("importation.services", level="ERROR"):
                with self.assertRaises(RuntimeError):
                    services.analyser(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ERREUR)
        self.assertIn("détail n°", imp.message)
        self.assertNotIn("tesseract", imp.message)  # le détail technique va au journal
        # Le worker réessaie : l'analyse repart d'un import en erreur.
        with reconnaissance_simulee(analyse_ecrite(3), {"oeuvres": [], "segments": []}):
            services.analyser(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertEqual(imp.message, "")

    def test_rappel_de_progression(self):
        tache = Tache.objects.create(type="analyser_import", parametres={})
        rappel = services.rappel_progression(tache, 10)
        rappel(10, 10)
        tache.refresh_from_db()
        self.assertEqual(tache.resultat, {"fait": 10, "total": 10})
        self.assertEqual(services._lire_progression((0.5,), {}, 10), (5, 10))
        self.assertEqual(services._lire_progression((), {"page": 3, "total": 4}, 10), (3, 4))
        services.rappel_progression(None, 3)(1, 3)  # sans tâche : sans effet


# ---------------------------------------------------------------------------
# 4. Vérification : contrôle, enregistrement, confiance, écart, reprise
# ---------------------------------------------------------------------------


class PropositionTests(ImportsDEssai, TestCase):
    def test_proposition_correcte_completee(self):
        propre = services.verifier_proposition(
            {"oeuvres": [{"cle": "o1", "titre": "  Marche   des Volontaires "}], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1", "instrument": "clarinette"}]},
            3,
        )
        self.assertEqual(propre["oeuvres"][0]["titre"], "Marche des Volontaires")
        self.assertEqual(propre["segments"][0]["instrument"], "Clarinette")
        self.assertEqual(propre["segments"][0]["type"], "partie")
        self.assertEqual(propre["ensembles"], [])

    def test_transposition_et_cle_par_defaut_de_l_instrument(self):
        imp = self.import_a_verifier()
        rendue = {
            "oeuvres": [{"cle": "o1", "titre": "Marche"}],
            "segments": [
                {"debut": 0, "fin": 0, "oeuvre": "o1", "instrument": "Trompette"},
                {"debut": 1, "fin": 1, "oeuvre": "o1", "instrument": "Cor", "transposition": "mib", "cle": "fa"},
            ],
        }
        complete = services.completer_proposition(imp, rendue, imp.analyse)
        self.assertEqual([(s["transposition"], s["cle"]) for s in complete["segments"]], [("sib", "sol"), ("mib", "fa")])

    def test_propositions_refusees(self):
        oeuvre = {"cle": "o1", "titre": "Marche"}
        cas = {
            "pages hors du document": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 5, "oeuvre": "o1"}]},
            "chevauchement": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1"}, {"debut": 1, "fin": 2, "oeuvre": "o1"}]},
            "œuvre inconnue": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o9"}]},
            "instrument inconnu": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1", "instrument": "Kazoo géant"}]},
            "transposition": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1", "transposition": "zz"}]},
            "type": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1", "type": "roman"}]},
            "sans titre": {"oeuvres": [{"cle": "o1", "titre": " "}], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1"}]},
            "existante inconnue": {"oeuvres": [{"cle": "o1", "existante": str(uuid.uuid4())}], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1"}]},
            "année": {"oeuvres": [dict(oeuvre, annee="vers 1900")], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1"}]},
            "formation inconnue": {"oeuvres": [oeuvre], "segments": [{"debut": 0, "fin": 1, "oeuvre": "o1"}], "ensembles": [str(uuid.uuid4())]},
            "pas un dictionnaire": ["oeuvres"],
        }
        for nom, donnees in cas.items():
            with self.subTest(nom):
                with self.assertRaises(services.PropositionInvalide):
                    services.verifier_proposition(donnees, 3)

    def test_oeuvre_sans_partie_retiree_meme_sans_titre(self):
        propre = services.verifier_proposition(
            {"oeuvres": [{"cle": "o1", "titre": "Marche"}, {"cle": "o2", "titre": ""}], "segments": [{"debut": 0, "fin": 0, "oeuvre": "o1"}]}, 2
        )
        self.assertEqual([oeuvre["cle"] for oeuvre in propre["oeuvres"]], ["o1"])

    def test_enregistrer_une_correction(self):
        imp = self.import_a_verifier()
        propre = services.enregistrer_proposition(imp, proposition(segments=[segment_propose(0, 0), segment_propose(1, 1, instrument="flûte", transposition="")]), par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.proposition, propre)
        self.assertEqual(imp.proposition["segments"][1]["instrument"], "Flûte")
        services.ecarter(imp, par=None, via="web")
        with self.assertRaises(services.PropositionInvalide):
            services.enregistrer_proposition(imp, propre, par=None, via="web")

    def test_confiance_et_validation_en_masse(self):
        sur = self.import_a_verifier(nom="sur.pdf")
        douteux = self.import_a_verifier(
            pdf_partie(2, graine=3), nom="douteux.pdf", proposition_=proposition(segments=[segment_propose(0, 1, confiance=0.6)])
        )
        titre_douteux = self.import_a_verifier(
            pdf_partie(2, graine=4), nom="titre.pdf", proposition_=proposition(oeuvres=[oeuvre_proposee(confiance={"titre": 0.4})])
        )
        self.assertTrue(services.est_sur(sur))
        self.assertFalse(services.est_sur(douteux))
        self.assertFalse(services.est_sur(titre_douteux))
        self.assertEqual([imp.pk for imp in services.imports_surs()], [sur.pk])
        Reglage.ecrire(Reglage.SEUIL_VALIDATION_MASSE, 0.5) if hasattr(Reglage, "ecrire") else Reglage.objects.update_or_create(
            cle=Reglage.SEUIL_VALIDATION_MASSE, defaults={"valeur": 0.5}
        )
        self.assertTrue(services.est_sur(douteux))
        # Une validation demandée sort l'import de la liste des imports sûrs.
        services.demander_validation(sur, None, par=None, via="web")
        self.assertNotIn(sur.pk, [imp.pk for imp in services.imports_surs()])

    def test_demander_la_validation(self):
        camille = creer_compte("camille")
        imp = self.import_a_verifier()
        tache = services.demander_validation(imp, proposition(), par=camille, via="web")
        self.assertEqual(tache.type, "valider_import")
        self.assertEqual(tache.priorite, services.PRIORITE_VALIDATION)
        self.assertEqual(tache.parametres, {"import": str(imp.uuid), "par": camille.pk, "via": "web"})
        self.assertTrue(services.validation_en_cours(imp))
        # Deux clics : une seule tâche.
        self.assertEqual(services.demander_validation(imp, None, par=camille, via="web").pk, tache.pk)
        self.assertEqual(Tache.objects.filter(type="valider_import").count(), 1)
        with self.assertRaises(services.PropositionInvalide):
            services.demander_validation(imp, proposition(segments=[segment_propose(0, 1, ecarte=True)]), par=camille, via="web")

    def test_ecarter_puis_reprendre(self):
        imp = self.import_a_verifier()
        services.ecarter(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ECARTE)
        self.assertTrue(Historique.objects.filter(action="ecarter_import", objet_uuid=imp.uuid).exists())
        services.reprendre(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        # Un import en erreur sans proposition repart en analyse.
        imp.etat, imp.proposition = Import.Etat.ERREUR, None
        imp.save()
        services.reprendre(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.ANALYSE)
        self.assertTrue(Tache.objects.filter(type="analyser_import", parametres__import=str(imp.uuid)).exists())
        with self.assertRaises(services.PropositionInvalide):
            services.reprendre(imp, par=None, via="web")

    def test_un_doublon_ne_se_reprend_pas_et_un_import_valide_ne_s_ecarte_pas(self):
        imp = self.import_a_verifier()
        # Le doublon existe toujours (même contenu dans la bibliothèque) : l'import ne se reprend pas.
        meme_contenu = Fichier.objects.create(sha256=imp.originaux[0]["sha256"], chemin="x.pdf", taille=1, mtime=0, nb_pages=1)
        Import.objects.filter(pk=imp.pk).update(etat=Import.Etat.ECARTE, doublon_de=meme_contenu)
        imp.refresh_from_db()
        with self.assertRaises(services.PropositionInvalide):
            services.reprendre(imp, par=None, via="web")
        Import.objects.filter(pk=imp.pk).update(etat=Import.Etat.VALIDE)
        imp.refresh_from_db()
        with self.assertRaises(services.PropositionInvalide):
            services.ecarter(imp, par=None, via="web")


# ---------------------------------------------------------------------------
# 5. Validation (dans le worker)
# ---------------------------------------------------------------------------


class ValidationTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.harmonie = creer_ensemble("Harmonie")
        textes = [f"Page {numero}" for numero in range(1, 7)]
        self.contenu = pdf_pages_texte(textes)
        self.analyse = analyse_ecrite(
            6,
            {
                0: {"rognage": [0.05, 0.04, 0.95, 0.96], "coupure": 0.52},
                1: {"rotation": 180},
                3: {"type": "garde", "portees": None},
            },
        )
        self.proposition = proposition(
            oeuvres=[oeuvre_proposee("o1"), oeuvre_proposee("o2", titre="Ave Maria", compositeur="Franz Schubert")],
            segments=[
                segment_propose(0, 1),
                segment_propose(2, 2, instrument="Trompette", pupitre="2"),
                segment_propose(4, 5, oeuvre="o2", instrument="Flûte", transposition="", cle="", pupitre=""),
            ],
            ensembles=[str(self.harmonie.uuid)],
        )

    def import_pret(self, **champs):
        return self.import_a_verifier(self.contenu, "classeur.pdf", analyse=self.analyse, proposition_=self.proposition, **champs)

    def test_valider_range_plusieurs_oeuvres_sans_perte(self):
        imp = self.import_pret()
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"])
        resultat = services.valider(imp, None, par=self.camille, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE)
        self.assertEqual(imp.valide_par, self.camille)
        self.assertEqual(len(resultat["parties"]), 3)
        self.assertEqual(len(resultat["oeuvres"]), 2)

        marche = Oeuvre.objets_actifs.get(titre="Marche des Volontaires")
        self.assertEqual(marche.compositeur, "Louis Ganne")
        ave = Oeuvre.objets_actifs.get(titre="Ave Maria")
        parties = list(Partie.objets_actifs.filter(oeuvre=marche).order_by("ordre"))
        self.assertEqual([partie.libelle_affiche for partie in parties], ["Clarinette en Si♭ 1", "Trompette en Si♭ 2"])
        self.assertEqual(parties[0].ordre, 0)
        self.assertEqual(parties[1].ordre, 10)
        self.assertIsNotNone(parties[0].revision)

        # Chaque partie est un PDF à part, avec exactement ses pages (page 4, page de garde, ignorée).
        attendus = {parties[0].uuid: ["Page 1", "Page 2"], parties[1].uuid: ["Page 3"]}
        flute = Partie.objets_actifs.get(oeuvre=ave)
        attendus[flute.uuid] = ["Page 5", "Page 6"]
        for partie in Partie.objets_actifs.filter(uuid__in=attendus):
            chemin = fichiers.chemin_absolu(partie.fichier.chemin)
            self.assertTrue(partie.fichier.chemin.startswith("Bibliothèque/"))
            self.assertEqual(texte_des_pages(chemin.read_bytes()), attendus[partie.uuid])
            self.assertEqual(partie.fichier.sha256, fichiers.sha256_fichier(chemin))
            self.assertEqual(partie.fichier.nb_pages, len(attendus[partie.uuid]))
            self.assertEqual(partie.fichier.import_origine, imp)
        self.assertIn("Marche des Volontaires (Louis Ganne)", parties[0].fichier.chemin)

        # Rotation, rognage et coupure de l'analyse vont dans Partie.pages, jamais dans le PDF.
        self.assertEqual(
            parties[0].pages,
            [
                {"rotation": 0, "rognage": None, "rognage_auto": [0.05, 0.04, 0.95, 0.96], "coupure": None, "coupure_auto": 0.52},
                {"rotation": 180, "rognage": None, "rognage_auto": None, "coupure": None, "coupure_auto": None},
            ],
        )
        from pypdf import PdfReader

        # La rotation vit dans Partie.pages, jamais dans le PDF (règle d'or n° 1).
        self.assertIn(PdfReader(str(fichiers.chemin_absolu(parties[0].fichier.chemin))).pages[1].get("/Rotate"), (None, 0))

        # Répertoire, historique, original intact.
        self.assertEqual(
            set(Repertoire.objets_actifs.filter(ensemble=self.harmonie).values_list("oeuvre__titre", flat=True)),
            {"Marche des Volontaires", "Ave Maria"},
        )
        self.assertEqual(Historique.objects.filter(action="creer", objet_type="oeuvre").count(), 2)
        ligne = Historique.objects.get(action="valider_import", objet_uuid=imp.uuid)
        self.assertEqual(ligne.utilisateur, self.camille)
        self.assertIn("3 parties", ligne.resume)
        self.assertEqual(fichiers.sha256_fichier(original), imp.originaux[0]["sha256"])

    def test_segment_ecarte_et_libelle_saisi(self):
        self.proposition["segments"][1]["ecarte"] = True
        self.proposition["segments"][0]["libelle"] = "Clarinette solo"
        imp = self.import_pret()
        services.valider(imp, None, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(len(imp.parties), 2)
        self.assertFalse(Partie.objets_actifs.filter(instrument__nom="Trompette").exists())
        partie = Partie.objets_actifs.get(libelle="Clarinette solo")
        self.assertTrue(partie.fichier.chemin.endswith("Clarinette solo.pdf"))

    def test_relancer_apres_une_coupure_ne_cree_rien_en_double(self):
        imp = self.import_pret()
        # Première tentative : les PDF sont écrits, puis la base refuse (coupure de courant simulée).
        with mock.patch("importation.services._mettre_au_repertoire", side_effect=RuntimeError("coupure")):
            with self.assertRaises(RuntimeError):
                services.valider(imp, None, par=None, via="web")
        self.assertFalse(Partie.objects.exists())
        self.assertFalse(Fichier.objects.exists())
        ecrits = fichiers_sous(self.bibliotheque / "Bibliothèque")
        self.assertEqual(len(ecrits), 3)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        # Nouvelle tentative du worker : les mêmes fichiers sont repris, aucun « (2) ».
        services.valider(imp, None, par=None, via="web")
        self.assertEqual(fichiers_sous(self.bibliotheque / "Bibliothèque"), ecrits)
        self.assertEqual(Fichier.objects.count(), 3)
        # Encore une fois : rien à faire.
        imp.refresh_from_db()
        self.assertTrue(services.valider(imp, None, par=None, via="web")["deja_fait"])
        self.assertEqual(Partie.objects.count(), 3)

    def test_oeuvre_existante_completee_seulement_sur_les_champs_vides(self):
        existante = creer_oeuvre("Marche des volontaires", compositeur="", genre="Marche")
        creer_partie(existante, "Hautbois", ordre=40)
        self.proposition["oeuvres"][0] = oeuvre_proposee("o1", existante=str(existante.uuid), titre="", genre="Défilé")
        imp = self.import_pret()
        services.valider(imp, None, par=None, via="web")
        existante.refresh_from_db()
        self.assertEqual(existante.compositeur, "Louis Ganne")
        self.assertEqual(existante.genre, "Marche")  # déjà rempli : pas touché
        self.assertEqual(Oeuvre.objets_actifs.filter(titre__iexact="Marche des volontaires").count(), 1)
        ordres = list(Partie.objets_actifs.filter(oeuvre=existante).order_by("ordre").values_list("ordre", flat=True))
        self.assertEqual(ordres, [40, 50, 60])
        self.assertTrue(Historique.objects.filter(action="modifier", objet_uuid=existante.uuid).exists())
        # Un dossier « Marche des volontaires (Louis Ganne) » au nom de l'œuvre existante.
        self.assertIn("Marche des volontaires", Partie.objets_actifs.filter(oeuvre=existante).last().fichier.chemin)

    def test_partition_recue_sur_la_tablette_garde_son_uuid(self):
        identifiant = uuid.uuid4()
        imp = self.import_a_verifier(
            pdf_partie(2), "recu.pdf", proposition_=proposition(segments=[segment_propose(0, 1)]), source=Import.Source.APPLI, uuid_partie=identifiant
        )
        services.valider(imp, None, par=None, via="tablette")
        self.assertEqual(Partie.objets_actifs.get().uuid, identifiant)

    def test_uuid_partie_ignore_si_plusieurs_parties(self):
        identifiant = uuid.uuid4()
        imp = self.import_a_verifier(
            pdf_partie(2), "recu.pdf", proposition_=proposition(segments=[segment_propose(0, 0), segment_propose(1, 1)]), uuid_partie=identifiant
        )
        services.valider(imp, None, par=None, via="tablette")
        self.assertFalse(Partie.objects.filter(uuid=identifiant).exists())

    def test_nouvelle_version_d_une_partie(self):
        """Vraie fonction bibliotheque.parties.remplacer_partie (module Échanges) : l'ancienne reste."""
        oeuvre = creer_oeuvre("Marche des volontaires")
        ancienne = creer_partie(oeuvre, "Clarinette", pupitre="1")  # 1 page : le nouveau PDF en a 2
        self.proposition["oeuvres"] = [oeuvre_proposee("o1", existante=str(oeuvre.uuid))]
        self.proposition["segments"] = [segment_propose(0, 1, remplace=str(ancienne.uuid))]
        imp = self.import_pret()
        services.valider(imp, None, par=None, via="web")
        imp.refresh_from_db()
        nouvelle = Partie.objets_actifs.get(uuid=imp.parties[0])
        ancienne.refresh_from_db()
        self.assertEqual(ancienne.remplacee_par, nouvelle, "L'ancienne version reste, reliée à la nouvelle.")
        self.assertEqual((nouvelle.instrument, nouvelle.pupitre), (ancienne.instrument, "1"))
        self.assertEqual(len(nouvelle.pages), 2, "Nombre de pages différent : réglages tirés de l'analyse.")
        self.assertEqual(nouvelle.pages, services.pages_de_partie(imp, 0, 1))
        self.assertTrue(Historique.objects.filter(action="remplacer", objet_uuid=nouvelle.uuid).exists())

    def test_auteur_de_ce_qui_est_range(self):
        """À la personne qui a envoyé le fichier, même si une autre le valide ; à défaut, à celle qui valide."""
        sacha = creer_compte("sacha")
        existante = creer_oeuvre("Marche des volontaires", cree_par=sacha)
        self.proposition["oeuvres"][0] = oeuvre_proposee("o1", existante=str(existante.uuid))
        for depose_par, auteur in ((self.camille, self.camille), (None, sacha)):
            with self.subTest(depose_par=depose_par):
                imp = self.import_pret(utilisateur=depose_par)
                services.valider(imp, None, par=sacha, via="web")
                imp.refresh_from_db()
                parties = Partie.objets_actifs.filter(uuid__in=imp.parties)
                self.assertEqual({partie.cree_par for partie in parties}, {auteur})
                nouvelle = Oeuvre.objets_actifs.exclude(pk=existante.pk).order_by("-id").first()
                self.assertEqual(nouvelle.cree_par, auteur)
                for ligne in Repertoire.objets_actifs.filter(ensemble=self.harmonie, oeuvre=nouvelle):
                    self.assertEqual(ligne.cree_par, auteur)
        existante.refresh_from_db()
        self.assertEqual(existante.cree_par, sacha)

    def test_nouvelle_version_garde_l_auteur_de_l_ancienne(self):
        """Remplacer la partition d'un autre ne la fait pas devenir la sienne."""
        sacha = creer_compte("sacha")
        oeuvre = creer_oeuvre("Marche des volontaires")
        ancienne = creer_partie(oeuvre, "Clarinette", pupitre="1", cree_par=sacha)
        self.proposition["oeuvres"] = [oeuvre_proposee("o1", existante=str(oeuvre.uuid))]
        self.proposition["segments"] = [segment_propose(0, 1, remplace=str(ancienne.uuid))]
        imp = self.import_pret(utilisateur=self.camille)
        services.valider(imp, None, par=self.camille, via="web")
        imp.refresh_from_db()
        self.assertEqual(Partie.objets_actifs.get(uuid=imp.parties[0]).cree_par, sacha)

    def test_nouvelle_version_d_une_partie_deja_remplacee_refusee(self):
        oeuvre = creer_oeuvre("Marche des volontaires")
        ancienne = creer_partie(oeuvre, "Clarinette")
        ancienne.remplacee_par = creer_partie(oeuvre, "Clarinette")
        ancienne.save()
        self.proposition["oeuvres"] = [oeuvre_proposee("o1", existante=str(oeuvre.uuid))]
        self.proposition["segments"] = [segment_propose(0, 1, remplace=str(ancienne.uuid))]
        imp = self.import_pret()
        self.assertIn("erreur", services.executer_validation(imp, par=None, via="web"))
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("a déjà une nouvelle version", imp.message)
        self.assertFalse(Partie.objets_actifs.filter(oeuvre=oeuvre).exclude(pk__in=[ancienne.pk, ancienne.remplacee_par_id]).exists())

    def test_page_qui_ne_se_rend_pas(self):
        imp = self.import_pret()
        with mock.patch("importation.services.verifier_rendu", side_effect=services.ValidationImpossible("La page 1 ne s'affiche pas.")):
            resultat = services.executer_validation(imp, par=None, via="web")
        self.assertIn("erreur", resultat)
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("ne s'affiche pas", imp.message)
        self.assertFalse(Partie.objects.exists())

    # -- disque plein (SFI-05) : le message dit de libérer de la place, pas de réimprimer le PDF -------

    def test_disque_plein_pendant_l_ecriture(self):
        import errno

        imp = self.import_pret()
        plein = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch("importation.services.fichiers.ecrire_nouveau", side_effect=plein), self.assertLogs("importation.services", "ERROR"):
            with self.assertRaises(OSError):
                services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("plein", imp.message)
        self.assertIn("place", imp.message)
        self.assertNotIn("Imprimer", imp.message)

    def test_quota_du_dossier_partage_atteint(self):
        import errno

        imp = self.import_pret()
        with mock.patch("importation.services.fichiers.ecrire_nouveau", side_effect=OSError(errno.EDQUOT, "Disk quota exceeded")):
            with self.assertLogs("importation.services", "ERROR"), self.assertRaises(OSError):
                services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertIn("plein", imp.message)

    def test_base_pleine_dans_la_transaction(self):
        from django.db import OperationalError

        imp = self.import_pret()
        with mock.patch("importation.services.historique.tracer", side_effect=OperationalError("database or disk is full")):
            with self.assertLogs("importation.services", "ERROR"), self.assertRaises(OperationalError):
                services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.A_VERIFIER)
        self.assertIn("plein", imp.message)
        self.assertIn("place", imp.message)

    def test_autre_erreur_du_disque_message_habituel(self):
        import errno

        imp = self.import_pret()
        with mock.patch("importation.services.fichiers.ecrire_nouveau", side_effect=OSError(errno.EIO, "Input/output error")):
            with self.assertLogs("importation.services", "ERROR"), self.assertRaises(OSError):
                services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertIn("Imprimer → Enregistrer en PDF", imp.message)
        self.assertNotIn("plein", imp.message)

    def test_verifier_rendu_refuse_un_pdf_abime(self):
        with self.assertRaises(services.ValidationImpossible):
            services.verifier_rendu(b"%PDF-1.4 abime", "la partie « essai »")
        services.verifier_rendu(pdf_partie(1), "la partie « essai »")

    def test_element_recu_d_une_setlist_devient_l_oeuvre(self):
        """Vraie fonction bibliotheque.setlists.remplacer_fichier_recu (§5.4)."""
        imp = self.import_pret(source=Import.Source.APPLI)
        self.proposition["oeuvres"] = self.proposition["oeuvres"][:1]
        self.proposition["segments"] = self.proposition["segments"][:2]
        setlist = Setlist(titre="Concert", elements=[{"cle": "e1", "type": "fichier", "import": str(imp.uuid)}, {"cle": "e2", "type": "pause"}])
        setlist.save()
        services.valider(imp, self.proposition, par=None, via="tablette")
        imp.refresh_from_db()
        setlist.refresh_from_db()
        self.assertEqual(setlist.elements[0], {"cle": "e1", "type": "oeuvre", "oeuvre": imp.oeuvres[0]})
        self.assertEqual(setlist.elements[1], {"cle": "e2", "type": "pause"})

    def test_extraction_sans_reencodage_et_ressources_reduites(self):
        contenu = pdf_ressources_partagees(6)
        chemin = fichiers.chemin_absolu(fichiers.ecrire_nouveau("Originaux/2026-01/partage.pdf", contenu))
        extrait = services.extraire_pages(chemin, 2, 2)
        self.assertLessEqual(len(extrait), 1.3 * len(contenu) / 6)
        self.assertEqual(chemin.read_bytes(), contenu)  # la source n'a pas bougé
        from pypdf import PdfReader

        source = PdfReader(io.BytesIO(contenu)).pages[2]["/Resources"]["/XObject"]["/Im2"].get_object()
        page = PdfReader(io.BytesIO(extrait)).pages[0]
        self.assertEqual(list(page["/Resources"]["/XObject"].keys()), ["/Im2"])
        self.assertEqual(page["/Resources"]["/XObject"]["/Im2"].get_object().get_data(), source.get_data())

    def test_fichier_identique_deja_range_reutilise(self):
        imp = self.import_pret()
        services.valider(imp, None, par=None, via="web")
        # Un second import qui contient exactement la même page 1-2 (même extraction).
        autre = self.import_a_verifier(self.contenu, "copie.pdf", analyse=self.analyse, proposition_=proposition(segments=[segment_propose(0, 1)]))
        avant = Fichier.objects.count()
        services.valider(autre, None, par=None, via="web")
        self.assertEqual(Fichier.objects.count(), avant)


# ---------------------------------------------------------------------------
# Miniatures et avancement
# ---------------------------------------------------------------------------


class MiniaturesTests(ImportsDEssai, TestCase):
    def test_miniature_tournee_et_mise_en_cache(self):
        from PIL import Image

        imp = self.import_a_verifier(pdf_pages_texte(["Paysage"], paysage=True), "paysage.pdf", analyse=analyse_ecrite(1, {0: {"rotation": 90}}))
        chemin = services.miniature_page(imp, 0, 200)
        with Image.open(chemin) as image:
            self.assertEqual(image.width, 200)
            self.assertGreater(image.height, image.width)  # page de côté remise à l'endroit
        with mock.patch("bibliotheque.miniatures.rendre_page") as rendu:
            self.assertEqual(services.miniature_page(imp, 0, 200), chemin)
        rendu.assert_not_called()

    def test_bande_d_en_tete(self):
        from PIL import Image

        imp = self.import_a_verifier(analyse=analyse_ecrite(2, {0: {"portees": dict(page_analyse(0)["portees"], y_premiere=0.15)}}))
        with Image.open(services.miniature_page(imp, 0, 800, bande="entete")) as bande, Image.open(services.miniature_page(imp, 0, 800)) as page:
            self.assertAlmostEqual(bande.height / page.height, 0.16, delta=0.01)

    def test_demandes_refusees(self):
        from bibliotheque.miniatures import PageIntrouvable

        imp = self.import_a_verifier()
        with self.assertRaises(PageIntrouvable):
            services.miniature_page(imp, 5, 200)
        with self.assertRaises(ValueError):
            services.miniature_page(imp, 0, 333)

    def test_avancement(self):
        imp = self.import_a_verifier(etat=Import.Etat.ANALYSE)
        self.assertEqual(services.progression(imp), {"etape": "attente", "fait": 0, "total": 2})
        tache = Tache.objects.create(type="analyser_import", parametres={"import": str(imp.uuid)}, etat=Tache.Etat.EN_COURS, resultat={"fait": 1, "total": 2})
        self.assertEqual(services.progression(imp), {"etape": "analyse", "fait": 1, "total": 2})
        tache.etat = Tache.Etat.TERMINEE
        tache.save()
        self.assertEqual(services.progression(imp)["etape"], "attente")
