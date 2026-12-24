"""
« Setlist », dans le menu d'un morceau et sur sa fiche (web:ajouter_a_une_setlist, architecture §8.3) : les setlists qu'on
peut changer, l'ajout à la fin, « Annuler », une nouvelle setlist ; et ce qui est refusé, au serveur et pas seulement à l'écran.
"""
import datetime
import uuid
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from bibliotheque import corbeille, droits
from bibliotheque.models import Historique, Setlist
from bibliotheque.setlists import NOMBRE_MAX_ELEMENTS, enregistrer_setlist
from bibliotheque.tests.outils import creer_oeuvre
from web.vues import setlists

from .test_formation import HTMX, Base


class AjoutBase(Base):
    def setUp(self):
        super().setUp()
        self.aujourd_hui = timezone.localdate()
        self.concert = self.setlist("Concert de printemps", jours=5, morceaux=[self.carmen])
        self.adresse = reverse("web:ajouter_a_une_setlist", args=[self.bolero.uuid])

    def setlist(self, titre, *, par=None, jours=None, morceaux=(), **champs):
        date = None if jours is None else self.aujourd_hui + datetime.timedelta(days=jours)
        elements = [{"type": "oeuvre", "oeuvre": str(oeuvre.uuid)} for oeuvre in morceaux]
        return enregistrer_setlist({"titre": titre, "date": date, "elements": elements} | champs, par=par or self.camille, via="web")

    def poster(self, action, setlist=None, *, entetes=HTMX, **champs):
        if setlist is not None:
            champs["setlist"] = str(setlist.uuid)
        return self.client.post(self.adresse, {"action": action, **champs}, **entetes)

    def morceaux_de(self, setlist):
        return [element.get("oeuvre") for element in Setlist.objects.get(pk=setlist.pk).elements]

    def lignes(self, setlist):
        return Historique.objects.filter(objet_uuid=setlist.uuid)

    def assertRefuse(self, reponse, message, *intactes, code=400):
        """Refusé avec ce message, et rien n'est écrit."""
        self.assertEqual(reponse.status_code, code)
        self.assertIn(message, reponse.json()["message"])
        for setlist in intactes:
            self.assertEqual(Setlist.objects.get(pk=setlist.pk).revision, setlist.revision)
            self.assertEqual(Setlist.objects.get(pk=setlist.pk).elements, setlist.elements)


