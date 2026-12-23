"""
Les droits (§4.7) : ce que voit un compte, ce qu'il peut supprimer, restaurer, remplacer ou modifier.

Trois comptes : l'administrateur ; Camille, simple utilisatrice de l'harmonie ; Sacha, simple utilisateur du
big band. L'application de ces droits dans les pages, l'API et le tirage a ses propres tests.
"""
import datetime
import uuid

from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from bibliotheque import corbeille, droits
from bibliotheque.models import (
    MODELES_SYNCHRONISABLES,
    Annotation,
    ChoixPartie,
    Ensemble,
    Favori,
    Fichier,
    Historique,
    Instrument,
    Lecture,
    MorceauArchive,
    Oeuvre,
    Partie,
    Profil,
    Pupitre,
    Reglage,
    Repertoire,
    Setlist,
)
from comptes.models import EtatCompte
from comptes.services import changer_compte
from importation.models import Import
from synchro.models import Appareil

from .outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre


def element_oeuvre(oeuvre):
    return {"cle": uuid.uuid4().hex, "type": "oeuvre", "oeuvre": str(oeuvre.uuid), "note": "", "enchainer": False}


class Droits(TestCase):
    def setUp(self):
        self.admin = creer_compte("administrateur")
        self.camille = creer_compte("camille", administrateur=False)
        self.sacha = creer_compte("sacha", administrateur=False)
        self.harmonie = creer_ensemble("Harmonie")
        self.big_band = creer_ensemble("Big band")
        droits.ouvrir_formation(self.camille, self.harmonie)
        droits.ouvrir_formation(self.sacha, self.big_band)
        self.marche = creer_oeuvre("Marche", cree_par=self.admin)
        self.swing = creer_oeuvre("Swing", cree_par=self.admin)
        self.marche_trompette = creer_partie(self.marche, "Trompette", cree_par=self.admin)
        self.swing_trompette = creer_partie(self.swing, "Trompette", cree_par=self.admin)
        self.ligne_marche = self.jouer(self.harmonie, self.marche)
        self.ligne_swing = self.jouer(self.big_band, self.swing)

    def jouer(self, ensemble, oeuvre, cree_par=None):
        ligne = Repertoire(ensemble=ensemble, oeuvre=oeuvre, cree_par=cree_par)
        ligne.save()
        return ligne

    def setlist(self, *oeuvres, ensemble=None, proprietaire=None, elements=(), **champs):
        setlist = Setlist(titre="Concert", ensemble=ensemble, proprietaire=proprietaire, **champs)
        setlist.elements = [element_oeuvre(oeuvre) for oeuvre in oeuvres] + list(elements)
        setlist.save()
        return setlist

    def importer(self, compte, nom="recu.pdf"):
        return Import.objects.create(nom_origine=nom, source="tablette", utilisateur=compte)

    def partager(self, un, autre):
        EtatCompte.de(un).partage_avec.add(EtatCompte.de(autre))

    def assertVoit(self, compte, modele, *objets, tablette=False):
        """Exactement ces objets, et est_visible() répond comme visibles()."""
        vus = set(droits.visibles(compte, modele, tablette=tablette))
        self.assertEqual(vus, set(objets))
        for objet in modele.objects.all():
            self.assertEqual(droits.est_visible(compte, objet, tablette=tablette), objet in vus, objet)

    def assertPermis(self, compte, objet):
        self.assertIsNone(droits.refus_de_suppression(compte, objet))
        self.assertTrue(droits.peut_supprimer(compte, objet))
        droits.verifier_suppression(compte, objet)

    def assertInterdit(self, compte, objet, contient="seul l'administrateur"):
        self.assertFalse(droits.peut_supprimer(compte, objet))
        with self.assertRaises(droits.ActionInterdite) as refus:
            droits.verifier_suppression(compte, objet)
        self.assertIn(contient, str(refus.exception))


