"""Couper une feuille double (architecture §5.6.8) : où couper, quelles moitiés montrer, quel PDF fabriquer."""
import hashlib
import io
import tempfile
import uuid
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from bibliotheque import fichiers, geometrie, parties
from bibliotheque.models import Annotation, Historique, Partie, Tache
from bibliotheque.tests.outils import creer_compte
from exploitation import execution
from importation import decoupe, pages_doubles, services, views

from .outils_pages_doubles import A3_PAYSAGE, numeros_montres, pdf_feuilles, poser, scanner, tailles_montrees
from .test_services_outils import ImportsDEssai, analyse_ecrite, proposition, segment_propose


class DecoupeTests(SimpleTestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)

    def ecrire(self, contenu):
        chemin = Path(self.dossier.name) / f"{hashlib.sha256(contenu).hexdigest()[:12]}.pdf"
        chemin.write_bytes(contenu)
        return chemin

    def couper(self, contenu, rotations=None, **options):
        """({index: Feuille}, PDF fabriqué)."""
        chemin = self.ecrire(contenu)
        nb_pages = len(numeros_montres(contenu))
        feuilles = decoupe.etudier(chemin, 0, nb_pages - 1, rotations=rotations or {}, **options)
        return feuilles, services.extraire_pages(chemin, 0, nb_pages - 1, feuilles=feuilles)

    # -- où couper --------------------------------------------------------------------------

    def test_deux_pages_dans_l_ordre(self):
        feuilles, contenu = self.couper(pdf_feuilles([(1, 2), (3, 4)]))
        self.assertEqual(numeros_montres(contenu), [[1], [2], [3], [4]])
        self.assertAlmostEqual(feuilles[0].milieu, 0.5, delta=0.02)
        # Deux A3 en paysage deviennent quatre A4 en portrait.
        for largeur, hauteur in tailles_montrees(contenu):
            self.assertAlmostEqual(largeur, A3_PAYSAGE[0] / 2, delta=12)
            self.assertAlmostEqual(hauteur, A3_PAYSAGE[1], delta=1)

    def test_la_coupe_suit_la_pliure(self):
        """Une feuille posée de travers sur la vitre : la pliure n'est pas au milieu."""
        for milieu in (0.46, 0.54):
            feuilles, contenu = self.couper(pdf_feuilles([(1, 2)], milieu=milieu, scan=False))
            self.assertAlmostEqual(feuilles[0].milieu, milieu, delta=0.005)
            self.assertEqual(numeros_montres(contenu), [[1], [2]])

    def test_sans_bande_blanche_la_feuille_reste_entiere(self):
        """Une image (ou une ombre du scan) couvre tout le milieu : dans le doute, rien n'est coupé."""
        binaire = np.zeros((1000, 1400), dtype=bool)
        binaire[:, 540:860] = np.random.default_rng(1).random((1000, 320)) > 0.9
        self.assertIsNone(decoupe.chercher_milieu(binaire))

    def test_la_musique_qui_traverse_n_est_pas_coupee(self):
        feuilles, contenu = self.couper(pdf_feuilles(["traverse"]))
        self.assertEqual(feuilles, {})
        self.assertEqual(numeros_montres(contenu), [[1]])

    def test_une_seule_page_scannee_de_travers_n_est_pas_coupee(self):
        """Un conducteur A3 posé un peu de travers sur la vitre : ses portées penchées traversent toujours."""
        feuilles = ["conducteur", "traverse", ("conducteur", 1, 0.3)]
        for angle in (0.4, -0.7, 1, 2, 4):
            self.assertEqual(self.couper(scanner(pdf_feuilles(feuilles), angle))[0], {}, angle)

    def test_une_feuille_double_scannee_de_travers_est_coupee(self):
        """Jusqu'à ne plus avoir de bande blanche d'aplomb (à 5°, elle ne se voit qu'une fois l'image redressée)."""
        contenu = pdf_feuilles([(1, 2)], scan=False)
        for angle in (0.4, -1, 2, 5):
            feuilles, _coupe = self.couper(scanner(contenu, angle))
            self.assertEqual(len(feuilles[0].moities), 2)
            self.assertAlmostEqual(feuilles[0].milieu, 0.5, delta=0.012, msg=angle)

    def test_une_page_en_portrait_reste_entiere(self):
        feuilles, contenu = self.couper(pdf_feuilles([7, (1, 2)]), doubles=[1])
        self.assertEqual(sorted(feuilles), [1])
        self.assertEqual(numeros_montres(contenu), [[7], [1], [2]])

    def test_seulement_le_format_des_feuilles_reconnues(self):
        """Un petit carnet de défilé en paysage n'est pas une feuille double."""
        petit = pdf_feuilles([(1, 2)], taille=(595, 420))
        self.assertEqual(self.couper(petit, formats=[A3_PAYSAGE])[0], {})
        self.assertEqual(sorted(self.couper(petit, formats=[(425, 600)])[0]), [0])
        # Sans rien de reconnu, la personne l'a demandé : toutes les pages en paysage.
        self.assertEqual(sorted(self.couper(petit)[0]), [0])

    # -- moitié blanche ------------------------------------------------------------------------

    def test_une_moitie_blanche_n_est_pas_montree(self):
        feuilles, contenu = self.couper(pdf_feuilles([(None, 1), (2, 3), (4, None)]))
        self.assertEqual(numeros_montres(contenu), [[1], [2], [3], [4]])
        self.assertEqual([len(feuilles[i].moities) for i in range(3)], [1, 2, 1])
        self.assertEqual([feuilles[i].blanches for i in range(3)], [1, 0, 1])
        # Une moitié blanche ne tire pas la coupe au centre de tout ce blanc.
        self.assertAlmostEqual(feuilles[0].milieu, 0.5, delta=0.03)

    def test_une_moitie_qui_ne_porte_qu_un_mot_est_gardee(self):
        """« TACET », « Fine », « V.S. » : la page dit quelque chose au musicien."""
        for mot in ("TACET", "Fine", "V.S.", "4. Finale : tacet"):
            feuilles, _coupe = self.couper(pdf_feuilles([(3, mot), (mot, None)]))
            self.assertEqual([len(feuilles[i].moities) for i in (0, 1)], [2, 1], mot)
            self.assertEqual(feuilles[1].moities[0].boite[0], 0.0)

    def test_moitie_blanche(self):
        """Le bruit des vrais scans (traces au pied) n'est pas de la musique ; une ligne dans la page, si."""
        blanche = np.zeros((1754, 1240), dtype=bool)
        blanche[1710:1740, 1170:1238] = True
        blanche[1725:1727, :] = True
        self.assertTrue(decoupe.est_vide(blanche))
        for rang, (y0, y1) in enumerate([(45, 58), (1680, 1682), (877, 879)]):  # en tête, au pied, au milieu
            ecrite = blanche.copy()
            ecrite[y0:y1, 200:600] = True
            self.assertFalse(decoupe.est_vide(ecrite), rang)

    def test_une_moitie_blanche_annotee_est_gardee(self):
        contenu = pdf_feuilles([(None, 1)])
        self.assertEqual(len(self.couper(contenu, garder={0: [(0.2, 0.5)]})[0][0].moities), 2)
        self.assertEqual(len(self.couper(contenu, garder={0: [(0.8, 0.5)]})[0][0].moities), 1)

    def test_une_feuille_toute_blanche_reste_entiere(self):
        self.assertEqual(self.couper(pdf_feuilles([(None, None)], scan=False))[0], {})

    # -- repères ---------------------------------------------------------------------------------

    def test_toutes_les_orientations(self):
        """/Rotate du PDF, rotation d'affichage choisie, CropBox décalée : même résultat, à l'endroit."""
        attendu = [[1], [2], [3]]
        for tournee in (0, 90, 180, 270):
            contenu = pdf_feuilles([(1, 2), (3, None)], tournee=tournee)
            with self.subTest("rotate", tournee=tournee):
                feuilles, coupe = self.couper(poser(contenu, rotate=tournee))
                self.assertEqual(numeros_montres(coupe), attendu)
                self.assertTrue(all(hauteur > largeur for largeur, hauteur in tailles_montrees(coupe)))
            with self.subTest("rotation d'affichage", tournee=tournee):
                feuilles, coupe = self.couper(contenu, rotations={0: tournee, 1: tournee})
                self.assertEqual(numeros_montres(coupe), attendu)
                self.assertEqual({f.rotation for f in feuilles.values()}, {tournee})
        contenu = pdf_feuilles([(1, 2)], tournee=90)
        with self.subTest("/Rotate 180 et affichage 270"):
            self.assertEqual(numeros_montres(self.couper(poser(contenu, rotate=180), {0: 270})[1]), [[1], [2]])

    def test_une_cropbox_deja_la(self):
        largeur, hauteur = A3_PAYSAGE
        contenu = poser(pdf_feuilles([(1, 2)]), cropbox=[20, 15, largeur - 5, hauteur - 10])
        feuilles, coupe = self.couper(contenu)
        self.assertEqual(numeros_montres(coupe), [[1], [2]])
        from pypdf import PdfReader

        gauche, droite = ([float(v) for v in page.cropbox] for page in PdfReader(io.BytesIO(coupe)).pages)
        self.assertEqual((gauche[0], gauche[1], gauche[3]), (20, 15, round(hauteur - 10, 3)))
        self.assertAlmostEqual(gauche[2], droite[0], places=2)
        self.assertAlmostEqual(droite[2], largeur - 5, places=2)

    def test_une_feuille_mise_a_l_envers_par_l_analyse_est_relue(self):
        contenu = pdf_feuilles([(1, 2)])
        self.assertEqual(numeros_montres(self.couper(contenu, {0: 180})[1]), [[2], [1]])
        lus = []
        feuilles, coupe = self.couper(contenu, {0: 180}, relire=lambda index: lus.append(index) or 0)
        self.assertEqual(lus, [0])
        self.assertEqual((feuilles[0].rotation, numeros_montres(coupe)), (0, [[1], [2]]))

    # -- réglages et PDF --------------------------------------------------------------------------

    def test_pages_de_la_version_coupee(self):
        contenu = pdf_feuilles([7, (1, 2)])
        feuilles, _coupe = self.couper(contenu, doubles=[1])
        ordinaire = {"rotation": 0, "rognage": None, "rognage_auto": [0.1, 0.1, 0.9, 0.9], "coupure": None, "coupure_auto": 0.4}
        pages = decoupe.pages_coupees([ordinaire, dict(ordinaire)], feuilles)
        self.assertEqual(pages[0], {**ordinaire, "decoupe": {"page": 0, "boite": [0.0, 0.0, 1.0, 1.0]}})
        milieu = feuilles[1].milieu
        self.assertEqual([p["decoupe"] for p in pages[1:]], [
            {"page": 1, "boite": [0.0, 0.0, milieu, 1.0]}, {"page": 1, "boite": [milieu, 0.0, 1.0, 1.0]},
        ])  # fmt: skip
        for page in pages[1:]:
            # Recalculés sur la page elle-même : l'encre commence à 30 points du bord, sur 595.
            self.assertAlmostEqual(page["rognage_auto"][0], 30 / 595 - 0.02, delta=0.02)
            self.assertTrue(0.4 < page["coupure_auto"] < 0.6)
        self.assertEqual(decoupe.pages_coupees([ordinaire], {}, debut=3)[0]["decoupe"]["page"], 0)

    def test_sans_perte_sans_doubler_et_toujours_pareil(self):
        """La feuille entière reste dans le fichier, une seule fois ; deux essais donnent les mêmes octets."""
        from pypdf import PdfReader

        original = pdf_feuilles([(1, 2), (3, 4)])
        chemin = self.ecrire(original)
        feuilles = decoupe.etudier(chemin, 0, 1, rotations={})
        entier = services.extraire_pages(chemin, 0, 1)
        coupe = services.extraire_pages(chemin, 0, 1, feuilles=feuilles)
        self.assertEqual(coupe, services.extraire_pages(chemin, 0, 1, feuilles=feuilles))
        self.assertLess(len(coupe), len(entier) + 1500)
        self.assertEqual(chemin.read_bytes(), original)
        pages, sources = PdfReader(io.BytesIO(coupe)).pages, PdfReader(io.BytesIO(original)).pages
        for index, source in ((0, 0), (1, 0), (2, 1), (3, 1)):
            self.assertEqual(pages[index].get_contents().get_data(), sources[source].get_contents().get_data())
            self.assertEqual([float(v) for v in pages[index].mediabox], [float(v) for v in sources[source].mediabox])
        # Contenu partagé par les deux copies.
        self.assertEqual(pages[0].raw_get("/Contents").idnum, pages[1].raw_get("/Contents").idnum)

    def test_boite_en_points_suit_la_geometrie_commune(self):
        for rotate in (0, 90, 180, 270):
            visible = (10.0, 20.0, 400.0, 620.0)
            boite = decoupe.boite_en_points([0.25, 0.0, 0.75, 0.5], visible, rotate)
            coins = [geometrie.pdf_vers_repere(p, visible, rotate) for p in ((boite[0], boite[1]), (boite[2], boite[3]))]
            u, v = zip(*coins, strict=True)
            for lu, voulu in zip((min(u), min(v), max(u), max(v)), (0.25, 0.0, 0.75, 0.5), strict=True):
                self.assertAlmostEqual(lu, voulu, places=4)


