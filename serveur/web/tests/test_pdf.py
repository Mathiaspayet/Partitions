"""
Livrets, exports annotés et feuille de setlist (§8.3) : pages recopiées sans perte, posées au bon
endroit (contrat contrats/reperes.json), annotations dessinées sur la musique, en-têtes et sommaire.
"""
import hashlib
import io
import json
import shutil
from pathlib import Path

import pypdfium2 as pdfium
from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4

from bibliotheque.models import Annotation, Fichier, Tache
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.taches import gestionnaire_de
from bibliotheque.tests.outils import DossiersTemporaires, creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre
from web import exports
from web.pdf import dessin, feuille, livret, pages

CONTRATS = Path(settings.PARTITIONS_CONTRATS)
REPERES = json.loads((CONTRATS / "reperes.json").read_text(encoding="utf-8"))


def rendre(contenu, index, echelle=1.0):
    """Image RVB d'une page (1 pixel = 1 point à l'échelle 1)."""
    document = pdfium.PdfDocument(contenu)
    try:
        return document[index].render(scale=echelle).to_pil().convert("RGB")
    finally:
        document.close()


def en_pixels(placement, u, v, hauteur_image):
    """Point (u, v) du repère des annotations -> pixel de la feuille rendue à l'échelle 1."""
    x, y = pages.appliquer(placement.vers_feuille, u * placement.largeur_repere, (1 - v) * placement.hauteur_repere)
    return x, hauteur_image - y


class PlacementTests(SimpleTestCase):
    """Le carré noir de chaque page de reperes.pdf tombe là où le repère des annotations l'attend."""

    def test_contrat_reperes(self):
        lecteur = PdfReader(CONTRATS / "pdf" / "reperes.pdf")
        for rotation in (0, 90):
            morceau = livret.Morceau(
                titre="Repères", chemin=str(CONTRATS / "pdf" / "reperes.pdf"), rotations=[rotation] * len(REPERES["pages"])
            )
            contenu = livret.produire([morceau])
            for cas in REPERES["pages"]:
                with self.subTest(page=cas["nom"], rotation=rotation):
                    placement = pages.placer(lecteur.pages[cas["index"]], rotation)
                    self.assertAlmostEqual(placement.largeur_repere, cas["taille_repere"][0], places=3)
                    self.assertAlmostEqual(placement.hauteur_repere, cas["taille_repere"][1], places=3)
                    image = rendre(contenu, cas["index"])
                    x0, y0, x1, y1 = cas["carre_repere"]
                    cx, cy = en_pixels(placement, (x0 + x1) / 2, (y0 + y1) / 2, image.height)
                    self.assertLess(sum(image.getpixel((int(cx), int(cy)))), 120, "le carré noir doit être là")
                    dehors_x, dehors_y = en_pixels(placement, 0.5, 0.6, image.height)
                    self.assertGreater(sum(image.getpixel((int(dehors_x), int(dehors_y)))), 600, "fond blanc ailleurs")

    def test_format_a4_portrait_ou_paysage(self):
        lecteur = PdfReader(CONTRATS / "pdf" / "reperes.pdf")
        portrait = pages.placer(lecteur.pages[0], 0)
        paysage = pages.placer(lecteur.pages[0], 90)
        self.assertEqual((round(portrait.largeur_feuille), round(portrait.hauteur_feuille)), (round(A4[0]), round(A4[1])))
        self.assertEqual((round(paysage.largeur_feuille), round(paysage.hauteur_feuille)), (round(A4[1]), round(A4[0])))


