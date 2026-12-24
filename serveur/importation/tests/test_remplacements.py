"""
« Nouvelle version d'une partie existante » (cahier des charges I8, architecture §5.2) : c'est une
option que la personne choisit, sur la page de vérification, pour une partie de l'œuvre existante
rattachée. Jamais un remplacement caché (œuvre détachée), jamais une partie d'une autre œuvre, jamais
un remplacement par « Valider les imports sûrs », jamais un autre arrangement rattaché tout seul.
Les réglages des pages de la nouvelle version (§4.1) : ceux du nouveau fichier, et de l'ancienne version
seulement ce qui vaut encore. La place d'une partie de plus dans la liste (§5.2).
"""
import io
import json

from django.test import TestCase
from django.urls import reverse

from bibliotheque.models import Historique, Oeuvre, Partie, Tache
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from exploitation import rangement
from web import remplacements

from importation import services
from importation.analyse import analyser
from importation.decoupage import proposer
from importation.models import Import
from importation.tests.outils_recette import exiger_tesseract
from importation.tests.test_analyse import pdf_d_image
from importation.tests.test_decoupage import CLARINETTE_1, analyse, page
from importation.tests.test_services_outils import (
    ImportsDEssai,
    analyse_ecrite,
    oeuvre_proposee,
    pdf_partie,
    proposition,
    segment_propose,
)

JSON = {"HTTP_ACCEPT": "application/json"}


class RemplacementCacheTests(ImportsDEssai, TestCase):
    """« Créer plutôt une nouvelle œuvre » après un rattachement : la partie P ne doit pas être remplacée."""

    def setUp(self):
        super().setUp()
        self.defile = creer_oeuvre("Défilé de printemps", compositeur="Jean Martin")
        self.p = creer_partie(self.defile, "Clarinette", transposition="sib", pupitre="1")

    def proposition_envoyee(self, existante, remplace):
        """Ce que la page envoie : œuvre détachée (existante=None) mais remplace resté dans le segment."""
        return proposition(
            oeuvres=[oeuvre_proposee("o1", titre="Marche (édition 2026)", compositeur="", existante=existante)],
            segments=[segment_propose(0, 1, remplace=remplace)],
        )

    def test_nouvelle_oeuvre_ne_remplace_aucune_partie(self):
        imp = self.import_a_verifier(pdf_partie(2, graine=31), "Marche 2026.pdf",
                                     proposition_=self.proposition_envoyee(None, str(self.p.uuid)))
        services.executer_validation(imp, par=None, via="web")
        imp.refresh_from_db()
        self.assertEqual(imp.etat, Import.Etat.VALIDE, imp.message)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.remplacee_par, "P n'est pas remplacée.")
        nouvelle_oeuvre = Oeuvre.objets_actifs.get(titre="Marche (édition 2026)")
        self.assertEqual(Partie.objets_actifs.filter(oeuvre=nouvelle_oeuvre).count(), 1, "La partie est dans la nouvelle œuvre.")
        self.assertEqual(list(Partie.objets_actifs.filter(oeuvre=self.defile)), [self.p])

    def test_partie_d_une_autre_oeuvre_refusee(self):
        autre = creer_partie(creer_oeuvre("Valse"), "Clarinette", transposition="sib", pupitre="1")
        imp = self.import_a_verifier(pdf_partie(2, graine=32), "Defile.pdf",
                                     proposition_=self.proposition_envoyee(str(self.defile.uuid), str(autre.uuid)))
        self.client.force_login(creer_compte())
        reponse = self.client.post(
            reverse("importation:enregistrer", args=[imp.uuid]),
            data=json.dumps({"proposition": imp.proposition}),
            content_type="application/json",
            **JSON,
        )
        self.assertEqual(reponse.status_code, 422)
        self.assertIn("n'appartient pas au morceau choisi", reponse.json()["message"])
        autre.refresh_from_db()
        self.assertIsNone(autre.remplacee_par)

    def test_nouvelle_version_choisie_dans_l_oeuvre_rattachee(self):
        imp = self.import_a_verifier(pdf_partie(2, graine=33), "Defile v2.pdf",
                                     proposition_=self.proposition_envoyee(str(self.defile.uuid), str(self.p.uuid)))
        services.executer_validation(imp, par=None, via="web")
        self.p.refresh_from_db()
        self.assertIsNotNone(self.p.remplacee_par, "Le choix explicite de la personne reste possible.")


