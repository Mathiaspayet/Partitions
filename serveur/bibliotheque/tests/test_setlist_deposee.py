"""
Après une restauration du NAS, une setlist ne change jamais d'auteur, quelle que soit la tablette qui la rend la
première (architecture §4.7, §6.4.1, §12.3 règle 8 b) ; et rendue par un simple utilisateur au nom d'un autre, elle
n'ouvre rien de plus à personne avant que son auteur ou un administrateur l'ait confirmée.

Camille joue dans l'harmonie. « Swing » n'est qu'au big band : seule la setlist de l'auteur le lui ouvre.
"""
import datetime
import uuid
from types import SimpleNamespace

from django.db import connection
from django.utils import timezone

from bibliotheque import corbeille, droits, echanges, revisions
from bibliotheque.models import Historique, Reglage, Setlist
from bibliotheque.setlists import enregistrer_setlist, remplacer_fichier_recu
from synchro.models import Appareil

from .outils import creer_compte, creer_oeuvre
from .test_droits import element_oeuvre
from .test_echanges_banc import Horloge, TabletteSimulee
from .test_echanges_droits import Base


class Restauration(Base):
    def setUp(self):
        super().setUp()
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.banc = SimpleNamespace(horloge=Horloge(timezone.now()))
        self.sauvegarde = revisions.valeur_actuelle()

    def tablette(self, compte):
        appareil = Appareil.objects.create(utilisateur=compte, nom=f"Tablette de {compte}", jeton_empreinte=uuid.uuid4().hex * 2)
        return TabletteSimulee(self.banc, appareil.nom, appareil, compte)

    def concert_de(self, auteur, *oeuvres, tablette=None):
        """Son uuid : écrite sur sa tablette, ou sur le site."""
        elements = [element_oeuvre(oeuvre) for oeuvre in oeuvres or (self.marche, self.swing)]
        if tablette is None:
            donnees = {"titre": "Concert", "ensemble": self.harmonie, "elements": elements}
            return str(enregistrer_setlist(donnees, par=auteur, via="web").uuid)
        donnees = {
            "titre": "Concert", "ensemble": str(self.harmonie.uuid), "type": "concert", "date": None, "heure": None, "lieu": "",
            "notes": "", "elements": elements, "proprietaire": str(auteur.profil.uuid),
        }  # fmt: skip
        return tablette.creer("setlist", str(uuid.uuid4()), donnees).uuid

    def synchroniser(self, *tablettes):
        resultats = []
        for tablette in tablettes:
            self.banc.horloge.avancer(60)
            resultats += tablette.synchroniser()
        return resultats

    def restaurer_le_nas(self):
        """La sauvegarde date d'avant toutes les setlists : la base ne les a plus."""
        with revisions.effacement_autorise():
            Setlist.objects.all().delete()
        Reglage.ecrire(Reglage.EPOQUE, str(uuid.uuid4()))
        Reglage.ecrire(Reglage.REVISION_RESTAURATION, self.sauvegarde)

    TABLES = ("bibliotheque_setlist", "bibliotheque_historique")

    def sauvegarder(self):
        self.sauvegarde = revisions.valeur_actuelle()
        with connection.cursor() as curseur:
            for table in self.TABLES:
                curseur.execute(f"DROP TABLE IF EXISTS temp.garde_{table}")
                curseur.execute(f"CREATE TEMP TABLE garde_{table} AS SELECT * FROM {table}")

    def restaurer_la_sauvegarde(self):
        """Les setlists et l'historique tels qu'ils étaient à sauvegarder()."""
        with connection.cursor() as curseur:
            for table in self.TABLES:
                curseur.execute(f"DELETE FROM {table}")
                curseur.execute(f"INSERT INTO {table} SELECT * FROM garde_{table}")
        Reglage.ecrire(Reglage.EPOQUE, str(uuid.uuid4()))
        Reglage.ecrire(Reglage.REVISION_RESTAURATION, self.sauvegarde)

    def assertVoitSwing(self, compte, attendu, *tablettes):
        self.assertEqual(droits.est_visible(compte, self.swing), attendu)
        for tablette in tablettes:
            for objet in (self.swing, self.swing_trompette):
                self.assertEqual(str(objet.uuid) in tablette.lignes, attendu, tablette.nom)