class RoleTests(Droits):
    def test_administrateur(self):
        self.assertTrue(droits.est_administrateur(self.admin))
        self.assertFalse(droits.est_administrateur(self.camille))
        self.assertFalse(droits.est_administrateur(None))
        self.assertFalse(droits.est_administrateur(AnonymousUser()))

    def test_role_relu_a_chaque_question(self):
        """Un compte rétrogradé ou désactivé ailleurs perd ses droits tout de suite, même tenu en mémoire."""
        EtatCompte.objects.filter(utilisateur=self.admin).update(administrateur=False)
        self.assertFalse(droits.est_administrateur(self.admin))
        EtatCompte.objects.filter(utilisateur=self.admin).update(administrateur=True)
        type(self.admin).objects.filter(pk=self.admin.pk).update(is_active=False)
        self.assertFalse(droits.est_administrateur(self.admin))
        self.assertVoit(self.admin, Oeuvre)
        self.assertInterdit(self.admin, self.marche, "Connectez-vous")

    def test_compte_sans_role_ne_voit_rien(self):
        EtatCompte.objects.filter(utilisateur=self.camille).delete()
        self.assertVoit(self.camille, Oeuvre)
        self.assertVoit(self.camille, Instrument)
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk})
        self.assertEqual(droits.cercle(None), set())

    def test_cercle_et_comptes_visibles(self):
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk})
        self.partager(self.camille, self.sacha)
        self.assertEqual(droits.cercle(self.camille), {self.camille.pk, self.sacha.pk})
        self.assertEqual(droits.cercle(self.sacha), {self.camille.pk, self.sacha.pk})
        self.assertEqual(list(droits.comptes_visibles(self.camille)), [self.camille, self.sacha])
        self.assertEqual(list(droits.comptes_visibles(self.admin)), [self.admin, self.camille, self.sacha])
        type(self.sacha).objects.filter(pk=self.sacha.pk).update(is_active=False)
        self.assertEqual(list(droits.comptes_visibles(self.camille)), [self.camille])

    def test_auteur(self):
        self.assertEqual(droits.auteur(self.camille), self.camille)
        self.assertIsNone(droits.auteur(None))
        self.assertIsNone(droits.auteur(AnonymousUser()))

    def test_page_reservee(self):
        @droits.administrateur_requis
        def page(request):
            return HttpResponse("ouverte")

        requete = RequestFactory().get("/comptes/")
        requete.user = AnonymousUser()
        self.assertEqual(page(requete).status_code, 302)  # d'abord se connecter
        requete.user = self.camille
        with self.assertRaises(droits.AccesReserve):
            page(requete)
        requete.user = self.admin
        self.assertEqual(page(requete).content, b"ouverte")


