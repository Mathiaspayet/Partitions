"""
Ce que quelqu'un perdrait dans une setlist à venir (bibliotheque.pertes, §4.7) : dit avant d'écrire, pour tous les
comptes et pas seulement celui qu'on change, et jamais plus que ce que la personne qui agit a le droit de lire.

L'administrateur ; Camille et Dominique à l'harmonie ; Sacha au big band.
"""
import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from bibliotheque import corbeille, droits, pertes, revisions
from bibliotheque.models import Setlist
from bibliotheque.setlists import enregistrer_setlist
from comptes.models import EtatCompte
from comptes.services import changer_avec_confirmation

from .outils import creer_compte, creer_oeuvre, creer_pupitre
from .test_droits import Droits


class PertesTests(Droits):
    def setUp(self):
        super().setUp()
        self.dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.dominique, self.harmonie)
        for compte in (self.camille, self.sacha, self.dominique):
            compte.profil.nom_affiche = compte.username.capitalize()
            compte.profil.save()
        self.jour = timezone.localdate() + datetime.timedelta(days=7)

    def a_venir(self, *oeuvres, titre="Répétition", **champs):
        setlist = self.setlist(*oeuvres, **{"date": self.jour, "elements": ()} | champs)
        setlist.titre = titre
        setlist.save()
        return setlist

    def essayer(self, geste, par=None, confirme=False):
        return pertes.essayer(geste, par=par or self.admin, confirme=confirme)[1]

    def retirer(self, ligne, par=None, confirme=False):
        """Sortir un morceau d'un répertoire ; ce que rend la fonction."""
        par = par or self.admin
        return self.essayer(lambda: corbeille.mettre_a_la_corbeille(ligne, par=par, via="web"), par, confirme)

    def changer(self, compte, confirme=False, **reglages):
        return changer_avec_confirmation([(compte, reglages)], par=self.admin, confirme=confirme)

    def test_un_morceau_retire_du_repertoire(self):
        """La setlist est celle de Camille : rien de Camille n'ouvre la Marche à Dominique une fois sortie du répertoire."""
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.camille)
        revision = revisions.valeur_actuelle()
        [perte] = self.retirer(self.ligne_marche)
        self.assertEqual((perte.titre, perte.date, perte.formation), ("Répétition", self.jour, "Harmonie"))
        self.assertEqual(perte.phrases, ("« Marche » ne sera plus visible pour Camille et Dominique.",))
        self.ligne_marche.refresh_from_db()
        self.assertFalse(self.ligne_marche.supprime)
        self.assertEqual(revisions.valeur_actuelle(), revision)  # rien n'est écrit, pas même une révision
        self.assertEqual(self.retirer(self.ligne_marche, confirme=True), [])
        self.ligne_marche.refresh_from_db()
        self.assertTrue(self.ligne_marche.supprime)

    def test_aucune_question_sans_perte(self):
        autre = creer_oeuvre("Valse", cree_par=self.admin)
        ligne = self.jouer(self.harmonie, autre)
        hier = timezone.localdate() - datetime.timedelta(days=1)
        for cas, setlist in (
            ("déjà jouée", {"date": hier, "proprietaire": self.camille}),
            ("sans date", {"date": None, "proprietaire": self.camille}),
            ("d'un administrateur : elle ouvre tout ce qu'elle cite", {"proprietaire": self.admin}),
            ("à la corbeille", {"proprietaire": self.camille, "supprime": True}),
        ):
            with self.subTest(cas):
                setlist = self.a_venir(autre, ensemble=self.harmonie, **setlist)
                self.assertEqual(self.retirer(ligne), [])
                ligne.refresh_from_db()
                self.assertTrue(ligne.supprime)
                ligne = self.jouer(self.harmonie, autre)
                corbeille.mettre_a_la_corbeille(setlist, par=None, via="web")

    def test_aujourd_hui_compte(self):
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.camille, date=timezone.localdate())
        self.assertEqual(len(self.retirer(self.ligne_marche)), 1)

    def test_un_autre_repertoire_suffit(self):
        """Le remède que dit la page : au répertoire d'une autre formation visible, le morceau reste."""
        self.a_venir(self.marche, proprietaire=self.sacha, ensemble=self.big_band)
        ailleurs = self.jouer(self.big_band, self.marche)
        self.assertEqual(self.retirer(self.ligne_marche), [])
        self.assertEqual(len(self.retirer(ailleurs)), 1)

    def test_fermer_un_groupe_le_retire_aussi_aux_autres(self):
        """La setlist de Camille ouvre à Dominique un morceau du big band : fermer le big band à Camille le ferme aux deux."""
        droits.ouvrir_formation(self.camille, self.big_band)
        self.a_venir(self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.camille)
        self.a_venir(titre="Bœuf", ensemble=self.big_band, date=self.jour + datetime.timedelta(days=1))
        changements, perdus = self.changer(self.camille, formations=[self.harmonie])
        self.assertEqual([compte for compte, _phrases in changements], [self.camille])
        self.assertEqual(
            [(perte.titre, perte.phrases) for perte in perdus],
            [
                ("Répétition", ("« Swing » ne sera plus visible pour Camille et Dominique.",)),
                ("Bœuf", ("Cette setlist ne sera plus visible pour Camille.",)),
            ],
        )
        self.assertTrue(EtatCompte.de(self.camille).formations.filter(pk=self.big_band.pk).exists())
        _changements, perdus = self.changer(self.camille, confirme=True, formations=[self.harmonie])
        self.assertEqual(perdus, [])
        self.assertFalse(EtatCompte.de(self.camille).formations.filter(pk=self.big_band.pk).exists())

    def test_retrograder(self):
        """Ses propres setlists ne lui ouvrent rien ; ce qu'elles ouvraient aux autres se ferme aussi."""
        autre = creer_compte("lou")
        self.a_venir(self.swing, titre="Ma liste", proprietaire=autre)
        self.a_venir(self.swing, self.marche, ensemble=self.harmonie, proprietaire=autre)
        _changements, perdus = self.changer(autre, administrateur=False, formations=[self.harmonie])
        self.assertEqual(
            {perte.titre: perte.phrases for perte in perdus},
            {
                "Ma liste": ("« Swing » ne sera plus visible pour lou.",),
                "Répétition": ("« Swing » ne sera plus visible pour Camille, Dominique et lou.",),
            },
        )
        self.assertTrue(droits.est_administrateur(autre))

    def test_arreter_un_partage(self):
        self.partager(self.camille, self.sacha)
        self.partager(self.admin, self.camille)
        self.a_venir(self.marche, titre="Avec Sacha", proprietaire=self.camille)
        _changements, perdus = self.changer(self.camille, partage_avec=[])
        self.assertEqual(
            [perte.phrases for perte in perdus],
            [("Cette setlist ne sera plus visible pour Sacha.", "Cette setlist ne sera plus visible pour vous, sur vos tablettes.")],
        )

    def test_formation_a_la_corbeille(self):
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.camille)
        [perte] = self.essayer(lambda: corbeille.mettre_a_la_corbeille(self.harmonie, par=self.admin, via="web"))
        self.assertEqual(perte.phrases, ("« Marche » ne sera plus visible pour Camille et Dominique.",))
        self.harmonie.refresh_from_db()
        self.assertFalse(self.harmonie.supprime)

    def test_une_partition_recue_et_plusieurs_morceaux(self):
        recue = self.importer(self.admin)
        element = {"cle": "a" * 32, "type": "fichier", "import": str(recue.uuid), "titre": "Hymne"}
        droits.ouvrir_formation(self.camille, self.big_band)
        self.a_venir(ensemble=self.big_band, proprietaire=self.admin, elements=[element], titre="Bal")
        self.a_venir(self.swing, proprietaire=self.camille, elements=[element], titre="Chez moi")
        _changements, perdus = self.changer(self.camille, formations=[self.harmonie])
        self.assertEqual(
            {perte.titre: perte.phrases for perte in perdus},
            {
                "Bal": ("Cette setlist ne sera plus visible pour Camille.",),
                "Chez moi": ("« Swing » et « Hymne » ne seront plus visibles pour Camille.",),
            },
        )

    def test_beaucoup_de_morceaux(self):
        oeuvres = [creer_oeuvre(f"Air {i}", cree_par=self.admin) for i in range(8)]
        for oeuvre in oeuvres:
            self.jouer(self.big_band, oeuvre)
        self.a_venir(*oeuvres, proprietaire=self.sacha)
        _changements, [perte] = self.changer(self.sacha, formations=[])
        self.assertEqual(
            perte.phrases,
            ("« Air 0 », « Air 1 », « Air 2 », « Air 3 », « Air 4 » et 3 autres morceaux ne seront plus visibles pour Sacha.",),
        )

    def test_un_simple_utilisateur_ne_lit_que_ce_qu_il_voit(self):
        """Camille retire son morceau : la setlist personnelle de Dominique est signalée, sans dire à qui ni quand."""
        valse = creer_oeuvre("Valse", cree_par=self.camille)
        ligne = self.jouer(self.harmonie, valse, cree_par=self.camille)
        secretes = [self.a_venir(valse, titre=titre, proprietaire=self.dominique) for titre in ("Mes solos", "Mes duos")]
        [perte] = self.retirer(ligne, par=self.camille)
        self.assertEqual(perte, pertes.Perte(pertes.SETLIST_CACHEE, None, "", ("« Valse » ne sera plus visible pour une autre personne.",)))
        # Dans une setlist de la formation, il nomme ceux qu'il y voit : ici, qui y a un pupitre.
        for setlist in secretes:
            corbeille.mettre_a_la_corbeille(setlist, par=None, via="web")
        droits.ouvrir_formation(self.sacha, self.harmonie)
        creer_pupitre(self.harmonie, self.dominique, "Trompette")
        self.a_venir(valse, ensemble=self.harmonie, proprietaire=self.dominique)
        [perte] = self.retirer(ligne, par=self.camille)
        self.assertEqual(perte.phrases, ("« Valse » ne sera plus visible pour Dominique et une autre personne.",))

    def test_une_autre_setlist_le_montrait(self):
        """
        Le constat de la relecture : la vieille setlist de l'administrateur ouvre « Swing » à l'harmonie ; Camille l'a
        reprise dans la sienne, demain. Jeter la vieille, en retirer « Swing » ou la changer de formation la troue.
        """
        vieille = self.setlist(self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.admin)
        self.a_venir(self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.camille)
        attendu = [("Répétition", ("« Swing » ne sera plus visible pour Camille et Dominique.",))]

        def enregistrer(**champs):
            return lambda: enregistrer_setlist({"uuid": str(vieille.uuid)} | champs, par=self.admin, via="web")

        restants = vieille.elements[:1]
        for cas, geste, nouveaux in (
            ("jetée", lambda: corbeille.mettre_a_la_corbeille(Setlist.objects.get(pk=vieille.pk), par=self.admin, via="web"), ()),
            ("morceau retiré", enregistrer(elements=restants), restants),
            ("autre formation", enregistrer(ensemble=self.big_band), ()),
        ):
            with self.subTest(cas):
                quittent = pertes.qui_quittent(vieille.elements, nouveaux)
                trouvees = pertes.essayer(geste, par=self.admin, confirme=False, morceaux=quittent, setlist=vieille)[1]
                self.assertEqual([(perte.titre, perte.phrases) for perte in trouvees], attendu)
                self.assertEqual(Setlist.objects.get(pk=vieille.pk).revision, vieille.revision)

    def test_la_setlist_qu_on_change_ne_compte_pas(self):
        """Elle est à venir, et la seule à montrer « Swing » : le retirer, ou la jeter, est le geste voulu."""
        concert = self.a_venir(self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.admin)
        for restants in (concert.elements[:1], ()):
            quittent = pertes.qui_quittent(concert.elements, restants)
            with self.assertNumQueries(3):  # le point de sauvegarde, et les setlists à venir
                self.assertEqual(pertes.essayer(lambda: None, par=self.admin, confirme=False, morceaux=quittent, setlist=concert), (None, []))
        with self.assertNumQueries(2):  # rien ne la quitte
            pertes.essayer(lambda: None, par=self.admin, confirme=False, morceaux=set(), setlist=concert)

    def test_au_repertoire_personne_ne_perd_rien(self):
        """Le cas de tous les jours : la répétition et le concert ont les mêmes morceaux, au répertoire. Six requêtes."""
        concert = self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.admin)
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.camille)
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.admin)  # celle-ci le montre à elle seule
        quittent = pertes.qui_quittent(concert.elements)
        with self.assertNumQueries(6):
            pertes.essayer(lambda: None, par=self.admin, confirme=False, morceaux=quittent, setlist=concert)

    def test_l_auteur_ne_voit_plus_la_formation(self):
        """Sa setlist y est toujours, et le morceau au répertoire : lui seul le perd."""
        vieille = self.setlist(self.marche, proprietaire=self.admin)
        self.partager(self.sacha, self.admin)
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.sacha)
        jeter = lambda: corbeille.mettre_a_la_corbeille(vieille, par=self.admin, via="web")  # noqa: E731
        [perte] = pertes.essayer(
            jeter, par=self.admin, confirme=False, morceaux=pertes.qui_quittent(vieille.elements), setlist=vieille
        )[1]
        self.assertEqual(perte.phrases, ("« Marche » ne sera plus visible pour Sacha.",))

    def test_un_morceau_entier_a_la_corbeille(self):
        """Il disparaît pour tout le monde, administrateurs compris : même leur site ne le leur ouvre plus."""
        self.a_venir(self.marche, ensemble=self.harmonie, proprietaire=self.camille)
        self.a_venir(self.swing, ensemble=self.big_band, proprietaire=self.admin, titre="Bal")
        jeter = lambda: corbeille.mettre_a_la_corbeille(self.marche, par=self.admin, via="web")  # noqa: E731
        [perte] = pertes.essayer(jeter, par=self.admin, confirme=False, morceaux={str(self.marche.uuid)})[1]
        self.assertEqual((perte.titre, perte.phrases), ("Répétition", ("« Marche » ne sera plus visible pour Camille, Dominique et vous.",)))

    def test_sans_setlist_a_venir_rien_a_lire(self):
        with CaptureQueriesContext(connection) as seul:
            corbeille.mettre_a_la_corbeille(self.ligne_swing, par=self.admin, via="web")
        with CaptureQueriesContext(connection) as avec:
            self.retirer(self.ligne_marche)
        self.assertLessEqual(len(avec), len(seul) + 3)