class DeuxOrdresTests(Restauration):
    def essayer(self, auteur, *, sur_sa_tablette, camille_d_abord):
        de_l_auteur, de_camille = self.tablette(auteur), self.tablette(self.camille)
        concert = self.concert_de(auteur, tablette=de_l_auteur if sur_sa_tablette else None)
        self.synchroniser(de_l_auteur, de_camille)
        self.assertVoitSwing(self.camille, True, de_camille)

        self.restaurer_le_nas()
        if camille_d_abord:
            self.assertEqual([r["statut"] for r in self.synchroniser(de_camille)], ["applique"])
            setlist = Setlist.objects.get(uuid=concert)
            self.assertEqual((setlist.proprietaire, setlist.deposee_par), (auteur, self.camille))
            self.assertVoitSwing(self.camille, False, de_camille)
            ligne = Historique.objects.get(objet_uuid=concert, appareil=de_camille.appareil)
            self.assertIn(f"« Concert » de {auteur} rendue au NAS depuis « Tablette de camille »", ligne.resume)
            self.assertIn("que les morceaux que camille voit", ligne.resume)
            self.assertEqual([r["statut"] for r in self.synchroniser(de_l_auteur)], ["applique"])
        else:
            self.synchroniser(de_l_auteur)
        self.synchroniser(de_camille, de_l_auteur)

        setlist = Setlist.objects.get()  # une seule : aucune copie « version de »
        self.assertEqual((str(setlist.uuid), setlist.proprietaire, setlist.deposee_par), (concert, auteur, None))
        self.assertVoitSwing(self.camille, True, de_camille)
        self.assertFalse(Historique.objects.filter(action="conflit").exists())
        self.assertEqual(de_l_auteur.lignes[concert].donnees, de_camille.lignes[concert].donnees)
        self.assertNotIn("deposee_par", de_l_auteur.lignes[concert].donnees)
        # Plus rien à envoyer, et l'auteur la modifie comme avant.
        self.assertEqual(self.synchroniser(de_l_auteur, de_camille), [])
        de_l_auteur.modifier(concert, {"titre": "Concert d'été"})
        self.assertEqual([r["statut"] for r in self.synchroniser(de_l_auteur)], ["applique"])
        self.assertEqual(Setlist.objects.get().titre, "Concert d'été")

    def test_auteur_simple_utilisateur(self):
        self.essayer(self.sacha, sur_sa_tablette=True, camille_d_abord=True)

    def test_auteur_simple_utilisateur_qui_passe_le_premier(self):
        self.essayer(self.sacha, sur_sa_tablette=True, camille_d_abord=False)

    def test_auteur_simple_utilisateur_sur_le_site(self):
        self.essayer(self.sacha, sur_sa_tablette=False, camille_d_abord=True)

    def test_auteur_administrateur(self):
        self.essayer(self.admin, sur_sa_tablette=True, camille_d_abord=True)

    def test_auteur_administrateur_qui_passe_le_premier(self):
        self.essayer(self.admin, sur_sa_tablette=True, camille_d_abord=False)

    def test_auteur_administrateur_sur_le_site(self):
        self.essayer(self.admin, sur_sa_tablette=False, camille_d_abord=True)

    def test_la_tablette_d_un_administrateur_la_confirme_aussi(self):
        concert = self.concert_de(self.sacha)
        de_camille, de_l_admin = self.tablette(self.camille), self.tablette(self.admin)
        self.synchroniser(de_camille, de_l_admin)
        self.restaurer_le_nas()
        self.synchroniser(de_camille, de_l_admin, de_camille)
        setlist = Setlist.objects.get(uuid=concert)
        self.assertEqual((setlist.proprietaire, setlist.deposee_par), (self.sacha, None))
        self.assertVoitSwing(self.camille, True, de_camille)

    def test_l_auteur_avait_change_autre_chose_hors_ligne(self):
        """Sa version, plus récente, est gardée ; celle que Camille a rendue reste à part, et n'ouvre toujours rien."""
        de_sacha, de_camille = self.tablette(self.sacha), self.tablette(self.camille)
        concert = self.concert_de(self.sacha, tablette=de_sacha)
        self.synchroniser(de_sacha, de_camille)
        self.banc.horloge.avancer(60)
        de_sacha.modifier(concert, {"elements": [element_oeuvre(self.marche)]})
        self.restaurer_le_nas()
        self.synchroniser(de_camille, de_sacha, de_camille)
        setlist = Setlist.objects.get(uuid=concert)
        self.assertEqual((setlist.proprietaire, setlist.deposee_par, len(setlist.elements)), (self.sacha, None, 1))
        for copie in Setlist.objects.exclude(uuid=concert):
            self.assertEqual((copie.proprietaire, copie.deposee_par), (self.sacha, self.camille))
        self.assertVoitSwing(self.camille, False, de_camille)