class AjouterTests(AjoutBase):
    def test_a_la_fin_avec_sa_revision_et_son_historique(self):
        lignes = self.lignes(self.concert).count()
        page = self.poster("ajouter", self.concert)
        self.assertContains(page, "Ajouté à « Concert de printemps ».")
        self.assertEqual(page["HX-Reswap"], "none")
        ecrite = Setlist.objects.get(pk=self.concert.pk)
        self.assertEqual(self.morceaux_de(self.concert), [str(self.carmen.uuid), str(self.bolero.uuid)])
        self.assertGreater(ecrite.revision, self.concert.revision)
        self.assertEqual(self.lignes(self.concert).count(), lignes + 1)
        ligne = self.lignes(self.concert).latest("pk")
        self.assertEqual((ligne.action, ligne.via, ligne.utilisateur), ("modifier", "web", self.camille))
        # Le reste de la setlist n'a pas bougé.
        self.assertEqual((ecrite.titre, ecrite.date, ecrite.proprietaire), (self.concert.titre, self.concert.date, self.camille))

    def test_annuler_retire_celui_la_et_garde_ce_qui_est_venu_apres(self):
        page = self.poster("ajouter", self.concert)
        self.assertContains(page, ">Annuler</button>")
        cle = page.context["annuler"]
        # Entre-temps, un autre morceau est ajouté depuis une tablette.
        autre = self.morceau("Danse")
        elements = Setlist.objects.get(pk=self.concert.pk).elements + [{"type": "oeuvre", "oeuvre": str(autre.uuid)}]
        enregistrer_setlist({"uuid": str(self.concert.uuid), "elements": elements}, par=self.camille, via="tablette")
        avant = Setlist.objects.get(pk=self.concert.pk).revision
        page = self.poster("annuler", self.concert, cle=cle)
        self.assertContains(page, "Retiré de « Concert de printemps ».")
        self.assertNotContains(page, "Annuler")
        self.assertEqual(self.morceaux_de(self.concert), [str(self.carmen.uuid), str(autre.uuid)])
        self.assertGreater(Setlist.objects.get(pk=self.concert.pk).revision, avant)
        self.assertEqual(self.lignes(self.concert).latest("pk").utilisateur, self.camille)

    def test_annuler_ne_retire_jamais_un_autre_morceau(self):
        """La clé d'un autre élément, ou annuler deux fois : la setlist reste comme elle est."""
        elements = Setlist.objects.get(pk=self.concert.pk).elements
        self.assertEqual(self.poster("annuler", self.concert, cle=elements[0]["cle"]).status_code, 200)
        cle = self.poster("ajouter", self.concert).context["annuler"]
        for _fois in range(2):
            self.poster("annuler", self.concert, cle=cle)
        self.assertEqual(Setlist.objects.get(pk=self.concert.pk).elements, elements)

    def test_annuler_pendant_qu_une_autre_annulation_passe(self):
        """Deux « Annuler » en même temps : la seconde ne s'appuie pas sur la setlist lue avant la première."""
        autre = self.morceau("Danse")
        cle = self.poster("ajouter", self.concert).context["annuler"]
        self.client.post(reverse("web:ajouter_a_une_setlist", args=[autre.uuid]), {"action": "ajouter", "setlist": str(self.concert.uuid)}, **HTMX)
        lire = setlists.objet_ou_404

        def lue_juste_avant(*arguments):
            lue = lire(*arguments)
            restants = [e for e in lue.elements if e.get("oeuvre") != str(autre.uuid)]
            enregistrer_setlist({"uuid": str(lue.uuid), "elements": restants}, par=self.camille, via="web")
            return lue

        with mock.patch.object(setlists, "objet_ou_404", lue_juste_avant):
            page = self.poster("annuler", self.concert, cle=cle)
        self.assertContains(page, "Retiré de « Concert de printemps ».")
        self.assertEqual(self.morceaux_de(self.concert), [str(self.carmen.uuid)])

    def test_annuler_quand_quelqu_un_y_perd_un_morceau(self):
        """La question remplace la page d'où l'on vient (formation, fiche) : son formulaire repart à l'adresse qui l'a posée."""
        swing = creer_oeuvre("Swing")
        a_eux = self.setlist("Concert de l'harmonie", jours=3, ensemble=self.harmonie)
        self.setlist("Audition de Sacha", par=self.camille, jours=9, morceaux=[swing], proprietaire=self.sacha)
        self.adresse = reverse("web:ajouter_a_une_setlist", args=[swing.uuid]) + f"?formation={self.big_band.uuid}"
        fiche = reverse("web:oeuvre", args=[swing.uuid]) + f"?formation={self.big_band.uuid}"
        for affichee in (reverse("web:ensemble", args=[self.big_band.uuid]), fiche):
            with self.subTest(affichee):
                cle = self.poster("ajouter", a_eux).context["annuler"]
                page = self.poster("annuler", a_eux, cle=cle, entetes=HTMX | {"HTTP_HX_CURRENT_URL": "http://testserver" + affichee})
                self.assertContains(page, "Audition de Sacha")
                self.assertContains(page, f'<form method="post" action="{self.adresse}" class="section">')
                self.assertEqual(self.morceaux_de(a_eux), [str(swing.uuid)])
                suite = self.client.post(page.context["action"], dict(page.context["champs"]) | {"confirme": "1"})
                self.assertRedirects(suite, fiche, fetch_redirect_response=False)
                self.assertContains(self.client.get(fiche), "Retiré de « Concert de l&#x27;harmonie ».")
                self.assertEqual(self.morceaux_de(a_eux), [])

    def test_deja_dans_la_setlist(self):
        """Deux touchers, ou une page ouverte depuis longtemps : pas de doublon."""
        self.poster("ajouter", self.concert)
        self.concert.refresh_from_db()
        self.assertRefuse(self.poster("ajouter", self.concert), "« Boléro » est déjà dans « Concert de printemps »", self.concert)
        self.assertContains(self.client.get(self.adresse, **HTMX), "Déjà dans la setlist", count=1)

    def test_setlist_pleine(self):
        pauses = [{"type": "pause", "texte": ""}] * NOMBRE_MAX_ELEMENTS
        pleine = enregistrer_setlist({"titre": "Marathon", "elements": pauses}, par=self.camille, via="web")
        self.assertRefuse(self.poster("ajouter", pleine), f"au plus {NOMBRE_MAX_ELEMENTS} éléments", pleine)

    def test_sans_javascript(self):
        """La même page entière, puis la fiche d'où l'on vient, avec le même message."""
        adresse, self.adresse = self.adresse, self.adresse + f"?formation={self.harmonie.uuid}"
        page = self.client.get(self.adresse)
        self.assertTemplateUsed(page, "web/setlists/ajouter.html")
        self.assertContains(page, "<h1>Ajouter à une setlist</h1>")
        self.assertIn("HX-Request", page["Vary"])
        self.assertNotContains(page, "hx-post")
        fiche = reverse("web:oeuvre", args=[self.bolero.uuid]) + f"?formation={self.harmonie.uuid}"
        self.assertRedirects(self.poster("ajouter", self.concert, entetes={}), fiche, fetch_redirect_response=False)
        self.assertContains(self.client.get(fiche), "Ajouté à « Concert de printemps ».")
        self.assertRedirects(self.poster("ajouter", self.concert, entetes={}), fiche, fetch_redirect_response=False)
        self.assertContains(self.client.get(fiche), "est déjà dans « Concert de printemps »")
        self.assertEqual(len(self.morceaux_de(self.concert)), 2)
        self.assertNotIn("formation=", adresse)


