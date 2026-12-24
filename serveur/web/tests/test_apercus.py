"""Les petites pages des accueils et des setlists, et le carré des formations : ce que chacun y voit."""
import datetime

from django.template import Context, Template
from django.urls import reverse
from django.utils import timezone

from bibliotheque.droits import Regard
from bibliotheque.models import ChoixPartie
from bibliotheque.setlists import enregistrer_setlist
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie
from web import tableau

from .test_pages import Base


class SigleTests(Base):
    def test_carre_d_une_formation(self):
        """Deux lettres sur la couleur de la formation, cachées aux lecteurs d'écran : le nom est écrit à côté."""
        self.harmonie.nom, self.harmonie.couleur = "Harmonie <de> démonstration", "#1f3a5f"
        rendu = Template('{% sigle e %}{% sigle e "petit" %}').render(Context({"e": self.harmonie}))
        self.assertIn('<span class="sigle petit" style="--f-clair: #', rendu)
        self.assertEqual(rendu.count('aria-hidden="true">HD</span>'), 2)


class AccueilTests(Base):
    def test_derniers_ajouts(self):
        """Autant de pages que la rangée en montre, la plus récente d'abord ; ma partie quand j'en ai une."""
        for numero in range(tableau.DERNIERS_AJOUTS):
            creer_oeuvre(f"Étude {numero}")
        derniers = tableau.donnees_accueil(self.camille)["derniers_ajouts"]
        self.assertEqual([r.oeuvre.titre for r in derniers], [f"Étude {n}" for n in reversed(range(tableau.DERNIERS_AJOUTS))])
        self.assertContains(self.client.get(reverse("web:accueil")), 'class="miniature', count=tableau.DERNIERS_AJOUTS)

    def test_formation_a_la_corbeille(self):
        setlist = self.setlist()
        self.assertEqual(tableau.donnees_accueil(self.camille)["prochaines_setlists"][0].formation, self.harmonie)
        self.harmonie.supprime = True
        self.harmonie.save()
        prochaine = tableau.donnees_accueil(self.camille)["prochaines_setlists"][0]
        self.assertEqual((prochaine, prochaine.formation), (setlist, None))


class AccueilDuModeJeuTests(Base):
    def pages(self, compte, setlist):
        return tableau.pages_de(setlist, compte, Regard(compte, tablette=True))

    def test_mes_pages_de_la_prochaine_setlist(self):
        """Ma partie de chaque morceau, dans l'ordre et numérotée ; ni les pauses, ni les parties des autres."""
        pages = self.pages(self.camille, self.setlist())
        self.assertEqual(
            [(p["numero"], p["titre"], p["partie"], p["tacet"]) for p in pages],
            [(1, "Africa", self.clarinette, False), (2, "Libertango", None, False)],
        )
        self.assertEqual(self.pages(self.sacha, self.setlist())[0]["partie"], self.trompette)

    def test_tacet(self):
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.harmonie, partie=None).save()
        page = self.pages(self.camille, self.setlist())[0]
        self.assertEqual((page["partie"], page["tacet"]), (None, True))
        self.client.cookies["mode"] = "jeu"
        self.assertContains(self.client.get(reverse("web:accueil")), '<span class="sans-vignette">Tacet</span>', count=1)

    def test_morceau_que_je_ne_vois_pas(self):
        """Un morceau d'un groupe qui ne m'est pas ouvert garde sa place dans l'ordre, sans titre, ni page, ni lien."""
        lou = creer_compte("lou", administrateur=False)
        secrete = creer_oeuvre("Morceau du big band", cree_par=self.sacha)
        creer_partie(secrete, "Clarinette", transposition="sib", pupitre="1")
        setlist = enregistrer_setlist(
            {
                "titre": "Bal",
                "date": timezone.localdate() + datetime.timedelta(days=3),
                "elements": [{"type": "oeuvre", "oeuvre": str(secrete.uuid)}],
            },
            par=lou,
            via="web",
        )
        (page,) = self.pages(lou, setlist)
        self.assertEqual((page["numero"], page["partie"], page["oeuvre"]), (1, None, None))
        self.client.force_login(lou)
        accueil = self.client.get(reverse("web:accueil"))
        self.assertContains(accueil, "bande-pages")
        self.assertNotContains(accueil, "Morceau du big band")
        self.assertNotContains(accueil, str(secrete.uuid))

    def test_une_seule_setlist_a_la_une(self):
        setlist = self.setlist()
        enregistrer_setlist(
            {"titre": "Bal d'été", "ensemble": creer_ensemble("Bal"), "date": "2099-07-14", "elements": []},
            par=self.camille, via="web",
        )  # fmt: skip
        self.client.cookies["mode"] = "jeu"
        page = self.client.get(reverse("web:accueil"))
        self.assertContains(page, 'class="carte a-la-une"', count=1)
        self.assertContains(page, "Bal d&#x27;été")
        self.assertEqual(page.context["prochaines_setlists"][0], setlist)
        self.assertFalse(hasattr(page.context["prochaines_setlists"][1], "pages"))


class ApercuDesLignesTests(Base):
    def apercus(self, compte):
        self.client.force_login(compte)
        page = self.client.get(reverse("web:setlist", args=[self.concert.uuid]))
        return [element["apercu"] for element in page.context["etat"]["elements"]]

    def test_ma_page_sinon_celle_d_un_autre(self):
        self.concert = self.setlist()
        self.assertEqual(self.apercus(self.camille), [self.clarinette, None, None])
        self.assertEqual(self.apercus(self.sacha), [self.trompette, None, None])
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.harmonie, partie=None).save()
        self.assertEqual(self.apercus(self.camille), [self.trompette, None, None])
