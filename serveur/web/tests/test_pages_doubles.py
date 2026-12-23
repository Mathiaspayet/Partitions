"""« Couper les pages doubles en deux » sur la fiche d'une œuvre (architecture §5.6.8, §12.4)."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bibliotheque import transposition
from bibliotheque.models import Partie, Tache
from bibliotheque.tests.outils import creer_compte
from exploitation import execution
from importation import services
from importation.tests.outils_pages_doubles import pdf_feuilles
from importation.tests.test_services_outils import ImportsDEssai, analyse_ecrite, oeuvre_proposee, proposition, segment_propose

BOUTON = "Couper les pages doubles en deux"
BOUTON_PARTIE = "Couper ses pages doubles en deux"


class FicheTests(ImportsDEssai, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.client.force_login(self.camille)
        self.flute = self.ranger("Flûte", [(1, 2), (3, 4)], doubles=[0, 1])
        self.oeuvre = self.flute.oeuvre
        self.adresse = reverse("web:oeuvre", args=[self.oeuvre.uuid])
        self.suivi = reverse("web:oeuvre_decoupe", args=[self.oeuvre.uuid])

    def ranger(self, instrument, feuilles, *, doubles, oeuvre=None):
        imp = self.import_a_verifier(
            pdf_feuilles(feuilles), f"{instrument}.pdf",
            analyse=analyse_ecrite(len(feuilles), {i: {"page_double": True} for i in doubles}),
            proposition_=proposition(
                oeuvres=[oeuvre_proposee(titre="Marche", existante=str(oeuvre.uuid) if oeuvre else None)],
                segments=[segment_propose(0, len(feuilles) - 1, instrument=instrument, transposition="", cle="", pupitre="", couper=False)],
            ),
        )  # fmt: skip
        services.valider(imp, None, par=self.camille, via="web")
        imp.refresh_from_db()
        return Partie.objects.select_related("oeuvre").get(uuid=imp.parties[0])

    def poster(self, action, partie=None):
        return self.client.post(self.adresse, {"action": action, **({"partie": str(partie.uuid)} if partie else {})}, follow=True)

    def tourner(self):
        with self.assertLogs("exploitation.execution"):
            execution.executer(Tache.objects.get(type="couper_pages_doubles", etat="attente"))

    def test_toute_l_oeuvre(self):
        hautbois = self.ranger("Hautbois", [(1, 2)], doubles=[], oeuvre=self.oeuvre)
        page = self.client.get(self.adresse)
        self.assertContains(page, BOUTON, count=1)
        self.assertContains(page, "2 parties ont")
        self.assertContains(page, "Chaque feuille double devient deux pages, dans 2 parties ; vos annotations suivent")
        self.assertContains(page, BOUTON_PARTIE, count=2)

        page = self.poster("couper_pages_doubles")
        self.assertContains(page, "Découpe demandée")
        self.assertContains(page, "en attente")
        self.assertContains(page, f'hx-get="{self.suivi}"')
        self.assertNotContains(page, BOUTON)
        # Double clic : pas de seconde découpe.
        self.assertContains(self.poster("couper_pages_doubles"), "Découpe des pages doubles")
        self.assertEqual(Tache.objects.filter(type="couper_pages_doubles").count(), 1)

        self.tourner()
        fini = self.client.get(self.suivi, headers={"HX-Request": "true"})
        self.assertContains(fini, "2 parties coupées en deux : 3 feuilles, 6 pages.")
        self.assertContains(fini, "Voir le résultat")
        self.assertNotContains(fini, "hx-get")  # finie : la fiche n'interroge plus le NAS
        page = self.client.get(self.adresse)
        self.assertContains(page, "2 parties coupées en deux")
        self.assertNotContains(page, BOUTON)
        self.assertNotContains(page, BOUTON_PARTIE)
        self.assertContains(page, "4 pages")
        for partie in (self.flute, hautbois):
            partie.refresh_from_db()
            self.assertTrue(transposition.est_coupee(partie.remplacee_par.pages))
        # Le résultat ne reste pas affiché pour toujours.
        Tache.objects.filter(type="couper_pages_doubles").update(fin=timezone.now() - timedelta(hours=2))
        self.assertNotContains(self.client.get(self.adresse), "coupées en deux :")

    def test_une_seule_partie_puis_retour(self):
        hautbois = self.ranger("Hautbois", [(1, 2)], doubles=[], oeuvre=self.oeuvre)
        self.poster("couper_pages_doubles", hautbois)
        self.tourner()
        hautbois.refresh_from_db()
        self.flute.refresh_from_db()
        self.assertIsNone(self.flute.remplacee_par)
        coupee = hautbois.remplacee_par
        page = self.client.get(self.adresse)
        self.assertContains(page, "Une partie a")
        self.assertContains(page, "Revenir aux feuilles entières (avant la découpe)", count=1)
        page = self.poster("feuille_entiere", coupee)
        self.assertContains(page, "montre de nouveau ses feuilles entières")
        hautbois.refresh_from_db()
        self.assertIsNone(hautbois.remplacee_par)
        # Page restée ouverte, bouton cliqué une seconde fois : un message, pas une erreur.
        self.assertEqual(self.poster("feuille_entiere", coupee).status_code, 404)
        self.assertContains(self.poster("feuille_entiere", hautbois), "pas")

    def test_rien_sur_une_oeuvre_sans_page_double(self):
        autre = self.ranger("Trompette", [7], doubles=[])
        self.assertNotEqual(autre.oeuvre, self.oeuvre)
        adresse = reverse("web:oeuvre", args=[autre.oeuvre.uuid])
        page = self.client.get(adresse)
        for texte in (BOUTON, BOUTON_PARTIE, "pages doubles", "feuilles entières"):
            self.assertNotContains(page, texte)
        page = self.client.post(adresse, {"action": "couper_pages_doubles"}, follow=True)
        self.assertContains(page, "Rien à couper")
        self.assertFalse(Tache.objects.filter(type="couper_pages_doubles").exists())

    def test_avancement_et_echec(self):
        self.poster("couper_pages_doubles")
        tache = Tache.objects.get(type="couper_pages_doubles")
        tache.etat, tache.resultat = Tache.Etat.EN_COURS, {"fait": 3, "total": 44}
        tache.save()
        self.assertContains(self.client.get(self.suivi, headers={"HX-Request": "true"}), "3 parties sur 44")
        tache.etat, tache.message, tache.fin = Tache.Etat.ERREUR, "Le disque du NAS est plein.", timezone.now()
        tache.save()
        page = self.client.get(self.adresse)
        self.assertContains(page, "La découpe des pages doubles a échoué.")
        self.assertContains(page, "Le disque du NAS est plein.")
        self.assertContains(page, BOUTON)  # on peut recommencer

    def test_adresse_du_suivi(self):
        self.assertRedirects(self.client.get(self.suivi), self.adresse)
        # Sans découpe : une réponse vide, jamais une erreur.
        self.assertNotContains(self.client.get(self.suivi, headers={"HX-Request": "true"}), "Découpe")
        self.client.logout()
        self.assertEqual(self.client.get(self.suivi).status_code, 302)

    def test_la_fiche_ne_lit_pas_le_pdf_des_oeuvres_ordinaires(self):
        autre = self.ranger("Trompette", [7], doubles=[])
        with mock.patch("importation.pages_doubles._tailles") as tailles:
            self.client.get(reverse("web:oeuvre", args=[autre.oeuvre.uuid]))
        tailles.assert_not_called()