class ChoixTests(AjoutBase):
    def test_a_venir_sans_date_puis_passees(self):
        """Dans l'ordre de la page des setlists ; celles d'un autre, pour un administrateur, disent à qui elles sont."""
        self.setlist("Mariage")
        self.setlist("Fête", jours=0)
        self.setlist("Hier", jours=-1)
        self.setlist("L'an dernier", jours=-300)
        self.setlist("Concert de Sacha", par=self.sacha, jours=2)
        page = self.client.get(self.adresse, **HTMX)
        self.assertTemplateNotUsed(page, "web/base.html")
        titres = {nom: [s.titre for s in page.context[nom]] for nom in ("a_venir", "sans_date", "passees")}
        self.assertEqual(titres, {
            "a_venir": ["Fête", "Concert de Sacha", "Concert de printemps"], "sans_date": ["Mariage"], "passees": ["Hier", "L'an dernier"],
        })  # fmt: skip
        self.assertContains(page, "setlist de sacha")

    def test_aucune_setlist_la_nouvelle_est_deja_ouverte(self):
        corbeille.mettre_a_la_corbeille(self.concert, par=self.camille, via="web")
        page = self.client.get(self.adresse, **HTMX)
        self.assertContains(page, '<details class="nouvelle-setlist" open>')
        self.assertNotContains(page, "Passées")

    def test_le_menu_et_la_fiche_y_menent(self):
        """Un seul bouton et une seule fenêtre, vide, dans la page : les setlists ne sont lues qu'au toucher."""
        formation = reverse("web:ensemble", args=[self.harmonie.uuid])
        page = self.client.get(formation)
        self.assertContains(page, "data-choisir-setlist", count=1)
        self.assertContains(page, 'id="dialogue-setlists"', count=1)
        self.assertNotContains(page, "Concert de printemps")
        with CaptureQueriesContext(connection) as avant:
            self.client.get(formation)
        for rang in range(5):
            self.setlist(f"Concert {rang}", jours=rang + 1, morceaux=[self.bolero])
        with CaptureQueriesContext(connection) as apres:
            self.client.get(formation)
        self.assertEqual(len(apres), len(avant))
        fiche = self.client.get(reverse("web:oeuvre", args=[self.bolero.uuid]) + f"?formation={self.harmonie.uuid}")
        self.assertContains(fiche, f'href="{self.adresse}?formation={self.harmonie.uuid}"', count=1)
        self.assertContains(fiche, 'id="dialogue-setlists"', count=1)

    def test_le_choix_ne_coute_pas_une_requete_par_setlist(self):
        self.client.get(self.adresse, **HTMX)
        with CaptureQueriesContext(connection) as avant:
            self.client.get(self.adresse, **HTMX)
        for rang in range(6):
            self.setlist(f"Concert {rang}", jours=rang + 1, ensemble=self.harmonie, morceaux=[self.carmen])
        with CaptureQueriesContext(connection) as apres:
            self.client.get(self.adresse, **HTMX)
        self.assertEqual(len(apres), len(avant))