class LivretTests(SimpleTestCase):
    def test_sommaire_entetes_pages_speciales_et_liens(self):
        source = str(CONTRATS / "pdf" / "partie-essai.pdf")
        nb = len(PdfReader(source).pages)
        morceaux = [
            livret.Morceau(titre="Clarinette ♭", numero=1, total=2, libelle="Clarinette en Si♭ 1", chemin=source),
            livret.Morceau(titre="Pause", special="Entracte"),
            livret.Morceau(titre="Africa", numero=2, total=2, special="Tacet : Africa", note="Sortir de scène"),
        ]
        contenu = livret.produire(morceaux, sommaire={"titre": "Concert", "lignes": ["Samedi"]}, titre_document="Concert")
        lecteur = PdfReader(io.BytesIO(contenu))
        self.assertEqual(len(lecteur.pages), 1 + nb + 2)
        self.assertIn("Concert", lecteur.pages[0].extract_text())
        self.assertIn("1/2 · Clarinette b · Clarinette en Sib 1", lecteur.pages[1].extract_text())
        self.assertIn("Tacet : Africa", lecteur.pages[-1].extract_text())
        liens = [a.get_object() for a in lecteur.pages[0]["/Annots"]]
        self.assertEqual(len(liens), 3)
        self.assertEqual(len(lecteur.outline), 3)
        for page in lecteur.pages:
            largeur, hauteur = sorted((float(page.mediabox.width), float(page.mediabox.height)))
            self.assertAlmostEqual(largeur, A4[0], places=0)
            self.assertAlmostEqual(hauteur, A4[1], places=0)

    def test_images_recopiees_sans_reencodage(self):
        """Une page scannée garde exactement les octets de son image (aucune perte)."""
        from PIL import Image
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas

        image = Image.new("RGB", (300, 400), "white")
        for x in range(50, 250):
            image.putpixel((x, 200), (0, 0, 0))
        tampon_image = io.BytesIO()
        image.save(tampon_image, "JPEG", quality=70)
        sortie = io.BytesIO()
        c = canvas.Canvas(sortie, pagesize=(300, 400))
        c.drawImage(ImageReader(io.BytesIO(tampon_image.getvalue())), 0, 0, 300, 400)
        c.showPage()
        c.save()
        dossier = Path(self.enterContext(_dossier()))
        chemin = dossier / "scan.pdf"
        chemin.write_bytes(sortie.getvalue())

        def octets_images(lecteur):
            trouvees = []
            for page in lecteur.pages:
                ressources = page["/Resources"].get_object()
                for objet in (ressources.get("/XObject") or {}).values():
                    objet = objet.get_object()
                    if objet.get("/Subtype") == "/Image":
                        trouvees.append(hashlib.sha256(objet._data).hexdigest())
                    elif objet.get("/Subtype") == "/Form":
                        for interne in (objet["/Resources"].get("/XObject") or {}).values():
                            interne = interne.get_object()
                            if interne.get("/Subtype") == "/Image":
                                trouvees.append(hashlib.sha256(interne._data).hexdigest())
            return trouvees

        contenu = livret.produire([livret.Morceau(titre="Scan", chemin=str(chemin))])
        self.assertEqual(octets_images(PdfReader(io.BytesIO(contenu))), octets_images(PdfReader(chemin)))

    def test_fichier_illisible_donne_une_page_explicative(self):
        contenu = livret.produire([livret.Morceau(titre="Perdu", chemin="/nexiste/pas.pdf")])
        self.assertIn("Fichier introuvable : Perdu", PdfReader(io.BytesIO(contenu)).pages[0].extract_text())


class _dossier:
    def __enter__(self):
        import tempfile

        self.chemin = tempfile.mkdtemp(prefix="partitions-test-")
        return self.chemin

    def __exit__(self, *erreur):
        shutil.rmtree(self.chemin, ignore_errors=True)


class DessinTests(SimpleTestCase):
    def test_texte_pdf_et_symboles(self):
        self.assertEqual(dessin.texte_pdf("Si♭ ♯ → ♩"), "Sib # » noire")
        for fichier in (CONTRATS / "symboles").glob("*.svg"):
            with self.subTest(symbole=fichier.stem):
                self.assertTrue(dessin.chemins_symbole(fichier.stem))
        with self.assertRaises(dessin.SymboleInconnu):
            dessin.chemins_symbole("../secret")

    def test_annotation_dessinee_sur_la_musique(self):
        source = str(CONTRATS / "pdf" / "reperes.pdf")
        annotations = {
            0: [
                ("trait", {"points": [[0.1, 0.5, 1.0], [0.9, 0.5, 1.0]], "couleur": "#FF0000", "epaisseur": 0.01, "opacite": 1.0}),
                ("lien", {"x": 0.5, "y": 0.5}),
                ("symbole", {"x": 0.5, "y": 0.8, "symbole": "point_orgue", "taille": 0.1, "couleur": "#0000FF"}),
                ("texte", {"x": 0.1, "y": 0.9, "texte": "Respirer", "taille": 0.03, "couleur": "#00AA00"}),
                ("trait", {"points": "illisible"}),
            ]
        }
        morceau = livret.Morceau(titre="Repères", chemin=source, annotations=annotations)
        contenu = livret.produire([morceau])
        placement = pages.placer(PdfReader(source).pages[0], 0)
        image = rendre(contenu, 0)
        x, y = en_pixels(placement, 0.5, 0.5, image.height)
        rouge = image.getpixel((int(x), int(y)))
        self.assertGreater(rouge[0], 200)
        self.assertLess(rouge[1] + rouge[2], 80)