class SansTabletteTests(Restauration):
    """L'auteur n'a pas de tablette, ou elle n'avait pas cette setlist : il la confirme sur le site."""

    def setUp(self):
        super().setUp()
        self.concert = self.concert_de(self.admin)
        self.de_camille = self.tablette(self.camille)
        self.synchroniser(self.de_camille)
        self.restaurer_le_nas()
        self.synchroniser(self.de_camille)

    def test_enregistree_a_l_identique(self):
        avant = Setlist.objects.get()
        enregistrer_setlist({"uuid": self.concert}, par=self.admin, via="web")
        apres = Setlist.objects.get()
        self.assertEqual((apres.proprietaire, apres.deposee_par), (self.admin, None))
        self.assertGreater(apres.revision, avant.revision)
        self.assertEqual(apres.modifie_le_contenu, avant.modifie_le_contenu)
        self.assertEqual(Historique.objects.filter(objet_uuid=self.concert, action="confirmer").count(), 1)
        self.synchroniser(self.de_camille)
        self.assertVoitSwing(self.camille, True, self.de_camille)
        # La seconde fois, il n'y a plus rien à confirmer.
        enregistrer_setlist({"uuid": self.concert}, par=self.admin, via="web")
        self.assertEqual(Setlist.objects.get().revision, apres.revision)

    def test_modifiee(self):
        enregistrer_setlist({"uuid": self.concert, "lieu": "Salle B"}, par=self.admin, via="claude")
        self.assertIsNone(Setlist.objects.get().deposee_par)
        self.synchroniser(self.de_camille)
        self.assertVoitSwing(self.camille, True, self.de_camille)

    def test_modifiee_sur_une_tablette_neuve(self):
        de_l_admin = self.tablette(self.admin)
        self.synchroniser(de_l_admin)
        self.assertEqual(Setlist.objects.get().deposee_par, self.camille)  # la recevoir n'est pas la rendre
        de_l_admin.modifier(self.concert, {"lieu": "Salle B"})
        self.assertEqual([r["statut"] for r in self.synchroniser(de_l_admin)], ["applique"])
        self.assertIsNone(Setlist.objects.get().deposee_par)
        self.synchroniser(self.de_camille)
        self.assertVoitSwing(self.camille, True, self.de_camille)

    def test_ce_qui_ne_la_confirme_pas(self):
        """Ni le déposant, ni un autre utilisateur, ni le système, ni une copie jamais confirmée rendue une fois de plus."""
        de_sacha, de_l_admin = self.tablette(self.sacha), self.tablette(self.admin)
        self.synchroniser(de_sacha, de_l_admin)
        for tablette in (self.de_camille, de_sacha):
            tablette._rejouer(tablette.lignes[self.concert], None, None)
            self.synchroniser(tablette)
        self.assertEqual(Setlist.objects.get().deposee_par, self.camille)
        self.assertVoitSwing(self.camille, False)
        for _seconde_restauration in range(2):
            self.restaurer_le_nas()
            self.synchroniser(de_l_admin)
            self.assertEqual(Setlist.objects.get().deposee_par, self.camille)
            self.synchroniser(self.de_camille)
            self.assertVoitSwing(self.camille, False, self.de_camille)

    def test_mise_a_la_corbeille_puis_restauree(self):
        setlist = Setlist.objects.get()
        corbeille.mettre_a_la_corbeille(setlist, par=self.admin, via="web")
        corbeille.restaurer(Setlist.objects.get(), par=self.admin, via="web")
        self.assertEqual(Setlist.objects.get().deposee_par, self.camille)
        self.assertVoitSwing(self.camille, False)