class ValidationEnMasseTests(ImportsDEssai, TestCase):
    def test_un_remplacement_n_est_jamais_sur(self):
        oeuvre = creer_oeuvre("Défilé de printemps")
        ancienne = creer_partie(oeuvre, "Clarinette", transposition="sib", pupitre="1")
        sure = proposition(
            oeuvres=[oeuvre_proposee("o1", existante=str(oeuvre.uuid))],
            segments=[segment_propose(0, 1, confiance=1.0)],
        )
        imp = self.import_a_verifier(pdf_partie(2, graine=34), "Defile.pdf", proposition_=sure)
        self.assertTrue(services.est_sur(imp, 0.9))
        imp.proposition["segments"][0]["remplace"] = str(ancienne.uuid)
        imp.save(update_fields=["proposition"])
        self.assertFalse(services.est_sur(imp, 0.9), "Un remplacement se confirme à l'œil.")
        self.assertNotIn(imp, services.imports_surs(0.9))
        imp.proposition["segments"][0]["ecarte"] = True
        imp.proposition["segments"].append(segment_propose(1, 1, confiance=1.0))
        imp.proposition["segments"][0]["fin"] = 0
        self.assertTrue(services.est_sur(imp, 0.9), "Une partie écartée ne remplace rien.")


class AutreArrangementTests(TestCase):
    def setUp(self):
        self.africa = creer_oeuvre("Africa", compositeur="David Paich", arrangeur="Jean Martin")
        self.ancienne = creer_partie(self.africa, "Clarinette", transposition="sib", pupitre="1")

    def proposer_avec_arrangeur(self, arrangeur):
        return proposer(
            analyse(page(instrument=CLARINETTE_1, titre="Africa", compositeur="David Paich", arrangeur=arrangeur, debut=0.9)),
            "africa.pdf",
            oeuvres_connues=services.oeuvres_connues(),
        )

    def test_autre_arrangeur_pas_de_rattachement_automatique(self):
        resultat = self.proposer_avec_arrangeur("Paul Durand")
        oeuvre = resultat["oeuvres"][0]
        self.assertIsNone(oeuvre["existante"])
        self.assertEqual([c["uuid"] for c in oeuvre["candidats"]], [str(self.africa.uuid)], "Reste proposée comme candidat.")
        self.assertIsNone(resultat["segments"][0]["remplace"])

    def test_meme_arrangeur_ou_aucun_lu_rattache(self):
        for arrangeur in ("Jean Martin", "J. Martin", None):
            with self.subTest(arrangeur=arrangeur):
                resultat = self.proposer_avec_arrangeur(arrangeur)
                self.assertEqual(resultat["oeuvres"][0]["existante"], str(self.africa.uuid))
                self.assertEqual(resultat["segments"][0]["remplace"], str(self.ancienne.uuid))

    def test_arrangeur_lu_mais_inconnu_de_l_oeuvre(self):
        self.africa.arrangeur = ""
        self.africa.save()
        resultat = self.proposer_avec_arrangeur("Paul Durand")
        self.assertIsNone(resultat["oeuvres"][0]["existante"], "Peut-être un autre arrangement : la personne choisit.")


# ---------------------------------------------------------------------------
# Réglages des pages de la nouvelle version (§4.1)
# ---------------------------------------------------------------------------

A4, A4_COUCHE = (595, 842), (842, 595)
ROGNAGE, ROGNAGE_AUTO, ROGNAGE_NEUF = [0.2, 0.2, 0.8, 0.8], [0.1, 0.1, 0.9, 0.9], [0.05, 0.06, 0.95, 0.94]


def pdf_de_tailles(tailles, graine):
    """Un PDF d'une page par taille (largeur, hauteur[, /Rotate]) en points, telle qu'on la voit (reportlab écrit la MediaBox tournée)."""
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    page = canvas.Canvas(tampon, invariant=1)
    for numero, (largeur, hauteur, *rotate) in enumerate(tailles):
        page.setPageSize((largeur, hauteur))
        page.setPageRotation(rotate[0] if rotate else 0)
        page.drawString(60, 60, f"Essai {graine}, page {numero + 1}")
        page.showPage()
    page.save()
    return tampon.getvalue()


def scan_de_paroles(tournee=0):
    """Une page de texte, sans portée ni texte lisible dans le PDF, posée de travers sur la vitre du scanner."""
    import pypdfium2 as pdfium
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    toile = canvas.Canvas(tampon, pagesize=A4, invariant=1)
    toile.setFont("Helvetica", 14)
    for rang in range(30):
        toile.drawString(60, 780 - rang * 22, "La nuit tombe doucement sur la ville endormie, encore une fois.")
    toile.save()
    document = pdfium.PdfDocument(tampon.getvalue())
    image = document[0].render(scale=200 / 72, grayscale=True).to_pil().convert("L")
    document.close()
    return pdf_d_image(image.rotate(tournee, expand=True), 200)