class FeuilleTests(TestCase):
    def test_une_page_et_au_moins_24_points(self):
        compte = creer_compte()
        oeuvres = [creer_oeuvre(f"Morceau {i}", tonalite="Fa", tempo="120", duree_secondes=200) for i in range(40)]
        setlist = enregistrer_setlist(
            {"titre": "Long concert", "elements": [{"type": "oeuvre", "oeuvre": str(o.uuid), "enchainer": True} for o in oeuvres]},
            par=compte,
            via="web",
        )
        contenu = feuille.produire(setlist)
        lecteur = PdfReader(io.BytesIO(contenu))
        self.assertEqual(len(lecteur.pages), 1)
        tailles = []
        lecteur.pages[0].extract_text(visitor_text=lambda texte, cm, tm, police, taille: texte.strip() and tailles.append(taille * tm[0]))
        self.assertGreaterEqual(min(tailles), 18)  # 24 pt pour la liste, 18 pt pour la ligne de date
        texte = lecteur.pages[0].extract_text()
        self.assertIn("1. Morceau 0 »", texte)  # une ligne par morceau, « → » pour enchaîner
        self.assertIn("40. Morceau 39", texte)  # tout tient sur la page
        self.assertNotIn("de plus", texte)

    def test_courte_setlist_en_grand(self):
        compte = creer_compte()
        oeuvre = creer_oeuvre("Africa")
        setlist = enregistrer_setlist(
            {"titre": "Bal", "elements": [{"type": "oeuvre", "oeuvre": str(oeuvre.uuid)}, {"type": "pause", "texte": "Entracte"}]},
            par=compte,
            via="web",
        )
        blocs = feuille.lignes_de(setlist)
        self.assertEqual(feuille._disposition(blocs, 700), (feuille.TAILLE_MAX, 1, False))
        texte = PdfReader(io.BytesIO(feuille.produire(setlist))).pages[0].extract_text()
        self.assertIn("1. Africa", texte)
        self.assertEqual(blocs[1], [("— Entracte —", "pause")])