class CreerTests(AjoutBase):
    def test_nouvelle_setlist_avec_ce_morceau(self):
        page = self.client.get(self.adresse + f"?formation={self.harmonie.uuid}", **HTMX)
        self.assertContains(page, f'<option value="{self.harmonie.uuid}" selected>')
        page = self.poster("creer", titre="Mariage", type="concert", date="2027-05-08", ensemble=str(self.harmonie.uuid))
        self.assertContains(page, "Ajouté à « Mariage ».")
        nouvelle = Setlist.objets_actifs.get(titre="Mariage")
        self.assertEqual((nouvelle.proprietaire, nouvelle.ensemble, nouvelle.date), (self.camille, self.harmonie, datetime.date(2027, 5, 8)))
        self.assertEqual(self.morceaux_de(nouvelle), [str(self.bolero.uuid)])
        self.assertEqual(self.lignes(nouvelle).get().action, "creer")
        # Annuler retire le morceau ; la setlist reste, comme toute setlist créée (rien ne se supprime tout seul).
        self.poster("annuler", nouvelle, cle=page.context["annuler"])
        self.assertEqual(self.morceaux_de(nouvelle), [])
        self.assertTrue(Setlist.objets_actifs.filter(pk=nouvelle.pk).exists())

    def test_nouvelle_setlist_refusee(self):
        avant = Setlist.objects.count()
        self.assertRefuse(self.poster("creer", titre="", type="concert"), "Setlist pas créée (titre)")
        page = self.poster("creer", titre="Mariage", type="concert", date="pas une date", entetes={})
        self.assertEqual(page.status_code, 400)
        self.assertContains(page, '<details class="nouvelle-setlist" open>', status_code=400)
        self.assertContains(page, 'value="Mariage"', status_code=400)
        self.assertEqual(Setlist.objects.count(), avant)


