"""Miniatures fabriquées d'avance par le worker (architecture §10.1) : lesquelles, dans quel ordre, et ce qui l'interrompt."""
import io
import logging
import os
import time
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from bibliotheque import corbeille, fichiers, miniatures, taches
from bibliotheque.models import Fichier, Partie, Tache
from exploitation import execution, nettoyage

from .outils import DossiersTemporaires, creer_compte, creer_oeuvre, creer_partie, suivant

JOUR = 86400


def pdf(texte, nb_pages=2):
    flux = io.BytesIO()
    dessin = canvas.Canvas(flux, pagesize=A4)
    for numero in range(nb_pages):
        dessin.drawString(100, 700, f"{texte}, page {numero + 1}")
        dessin.showPage()
    dessin.save()
    return flux.getvalue()


class AvecDesParties(DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.oeuvre = creer_oeuvre()

    def partie(self, contenu=None, **champs):
        numero = suivant()
        chemin = fichiers.ecrire_nouveau(f"Bibliothèque/Essai/{numero}.pdf", contenu or pdf(f"Essai {numero}"))
        absolu = fichiers.chemin_absolu(chemin)
        fichier = Fichier.objects.create(
            sha256=fichiers.sha256_fichier(absolu), chemin=chemin, taille=absolu.stat().st_size, mtime=absolu.stat().st_mtime, nb_pages=2,
        )
        return creer_partie(self.oeuvre, fichier=fichier, **champs)

    def titre(self, partie, page=0, rotation=0):
        return miniatures.chemin_titre(partie.fichier.sha256, page, rotation)

    def dans_le_cache(self, motif="*.jpg"):
        return sorted(chemin.name for chemin in miniatures.dossier_cache().rglob(motif))

    def lancer(self):
        """La tâche, comme le worker : prise dans la file, exécutée, enregistrée."""
        if not taches.pretes().exists():
            taches.planifier("miniatures", priorite=miniatures.PRIORITE)
        return execution.executer(execution.prendre_prochaine())


class LesquellesTests(AvecDesParties):
    def test_la_premiere_page_montree_dans_son_sens(self):
        droite = self.partie()
        tournee = self.partie(pages=[{"rotation": 0}, {"rotation": 90}], ordre_lecture=[1, 0])
        tache = self.lancer()
        self.assertEqual((tache.etat, tache.resultat["faites"], tache.resultat["ratees"]), (Tache.Etat.TERMINEE, 2, 0))
        with Image.open(self.titre(droite)) as image:
            self.assertEqual(image.size, (560, 728))
        self.assertTrue(self.titre(tournee, page=1, rotation=90).exists())
        self.assertEqual(self.dans_le_cache(), ["0-titre.jpg", "1-titre-r90.jpg"])
        self.assertEqual(self.dans_le_cache(".*"), [])  # ni fichier temporaire, ni essai compté
        with mock.patch.object(miniatures, "_rendre") as rendre:
            self.assertEqual(self.lancer().resultat["faites"], 0)
        rendre.assert_not_called()

    def test_rien_pour_une_partie_jetee_remplacee_ou_dont_le_pdf_manque(self):
        jetee, ancienne, manquante, actuelle = (self.partie() for _ in range(4))
        corbeille.mettre_a_la_corbeille(jetee, par=creer_compte(), via="web")
        ancienne.remplacee_par = actuelle
        ancienne.save()
        Fichier.objects.filter(pk=manquante.fichier_id).update(etat=Fichier.Etat.MANQUANT)
        self.lancer()
        self.assertEqual(self.dans_le_cache(), ["0-titre.jpg"])
        self.assertTrue(self.titre(actuelle).exists())

    def test_les_dernieres_parties_changees_d_abord(self):
        premiere, seconde = self.partie(), self.partie()
        self.assertEqual([chemin for chemin, _ in miniatures._manquantes()], [self.titre(seconde), self.titre(premiere)])
        premiere.save()
        self.assertEqual(miniatures._manquantes()[0][0], self.titre(premiere))

    def test_deux_parties_sur_le_meme_pdf_n_en_font_qu_une(self):
        partie = self.partie()
        creer_partie(self.oeuvre, fichier=partie.fichier)
        self.assertEqual(len(miniatures._manquantes()), 1)


class EssaisRatesTests(AvecDesParties):
    def test_un_pdf_illisible_n_arrete_rien_et_n_est_pas_retente_sans_fin(self):
        bonne = self.partie()
        mauvaise = self.partie(b"%PDF-1.4 rien d'autre")  # la plus récente : essayée la première
        tache = self.lancer()
        self.assertEqual((tache.etat, tache.resultat["faites"], tache.resultat["ratees"]), (Tache.Etat.TERMINEE, 1, 1))
        self.assertTrue(self.titre(bonne).exists())
        # Un second essai, après toutes les autres ; puis plus rien.
        autre = self.partie()
        mauvaise.save()
        self.assertEqual([c for c, _ in miniatures._manquantes()], [self.titre(autre), self.titre(mauvaise)])
        self.assertEqual(self.lancer().resultat["ratees"], 1)
        self.assertEqual(miniatures._manquantes(), [])
        self.assertEqual(self.lancer().resultat, {"faites": 0, "ratees": 0, "resume": "0 miniature(s) faite(s) d'avance."})
        # Le nettoyage oublie les essais après 30 jours.
        nettoyage._nettoyer_dossier(self.donnees / "cache", nettoyage.AGE_MAX_CACHE, time.time() + 31 * JOUR)
        self.assertIn(self.titre(mauvaise), [c for c, _ in miniatures._manquantes()])

    def test_un_pdf_qui_fait_tomber_le_worker_est_compte_avant(self):
        partie = self.partie()
        with mock.patch.object(miniatures, "_rendre", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.lancer()  # comme un processus tué : aucun « except » ne tourne
        temoin = miniatures._temoin(self.titre(partie))
        self.assertEqual(temoin.stat().st_size, 1)
        temoin.write_bytes(b"..")
        self.assertEqual(miniatures._manquantes(), [])

    def test_un_pdf_absent_n_est_pas_un_essai(self):
        partie = self.partie()
        chemin = fichiers.chemin_absolu(partie.fichier.chemin)
        chemin.rename(chemin.with_suffix(".ailleurs"))
        self.assertEqual(self.lancer().resultat["ratees"], 1)
        self.assertEqual(self.dans_le_cache(".*"), [])
        chemin.with_suffix(".ailleurs").rename(chemin)
        self.assertEqual(self.lancer().resultat["faites"], 1)

    def test_un_disque_plein_fait_echouer_la_tache_sans_accuser_le_pdf(self):
        self.partie()
        with mock.patch.object(miniatures.tempfile, "mkstemp", side_effect=OSError(28, "No space left on device")):
            tache = self.lancer()
        self.assertEqual((tache.etat, tache.tentatives), (Tache.Etat.ATTENTE, 1))
        self.assertEqual(self.dans_le_cache(".*"), [])


class RendreLaMainTests(AvecDesParties):
    def setUp(self):
        super().setUp()
        for _ in range(3):
            self.partie()

    def test_une_tache_plus_urgente_passe_avant_la_suite(self):
        faire = miniatures._essayer

        def essayer(*arguments):  # un import arrive pendant la première image
            if not Tache.objects.filter(type="analyser_import").exists():
                taches.planifier("analyser_import")
            return faire(*arguments)

        with mock.patch.object(miniatures, "_essayer", essayer):
            tache = self.lancer()
        self.assertEqual((tache.etat, tache.fin, tache.resultat["faites"]), (Tache.Etat.ATTENTE, None, 1))
        self.assertNotIn("a_suivre", tache.resultat)
        self.assertEqual(tache.message, "1 miniature(s) faite(s), encore 2.")
        suivante = execution.prendre_prochaine()
        self.assertEqual(suivante.type, "analyser_import")
        suivante.delete()
        # La même tâche reprend où elle en était.
        tache = self.lancer()
        self.assertEqual((tache.etat, tache.resultat["faites"], Tache.objects.count()), (Tache.Etat.TERMINEE, 3, 1))

    def test_une_tache_remise_a_plus_tard_ne_la_retient_pas(self):
        plus_tard = taches.planifier("analyser_import")
        plus_tard.pas_avant = timezone.now() + timedelta(minutes=10)
        plus_tard.save()
        taches.planifier("miniatures", priorite=miniatures.PRIORITE)
        self.assertEqual(self.lancer().resultat["faites"], 3)

    def test_par_petits_lots(self):
        with mock.patch.object(miniatures, "DUREE_LOT", -1):
            tache = self.lancer()
        self.assertEqual((tache.etat, tache.resultat["faites"]), (Tache.Etat.ATTENTE, 0))

    def test_l_arret_du_worker(self):
        with taches.points_de_controle(lambda: True):
            tache = self.lancer()
        self.assertEqual((tache.etat, tache.tentatives, tache.resultat["faites"]), (Tache.Etat.ATTENTE, 0, 0))


class CacheTests(AvecDesParties):
    def test_celles_qui_servent_ne_sont_jamais_effacees(self):
        partie = self.partie()
        self.lancer()
        utile, perimee = self.titre(partie), self.titre(partie, rotation=180)
        perimee.write_bytes(utile.read_bytes())  # la page a été remise à l'endroit
        for chemin in (utile, perimee):
            os.utime(chemin, (time.time() - 20 * JOUR,) * 2)
        self.lancer()
        nettoyage._nettoyer_dossier(self.donnees / "cache", nettoyage.AGE_MAX_CACHE, time.time() + 11 * JOUR)
        self.assertEqual((utile.exists(), perimee.exists()), (True, False))

    def test_une_image_vide_est_refaite(self):
        partie = self.partie()
        self.titre(partie).parent.mkdir(parents=True)
        self.titre(partie).touch()  # coupure de courant juste après l'écriture
        self.lancer()
        self.assertGreater(self.titre(partie).stat().st_size, 0)

    def test_l_app_fabrique_la_meme_au_meme_moment(self):
        partie = self.partie()
        rendre, lues = miniatures.rendre_titre, []

        def rendre_pendant_que_l_app_finit(*arguments):
            image = rendre(*arguments)
            with mock.patch.object(miniatures, "rendre_titre", rendre):
                lues.append(miniatures.miniature_titre(partie.fichier.sha256, 0).read_bytes())
            return image

        with mock.patch.object(miniatures, "rendre_titre", rendre_pendant_que_l_app_finit):
            self.assertEqual(self.lancer().resultat["ratees"], 0)
        self.assertEqual(self.titre(partie).read_bytes(), lues[0])
        self.assertEqual(self.dans_le_cache(".*"), [])


class QuandTests(AvecDesParties):
    def test_au_demarrage_puis_seulement_s_il_manque_une_image(self):
        self.assertEqual(miniatures.planifier_manquantes(), (0, None))  # bibliothèque vide
        partie = self.partie(pages=[{"rotation": 0}, {"rotation": 0}])
        vue, tache = miniatures.planifier_manquantes()
        self.assertEqual((vue, tache.type, tache.priorite), (partie.revision, "miniatures", miniatures.PRIORITE))
        self.assertEqual(miniatures.planifier_manquantes(), (vue, None))  # une seule en attente
        self.lancer()
        self.assertEqual(miniatures.planifier_manquantes(vue), (vue, None))

        partie.libelle = "Trompette solo"
        partie.save()
        vue, tache = miniatures.planifier_manquantes(vue)
        self.assertEqual((vue, tache), (partie.revision, None))  # la même page qu'avant

        for changement in ({"pages": [{"rotation": 90}, {"rotation": 0}]}, {"ordre_lecture": [1, 0]}):
            with self.subTest(changement):
                partie = Partie.objects.get(pk=partie.pk)
                for champ, valeur in changement.items():
                    setattr(partie, champ, valeur)
                partie.save()
                vue, tache = miniatures.planifier_manquantes(vue)
                self.assertIsNotNone(tache)
                self.assertEqual(self.lancer().resultat["faites"], 1)