class TachesExportTests(DossiersTemporaires, TestCase):
    """Les tâches du worker écrivent dans Exports/ sans jamais écraser, puis le PDF se télécharge."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        harmonie = creer_ensemble("Harmonie")
        creer_pupitre(harmonie, self.camille, "Clarinette", transposition="sib", pupitre="1")
        self.oeuvre = creer_oeuvre("Africa")
        dossier = self.bibliotheque / "Bibliothèque" / "Africa"
        dossier.mkdir(parents=True)
        shutil.copy(CONTRATS / "pdf" / "partie-essai.pdf", dossier / "Africa - Clarinette.pdf")
        contenu = (dossier / "Africa - Clarinette.pdf").read_bytes()
        fichier = Fichier.objects.create(
            sha256=hashlib.sha256(contenu).hexdigest(), chemin="Bibliothèque/Africa/Africa - Clarinette.pdf",
            taille=len(contenu), mtime=0.0, nb_pages=len(PdfReader(io.BytesIO(contenu)).pages),
        )
        self.partie = creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1", fichier=fichier)
        Annotation(utilisateur=self.camille, partie=self.partie, page=0, type="trait",
                   donnees={"points": [[0.1, 0.1, 1], [0.2, 0.2, 1]], "couleur": "#FF0000", "epaisseur": 0.004}).save()
        self.setlist = enregistrer_setlist(
            {"titre": "Concert", "ensemble": harmonie, "date": "2099-05-01",
             "elements": [{"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid)}, {"type": "oeuvre", "oeuvre": str(creer_oeuvre("Sans partie").uuid)}]},
            par=self.camille, via="web",
        )
        self.client.force_login(self.camille)

    def executer(self, type_tache, parametres):
        from exploitation.execution import executer

        tache = Tache.objects.create(type=type_tache, parametres=parametres, etat=Tache.Etat.EN_COURS)
        executer(tache)
        tache.refresh_from_db()
        return tache

    def test_livret_de_setlist(self):
        tache = self.executer("livret_setlist", {"setlist": str(self.setlist.uuid), "utilisateur": self.camille.pk, "annotations": True})
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, tache.message)
        chemin = tache.resultat["chemin"]
        self.assertTrue(chemin.startswith("Exports/Livrets/2099-05-01 Concert - "))
        lecteur = PdfReader(self.bibliotheque / chemin)
        self.assertIn("Pas de partie : Sans partie", lecteur.pages[-1].extract_text())
        self.assertEqual(tache.resultat["sha256"], hashlib.sha256((self.bibliotheque / chemin).read_bytes()).hexdigest())
        reponse = self.client.get(reverse("web:telecharger", args=[tache.pk]))
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(b"".join(reponse.streaming_content).startswith(b"%PDF"))
        # Le même livret fabriqué de nouveau : jamais d'écrasement (« (2) »), puis l'ancien, que
        # personne n'a modifié, est effacé (§3.6 g) : les livrets ne s'empilent pas.
        deuxieme = self.executer("livret_setlist", {"setlist": str(self.setlist.uuid), "utilisateur": self.camille.pk})
        self.assertNotEqual(deuxieme.resultat["chemin"], chemin)
        self.assertTrue((self.bibliotheque / deuxieme.resultat["chemin"]).exists())
        self.assertFalse((self.bibliotheque / chemin).exists())
        self.assertEqual(deuxieme.resultat["remplaces"], [chemin])
        self.assertIn("1 version(s) précédente(s) effacée(s)", deuxieme.resultat["resume"])
        tache.refresh_from_db()
        self.assertEqual(tache.resultat["remplace_par"], deuxieme.pk)
        ancienne = self.client.get(reverse("web:telecharger", args=[tache.pk]))
        self.assertEqual(ancienne.status_code, 404)
        page = self.client.get(reverse("web:livret", args=[self.setlist.uuid, self.camille.profil.uuid]))
        self.assertContains(page, "remplacé par un PDF plus récent")
        self.assertContains(page, reverse("web:telecharger", args=[deuxieme.pk]))
        self.assertNotContains(page, reverse("web:telecharger", args=[tache.pk]))
        # Sans annotations, c'est un autre document : les deux restent.
        sans = self.executer("livret_setlist", {"setlist": str(self.setlist.uuid), "utilisateur": self.camille.pk, "annotations": False})
        self.assertNotIn("remplaces", sans.resultat)
        self.assertTrue((self.bibliotheque / deuxieme.resultat["chemin"]).exists())

    def test_export_modifie_a_la_main_jamais_efface(self):
        premier = self.executer("exporter_annote", {"partie": str(self.partie.uuid), "utilisateur": self.camille.pk})
        chemin = self.bibliotheque / premier.resultat["chemin"]
        chemin.write_bytes(chemin.read_bytes() + "\n% annoté à la main".encode())
        second = self.executer("exporter_annote", {"partie": str(self.partie.uuid), "utilisateur": self.camille.pk})
        self.assertEqual(second.etat, Tache.Etat.TERMINEE, second.message)
        self.assertTrue(chemin.exists(), "Un export modifié depuis sa fabrication reste.")
        premier.refresh_from_db()
        self.assertNotIn("remplace_par", premier.resultat)
        # Un export d'avant cette règle (sans empreinte notée) reste aussi.
        ancien = Tache.objects.create(type="feuille_setlist", etat=Tache.Etat.TERMINEE, parametres={"setlist": str(self.setlist.uuid)},
                                      resultat={"chemin": "Exports/Feuilles/vieux.pdf"})
        (self.bibliotheque / "Exports" / "Feuilles").mkdir(parents=True, exist_ok=True)
        (self.bibliotheque / "Exports" / "Feuilles" / "vieux.pdf").write_bytes(b"%PDF vieux")
        feuille_tache = self.executer("feuille_setlist", {"setlist": str(self.setlist.uuid)})
        self.assertEqual(feuille_tache.etat, Tache.Etat.TERMINEE, feuille_tache.message)
        self.assertTrue((self.bibliotheque / "Exports" / "Feuilles" / "vieux.pdf").exists())
        ancien.refresh_from_db()
        self.assertNotIn("remplace_par", ancien.resultat)

    def test_feuille_rangee_dans_exports_feuilles(self):
        # Le bouton « Feuille A4 » : la feuille s'affiche tout de suite et le worker en range une copie.
        reponse = self.client.post(reverse("web:feuille_setlist", args=[self.setlist.uuid]))
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertTrue(reponse.content.startswith(b"%PDF"))
        self.client.post(reverse("web:feuille_setlist", args=[self.setlist.uuid]))
        planifiee = Tache.objects.get(type="feuille_setlist")  # une seule en attente
        self.assertEqual(planifiee.parametres, {"setlist": str(self.setlist.uuid), "par": self.camille.pk})
        planifiee.delete()
        premiere = self.executer("feuille_setlist", {"setlist": str(self.setlist.uuid), "par": self.camille.pk})
        self.assertEqual(premiere.etat, Tache.Etat.TERMINEE, premiere.message)
        self.assertEqual(premiere.resultat["chemin"], "Exports/Feuilles/2099-05-01 Concert.pdf")
        self.assertEqual(len(PdfReader(self.bibliotheque / premiere.resultat["chemin"]).pages), 1)
        page = self.client.get(reverse("web:setlist", args=[self.setlist.uuid]))
        self.assertContains(page, "Dernière feuille A4 rangée sur le NAS")
        self.assertContains(page, reverse("web:telecharger", args=[premiere.pk]))
        telechargee = self.client.get(reverse("web:telecharger", args=[premiere.pk]))
        self.assertEqual(telechargee.status_code, 200)
        # Refaite après un changement : une seule feuille par setlist reste dans Exports/Feuilles/.
        seconde = self.executer("feuille_setlist", {"setlist": str(self.setlist.uuid), "par": self.camille.pk})
        restantes = sorted(p.name for p in (self.bibliotheque / "Exports" / "Feuilles").iterdir())
        self.assertEqual(restantes, ["2099-05-01 Concert (2).pdf"])
        self.assertEqual(seconde.resultat["remplaces"], [premiere.resultat["chemin"]])
        # Une autre setlist a sa propre feuille, jamais effacée par celle-ci.
        autre = enregistrer_setlist({"titre": "Bal", "date": "2099-07-14", "elements": []}, par=self.camille, via="web")
        self.executer("feuille_setlist", {"setlist": str(autre.uuid)})
        self.executer("feuille_setlist", {"setlist": str(self.setlist.uuid)})
        restantes = sorted(p.name for p in (self.bibliotheque / "Exports" / "Feuilles").iterdir())
        self.assertEqual(restantes, ["2099-05-01 Concert.pdf", "2099-07-14 Bal.pdf"])

    def test_supprimer_export_refuse_ce_qui_n_est_pas_un_export(self):
        from bibliotheque import fichiers

        for chemin in ("Bibliothèque/Africa/Africa - Clarinette.pdf", "Originaux/2026-12/x.pdf", "Exports/x.pdf",
                       "Exports/Livrets/sous/x.pdf", "Exports/Livrets/x.txt", "Exports/Livrets/../../Originaux/x.pdf"):
            with self.subTest(chemin=chemin), self.assertRaises(fichiers.EcritureInterdite):
                fichiers.supprimer_export(chemin, empreinte="0" * 64)
        self.assertFalse(fichiers.supprimer_export("Exports/Livrets/absent.pdf", empreinte="0" * 64))

    def test_livret_d_une_oeuvre_et_export_annote(self):
        tache = self.executer("livret_setlist", {"oeuvre": str(self.oeuvre.uuid), "utilisateur": self.camille.pk})
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, tache.message)
        tache = self.executer("exporter_annote", {"partie": str(self.partie.uuid), "utilisateur": self.camille.pk})
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, tache.message)
        self.assertTrue(tache.resultat["chemin"].startswith("Exports/Annotés/Africa - "))
        self.assertIn("1 annotation", tache.resultat["resume"])
        self.assertTrue(gestionnaire_de("exporter_annote"))

    def test_setlist_supprimee_message_lisible(self):
        from bibliotheque import corbeille

        corbeille.mettre_a_la_corbeille(self.setlist, par=self.camille, via="web")
        tache = self.executer("livret_setlist", {"setlist": str(self.setlist.uuid), "utilisateur": self.camille.pk})
        self.assertIn("corbeille", tache.message)
        self.assertEqual(self.client.get(reverse("web:telecharger", args=[tache.pk])).status_code, 404)

    def test_telecharger_refuse_hors_exports(self):
        tache = Tache.objects.create(type="exporter_annote", etat=Tache.Etat.TERMINEE, resultat={"chemin": "Originaux/x.pdf"})
        self.assertEqual(self.client.get(reverse("web:telecharger", args=[tache.pk])).status_code, 404)

    def test_morceaux_de_setlist(self):
        morceaux = exports.morceaux_setlist(self.setlist, self.camille)
        self.assertEqual([m.numero for m in morceaux], [1, 2])
        self.assertEqual(len(morceaux[0].annotations[0]), 1)
        self.assertEqual(morceaux[1].special, "Pas de partie : Sans partie")