def reglages(rotation=0, rognage=ROGNAGE, coupure=0.4):
    """Une page de l'ancienne version, réglée par une personne."""
    return {"rotation": rotation, "rognage": rognage, "rognage_auto": ROGNAGE_AUTO, "coupure": coupure, "coupure_auto": 0.6}


def lue(rotation=0, sure=0.95, coupure=0.53):
    """Ce que l'analyse mesure sur une page du nouveau fichier."""
    return {"rotation": rotation, "rotation_confiance": sure, "rognage": ROGNAGE_NEUF, "coupure": coupure}


class ReglagesDeLaNouvelleVersionTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")

    def ancienne(self, *pages, tailles=None, **champs):
        """Une partie rangée (son PDF est sur le disque) dont les pages portent ces réglages."""
        imp = self.import_a_verifier(pdf_de_tailles(tailles or [A4] * len(pages), "ancienne"), "Marche.pdf")
        services.valider(imp, None, par=self.camille, via="web")
        partie = Partie.objets_actifs.get()
        partie.pages = list(pages)
        for nom, valeur in champs.items():
            setattr(partie, nom, valeur)
        partie.save()
        return partie

    def remplacer(self, ancienne, *pages, tailles=None, segment=None):
        """La nouvelle version, rangée d'après ce que l'analyse a lu sur chaque page (lue())."""
        imp = self.import_a_verifier(
            pdf_de_tailles(tailles or [A4] * len(pages), "nouvelle"), "Marche v2.pdf",
            analyse=analyse_ecrite(len(pages), dict(enumerate(pages))),
            proposition_=proposition(
                oeuvres=[oeuvre_proposee("o1", existante=str(ancienne.oeuvre.uuid))],
                segments=[segment_propose(0, len(pages) - 1, remplace=str(ancienne.uuid), **(segment or {}))],
            ),
        )
        services.valider(imp, None, par=self.camille, via="web")
        ancienne.refresh_from_db()
        return ancienne.remplacee_par

    def test_un_fichier_couche_est_montre_a_l_endroit(self):
        """L'analyse a trouvé 90° : la nouvelle version ne reprend pas le 0° de l'ancienne, elle s'afficherait couchée."""
        ancienne = self.ancienne(reglages(), reglages(), ordre_lecture=[0, 1, 0])
        nouvelle = self.remplacer(ancienne, lue(90, coupure=None), lue(90, coupure=None), tailles=[A4_COUCHE] * 2)
        attendue = {"rotation": 90, "rognage": None, "rognage_auto": ROGNAGE_NEUF, "coupure": None, "coupure_auto": None}
        self.assertEqual(nouvelle.pages, [attendue, attendue])
        self.assertEqual(nouvelle.ordre_lecture, [0, 1, 0], "Même nombre de pages : l'ordre de lecture suit.")
        ligne = Historique.objects.get(action="remplacer")
        self.assertFalse(ligne.details["pages_recopiees"])
        self.assertEqual(ligne.details["pages_a_regler"], [0, 1])
        self.assertIn("Pages 1-2 : le rognage et la coupure réglés à la main sont à refaire", ligne.resume)
        self.assertEqual(ancienne.pages, [reglages(), reglages()], "L'ancienne version garde ses réglages.")

    def test_meme_mise_en_page_les_reglages_d_une_personne_suivent(self):
        """Ce qui est mesuré vient toujours du nouveau fichier ; ce qu'une personne a réglé suit."""
        nouvelle = self.remplacer(self.ancienne(reglages(), reglages(180)), lue(), lue(180), tailles=[A4, (597, 840)])
        self.assertEqual(
            nouvelle.pages,
            [
                {"rotation": 0, "rognage": ROGNAGE, "rognage_auto": ROGNAGE_NEUF, "coupure": 0.4, "coupure_auto": 0.53},
                {"rotation": 180, "rognage": ROGNAGE, "rognage_auto": ROGNAGE_NEUF, "coupure": 0.4, "coupure_auto": 0.47},
            ],
        )
        ligne = Historique.objects.get(action="remplacer")
        self.assertNotIn("pages_a_regler", ligne.details)
        self.assertNotIn("à refaire", ligne.resume)

    def test_rotation_douteuse_celle_de_l_ancienne_version_reste(self):
        """Sous 0,7, l'analyse hésite : la rotation déjà choisie vaut mieux. La coupure mesurée suit le sens gardé."""
        ancienne = self.ancienne(reglages(180), reglages(90), reglages(0))
        nouvelle = self.remplacer(ancienne, lue(0, 0.69), lue(0, 0.0), lue(180, 0.7))
        self.assertEqual([page["rotation"] for page in nouvelle.pages], [180, 90, 180])
        self.assertEqual([page["rognage"] for page in nouvelle.pages], [ROGNAGE, ROGNAGE, None])
        self.assertEqual([page["coupure"] for page in nouvelle.pages], [0.4, 0.4, None])
        self.assertEqual([page["rognage_auto"] for page in nouvelle.pages], [ROGNAGE_NEUF] * 3)
        self.assertEqual([page["coupure_auto"] for page in nouvelle.pages], [0.47, None, 0.47])
        self.assertEqual(Historique.objects.get(action="remplacer").details["rotations_gardees"], [0, 1])

    def test_analyse_sans_confiance_la_rotation_de_l_ancienne_reste(self):
        """Un import analysé il y a longtemps ne dit pas s'il est sûr."""
        nouvelle = self.remplacer(self.ancienne(reglages(180)), {**lue(0), "rotation_confiance": None})
        self.assertEqual(nouvelle.pages[0]["rotation"], 180)

    def test_rotation_douteuse_mais_feuille_couchee_le_quart_de_tour_compte(self):
        """
        Sans portée (paroles, grille), ou sens haut/bas indécis (clé de fa), l'analyse n'est jamais « sûre », mais le
        quart de tour, elle le voit : une page montrée debout ne se couche pas en changeant de version, ni l'inverse.
        """
        ancienne = self.ancienne(reglages(), reglages(180), reglages(90), reglages(), tailles=[A4, A4, A4_COUCHE, A4_COUCHE])
        nouvelle = self.remplacer(
            ancienne, lue(90, 0.6, None), lue(270, 0.4, None), lue(0, 0.6), lue(90, 0.6, None), tailles=[A4_COUCHE, A4_COUCHE, A4, A4]
        )
        self.assertEqual([page["rotation"] for page in nouvelle.pages], [90, 270, 0, 90])
        self.assertEqual([page["coupure_auto"] for page in nouvelle.pages], [None, None, 0.53, None])
        self.assertEqual([page["rognage"] for page in nouvelle.pages], [None] * 4)
        details = Historique.objects.get(action="remplacer").details
        self.assertNotIn("rotations_gardees", details)
        self.assertEqual(details["pages_a_regler"], [0, 1, 2, 3])

    def test_rotation_douteuse_et_feuille_dans_le_meme_sens_l_ancienne_reste(self):
        """Autre papier, mais toujours debout (ou toujours couché) : un quart de tour lu dans le doute ne compte pas."""
        ancienne = self.ancienne(reglages(), reglages(90), tailles=[A4, A4_COUCHE])
        nouvelle = self.remplacer(ancienne, lue(90, 0.6, None), lue(0, 0.6), tailles=[(612, 792), (792, 612)])
        self.assertEqual([page["rotation"] for page in nouvelle.pages], [0, 90])

    def test_autre_format_les_reglages_d_une_personne_ne_suivent_pas(self):
        """Page par page, à 2 % près, sur la page telle qu'on la voit : /Rotate compte, un quart de tour aussi."""
        ancienne = self.ancienne(*[reglages()] * 4)
        nouvelle = self.remplacer(ancienne, *[lue()] * 4, tailles=[(612, 792), (605, 850), A4_COUCHE, (*A4, 90)])
        self.assertEqual([page["rognage"] for page in nouvelle.pages], [None, ROGNAGE, None, ROGNAGE])
        self.assertEqual([page["coupure"] for page in nouvelle.pages], [None, 0.4, None, 0.4])
        self.assertEqual(Historique.objects.get(action="remplacer").details["pages_a_regler"], [0, 2])

    def test_ancien_pdf_introuvable(self):
        """Rien ne dit que la page a gardé son format : la validation se fait, sans les réglages d'une personne."""
        ancienne = self.ancienne(reglages(180))
        (self.bibliotheque / ancienne.fichier.chemin).unlink()
        nouvelle = self.remplacer(ancienne, lue(0, 0.2))
        self.assertEqual((nouvelle.pages[0]["rotation"], nouvelle.pages[0]["rognage"]), (180, None))

    def test_ancien_pdf_introuvable_et_quart_de_tour(self):
        """Impossible de savoir comment la page était montrée : le quart de tour vu sur le nouveau fichier compte."""
        ancienne = self.ancienne(reglages())
        (self.bibliotheque / ancienne.fichier.chemin).unlink()
        self.assertEqual(self.remplacer(ancienne, lue(90, 0.6, None), tailles=[A4_COUCHE]).pages[0]["rotation"], 90)

    def test_autre_nombre_de_pages(self):
        nouvelle = self.remplacer(self.ancienne(reglages(180), ordre_lecture=[0, 0]), lue(0, 0.2), lue())
        self.assertEqual([(page["rotation"], page["rognage"]) for page in nouvelle.pages], [(0, None)] * 2)
        self.assertIsNone(nouvelle.ordre_lecture)

    def test_remplacer_le_pdf_sur_le_site(self):
        """« Remplacer le PDF » (web.remplacements) passe par la même validation."""
        ancienne = self.ancienne(reglages(), reglages())
        imp = self.import_a_verifier(
            pdf_de_tailles([A4_COUCHE, A4], "site"), "clarinette corrigée.pdf",
            analyse=analyse_ecrite(2, {0: lue(90, coupure=None), 1: lue()}),
        )
        services.valider(imp, remplacements.proposition_remplacement(imp, ancienne), par=self.camille, via="web")
        ancienne.refresh_from_db()
        pages = ancienne.remplacee_par.pages
        self.assertEqual([(page["rotation"], page["rognage"]) for page in pages], [(90, None), (0, ROGNAGE)])
        self.assertEqual([page["rognage_auto"] for page in pages], [ROGNAGE_NEUF] * 2)

    def test_des_paroles_scannees_dans_un_autre_sens(self):
        """Avec la vraie analyse, qui n'est jamais sûre d'une page sans portée : la page reste debout, dans les deux sens."""
        exiger_tesseract(self)
        droite, couchee = scan_de_paroles(), scan_de_paroles(tournee=90)
        for avant, apres, attendue in ((droite, couchee, 90), (couchee, droite, 0)):
            with self.subTest(attendue=attendue):
                ancienne = self.valider_vraiment(avant)
                nouvelle = self.valider_vraiment(apres, ancienne)
                self.assertEqual(nouvelle.pages[0]["rotation"], attendue)

    def valider_vraiment(self, contenu, ancienne=None):
        """Range ce PDF, lu par la vraie analyse ; la nouvelle version de « ancienne » si elle est donnée."""
        imp = self.import_a_verifier(contenu, "Paroles.pdf", proposition_=proposition(
            oeuvres=[oeuvre_proposee("o1", existante=str(ancienne.oeuvre.uuid) if ancienne else None)],
            segments=[segment_propose(0, 0, type="paroles", remplace=str(ancienne.uuid) if ancienne else None)],
        ))  # fmt: skip
        imp.analyse = analyser(services.chemin_pdf_absolu(imp))
        imp.save()
        self.assertLess(imp.analyse["pages"][0]["rotation_confiance"], services.ROTATION_SURE)
        rangees = services.valider(imp, None, par=self.camille, via="web")["parties"]
        return Partie.objects.get(uuid=rangees[0])