class VisibiliteTests(Droits):
    def test_chaque_modele_synchronisable_a_sa_regle(self):
        for modele in (*MODELES_SYNCHRONISABLES, Fichier, Historique, Import, Appareil):
            for compte in (self.admin, self.camille):
                for tablette in (False, True):
                    with self.subTest(modele=modele.__name__, compte=compte.username, tablette=tablette):
                        droits.visibles(compte, modele, tablette=tablette).count()
        with self.assertRaisesMessage(TypeError, "bibliotheque.droits"):
            droits.visibles(self.camille, Reglage)
        with self.assertRaises(TypeError):
            droits.visibles(self.admin, Reglage)

    def test_ce_que_jouent_les_formations_ouvertes(self):
        self.assertVoit(self.camille, Ensemble, self.harmonie)
        self.assertVoit(self.camille, Repertoire, self.ligne_marche)
        self.assertVoit(self.camille, Oeuvre, self.marche)
        self.assertVoit(self.camille, Partie, self.marche_trompette)
        self.assertVoit(self.camille, Fichier, self.marche_trompette.fichier)
        self.assertVoit(self.sacha, Oeuvre, self.swing)
        self.assertVoit(self.admin, Oeuvre, self.marche, self.swing)
        self.assertVoit(self.admin, Fichier, self.marche_trompette.fichier, self.swing_trompette.fichier)
        self.assertEqual(droits.visibles(self.camille, Instrument).count(), Instrument.objects.count())

    def test_objet_a_la_corbeille(self):
        """La corbeille est comprise : les tablettes doivent recevoir les suppressions."""
        corbeille.mettre_a_la_corbeille(self.marche_trompette, par=self.admin, via="web")
        self.assertVoit(self.camille, Partie, self.marche_trompette)
        # Une ligne retirée du répertoire reste visible, mais n'ouvre plus le morceau.
        corbeille.mettre_a_la_corbeille(self.ligne_marche, par=self.admin, via="web")
        self.assertVoit(self.camille, Repertoire, self.ligne_marche)
        self.assertVoit(self.camille, Oeuvre)

    def test_ce_qu_on_a_ajoute_soi_meme(self):
        solo = creer_oeuvre("Solo", cree_par=self.camille)
        # Une partition ajoutée au morceau d'un autre : on voit le morceau et toutes ses parties.
        ajoutee = creer_partie(self.swing, "Clarinette", cree_par=self.camille)
        self.assertVoit(self.camille, Oeuvre, self.marche, solo, self.swing)
        self.assertVoit(self.camille, Partie, self.marche_trompette, self.swing_trompette, ajoutee)
        # À la corbeille, elle n'ouvre plus le morceau, mais son auteur la retrouve.
        corbeille.mettre_a_la_corbeille(ajoutee, par=self.camille, via="web")
        self.assertVoit(self.camille, Oeuvre, self.marche, solo)
        self.assertVoit(self.camille, Partie, self.marche_trompette, ajoutee)

    def test_setlist_d_une_formation_ouverte(self):
        """Une setlist de l'harmonie ouvre ce qu'elle joue, même hors du répertoire et quel que soit son auteur."""
        setlist = self.setlist(self.swing, ensemble=self.harmonie, proprietaire=self.admin)
        self.assertVoit(self.camille, Setlist, setlist)
        self.assertVoit(self.camille, Oeuvre, self.marche, self.swing)
        self.assertVoit(self.camille, Partie, self.marche_trompette, self.swing_trompette)
        corbeille.mettre_a_la_corbeille(setlist, par=self.admin, via="web")
        self.assertVoit(self.camille, Setlist, setlist)
        self.assertVoit(self.camille, Oeuvre, self.marche)

    def test_setlist_personnelle_d_un_autre_compte(self):
        """Sans formation : visible, avec ce qu'elle joue, dans le cercle de partage seulement."""
        de_sacha = self.setlist(self.swing, proprietaire=self.sacha)
        self.assertVoit(self.camille, Setlist)
        self.partager(self.camille, self.sacha)
        self.assertVoit(self.camille, Setlist, de_sacha)
        self.assertVoit(self.camille, Oeuvre, self.marche, self.swing)
        # Le cercle n'ouvre pas les setlists d'une formation fermée.
        self.setlist(self.swing, ensemble=self.big_band, proprietaire=self.sacha)
        self.assertVoit(self.camille, Setlist, de_sacha)

    def test_ma_propre_setlist_ne_rouvre_rien(self):
        """Une copie de la setlist du big band, gardée sans formation, ne doit pas annuler le retrait."""
        copie = self.setlist(self.swing, proprietaire=self.camille)
        self.assertVoit(self.camille, Setlist, copie)  # la setlist reste : rien n'est effacé
        self.assertVoit(self.camille, Oeuvre, self.marche)
        self.assertVoit(self.camille, Partie, self.marche_trompette)
        dans_le_groupe_ferme = self.setlist(self.swing, ensemble=self.big_band, proprietaire=self.camille)
        self.assertVoit(self.camille, Setlist, copie, dans_le_groupe_ferme)
        self.assertVoit(self.camille, Oeuvre, self.marche)

    def test_la_setlist_d_un_utilisateur_n_ouvre_que_ce_qu_il_voit_lui_meme(self):
        """Fermer un groupe à Camille ferme aussi ce que ses setlists en montraient, à elle comme aux autres."""
        droits.ouvrir_formation(self.sacha, self.harmonie)
        droits.ouvrir_formation(self.camille, self.big_band)
        solo = creer_oeuvre("Solo", cree_par=self.camille)
        liste = self.setlist(self.swing, solo, ensemble=self.harmonie, proprietaire=self.camille)
        droits.fermer_formation(self.sacha, self.big_band)
        self.assertVoit(self.sacha, Oeuvre, self.marche, self.swing, solo)
        droits.fermer_formation(self.camille, self.big_band)
        self.assertVoit(self.camille, Oeuvre, self.marche, solo)
        self.assertVoit(self.sacha, Oeuvre, self.marche, solo)
        # Un administrateur, lui, ouvre ce qu'il met dans une setlist de l'harmonie ; elle le revoit, et ses setlists aussi.
        de_l_admin = self.setlist(self.swing, ensemble=self.harmonie, proprietaire=self.admin)
        self.assertVoit(self.camille, Oeuvre, self.marche, solo, self.swing)
        corbeille.mettre_a_la_corbeille(de_l_admin, par=self.admin, via="web")
        self.assertVoit(self.camille, Oeuvre, self.marche, solo)
        # Un administrateur rétrogradé n'ouvre plus que ce qu'il voit lui-même.
        liste.proprietaire = self.admin
        liste.save()
        self.assertVoit(self.camille, Oeuvre, self.marche, self.swing, solo)
        EtatCompte.objects.filter(utilisateur=self.admin).update(administrateur=False)
        self.assertVoit(self.camille, Oeuvre, self.marche, solo, self.swing)  # il a lui-même ajouté Swing
        for objet in (self.swing, self.swing_trompette):
            objet.cree_par = None
            objet.save()
        self.assertVoit(self.camille, Oeuvre, self.marche, solo)

    def test_ce_qu_un_administrateur_montre_a_l_auteur_compte_dans_ses_setlists(self):
        """L'administratrice prête à Camille une setlist sans formation : Camille voit Swing, donc ses collègues aussi."""
        droits.ouvrir_formation(self.sacha, self.harmonie)
        droits.fermer_formation(self.sacha, self.big_band)
        self.partager(self.camille, self.admin)
        recu = self.importer(self.admin)
        fichier = {"cle": "f", "type": "fichier", "import": str(recu.uuid), "titre": "Reçue"}
        pretee = self.setlist(self.swing, proprietaire=self.admin, elements=[fichier])
        self.setlist(self.swing, ensemble=self.harmonie, proprietaire=self.camille, elements=[fichier])
        for compte in (self.camille, self.sacha):
            self.assertVoit(compte, Oeuvre, self.marche, self.swing)
            self.assertVoit(compte, Import, recu)
        corbeille.mettre_a_la_corbeille(pretee, par=self.admin, via="web")
        for compte in (self.camille, self.sacha):
            self.assertVoit(compte, Oeuvre, self.marche)
        # Prêtée par un simple utilisateur, elle ne suffit pas : c'est la règle des deux copies.
        lou = creer_compte("lou", administrateur=False)
        droits.ouvrir_formation(lou, self.big_band)
        self.partager(self.camille, lou)
        self.setlist(self.swing, proprietaire=lou)
        self.assertVoit(self.camille, Oeuvre, self.marche, self.swing)
        self.assertVoit(self.sacha, Oeuvre, self.marche)

    def test_deux_copies_ne_se_rouvrent_pas_l_une_l_autre(self):
        """Camille et Sacha partagent, et gardent chacun une copie : le big band fermé aux deux l'est vraiment."""
        self.partager(self.camille, self.sacha)
        droits.ouvrir_formation(self.camille, self.big_band)
        for compte in (self.camille, self.sacha):
            self.setlist(self.swing, proprietaire=compte)
        for compte in (self.camille, self.sacha):
            droits.fermer_formation(compte, self.big_band)
        self.assertVoit(self.camille, Oeuvre, self.marche)
        self.assertVoit(self.sacha, Oeuvre)

    def test_partition_recue_dans_la_setlist_d_un_utilisateur(self):
        """Même règle que pour une œuvre : la citer n'ouvre pas la partition reçue d'un autre."""
        de_l_admin, de_camille = self.importer(self.admin), self.importer(self.camille, "mien.pdf")
        droits.ouvrir_formation(self.sacha, self.harmonie)
        elements = [
            {"cle": f"e{i}", "type": "fichier", "import": str(recu.uuid), "titre": "Reçue", "note": "", "enchainer": False}
            for i, recu in enumerate((de_l_admin, de_camille))
        ]
        self.setlist(ensemble=self.harmonie, proprietaire=self.camille, elements=elements)
        self.assertVoit(self.camille, Import, de_camille)
        self.assertVoit(self.sacha, Import, de_camille)

    def test_partition_recue_citee_par_une_setlist_visible(self):
        """Les tablettes jouent une partition reçue avant qu'elle soit rangée : son import se lit avec la setlist."""
        recu, autre = self.importer(self.sacha), self.importer(self.sacha, "autre.pdf")
        mien = self.importer(self.camille, "mien.pdf")
        self.assertVoit(self.camille, Import, mien)
        fichier = {"cle": "e1", "type": "fichier", "import": str(recu.uuid), "titre": "Reçue", "note": "", "enchainer": False}
        self.setlist(ensemble=self.harmonie, proprietaire=self.admin, elements=[fichier])
        self.assertVoit(self.camille, Import, mien, recu)
        self.assertVoit(self.admin, Import, mien, recu, autre)
        self.assertFalse(droits.peut_traiter_import(self.camille, recu))  # lire, pas ranger
        self.assertTrue(droits.peut_traiter_import(self.camille, mien))
        self.assertTrue(droits.peut_traiter_import(self.admin, recu))

    def test_objets_personnels(self):
        """Annotations, favoris, choix, lectures et archivages : au cercle seulement, même pour l'administrateur."""
        objets = [
            Annotation(utilisateur=self.camille, partie=self.marche_trompette, page=0, type="trait", donnees={"points": []}),
            Favori(utilisateur=self.camille, oeuvre=self.marche),
            ChoixPartie(utilisateur=self.camille, oeuvre=self.marche),
            Lecture(utilisateur=self.camille, partie=self.marche_trompette),
            MorceauArchive(utilisateur=self.camille, ensemble=self.harmonie, oeuvre=self.marche),
        ]
        self.assertEqual({type(objet) for objet in objets}, set(droits.PERSONNELS))
        for objet in objets:
            objet.save()
            self.assertVoit(self.camille, type(objet), objet)
            self.assertVoit(self.sacha, type(objet))
            self.assertVoit(self.admin, type(objet))
        self.partager(self.camille, self.admin)
        for objet in objets:
            self.assertVoit(self.admin, type(objet), objet)
            self.assertVoit(self.sacha, type(objet))

    def test_pupitres_et_profils(self):
        a_moi = creer_pupitre(self.harmonie, self.camille, "Trompette")
        voisin = creer_pupitre(self.harmonie, self.sacha, "Tuba")
        ailleurs = creer_pupitre(self.big_band, self.sacha, "Tuba")
        self.assertVoit(self.camille, Pupitre, a_moi, voisin)
        self.assertVoit(self.admin, Pupitre, a_moi, voisin, ailleurs)
        self.assertVoit(self.camille, Profil, self.camille.profil)
        self.assertEqual(droits.visibles(self.admin, Profil).count(), 3)
        # Les tablettes déjà installées n'attendent que des comptes qui partagent.
        self.assertVoit(self.camille, Pupitre, a_moi, tablette=True)
        self.assertVoit(self.admin, Pupitre, tablette=True)
        self.assertVoit(self.admin, Profil, self.admin.profil, tablette=True)
        self.partager(self.camille, self.sacha)
        self.assertVoit(self.camille, Pupitre, a_moi, voisin, tablette=True)
        self.assertVoit(self.camille, Profil, self.camille.profil, self.sacha.profil, tablette=True)

    def test_setlists_sur_la_tablette_d_un_administrateur(self):
        personnelle = self.setlist(proprietaire=self.camille)
        du_groupe = self.setlist(ensemble=self.harmonie, proprietaire=self.camille)
        orpheline = self.setlist()
        self.assertVoit(self.admin, Setlist, personnelle, du_groupe, orpheline)
        self.assertVoit(self.admin, Setlist, du_groupe, orpheline, tablette=True)
        self.partager(self.admin, self.camille)
        self.assertVoit(self.admin, Setlist, personnelle, du_groupe, orpheline, tablette=True)

    def test_historique_et_appareils(self):
        ligne = Historique.objects.create(action="modifier", resume="a", utilisateur=self.camille)
        autre = Historique.objects.create(action="modifier", resume="b", utilisateur=self.sacha)
        systeme = Historique.objects.create(action="modifier", resume="c")
        self.assertVoit(self.camille, Historique, ligne)
        self.assertVoit(self.admin, Historique, ligne, autre, systeme)
        tablette = Appareil.objects.create(nom="Tablette", utilisateur=self.camille, jeton_empreinte="0" * 64)
        self.assertVoit(self.camille, Appareil, tablette)
        self.assertVoit(self.sacha, Appareil)
        self.assertVoit(self.admin, Appareil, tablette)