class DroitsTests(AjoutBase):
    """Sacha, simple utilisatrice de l'harmonie : ses setlists seulement, et les morceaux qu'elle voit."""

    def setUp(self):
        super().setUp()
        self.partagee = self.setlist("Concert de l'harmonie", jours=3, ensemble=self.harmonie, morceaux=[self.carmen])
        self.ailleurs = self.setlist("Soirée du big band", jours=4, ensemble=self.big_band)
        self.la_sienne = self.setlist("Audition", par=self.sacha, jours=9)
        self.client.force_login(self.sacha)

    def test_seulement_ses_setlists(self):
        page = self.client.get(self.adresse, **HTMX)
        self.assertEqual([s.titre for s in page.context["a_venir"]], ["Audition"])
        for titre in ("Concert de l'harmonie", "Soirée du big band", "Concert de printemps"):
            self.assertNotContains(page, titre, html=False)
        self.assertContains(self.poster("ajouter", self.la_sienne), "Ajouté à « Audition ».")
        self.assertEqual(self.morceaux_de(self.la_sienne), [str(self.bolero.uuid)])

    def test_la_setlist_d_un_autre(self):
        """Visible ou non, une adresse écrite à la main n'y ajoute rien et n'en retire rien."""
        self.assertTrue(droits.visibles(self.sacha, Setlist).filter(pk=self.partagee.pk).exists())
        self.assertRefuse(self.poster("ajouter", self.partagee), "celle d'une autre personne", self.partagee, code=403)
        self.assertRefuse(self.poster("ajouter", self.ailleurs), "n'existe plus", self.ailleurs)
        self.adresse = reverse("web:ajouter_a_une_setlist", args=[self.carmen.uuid])
        page = self.poster("annuler", self.partagee, cle=self.partagee.elements[0]["cle"])
        self.assertRefuse(page, "celle d'une autre personne", self.partagee, code=403)

    def test_un_morceau_qu_elle_ne_voit_pas(self):
        cache = creer_oeuvre("Swing du jeudi")
        self.adresse = reverse("web:ajouter_a_une_setlist", args=[cache.uuid])
        self.assertEqual(self.client.get(self.adresse).status_code, 404)
        self.assertEqual(self.poster("ajouter", self.la_sienne).status_code, 404)
        self.assertEqual(self.poster("creer", titre="Mariage", type="concert").status_code, 404)
        self.assertEqual(self.morceaux_de(self.la_sienne), [])

    def test_une_formation_qu_elle_ne_voit_pas(self):
        avant = Setlist.objects.count()
        page = self.poster("creer", titre="Mariage", type="concert", ensemble=str(self.big_band.uuid))
        self.assertRefuse(page, "Setlist pas créée (formation)")
        self.assertEqual(Setlist.objects.count(), avant)
        self.assertNotContains(self.client.get(self.adresse + f"?formation={self.big_band.uuid}", **HTMX), self.big_band.nom)

    def test_sans_connexion(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.adresse), f"{reverse('comptes:connexion')}?next={self.adresse}")
        self.poster("ajouter", self.la_sienne)
        self.assertEqual(self.morceaux_de(self.la_sienne), [])


class RefusTests(AjoutBase):
    def test_setlist_a_la_corbeille_ou_inconnue(self):
        corbeille.mettre_a_la_corbeille(self.concert, par=self.camille, via="web")
        self.concert.refresh_from_db()
        self.assertRefuse(self.poster("ajouter", self.concert), "elle est peut-être à la corbeille", self.concert)
        for valeur in ("", "pas-un-uuid", str(uuid.uuid4())):
            self.assertRefuse(self.client.post(self.adresse, {"action": "ajouter", "setlist": valeur}, **HTMX), "n'existe plus")

    def test_setlist_a_confirmer(self):
        """Après une restauration (§4.7), l'écrire la confirmerait sans que personne l'ait relue : on renvoie à sa page."""
        self.concert.deposee_par = self.camille
        self.concert.save()
        page = self.client.get(self.adresse, **HTMX)
        self.assertContains(page, f'<a class="entree" href="{reverse("web:setlist", args=[self.concert.uuid])}">')
        self.assertNotContains(page, f'value="{self.concert.uuid}"')
        self.assertRefuse(self.poster("ajouter", self.concert), "est à confirmer", self.concert)
        self.assertEqual(Setlist.objects.get(pk=self.concert.pk).deposee_par, self.camille)

    def test_action_inconnue(self):
        self.assertEqual(self.poster("retirer", self.concert).status_code, 400)
        self.assertEqual(len(self.morceaux_de(self.concert)), 1)