# ---------------------------------------------------------------------------
# La place d'une partie de plus (§5.2)
# ---------------------------------------------------------------------------


class PlaceDesPartiesTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.oeuvre = creer_oeuvre("Marche des Volontaires", compositeur="Louis Ganne")

    def alto(self, pupitre, ordre, **champs):
        return creer_partie(self.oeuvre, "Saxophone alto", **{"transposition": "mib", "pupitre": pupitre, "ordre": ordre, **champs})

    def ajouter(self, *pupitres, **segment):
        champs = {"instrument": "Saxophone alto", "transposition": "mib", **segment}
        imp = self.import_a_verifier(
            pdf_partie(len(pupitres), graine=len(pupitres)), "Marche.pdf",
            proposition_=proposition(
                oeuvres=[oeuvre_proposee("o1", existante=str(self.oeuvre.uuid))],
                segments=[segment_propose(rang, rang, pupitre=pupitre, **champs) for rang, pupitre in enumerate(pupitres)],
            ),
        )
        services.valider(imp, None, par=None, via="web")
        imp.refresh_from_db()
        return [Partie.objects.get(uuid=identifiant) for identifiant in imp.parties]

    def liste(self):
        """(pupitre, ordre) des parties en service, comme sur la fiche."""
        return list(
            Partie.objets_actifs.filter(oeuvre=self.oeuvre, remplacee_par__isnull=True)
            .order_by("ordre", "id").values_list("pupitre", "ordre")
        )  # fmt: skip

    def test_entre_ses_voisines(self):
        creer_partie(self.oeuvre, "Clarinette", transposition="sib", pupitre="1", ordre=0)
        self.alto("2", 10)
        self.alto("3", 20)
        self.ajouter("1")
        self.assertEqual([pupitre for pupitre, _ordre in self.liste()], ["1", "1", "2", "3"])
        self.assertEqual(self.liste()[1], ("1", 5))
        self.assertEqual(self.liste()[2:], [("2", 10), ("3", 20)], "Les parties déjà là ne bougent pas.")

    def test_avant_la_premiere_de_la_liste(self):
        """Aucune voisine avant elle : juste devant, à un pas."""
        self.alto("2", 0)
        self.alto("3", 10)
        self.ajouter("1")
        self.assertEqual(self.liste(), [("1", -10), ("2", 0), ("3", 10)])

    def test_plusieurs_parties_arrivees_dans_le_desordre(self):
        self.ajouter("2", "3 & 4", "1", "2nd")
        self.assertEqual([pupitre for pupitre, _ordre in self.liste()], ["1", "2", "2nd", "3 & 4"])

    def test_pas_de_place_a_la_fin(self):
        self.alto("1", 0)
        self.alto("3", 1)
        self.ajouter("2")
        self.assertEqual(self.liste(), [("1", 0), ("3", 1), ("2", 11)])

    def test_sans_numero_ou_sans_suivante_a_la_fin(self):
        self.alto("solo", 0)
        self.alto("2", 10)
        for pupitre in ("", "solo", "2", "3"):
            with self.subTest(pupitre=pupitre):
                (partie,) = self.ajouter(pupitre)
                self.assertEqual(self.liste()[-1], (pupitre, partie.ordre))

    def test_seulement_les_parties_en_service_du_meme_instrument(self):
        suivante = self.alto("4", 60)
        self.alto("3", 10, remplacee_par=suivante)
        self.alto("3", 20, supprime=True)
        self.alto("3", 30, transposition="sib")
        creer_partie(self.oeuvre, "Clarinette", transposition="mib", pupitre="3", ordre=40)
        (partie,) = self.ajouter("2")
        self.assertEqual(partie.ordre, 50, "Juste avant l'alto 4, après la clarinette.")
        # Sans instrument (grille, conducteur), un numéro ne classe rien.
        creer_partie(self.oeuvre, None, type="grille", pupitre="2", ordre=70)
        (grille,) = self.ajouter("1", type="grille", instrument=None, transposition="")
        self.assertEqual(grille.ordre, 80)

    def test_un_fichier_partage_prend_le_nom_de_la_premiere_partie(self):
        """Le même PDF pour l'alto 2 puis l'alto 1 : il porte le nom de la première partie (§10.1), l'alto 1 désormais."""
        self.ajouter("2")
        self.assertFalse(Tache.objects.filter(type="renommer_fichiers").exists())
        (partie,) = self.ajouter("1")
        self.assertEqual(Partie.objets_actifs.filter(fichier=partie.fichier).count(), 2)
        (tache,) = Tache.objects.filter(type="renommer_fichiers")
        self.assertIn("ordre des parties", tache.parametres["raison"])
        self.assertIn("alto en Mib 2", partie.fichier.chemin)
        rangement.ranger_fichiers()
        partie.fichier.refresh_from_db()
        self.assertIn("alto en Mib 1", partie.fichier.chemin)

    def test_pas_de_rangement_pour_rien(self):
        """Un fichier à elle, ou un fichier partagé mais une place à la fin : aucun nom ne change."""
        self.alto("2", 0)
        self.ajouter("1")
        self.ajouter("3")
        self.assertEqual(Partie.objets_actifs.get(pupitre="1").fichier, Partie.objets_actifs.get(pupitre="3").fichier)
        self.assertFalse(Tache.objects.filter(type="renommer_fichiers").exists())

    def test_une_nouvelle_version_garde_la_place_de_l_ancienne(self):
        self.alto("2", 0)
        ancienne = self.alto("1", 10)
        self.ajouter("1", remplace=str(ancienne.uuid))
        self.assertEqual(self.liste(), [("2", 0), ("1", 10)])