class SuppressionTests(Droits):
    def test_l_administrateur_supprime_tout_sauf_les_objets_personnels(self):
        annotation = Annotation(utilisateur=self.camille, partie=self.marche_trompette, page=0, type="trait", donnees={})
        annotation.save()
        setlist = self.setlist(proprietaire=self.camille)
        for objet in (self.marche, self.marche_trompette, self.harmonie, self.ligne_marche, setlist,
                      creer_pupitre(self.harmonie, self.camille, "Trompette")):
            self.assertPermis(self.admin, objet)
        self.assertInterdit(self.admin, annotation, "elle seule")
        self.assertPermis(self.camille, annotation)

    def test_morceau(self):
        self.assertInterdit(self.camille, self.marche, "l'archiver pour vous")
        self.assertInterdit(self.camille, creer_oeuvre("Auteur inconnu"))
        mien = creer_oeuvre("Mien", cree_par=self.camille)
        creer_partie(mien, "Trompette", cree_par=self.camille)
        self.jouer(self.harmonie, mien, cree_par=self.camille)
        self.setlist(mien, proprietaire=self.camille)
        self.assertPermis(self.camille, mien)
        self.assertInterdit(self.sacha, mien)

    def test_mon_morceau_dont_un_autre_se_sert(self):
        def partie(oeuvre):
            creer_partie(oeuvre, "Clarinette", cree_par=self.sacha)

        def repertoire(oeuvre):
            self.jouer(self.harmonie, oeuvre, cree_par=self.sacha)

        def annotation(oeuvre):
            Annotation(utilisateur=self.sacha, partie=creer_partie(oeuvre, cree_par=self.camille), page=0, type="trait", donnees={}).save()

        def setlist(oeuvre):
            self.setlist(oeuvre, proprietaire=self.sacha)

        def setlist_orpheline(oeuvre):
            self.setlist(oeuvre)

        for usage in (partie, repertoire, annotation, setlist, setlist_orpheline):
            with self.subTest(usage=usage.__name__):
                oeuvre = creer_oeuvre(cree_par=self.camille)
                self.assertPermis(self.camille, oeuvre)
                usage(oeuvre)
                self.assertInterdit(self.camille, oeuvre, "Quelqu'un d'autre se sert de ce morceau")
                self.assertPermis(self.admin, oeuvre)

    def test_partition(self):
        mienne = creer_partie(self.marche, "Clarinette", cree_par=self.camille)
        self.assertPermis(self.camille, mienne)
        self.assertInterdit(self.camille, self.marche_trompette)
        self.assertInterdit(self.sacha, mienne)
        Annotation(utilisateur=self.camille, partie=mienne, page=0, type="trait", donnees={}).save()
        self.assertPermis(self.camille, mienne)
        Annotation(utilisateur=self.sacha, partie=mienne, page=0, type="trait", donnees={}).save()
        self.assertInterdit(self.camille, mienne, "a annoté cette partition")

    def test_formation(self):
        mienne = creer_ensemble("Quatuor", cree_par=self.camille)
        self.assertInterdit(self.camille, mienne)  # fermée : elle ne la voit pas
        droits.ouvrir_formation(self.camille, mienne)
        self.assertPermis(self.camille, mienne)
        self.assertTrue(droits.peut_modifier_formation(self.camille, mienne))
        self.assertInterdit(self.camille, self.harmonie)
        self.assertFalse(droits.peut_modifier_formation(self.camille, self.harmonie))
        self.assertTrue(droits.peut_modifier_formation(self.admin, self.harmonie))
        self.assertFalse(droits.peut_modifier_formation(None, creer_ensemble()))

    def test_ligne_de_repertoire(self):
        self.assertInterdit(self.camille, self.ligne_marche, "l'archiver pour vous")
        mienne = self.jouer(self.harmonie, creer_oeuvre(), cree_par=self.camille)
        self.assertPermis(self.camille, mienne)
        droits.fermer_formation(self.camille, self.harmonie)
        self.assertInterdit(self.camille, mienne)
        # Dans la formation qu'elle a créée, elle retire tout.
        quatuor = creer_ensemble("Quatuor", cree_par=self.camille)
        droits.ouvrir_formation(self.camille, quatuor)
        self.assertPermis(self.camille, self.jouer(quatuor, self.marche, cree_par=self.sacha))

    def test_pupitre(self):
        self.assertPermis(self.camille, creer_pupitre(self.harmonie, self.camille, "Trompette"))
        self.assertInterdit(self.camille, creer_pupitre(self.harmonie, self.sacha, "Tuba"))
        quatuor = creer_ensemble("Quatuor", cree_par=self.camille)
        droits.ouvrir_formation(self.camille, quatuor)
        self.assertPermis(self.camille, creer_pupitre(quatuor, self.sacha, "Tuba"))

    def test_setlist(self):
        mienne = self.setlist(proprietaire=self.camille)
        partagee = self.setlist(ensemble=self.harmonie, proprietaire=self.sacha)
        self.assertPermis(self.camille, mienne)
        self.assertInterdit(self.camille, partagee, "l'administrateur peut la supprimer")
        self.assertTrue(droits.peut_modifier_setlist(self.camille, mienne))
        self.assertFalse(droits.peut_modifier_setlist(self.camille, partagee))
        self.assertTrue(droits.peut_modifier_setlist(self.admin, partagee))
        self.assertFalse(droits.peut_modifier_setlist(None, self.setlist()))

    def test_objets_personnels(self):
        favori = Favori(utilisateur=self.sacha, oeuvre=self.marche)
        choix = ChoixPartie(utilisateur=self.sacha, oeuvre=self.marche)
        self.assertInterdit(self.camille, favori, "elle seule")
        self.assertInterdit(self.camille, choix, "elle seule")
        self.assertPermis(self.sacha, favori)
        # « Revenir à l'automatique » reste possible pour quelqu'un avec qui on partage (page d'un morceau).
        self.partager(self.camille, self.sacha)
        self.assertPermis(self.camille, choix)
        self.assertPermis(self.admin, choix)
        self.assertInterdit(self.camille, favori, "elle seule")

    def test_type_sans_regle_reserve_a_l_administrateur(self):
        instrument = Instrument.objects.first()
        self.assertInterdit(self.camille, instrument, "Seul l'administrateur")
        self.assertPermis(self.admin, instrument)