class DejaDansLaSauvegardeTests(Restauration):
    """
    La setlist est dans la sauvegarde, mais l'auteur l'a complétée ensuite : un morceau et une salle de plus, reçus par
    toutes les tablettes. Qui la rend n'a rien changé lui-même : ni conflit, ni copie « version de », dans aucun ordre.
    """

    def setUp(self):
        super().setUp()
        self.dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.dominique, self.harmonie)
        self.de_camille, self.de_sacha, self.de_dominique = (
            self.tablette(compte) for compte in (self.camille, self.sacha, self.dominique)
        )
        self.simples = [self.de_camille, self.de_sacha, self.de_dominique]

    def completer(self, concert, auteur, *oeuvres, lieu="Salle B"):
        self.banc.horloge.avancer(60)
        elements = [element_oeuvre(oeuvre) for oeuvre in oeuvres or (self.marche, self.swing)]
        with self.banc.horloge.active():
            enregistrer_setlist({"uuid": concert, "lieu": lieu, "elements": elements}, par=auteur, via="web")

    def preparer(self, auteur, *tablettes):
        concert = self.concert_de(auteur, self.marche)
        self.synchroniser(*tablettes)
        self.sauvegarder()
        self.completer(concert, auteur)
        self.synchroniser(*tablettes)
        self.restaurer_la_sauvegarde()
        self.assertEqual((Setlist.objects.get().lieu, len(Setlist.objects.get().elements)), ("", 1))
        return concert

    def assertUneSeule(self, concert, auteur, *, deposee_par=None):
        setlist = Setlist.objects.get()
        self.assertEqual((str(setlist.uuid), setlist.lieu, len(setlist.elements)), (concert, "Salle B", 2))
        self.assertEqual((setlist.proprietaire, setlist.deposee_par), (auteur, deposee_par))
        self.assertFalse(Historique.objects.filter(action="conflit").exists())

    def test_l_auteur_passe_le_dernier_ou_le_premier(self):
        for auteur, en_tete in ((self.admin, False), (self.admin, True), (self.sacha, False), (self.sacha, True)):
            with self.subTest(auteur=str(auteur), en_tete=en_tete):
                de_l_auteur = self.de_sacha if auteur == self.sacha else self.tablette(auteur)
                autres = [tablette for tablette in self.simples if tablette is not de_l_auteur]
                concert = self.preparer(auteur, *autres, de_l_auteur)
                ordre = [de_l_auteur, *autres] if en_tete else [*autres, de_l_auteur]
                statuts = {resultat["statut"] for resultat in self.synchroniser(*ordre, *ordre)}
                self.assertEqual(statuts, {"applique"})
                self.assertUneSeule(concert, auteur)
                for tablette in ordre:
                    self.assertEqual(tablette.lignes[concert].donnees["lieu"], "Salle B")
                    self.assertEqual(sum(ligne.type == "setlist" for ligne in tablette.lignes.values()), 1)
                self.assertVoitSwing(self.camille, True, self.de_camille)
                self.assertEqual(self.synchroniser(*ordre), [])
                with revisions.effacement_autorise():
                    Setlist.objects.all().delete()
                Historique.objects.all().delete()
                for tablette in ordre:
                    tablette.lignes.pop(concert)

    def test_l_auteur_n_a_pas_de_tablette(self):
        concert = self.preparer(self.admin, *self.simples)
        self.synchroniser(*self.simples, *self.simples)
        self.assertUneSeule(concert, self.admin, deposee_par=self.camille)
        self.assertVoitSwing(self.camille, False, self.de_camille)  # pas avant que l'auteur ait confirmé
        ligne = Historique.objects.get(objet_uuid=concert, appareil=self.de_camille.appareil, action="modifier")
        self.assertIn(f"« Concert » de {self.admin} rendue au NAS depuis « Tablette de camille »", ligne.resume)
        self.assertEqual((ligne.details["avant"]["lieu"], len(ligne.details["avant"]["elements"])), ("", 1))
        enregistrer_setlist({"uuid": concert}, par=self.admin, via="web")
        self.synchroniser(*self.simples)
        self.assertUneSeule(concert, self.admin)
        self.assertVoitSwing(self.camille, True, self.de_camille)

    def test_des_tablettes_plus_ou_moins_a_jour(self):
        """Camille n'avait reçu que la première des deux versions : celle de Sacha, plus récente, la remplace, ou l'emporte."""
        for ordre in ([self.de_camille, self.de_sacha], [self.de_sacha, self.de_camille]):
            with self.subTest(premier=ordre[0].nom):
                concert = self.concert_de(self.admin, self.marche)
                self.synchroniser(*ordre)
                self.sauvegarder()
                self.completer(concert, self.admin, self.marche, lieu="Salle A")
                self.synchroniser(self.de_camille)
                self.completer(concert, self.admin)
                self.synchroniser(self.de_sacha)
                self.restaurer_la_sauvegarde()
                self.synchroniser(*ordre, *ordre)
                self.assertUneSeule(concert, self.admin, deposee_par=self.sacha)
                with revisions.effacement_autorise():
                    Setlist.objects.all().delete()
                for tablette in ordre:
                    tablette.lignes.pop(concert)

    def test_ce_que_quelqu_un_a_change_reste_un_conflit(self):
        """
        Camille l'a changée elle-même, hors ligne : sa version devient la sienne, comme toujours. Et la setlist n'est pas
        touchée : la tablette de l'auteur, qui passe après, la complète sans conflit.
        """
        de_l_admin = self.tablette(self.admin)
        concert = self.concert_de(self.admin, self.marche)
        self.synchroniser(self.de_camille, de_l_admin)
        self.sauvegarder()
        self.completer(concert, self.admin)
        self.synchroniser(self.de_camille, de_l_admin)
        self.banc.horloge.avancer(60)
        self.de_camille.modifier(concert, {"lieu": "Chez Camille"})
        self.restaurer_la_sauvegarde()
        avant = Setlist.objects.get(uuid=concert).revision
        self.assertEqual([r["statut"] for r in self.synchroniser(self.de_camille)], ["conflit"])
        self.assertEqual(Setlist.objects.get(uuid=concert).revision, avant)
        self.assertEqual(Setlist.objects.exclude(uuid=concert).get().proprietaire, self.camille)
        self.assertEqual([r["statut"] for r in self.synchroniser(de_l_admin)], ["applique"])
        setlist = Setlist.objects.get(uuid=concert)
        self.assertEqual((setlist.lieu, setlist.deposee_par, Setlist.objects.count()), ("Salle B", None, 2))

    def test_requete_fabriquee(self):
        """Une date « donnée par le NAS » ne suffit pas : seulement une setlist que personne n'a touchée depuis la restauration."""
        concert = self.concert_de(self.admin, self.marche)

        def fabriquer(date=None, **donnees):
            setlist = Setlist.objects.get(uuid=concert)
            appareil = self.de_camille.appareil
            changement = {
                "type": "setlist", "uuid": concert, "id_changement": str(uuid.uuid4()), "supprime": False,
                "base_revision": setlist.revision, "base": {}, "donnees": donnees,
                "modifie_le": echanges.texte_date_heure(date or timezone.now()),
            }  # fmt: skip
            envoi = {"utilisateur": self.camille, "appareil": appareil, "via": "tablette", "horloge_envoi": None}
            return echanges.appliquer_changements([changement], **envoi)["resultats"][0]["statut"]

        swing = [element_oeuvre(self.marche), element_oeuvre(self.swing)]
        self.assertEqual(fabriquer(lieu="Jamais restauré"), "conflit")
        self.sauvegarder()
        self.restaurer_la_sauvegarde()
        ancienne = Setlist.objects.get(uuid=concert).modifie_le_contenu - datetime.timedelta(seconds=1)
        self.assertEqual(fabriquer(date=ancienne, lieu="Plus ancien"), "conflit")
        self.assertEqual(fabriquer(ensemble=None), "conflit")  # elle ne recevrait pas une setlist personnelle de l'admin
        self.assertEqual(fabriquer(elements=swing), "applique")  # possible, mais visible, et n'ouvre rien
        self.assertEqual(Setlist.objects.get(uuid=concert).deposee_par, self.camille)
        self.assertVoitSwing(self.camille, False)
        enregistrer_setlist({"uuid": concert, "lieu": "Salle C"}, par=self.admin, via="web")
        self.assertEqual(fabriquer(lieu="Relue depuis"), "conflit")
        self.assertEqual(Setlist.objects.get(uuid=concert).lieu, "Salle C")