class ImportAvecPagesDoublesTests(ImportsDEssai, TestCase):
    """« couper » dans la proposition (§5.2), puis la validation."""

    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def import_double(self, feuilles=((1, 2), (3, 4)), *, doubles=(0, 1), segments=None, **champs):
        contenu = pdf_feuilles(list(feuilles))
        analyse = analyse_ecrite(len(feuilles), {index: {"page_double": True} for index in doubles})
        segments = segments or [segment_propose(0, len(feuilles) - 1)]
        return self.import_a_verifier(contenu, "doubles.pdf", analyse=analyse, proposition_=proposition(segments=segments), **champs)

    def rangees(self, imp):
        services.valider(imp, None, par=self.camille, via="web")
        imp.refresh_from_db()
        return [Partie.objects.select_related("fichier").get(uuid=u) for u in imp.parties]

    def montre(self, partie):
        return numeros_montres(fichiers.chemin_absolu(partie.fichier.chemin).read_bytes())

    def test_par_defaut_les_pages_doubles_sont_coupees(self):
        """Une proposition d'avant cette version n'a pas la clé : elle suit l'analyse."""
        imp = self.import_double()
        self.assertNotIn("couper", imp.proposition["segments"][0])
        original = fichiers.chemin_absolu(imp.originaux[0]["chemin"])
        avant = original.read_bytes()
        (partie,) = self.rangees(imp)
        self.assertEqual(self.montre(partie), [[1], [2], [3], [4]])
        self.assertEqual((partie.fichier.nb_pages, len(partie.pages)), (4, 4))
        self.assertEqual([p["decoupe"]["page"] for p in partie.pages], [0, 0, 1, 1])
        self.assertEqual(original.read_bytes(), avant)

    def test_la_personne_peut_refuser(self):
        imp = self.import_double(segments=[segment_propose(0, 1, couper=False)])
        (partie,) = self.rangees(imp)
        self.assertEqual(self.montre(partie), [[1, 2], [3, 4]])
        self.assertNotIn("decoupe", partie.pages[0])

    def test_la_page_de_verification_connait_les_feuilles_en_paysage(self):
        """Même sans page double reconnue (la page 1 est à droite d'un blanc) : la case est proposée, décochée."""
        imp = self.import_double(((None, 1), 7), doubles=())
        pages = views.donnees_verification(imp, self.camille)["pages"]
        self.assertEqual([(page["double"], page["paysage"]) for page in pages], [(False, True), (False, False)])
        # Dans le sens de la lecture : un scan posé de côté, que l'analyse a remis droit.
        imp.analyse["pages"][0]["rotation"] = imp.analyse["pages"][1]["rotation"] = 90
        self.assertEqual([page["paysage"] for page in views.donnees_verification(imp, self.camille)["pages"]], [False, True])
        fichiers.chemin_absolu(imp.chemin_pdf).unlink()  # PDF absent : la page s'ouvre quand même
        pages_doubles._tailles.cache_clear()
        self.assertEqual([page["paysage"] for page in views.donnees_verification(imp, self.camille)["pages"]], [False, False])

    def test_ou_le_demander_quand_l_analyse_n_a_rien_vu(self):
        self.assertEqual(self.montre(self.rangees(self.import_double(doubles=()))[0]), [[1, 2], [3, 4]])
        imp = self.import_double(((5, 6), (7, 8)), doubles=(), segments=[segment_propose(0, 1, couper=True)])
        self.assertEqual(self.montre(self.rangees(imp)[0]), [[5], [6], [7], [8]])

    def test_chaque_partie_du_meme_pdf_compte_ses_feuilles(self):
        """« decoupe.page » est l'index dans la partie, pas dans le classeur ; la page A4 reste entière."""
        imp = self.import_double(
            (9, (None, 1), (2, 3)), doubles=(2,),
            segments=[segment_propose(0, 0, pupitre="1"), segment_propose(1, 2, pupitre="2")],
        )  # fmt: skip
        premiere, seconde = self.rangees(imp)
        self.assertEqual((self.montre(premiere), self.montre(seconde)), ([[9]], [[1], [2], [3]]))
        self.assertNotIn("decoupe", premiere.pages[0])
        self.assertEqual([p["decoupe"]["page"] for p in seconde.pages], [0, 1, 1])

    def test_couper_dans_la_proposition(self):
        for envoye, garde in ((True, True), (False, False), (None, None), ("oui", None)):
            propre = services.verifier_proposition(proposition(segments=[segment_propose(0, 1, couper=envoye)]), 2)
            self.assertIs(propre["segments"][0]["couper"], garde)
        imp = self.import_double()
        propre = services.verifier_proposition(imp.proposition, imp.nb_pages)
        self.assertIsNone(propre["segments"][0]["couper"])
        self.assertTrue(services.faut_couper(imp.analyse, propre["segments"][0]))
        self.assertFalse(services.faut_couper(analyse_ecrite(2), propre["segments"][0]))
        choisi = [segment_propose(0, 1, couper=False)]
        self.assertIs(services.completer_proposition(imp, proposition(segments=choisi), imp.analyse)["segments"][0]["couper"], False)

    def test_une_page_tacet_est_rangee(self):
        """À l'import, il n'existe pas de version entière pour s'apercevoir qu'une page manque."""
        imp = self.import_double(((1, 2), (3, "TACET"), (4, None)), doubles=(0, 1))
        (partie,) = self.rangees(imp)
        self.assertEqual(self.montre(partie), [[1], [2], [3], [], [4]])
        # Ce qui n'est pas gardé est dit, dans l'historique et sur la page de l'import.
        phrase = "Une moitié de feuille était blanche : elle n'a pas été gardée."
        self.assertEqual(imp.message, phrase)
        self.assertTrue(Historique.objects.get(action="valider_import", objet_uuid=imp.uuid).resume.endswith(f"1 œuvre. {phrase}"))
        self.client.force_login(self.camille)
        for adresse in (reverse("importation:verifier", args=[imp.uuid]), reverse("importation:liste")):
            self.assertContains(self.client.get(adresse), "Une moitié de feuille était blanche")

    def test_nouvelle_version_coupee_d_une_partie_entiere(self):
        """Même document déposé de nouveau, coupé cette fois : ordre, réglages et annotations suivent, sans clic."""
        (entiere,) = self.rangees(self.import_double(segments=[segment_propose(0, 1, couper=False)]))
        annotation = Annotation(utilisateur=self.camille, partie=entiere, page=1, type="trait",
                                donnees={"points": [[0.75, 0.5, 1.0], [0.8, 0.5, 1.0]], "epaisseur": 0.003})  # fmt: skip
        annotation.save()
        entiere.ordre_lecture = [0, 1, 0]
        entiere.save()
        imp = self.import_double(segments=[segment_propose(0, 1, remplace=str(entiere.uuid))])
        imp.proposition["oeuvres"][0]["existante"] = str(entiere.oeuvre.uuid)
        imp.save()
        (coupee,) = self.rangees(imp)
        self.assertEqual(self.montre(coupee), [[1], [2], [3], [4]])
        self.assertNotEqual(coupee.fichier.import_origine_id, entiere.fichier.import_origine_id)
        self.assertEqual(coupee.ordre_lecture, [0, 1, 2, 3, 0, 1])
        tache = Tache.objects.get(type="couper_pages_doubles")
        with self.assertLogs("exploitation.execution"):
            execution.executer(tache)
        self.assertIn("1 annotation recopiée sur les pages coupées", tache.message)
        copie = Annotation.objets_actifs.get(partie=coupee)
        self.assertEqual(copie.page, 3)
        self.assertAlmostEqual(copie.donnees["points"][0][0], 0.5, delta=0.03)
        self.assertEqual(parties.annotations_a_reprendre(coupee, self.camille), [])

    def test_nouvelle_version_coupee_d_un_autre_document(self):
        """D'autres feuilles : rien n'est transposé, la fiche propose la reprise comme pour toute nouvelle version."""
        (entiere,) = self.rangees(self.import_double(segments=[segment_propose(0, 1, couper=False)]))
        Annotation(utilisateur=self.camille, partie=entiere, page=1, type="texte", donnees={"x": 0.5, "y": 0.5, "texte": "rit."}).save()
        imp = self.import_double(((1, 2), (3, 4), (5, 6)), segments=[segment_propose(0, 2, remplace=str(entiere.uuid))])
        imp.proposition["oeuvres"][0]["existante"] = str(entiere.oeuvre.uuid)
        imp.save()
        (coupee,) = self.rangees(imp)
        self.assertEqual(len(self.montre(coupee)), 6)
        self.assertFalse(Tache.objects.filter(type="couper_pages_doubles").exists())
        self.assertEqual(len(parties.annotations_a_reprendre(coupee, self.camille)), 1)

    def test_une_partition_recue_sur_une_tablette_est_coupee_en_seconde_version(self):
        """Ses annotations sont sur la feuille entière : la partie de la tablette d'abord, la découpe ensuite."""
        identifiant = uuid.uuid4()
        imp = self.import_double(uuid_partie=identifiant)
        (partie,) = self.rangees(imp)
        self.assertEqual((partie.uuid, self.montre(partie)), (identifiant, [[1, 2], [3, 4]]))
        tache = Tache.objects.get(type="couper_pages_doubles")
        execution.executer(tache)
        self.assertEqual(tache.etat, Tache.Etat.TERMINEE, tache.message)
        partie.refresh_from_db()
        self.assertEqual(self.montre(partie.remplacee_par), [[1], [2], [3], [4]])