class RestaurationTests(Droits):
    def test_ce_qu_on_a_supprime_soi_meme(self):
        mien = creer_oeuvre("Mien", cree_par=self.camille)
        partie = creer_partie(mien, "Trompette", cree_par=self.camille)
        corbeille.mettre_a_la_corbeille(mien, par=self.camille, via="web")
        for objet in (mien, partie):
            objet.refresh_from_db()
            self.assertTrue(droits.peut_restaurer(self.camille, objet))
            droits.verifier_restauration(self.camille, objet)
            self.assertFalse(droits.peut_restaurer(self.sacha, objet))
            self.assertTrue(droits.peut_restaurer(self.admin, objet))

    def test_ce_qu_un_autre_a_ajoute(self):
        corbeille.mettre_a_la_corbeille(self.marche_trompette, par=self.admin, via="web")
        self.marche_trompette.refresh_from_db()
        with self.assertRaises(droits.ActionInterdite) as refus:
            droits.verifier_restauration(self.camille, self.marche_trompette)
        self.assertIn("seul l'administrateur peut la restaurer", str(refus.exception))

    def test_ne_fait_pas_revenir_le_morceau_supprime_par_un_autre(self):
        """Restaurer sa partition ferait aussi revenir le morceau, que l'administrateur a supprimé ensuite."""
        mienne = creer_partie(self.marche, "Clarinette", cree_par=self.camille)
        corbeille.mettre_a_la_corbeille(mienne, par=self.camille, via="web")
        mienne.refresh_from_db()
        self.assertTrue(droits.peut_restaurer(self.camille, mienne))
        corbeille.mettre_a_la_corbeille(self.marche, par=self.admin, via="web")
        with self.assertRaises(droits.ActionInterdite) as refus:
            droits.verifier_restauration(self.camille, mienne)
        self.assertIn("demandez à l'administrateur", str(refus.exception))
        self.assertNotIn("Marche", str(refus.exception))
        self.assertTrue(droits.peut_restaurer(self.admin, mienne))
        self.marche.refresh_from_db()
        self.assertFalse(droits.peut_restaurer(self.camille, self.marche))

    def test_partition_partie_dans_le_lot_du_morceau_d_un_autre(self):
        mienne = creer_partie(self.marche, "Clarinette", cree_par=self.camille)
        corbeille.mettre_a_la_corbeille(self.marche, par=self.admin, via="web")
        mienne.refresh_from_db()
        self.assertFalse(droits.peut_restaurer(self.camille, mienne))

    def test_setlist_dont_la_formation_est_a_la_corbeille(self):
        """La setlist revient seule, sans la formation supprimée par l'administrateur."""
        setlist = self.setlist(ensemble=self.harmonie, proprietaire=self.camille)
        corbeille.mettre_a_la_corbeille(setlist, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(self.harmonie, par=self.admin, via="web")
        setlist.refresh_from_db()
        self.assertTrue(droits.peut_restaurer(self.camille, setlist))
        corbeille.restaurer(setlist, par=self.camille, via="web")
        self.harmonie.refresh_from_db()
        self.assertTrue(self.harmonie.supprime)

    def test_morceau_archive_dont_la_formation_est_partie(self):
        """Désarchivé puis formation supprimée : le remettre archivé ferait revenir la formation."""
        archive = MorceauArchive(utilisateur=self.camille, ensemble=self.harmonie, oeuvre=self.marche)
        archive.save()
        corbeille.mettre_a_la_corbeille(archive, par=self.camille, via="web")
        archive.refresh_from_db()
        self.assertTrue(droits.peut_restaurer(self.camille, archive))
        corbeille.mettre_a_la_corbeille(self.harmonie, par=self.admin, via="web")
        archive = MorceauArchive.objects.get(pk=archive.pk)
        self.assertFalse(droits.peut_restaurer(self.camille, archive))


class RemplacementTests(Droits):
    def test_remplacer_le_pdf(self):
        mienne = creer_partie(self.marche, "Clarinette", cree_par=self.camille)
        self.assertTrue(droits.peut_remplacer(self.camille, mienne))
        droits.verifier_remplacement(self.camille, mienne)
        self.assertTrue(droits.peut_remplacer(self.admin, mienne))
        for partie in (self.marche_trompette, creer_partie(self.marche, "Tuba")):
            self.assertFalse(droits.peut_remplacer(self.camille, partie))
            with self.assertRaises(droits.ActionInterdite) as refus:
                droits.verifier_remplacement(self.camille, partie)
            self.assertIn("en ajouter une autre à côté", str(refus.exception))
        self.assertFalse(droits.peut_remplacer(None, creer_partie(self.marche, "Tuba")))


class FormationsOuvertesTests(Droits):
    def revision_droits(self, compte):
        return EtatCompte.objects.get(utilisateur=compte).revision_droits

    def test_ajouter_un_pupitre(self):
        self.assertTrue(droits.peut_ajouter_pupitre(self.camille, self.harmonie, self.camille))
        droits.verifier_pupitre(self.camille, self.harmonie, self.camille)
        with self.assertRaisesMessage(droits.ActionInterdite, "pas ouverte pour vous"):
            droits.verifier_pupitre(self.camille, self.big_band, self.camille)
        with self.assertRaisesMessage(droits.ActionInterdite, "pour vous seulement"):
            droits.verifier_pupitre(self.camille, self.harmonie, self.sacha)
        # Même dans sa propre formation : un pupitre ouvrirait la formation à quelqu'un d'autre.
        quatuor = creer_ensemble("Quatuor", cree_par=self.camille)
        droits.ouvrir_formation(self.camille, quatuor)
        self.assertFalse(droits.peut_ajouter_pupitre(self.camille, quatuor, self.sacha))
        self.assertTrue(droits.peut_ajouter_pupitre(self.admin, self.big_band, self.camille))

    def test_ouvrir_puis_fermer(self):
        avant, de_sacha = self.revision_droits(self.camille), self.revision_droits(self.sacha)
        self.assertTrue(droits.ouvrir_formation(self.camille, self.big_band))
        ouverte = self.revision_droits(self.camille)
        self.assertGreater(ouverte, avant)
        self.assertVoit(self.camille, Ensemble, self.harmonie, self.big_band)
        self.assertVoit(self.camille, Oeuvre, self.marche, self.swing)
        self.assertFalse(droits.ouvrir_formation(self.camille, self.big_band))  # déjà ouverte
        self.assertEqual(self.revision_droits(self.camille), ouverte)
        self.assertTrue(droits.fermer_formation(self.camille, self.big_band))
        self.assertGreater(self.revision_droits(self.camille), ouverte)
        self.assertVoit(self.camille, Oeuvre, self.marche)
        self.assertEqual(self.revision_droits(self.sacha), de_sacha)  # les autres comptes ne refont rien

    def test_les_autres_perdent_ce_que_ses_setlists_leur_ouvraient(self):
        """Fermer le big band à Sacha retire Swing à Camille, qui le voyait par lui : sa tablette le rend aussi."""
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.setlist(self.swing, ensemble=self.harmonie, proprietaire=self.sacha)
        avant = self.revision_droits(self.camille), self.revision_droits(self.admin)
        droits.fermer_formation(self.sacha, self.big_band)
        self.assertGreater(self.revision_droits(self.camille), avant[0])
        self.assertEqual(self.revision_droits(self.admin), avant[1])
        fermee = self.revision_droits(self.camille)
        droits.ouvrir_formation(self.sacha, self.big_band)  # et le retour
        self.assertGreater(self.revision_droits(self.camille), fermee)
        # Même effet quand son rôle change.
        avant = self.revision_droits(self.camille)
        changer_compte(self.sacha, par=self.admin, formations=[self.harmonie])
        self.assertGreater(self.revision_droits(self.camille), avant)
        avant = self.revision_droits(self.camille)
        changer_compte(self.sacha, par=self.admin, administrateur=True)
        self.assertGreater(self.revision_droits(self.camille), avant)

    def test_un_partage_change_aussi_ce_que_voient_les_autres(self):
        """Camille ne partage plus avec l'administratrice : Swing, qu'elle tenait d'elle, quitte aussi Sacha."""
        droits.ouvrir_formation(self.sacha, self.harmonie)
        droits.fermer_formation(self.sacha, self.big_band)
        changer_compte(self.admin, par=self.admin, partage_avec=[self.camille])
        self.setlist(self.swing, proprietaire=self.admin)
        self.setlist(self.swing, ensemble=self.harmonie, proprietaire=self.camille)
        self.assertVoit(self.sacha, Oeuvre, self.marche, self.swing)
        lou = creer_compte("lou", administrateur=False)
        for compte, avec in ((self.camille, []), (self.admin, [self.camille]), (self.admin, [])):  # depuis l'une ou l'autre carte
            avant, de_lou = self.revision_droits(self.sacha), self.revision_droits(lou)
            changer_compte(compte, par=self.admin, partage_avec=avec)
            self.assertGreater(self.revision_droits(self.sacha), avant)
            self.assertEqual(self.revision_droits(lou), de_lou)
        self.assertVoit(self.sacha, Oeuvre, self.marche)

    def test_sans_nouveau_tirage_complet(self):
        """Formation toute neuve, ou administrateur qui voyait déjà tout : les tablettes suivent sans tout refaire."""
        avant = self.revision_droits(self.camille), self.revision_droits(self.admin)
        droits.ouvrir_formation(self.camille, creer_ensemble("Neuve"), relever=False)
        droits.ouvrir_formation(self.admin, self.harmonie)
        droits.fermer_formation(self.admin, self.harmonie)
        self.assertEqual((self.revision_droits(self.camille), self.revision_droits(self.admin)), avant)

    def test_compte_sans_ligne_de_role(self):
        EtatCompte.objects.filter(utilisateur=self.camille).delete()
        self.assertTrue(droits.ouvrir_formation(self.camille, self.harmonie))
        self.assertVoit(self.camille, Ensemble, self.harmonie)
        self.assertFalse(droits.est_administrateur(self.camille))

    def test_faire_entrer_un_morceau(self):
        """Le morceau et ses parties reçoivent une révision neuve, sans paraître modifiés ; le reste ne bouge pas."""
        jetee = creer_partie(self.swing, "Tuba")
        corbeille.mettre_a_la_corbeille(jetee, par=self.admin, via="web")
        jamais = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
        self.swing.save(contenu=jamais)

        def etat(*objets):
            for objet in objets:
                objet.refresh_from_db()
            return [(objet.revision, objet.modifie_le_contenu) for objet in objets]

        avant = etat(self.swing, self.swing_trompette, self.marche, self.marche_trompette, jetee)
        droits.faire_entrer([self.swing])
        apres = etat(self.swing, self.swing_trompette, self.marche, self.marche_trompette, jetee)
        self.assertEqual([date for _revision, date in apres], [date for _revision, date in avant])
        self.assertGreater(apres[0][0], avant[0][0])
        self.assertGreater(apres[1][0], avant[1][0])
        self.assertEqual(apres[2:], avant[2:])


class RegardTests(Droits):
    def test_une_seule_lecture_pour_plusieurs_questions(self):
        regard = droits.Regard(self.camille)
        list(regard.visibles(Oeuvre))
        with self.assertNumQueries(2):
            list(regard.visibles(Oeuvre))
            list(regard.visibles(Partie))

    def test_accepte_a_la_place_d_un_compte(self):
        """Une page qui montre vingt boutons « Supprimer » ne relit pas le compte vingt fois."""
        regard = droits.Regard(self.camille)
        self.assertIsNotNone(droits.refus_de_suppression(regard, self.marche))
        with self.assertNumQueries(0):
            droits.refus_de_suppression(regard, self.marche)