class RequeteFabriqueeTests(Restauration):
    """
    Le tout premier constat : une utilisatrice crée une setlist au nom de quelqu'un qui voit plus de groupes qu'elle.
    Son contenu ne s'ouvre ni à elle, ni aux autres, quoi qu'il arrive ensuite sans qu'une personne la confirme.
    """

    def setUp(self):
        super().setUp()
        self.lou = creer_compte("lou", administrateur=False)
        for ensemble in (self.harmonie, self.big_band):
            droits.ouvrir_formation(self.lou, ensemble)
        self.dominique = creer_compte("dominique", administrateur=False)
        droits.ouvrir_formation(self.dominique, self.harmonie)
        self.recue = self.importer(self.admin, "Hymne caché.pdf")
        self.fichier = {"cle": "f", "type": "fichier", "import": str(self.recue.uuid), "titre": "?"}

    def fabriquer(self, proprietaire, ensemble=None, **en_plus):
        return self.envoyer(
            {
                "type": "setlist", "uuid": str(uuid.uuid4()), "base_revision": None, "base": None,
                "donnees": {
                    "titre": "Bal", "ensemble": str(ensemble.uuid) if ensemble else None,
                    "elements": [element_oeuvre(self.swing), self.fichier], "proprietaire": str(proprietaire.profil.uuid),
                    **en_plus,
                },
            }
        )  # fmt: skip

    def assertRienNeSOuvre(self):
        for compte in (self.camille, self.dominique):
            recus = self.recus(self.tirer(compte, complet=True))
            for objet in (self.swing, self.swing_trompette):
                self.assertNotIn(str(objet.uuid), recus)
                self.assertFalse(droits.est_visible(compte, objet))
            self.assertFalse(droits.est_visible(compte, self.recue))

    def test_au_nom_de_qui_en_voit_plus(self):
        for proprietaire in (self.lou, self.admin):
            reponse = self.fabriquer(proprietaire, self.harmonie)
            self.assertEqual(reponse["statut"], "applique", reponse)
            setlist = Setlist.objects.get(uuid=reponse["uuid"])
            self.assertEqual((setlist.proprietaire, setlist.deposee_par), (proprietaire, self.camille))
            self.assertRienNeSOuvre()
        # Leurs tablettes synchronisent, avant et après une restauration : recevoir n'est pas rendre.
        tablettes = [self.tablette(compte) for compte in (self.lou, self.admin)]
        self.synchroniser(*tablettes)
        self.assertRienNeSOuvre()
        self.restaurer_le_nas()
        self.synchroniser(*reversed(tablettes))
        self.assertEqual(Setlist.objects.filter(deposee_par=self.camille).count(), 2)
        self.assertRienNeSOuvre()

    def test_le_champ_ne_se_choisit_pas(self):
        """« deposee_par » écrit dans la requête : au nom d'un autre, c'est toujours le compte du jeton."""
        for valeur in (None, str(self.admin.profil.uuid), str(self.lou.profil.uuid), str(uuid.uuid4())):
            reponse = self.fabriquer(self.admin, self.harmonie, deposee_par=valeur)
            self.assertEqual(Setlist.objects.get(uuid=reponse["uuid"]).deposee_par, self.camille)
        self.assertRienNeSOuvre()

    def test_l_import_range_n_ouvre_pas_le_morceau(self):
        """Ranger la partition reçue remplace l'élément dans la setlist, au nom de qui valide : personne n'a relu la setlist."""
        self.fabriquer(self.admin, self.harmonie)
        hymne = creer_oeuvre("Hymne caché", cree_par=self.admin)
        self.assertEqual(remplacer_fichier_recu(self.recue.uuid, hymne.uuid, par=self.admin), 1)
        self.assertEqual(Setlist.objects.get().deposee_par, self.camille)
        self.assertFalse(droits.est_visible(self.camille, hymne))
        self.assertRienNeSOuvre()

    def test_seulement_celle_qu_elle_pouvait_avoir(self):
        """Dans une formation qu'elle ne voit pas, ou personnelle hors de son cercle : elle est à elle."""
        for ensemble in (self.big_band, None):
            reponse = self.fabriquer(self.lou, ensemble)
            setlist = Setlist.objects.get(uuid=reponse["uuid"])
            self.assertEqual((setlist.proprietaire, setlist.deposee_par), (self.camille, None))
        self.partager(self.camille, self.lou)
        setlist = Setlist.objects.get(uuid=self.fabriquer(self.lou)["uuid"])
        self.assertEqual((setlist.proprietaire, setlist.deposee_par), (self.lou, self.camille))
        self.assertRienNeSOuvre()

    def test_la_copie_d_un_conflit_n_ouvre_rien(self):
        """L'auteur annoncé change la date pendant qu'une page restée ouverte garde l'ancienne : la copie reste à confirmer."""
        reponse = self.fabriquer(self.lou, self.harmonie, lieu="Salle A")
        enregistree = enregistrer_setlist(
            {"uuid": reponse["uuid"], "lieu": "Salle C"}, par=self.lou, via="web", base={"lieu": "Salle B"}
        )
        self.assertEqual(enregistree.version_gardee.deposee_par, self.camille)
        self.assertIsNone(enregistree.deposee_par)  # Lou l'a enregistrée : la sienne ouvre ce que Lou voit

    def test_sa_version_a_elle_n_ouvre_rien(self):
        """Elle modifie ensuite la setlist déposée : sa version est une setlist à elle, comme pour toute setlist d'un autre."""
        reponse = self.fabriquer(self.admin, self.harmonie)
        reponse = self.envoyer(
            {"type": "setlist", "uuid": reponse["uuid"], "base_revision": reponse["revision"], "donnees": {"lieu": "Salle B"},
             "base": {"lieu": ""}}
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "conflit")
        copie = Setlist.objects.exclude(uuid=reponse["uuid"]).get()
        self.assertEqual((copie.proprietaire, copie.deposee_par), (self.camille, None))
        self.assertRienNeSOuvre()

    def test_ce_que_voit_le_deposant_change(self):
        """Elle voit le big band le temps d'un essai : la setlist l'ouvre alors aussi à Dominique, puis le referme."""
        self.fabriquer(self.admin, self.harmonie)
        droits.ouvrir_formation(self.camille, self.big_band)
        self.assertTrue(droits.est_visible(self.dominique, self.swing))
        droits.fermer_formation(self.camille, self.big_band)
        self.assertRienNeSOuvre()
