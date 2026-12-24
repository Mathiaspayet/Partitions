"""
Jeter une setlist, en retirer un morceau ou en changer la formation, et mettre un morceau entier à la corbeille : la
question avant de trouer une AUTRE setlist à venir (architecture §4.7), et aucune question sinon.

La vieille setlist de l'administrateur montre « Swing » à l'harmonie, qui ne l'a pas au répertoire ; Camille l'a reprise
dans son concert de demain.
"""
import datetime

from django.urls import reverse
from django.utils import timezone

from bibliotheque.models import Oeuvre, Setlist
from bibliotheque.tests.outils import DossiersTemporaires
from bibliotheque.tests.test_droits import Droits

HTMX = {"HTTP_HX_REQUEST": "true"}


def element_oeuvre(oeuvre, cle="e"):
    return {"cle": cle, "type": "oeuvre", "oeuvre": str(oeuvre.uuid)}


class PertesDesSetlistsTests(DossiersTemporaires, Droits):
    def setUp(self):
        super().setUp()
        self.vieille = self.setlist(
            ensemble=self.harmonie, proprietaire=self.admin, date=timezone.localdate() - datetime.timedelta(days=30),
            elements=[element_oeuvre(self.marche, "m"), element_oeuvre(self.swing, "s"), {"cle": "p", "type": "pause", "texte": "Entracte"}],
        )  # fmt: skip
        self.adresse = reverse("web:setlist", args=[self.vieille.uuid])
        self.client.force_login(self.admin)

    def demain(self, *oeuvres, proprietaire=None):
        setlist = Setlist(
            titre="Concert de demain", ensemble=self.harmonie, proprietaire=proprietaire or self.camille,
            date=timezone.localdate() + datetime.timedelta(days=1), elements=[element_oeuvre(oeuvre, f"e{rang}") for rang, oeuvre in enumerate(oeuvres)],
        )  # fmt: skip
        setlist.save()
        return setlist

    def fiche(self, **champs):
        return {"action": "modifier", "titre": "Concert", "type": "concert", "ensemble": str(self.harmonie.uuid)} | champs

    def assertDemande(self, page, bouton, morceau="Swing"):
        self.assertTemplateUsed(page, "comptes/confirmer.html")
        self.assertContains(page, "Rien n'est encore changé.")
        self.assertContains(page, "Concert de demain")
        self.assertContains(page, f"« {morceau} » ne sera plus visible pour camille.")
        self.assertContains(page, bouton)
        self.assertEqual(Setlist.objects.get(pk=self.vieille.pk).revision, self.vieille.revision)

    def accepter(self, page):
        """Le bouton de la page : les champs qu'elle montre, et « confirme »."""
        return self.client.post(self.adresse, dict(page.context["champs"]) | {"confirme": "1"})

    def test_retirer_un_morceau_par_htmx(self):
        self.demain(self.marche, self.swing)
        page = self.client.post(self.adresse, {"action": "retirer", "cle": "s"}, **HTMX)
        self.assertDemande(page, "Retirer de la setlist")
        # La question remplace la page, pas la liste ; « Annuler » revient au morceau, à une autre adresse (il quitte la page).
        self.assertEqual((page["HX-Retarget"], page["HX-Reselect"]), ("#contenu", "#contenu"))
        self.assertIn("outerHTML", page["HX-Reswap"])
        self.assertContains(page, f'href="{self.adresse}?annuler=1#element-s"')
        self.assertContains(page, f'<form method="post" action="{self.adresse}" class="section">')
        self.assertContains(self.client.get(self.adresse), 'id="element-s"')
        self.assertRedirects(self.accepter(page), self.adresse + "#elements", fetch_redirect_response=False)
        self.assertEqual([e["cle"] for e in Setlist.objects.get(pk=self.vieille.pk).elements], ["m", "p"])

    def test_annuler_une_seconde_fois(self):
        """Après une première annulation, l'adresse finit par « annuler=1 » : le même lien ne quitterait plus la question."""
        self.demain(self.swing)
        deja = f"{self.adresse}?annuler=1"
        retirer = {"action": "retirer", "cle": "s"}
        for cas, page in (
            ("htmx", self.client.post(self.adresse, retirer, HTTP_HX_CURRENT_URL=f"http://testserver{deja}#element-s", **HTMX)),
            ("formulaire", self.client.post(deja, retirer)),
        ):
            with self.subTest(cas):
                self.assertContains(page, f'href="{self.adresse}?annuler=2#element-s"')
        page = self.client.post(f"{self.adresse}?annuler=2", retirer)
        self.assertContains(page, f'href="{self.adresse}?annuler=1#element-s"')

    def test_retirer_sans_question(self):
        """Rien à perdre : la liste seule est réaffichée, comme avant."""
        self.demain(self.marche, self.swing)
        for cas, cle in (("au répertoire de la formation", "m"), ("une pause", "p")):
            with self.subTest(cas):
                reponse = self.client.post(self.adresse, {"action": "retirer", "cle": cle}, **HTMX)
                self.assertTemplateUsed(reponse, "web/setlists/_elements.html")
                self.assertTemplateNotUsed(reponse, "web/setlists/detail.html")
                self.assertNotIn("HX-Retarget", reponse)
        self.assertEqual([e["cle"] for e in Setlist.objects.get(pk=self.vieille.pk).elements], ["s"])

    def test_sa_propre_setlist_ne_pose_jamais_de_question(self):
        """Le concert de demain est à l'administrateur, seul à montrer « Swing » : retirer, déplacer et jeter sont directs."""
        concert = self.demain(self.marche, self.swing, proprietaire=self.admin)
        adresse = reverse("web:setlist", args=[concert.uuid])
        cle = concert.elements[1]["cle"]
        self.assertTemplateUsed(self.client.post(adresse, {"action": "retirer", "cle": cle}, **HTMX), "web/setlists/_elements.html")
        reponse = self.client.post(adresse, self.fiche(ensemble=str(self.big_band.uuid)))
        self.assertRedirects(reponse, adresse)
        self.assertRedirects(self.client.post(adresse, {"action": "corbeille"}), reverse("web:setlists"))

    def test_jeter_la_setlist(self):
        self.demain(self.swing)
        page = self.client.post(self.adresse, {"action": "corbeille"})
        self.assertDemande(page, "Mettre à la corbeille")
        self.assertNotIn("HX-Retarget", page)
        self.assertRedirects(self.accepter(page), reverse("web:setlists"))
        self.assertTrue(Setlist.objects.get(pk=self.vieille.pk).supprime)

    def test_changer_la_formation(self):
        self.demain(self.swing)
        # Les autres champs ne demandent rien.
        self.assertRedirects(self.client.post(self.adresse, self.fiche(lieu="Salle B")), self.adresse)
        self.vieille.refresh_from_db()
        self.assertEqual(self.vieille.lieu, "Salle B")
        page = self.client.post(self.adresse, self.fiche(lieu="Salle C", ensemble=str(self.big_band.uuid)))
        self.assertDemande(page, "Changer la formation")
        self.assertRedirects(self.accepter(page), self.adresse)
        self.vieille.refresh_from_db()
        self.assertEqual((self.vieille.ensemble, self.vieille.lieu), (self.big_band, "Salle C"))

    def test_un_morceau_entier_a_la_corbeille(self):
        """La fenêtre de confirmation du site ne nomme aucune setlist : la page le fait, seulement s'il y en a une à venir."""
        fiche = reverse("web:oeuvre", args=[self.marche.uuid])
        concert = self.demain(self.swing)
        self.assertRedirects(self.client.post(fiche, {"action": "corbeille"}), reverse("web:bibliotheque"))
        self.assertTrue(Oeuvre.objects.get(pk=self.marche.pk).supprime)
        fiche = reverse("web:oeuvre", args=[self.swing.uuid])
        page = self.client.post(fiche, {"action": "corbeille"})
        self.assertTemplateUsed(page, "comptes/confirmer.html")
        self.assertContains(page, "« Swing » ne sera plus visible pour camille et vous.")
        self.assertFalse(Oeuvre.objects.get(pk=self.swing.pk).supprime)
        self.assertRedirects(self.client.post(fiche, {"action": "corbeille", "confirme": "1"}), reverse("web:bibliotheque"))
        self.assertTrue(Oeuvre.objects.get(pk=self.swing.pk).supprime)
        concert.refresh_from_db()
        self.assertEqual(len(concert.elements), 1)  # la setlist, elle, garde sa place dans la liste
