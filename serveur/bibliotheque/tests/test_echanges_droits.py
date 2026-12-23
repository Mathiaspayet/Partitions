"""
Les groupes visibles dans la synchronisation (§4.7, §6.2, §6.3) : ce qui part sur la tablette d'un simple
utilisateur, ce qui revient d'un envoi, et ce qui arrive quand une formation s'ouvre, se ferme ou gagne un morceau.

Camille joue dans l'harmonie, Sacha dans le big band ; tout ce qui est au big band est caché à Camille.
"""
import datetime
import json
import uuid
from types import SimpleNamespace
from unittest import mock

from django.db import transaction
from django.utils import timezone

from bibliotheque import corbeille, droits, echanges, revisions
from bibliotheque.models import Annotation, ChoixPartie, Favori, Historique, MorceauArchive, Partie, Repertoire, Setlist
from comptes.services import changer_compte
from synchro.models import Appareil

from .outils import creer_compte, creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre
from .test_droits import Droits
from .test_echanges_banc import Horloge, TabletteSimulee


class Base(Droits):
    def setUp(self):
        super().setUp()
        self.appareil = Appareil.objects.create(utilisateur=self.camille, nom="Tablette", jeton_empreinte="ab" * 32)

    def annoter(self, compte, partie, texte="Doucement"):
        annotation = Annotation(utilisateur=compte, partie=partie, page=0, type="texte", donnees={"texte": texte})
        annotation.save()
        return annotation

    def tirer(self, compte=None, depuis=0, **options):
        return echanges.tirer(depuis, compte=compte or self.camille, **options)

    def recus(self, page):
        return {objet["uuid"]: objet for objet in page["objets"]}

    def envoyer(self, changement, compte=None):
        complet = {
            "id_changement": str(uuid.uuid4()), "supprime": False, "base_revision": 0, "age_ms": 0, "donnees": {}, "base": {},
        } | changement  # fmt: skip
        reponse = echanges.appliquer_changements(
            [complet], utilisateur=compte or self.camille, appareil=self.appareil, via="tablette", horloge_envoi=None
        )
        return reponse["resultats"][0]

    def assertNu(self, objet, ligne):
        self.assertEqual(
            objet,
            {
                "type": ligne.TYPE_SYNCHRO, "uuid": str(ligne.uuid), "revision": objet["revision"], "supprime": True,
                "modifie_le_contenu": None, "donnees": {},
            },
        )  # fmt: skip


class TirageFiltreTests(Base):
    def test_seulement_ses_groupes(self):
        self.swing.notes = "Secret du big band"
        self.swing.save()
        self.setlist(self.swing, ensemble=self.big_band, proprietaire=self.sacha)
        de_sacha = creer_pupitre(self.big_band, self.sacha, "Trompette")
        for objets in (self.tirer()["objets"], self.tirer(complet=True)["objets"]):
            recus = {objet["uuid"] for objet in objets}
            for attendu in (self.harmonie, self.marche, self.marche_trompette, self.ligne_marche, self.camille.profil):
                self.assertIn(str(attendu.uuid), recus)
            texte = json.dumps(objets, ensure_ascii=False)
            caches = (self.big_band, self.swing, self.swing_trompette, self.ligne_swing, self.sacha.profil, de_sacha)
            for cache in (*(str(objet.uuid) for objet in caches), "Swing", "Big band", "Secret", self.swing_trompette.fichier.sha256):
                self.assertNotIn(cache, texte)

    def test_l_administrateur_recoit_toutes_les_formations(self):
        recus = self.recus(self.tirer(self.admin))
        for objet in (self.harmonie, self.big_band, self.marche, self.swing, self.swing_trompette):
            self.assertIn(str(objet.uuid), recus)
        # Mais ni les profils ni les pupitres des autres : « Copier aussi les partitions de… » n'en liste pas dix.
        self.assertNotIn(str(self.camille.profil.uuid), recus)

    def test_annotations_du_cercle_seulement(self):
        la_mienne, la_sienne = self.annoter(self.camille, self.marche_trompette), self.annoter(self.sacha, self.marche_trompette)
        effacee = self.annoter(self.sacha, self.marche_trompette)
        corbeille.mettre_a_la_corbeille(effacee, par=self.sacha, via="web")
        recus = self.recus(self.tirer())
        self.assertIn(str(la_mienne.uuid), recus)
        self.assertNotIn(str(la_sienne.uuid), recus)
        self.assertNotIn(str(effacee.uuid), recus)  # pas même une pierre tombale
        self.assertNotIn(str(la_mienne.uuid), self.recus(self.tirer(self.admin)))  # l'administrateur non plus
        self.partager(self.camille, self.sacha)
        self.assertIn(str(la_sienne.uuid), self.recus(self.tirer()))

    def test_annotation_partagee_sur_une_partie_cachee(self):
        """Partager ses annotations n'ouvre pas ses groupes : rien ne dit que cette partie existe."""
        self.partager(self.camille, self.sacha)
        cachee, choix = self.annoter(self.sacha, self.swing_trompette), ChoixPartie(utilisateur=self.sacha, oeuvre=self.swing)
        choix.save()
        archive = MorceauArchive(utilisateur=self.sacha, ensemble=self.big_band, oeuvre=self.swing)
        archive.save()
        partout = ChoixPartie(utilisateur=self.sacha, oeuvre=self.marche)
        partout.save()
        recus = self.recus(self.tirer())
        for objet in (cachee, choix, archive):
            self.assertNotIn(str(objet.uuid), recus)
        self.assertIn(str(partout.uuid), recus)

    def test_mes_annotations_partout(self):
        """Celles d'une formation fermée depuis me restent : elles reviennent avec elle."""
        la_mienne = self.annoter(self.camille, self.swing_trompette)
        self.assertIn(str(la_mienne.uuid), self.recus(self.tirer()))

    def test_page_par_page(self):
        """Un objet caché ne compte pas dans une page : la tablette ne reçoit jamais de page vide pour rien."""
        for _ in range(6):
            self.annoter(self.sacha, self.swing_trompette)
        self.annoter(self.camille, self.marche_trompette)
        depuis, vus, pages = 0, [], 0
        while True:
            page = self.tirer(depuis=depuis, limite=4, complet=True)
            pages += 1
            vus += [objet["uuid"] for objet in page["objets"]]
            self.assertTrue(page["objets"] or not page["encore"])
            depuis = page["revision"]
            if not page["encore"]:
                break
        self.assertEqual(sorted(vus), sorted(self.recus(self.tirer(complet=True))))
        self.assertEqual(len(vus), len(set(vus)))
        self.assertEqual(depuis, revisions.valeur_actuelle())
        self.assertGreater(pages, 1)


class PierresTombalesTests(Base):
    def test_nue_si_je_ne_vois_pas_l_objet(self):
        depuis = revisions.valeur_actuelle()
        corbeille.mettre_a_la_corbeille(self.swing, par=self.admin, via="web")
        recus = self.recus(self.tirer(depuis=depuis))
        self.assertNu(recus[str(self.swing.uuid)], self.swing)
        self.assertNu(recus[str(self.swing_trompette.uuid)], self.swing_trompette)
        self.assertNotIn("Swing", json.dumps(recus))
        # L'administrateur, qui la voyait, la reçoit en entier, comme avant.
        self.assertEqual(self.recus(self.tirer(self.admin, depuis))[str(self.swing.uuid)]["donnees"]["titre"], "Swing")

    def test_morceau_sorti_puis_jete(self):
        """Resté sur la tablette quand il a quitté le répertoire, il en part le jour où il est jeté."""
        depuis = revisions.valeur_actuelle()
        corbeille.mettre_a_la_corbeille(self.ligne_marche, par=self.admin, via="web")
        page = self.tirer(depuis=depuis)
        self.assertEqual([objet["type"] for objet in page["objets"]], ["repertoire"])
        self.assertFalse(page["reinitialiser"])
        corbeille.mettre_a_la_corbeille(self.marche, par=self.admin, via="web")
        recus = self.recus(self.tirer(depuis=page["revision"]))
        self.assertNu(recus[str(self.marche.uuid)], self.marche)
        self.assertNu(recus[str(self.marche_trompette.uuid)], self.marche_trompette)

    def test_absentes_de_la_premiere_page_d_un_tirage_complet(self):
        corbeille.mettre_a_la_corbeille(self.swing, par=self.admin, via="web")
        self.assertNotIn(str(self.swing.uuid), self.recus(self.tirer(complet=True)))
        self.assertIn(str(self.swing.uuid), self.recus(self.tirer(depuis=1, complet=True)))


class DroitsChangesTests(Base):
    """Une formation ouverte ou fermée : la tablette refait un tirage complet, et sait pourquoi."""

    def test_reinitialisation_avec_son_motif(self):
        curseur = self.tirer()["revision"]
        self.assertFalse(self.tirer(depuis=curseur)["reinitialiser"])
        droits.fermer_formation(self.camille, self.harmonie)
        page = self.tirer(depuis=curseur)
        self.assertEqual((page["reinitialiser"], page["motif"], page["objets"], page["revision"]), (True, "droits", [], 0))
        self.assertEqual(page["seuil"], droits.revision_des_droits(self.camille))
        complet = self.tirer(complet=True)
        self.assertFalse(complet["reinitialiser"])
        self.assertNotIn("motif", complet)
        self.assertNotIn(str(self.marche.uuid), self.recus(complet))
        # Le tirage complet fini, plus rien à refaire.
        self.assertFalse(self.tirer(depuis=complet["revision"])["reinitialiser"])
        self.assertFalse(self.tirer(self.sacha, depuis=curseur)["reinitialiser"])  # les autres comptes ne refont rien

    def test_corbeille_videe_sans_motif(self):
        """Le garde-fou des 50 % reste armé : ce n'est pas l'administrateur qui a fermé une formation."""
        curseur = self.tirer()["revision"]
        corbeille.mettre_a_la_corbeille(self.marche, par=self.admin, via="web")
        corbeille.vider_corbeille(par=self.admin)
        page = self.tirer(depuis=curseur)
        self.assertTrue(page["reinitialiser"])
        self.assertNotIn("motif", page)

    def test_tirage_complet_commence_pour_une_autre_raison(self):
        """Mise à jour de l'appli, puis formation fermée : la première page du tirage complet donne aussi le motif."""
        curseur = self.tirer()["revision"]
        self.assertNotIn("motif", self.tirer(complet=True, deja_vu=curseur))
        droits.fermer_formation(self.camille, self.harmonie)
        self.assertEqual(self.tirer(complet=True, deja_vu=curseur)["motif"], "droits")
        self.assertNotIn("motif", self.tirer(complet=True, deja_vu=0))  # première synchro : rien à retirer
        self.assertNotIn("motif", self.tirer(depuis=1, complet=True, deja_vu=curseur))

    def tirer_en_fermant(self, depuis, **options):
        """tirer(), l'harmonie étant fermée juste après la première lecture des droits."""
        lire, deja = droits.revision_des_droits, []

        def lire_puis_fermer(compte):
            valeur = lire(compte)
            if not deja:
                deja.append(True)
                droits.fermer_formation(self.camille, self.harmonie)
            return valeur

        with mock.patch.object(droits, "revision_des_droits", side_effect=lire_puis_fermer):
            return self.tirer(depuis=depuis, **options)

    def test_fermee_pendant_un_tirage(self):
        curseur = self.tirer()["revision"]
        self.marche.save()
        page = self.tirer_en_fermant(curseur)
        self.assertEqual((page["reinitialiser"], page["motif"], page["objets"]), (True, "droits", []))

    def test_fermee_pendant_un_tirage_complet(self):
        """La page est gardée ; le seuil a changé, la tablette recommence à 0 (§6.3 étape 4)."""
        avant = droits.revision_des_droits(self.camille)
        page = self.tirer_en_fermant(0, complet=True)
        self.assertFalse(page["reinitialiser"])
        self.assertGreater(page["seuil"], avant)
        self.assertEqual(page["seuil"], droits.revision_des_droits(self.camille))

    def test_partage_ouvert_puis_retire(self):
        de_sacha = self.annoter(self.sacha, self.marche_trompette)
        curseur = self.tirer()["revision"]
        changer_compte(self.camille, par=self.admin, partage_avec=[self.sacha])
        self.assertEqual(self.tirer(depuis=curseur)["motif"], "droits")
        complet = self.tirer(complet=True)
        self.assertIn(str(de_sacha.uuid), self.recus(complet))
        self.assertIn(str(self.sacha.profil.uuid), self.recus(complet))
        changer_compte(self.camille, par=self.admin, partage_avec=[])
        self.assertEqual(self.tirer(depuis=complet["revision"])["motif"], "droits")
        self.assertNotIn(str(de_sacha.uuid), self.recus(self.tirer(complet=True)))


class EntreesTests(Base):
    """Une œuvre qui entre dans ce que joue une formation arrive par le tirage normal, sans tout refaire (C1)."""

    def setUp(self):
        super().setUp()
        self.ancienne = creer_oeuvre("Ancienne marche", cree_par=self.admin)
        self.ancienne_trompette = creer_partie(self.ancienne, "Trompette", cree_par=self.admin)
        self.curseur = self.tirer()["revision"]

    def assertArrive(self, *objets, depuis=None):
        page = self.tirer(depuis=self.curseur if depuis is None else depuis)
        self.assertFalse(page["reinitialiser"])
        recus = self.recus(page)
        for objet in objets:
            self.assertFalse(recus[str(objet.uuid)]["supprime"])
        return recus

    def test_mise_au_repertoire(self):
        from web import ecritures

        ecritures.mettre_au_repertoire(self.harmonie, self.ancienne, "actuel", par=self.admin)
        self.assertArrive(self.ancienne, self.ancienne_trompette)
        # Remise après un retrait : la ligne d'avant ressert, l'œuvre revient aussi.
        ligne = Repertoire.objets_actifs.get(oeuvre=self.ancienne)
        ecritures.retirer_du_repertoire(ligne, par=self.admin)
        depuis = revisions.valeur_actuelle()
        ecritures.mettre_au_repertoire(self.harmonie, self.ancienne, "actuel", par=self.admin)
        self.assertArrive(self.ancienne, self.ancienne_trompette, depuis=depuis)

    def test_formation_que_personne_d_autre_ne_voit(self):
        """Rien ne bouge quand personne ne découvre l'œuvre (la plupart des écritures)."""
        fanfare = creer_ensemble("Fanfare")
        avant = revisions.valeur_actuelle()
        self.jouer(fanfare, self.ancienne)  # ouverte à aucun simple utilisateur
        self.jouer(self.big_band, self.marche, cree_par=self.admin)  # nouvelle pour Sacha
        self.ligne_marche.statut = Repertoire.Statut.A_TRAVAILLER
        self.ligne_marche.save()
        self.assertEqual(revisions.valeur_actuelle(), avant + 1 + 3 + 1)

    def test_setlist_de_la_formation(self):
        setlist = self.setlist(ensemble=self.harmonie, proprietaire=self.admin)
        depuis = self.tirer()["revision"]
        setlist.elements = [{"cle": "a", "type": "oeuvre", "oeuvre": str(self.ancienne.uuid)}]
        setlist.save()
        self.assertArrive(setlist, self.ancienne, self.ancienne_trompette, depuis=depuis)
        # Déplacée de la formation cachée à la visible : ses morceaux arrivent aussi.
        cachee = self.setlist(self.swing, ensemble=self.big_band, proprietaire=self.admin)
        depuis = self.tirer()["revision"]
        cachee.ensemble = self.harmonie
        cachee.save()
        self.assertArrive(cachee, self.swing, self.swing_trompette, depuis=depuis)

    def test_ma_propre_setlist_n_ouvre_rien(self):
        """Sinon une copie garderait ouvert un groupe que l'administrateur vient de fermer (A5)."""
        mienne = self.setlist(self.ancienne, ensemble=None, proprietaire=self.camille)
        recus = self.recus(self.tirer(depuis=self.curseur))
        self.assertIn(str(mienne.uuid), recus)
        self.assertNotIn(str(self.ancienne.uuid), recus)

    def test_setlist_partagee_sans_formation(self):
        self.partager(self.camille, self.sacha)
        self.jouer(self.big_band, self.ancienne)
        setlist = self.setlist(self.ancienne, ensemble=None, proprietaire=self.sacha)
        self.assertArrive(setlist, self.ancienne, self.ancienne_trompette)

    def test_par_la_setlist_d_un_autre_utilisateur(self):
        """Sacha avait mis l'œuvre dans une setlist de l'harmonie avant de la voir : elle entre pour Camille avec lui."""
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.setlist(self.ancienne, ensemble=self.harmonie, proprietaire=self.sacha)
        depuis = self.tirer()["revision"]
        self.assertNotIn(str(self.ancienne.uuid), self.recus(self.tirer(complet=True)))
        self.jouer(self.big_band, self.ancienne)
        self.assertArrive(self.ancienne, self.ancienne_trompette, depuis=depuis)

    def test_ce_qu_y_a_ecrit_mon_cercle(self):
        self.partager(self.camille, self.sacha)
        annotation = self.annoter(self.sacha, self.ancienne_trompette)
        favori = Favori(utilisateur=self.sacha, oeuvre=self.ancienne)
        favori.save()
        de_l_admin = self.annoter(self.admin, self.ancienne_trompette)
        depuis = self.tirer()["revision"]
        self.jouer(self.harmonie, self.ancienne)
        recus = self.assertArrive(annotation, favori, depuis=depuis)
        self.assertNotIn(str(de_l_admin.uuid), recus)

    def test_ma_partition_rangee_dans_le_morceau_d_un_autre(self):
        """L'administrateur valide l'import de Camille dans une œuvre qu'elle ne voyait pas : tout le morceau arrive."""
        mienne = creer_partie(self.ancienne, "Clarinette", cree_par=self.camille)
        self.assertArrive(self.ancienne, self.ancienne_trompette, mienne)

    def test_compte_desactive(self):
        """Sa tablette garde son curseur : ce qui est entré pendant ce temps doit l'attendre, sans boucle sans fin."""
        mienne = creer_partie(self.ancienne, "Clarinette", cree_par=self.camille)
        depuis = self.tirer()["revision"]
        autre = creer_oeuvre("Autre marche")
        type(self.camille).objects.filter(pk=self.camille.pk).update(is_active=False)
        self.jouer(self.harmonie, autre)
        creer_partie(self.ancienne, "Tuba", cree_par=self.camille)
        mienne.save()
        type(self.camille).objects.filter(pk=self.camille.pk).update(is_active=True)
        self.assertArrive(autre, mienne, depuis=depuis)

    def test_restauration(self):
        depuis = self.tirer()["revision"]
        corbeille.mettre_a_la_corbeille(self.ligne_marche, par=self.admin, via="web")
        suite = self.tirer(depuis=depuis)["revision"]
        self.ligne_marche.refresh_from_db()
        corbeille.restaurer(self.ligne_marche, par=self.admin, via="web")
        self.assertArrive(self.ligne_marche, self.marche, self.marche_trompette, depuis=suite)


class SetlistQuiSortTests(Base):
    """Une setlist rangée ailleurs quitte les tablettes qui ne doivent plus la voir, au lieu d'y rester fausse."""

    def assertPartie(self, compte, setlist, depuis):
        page = self.tirer(compte, depuis)
        self.assertEqual((page["reinitialiser"], page["motif"]), (True, "droits"))
        self.assertNotIn(str(setlist.uuid), self.recus(self.tirer(compte, complet=True)))

    def test_corrigee_vers_une_formation_cachee(self):
        setlist = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.admin)
        depuis, de_l_admin = self.tirer()["revision"], self.tirer(self.admin)["revision"]
        setlist.ensemble, setlist.titre = self.big_band, "Concert du big band"
        setlist.save()
        self.assertPartie(self.camille, setlist, depuis)
        # Ceux qui la voient encore, ou depuis toujours pas, ne refont rien.
        for compte in (self.admin, self.sacha):
            page = self.tirer(compte, de_l_admin)
            self.assertFalse(page["reinitialiser"])
            self.assertEqual(self.recus(page)[str(setlist.uuid)]["donnees"]["titre"], "Concert du big band")

    def test_devenue_personnelle(self):
        """L'administrateur, hors du cercle de Camille, ne garde pas l'ancienne version sur sa tablette."""
        setlist = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.camille)
        depuis = self.tirer(self.admin)["revision"]
        reponse = self.envoyer(
            {
                "type": "setlist", "uuid": str(setlist.uuid), "base_revision": setlist.revision,
                "donnees": {"ensemble": None, "titre": "Chez moi"}, "base": {"ensemble": str(self.harmonie.uuid), "titre": "Concert"},
            }
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "applique", reponse)
        self.assertPartie(self.admin, setlist, depuis)
        self.assertFalse(self.tirer(depuis=depuis)["reinitialiser"])

    def test_un_autre_changement_ne_fait_rien_refaire(self):
        setlist = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.admin)
        depuis = self.tirer()["revision"]
        setlist.titre = "Concert de printemps"
        setlist.save()
        page = self.tirer(depuis=depuis)
        self.assertEqual([objet["donnees"]["titre"] for objet in page["objets"]], ["Concert de printemps"])


class EnvoiTests(Base):
    def test_annotation_faite_hors_ligne_sur_une_formation_fermee(self):
        """Gardée, et rendue en entier : la tablette retouchée pendant l'envoi repart de cette réponse (C3)."""
        droits.fermer_formation(self.camille, self.harmonie)
        identifiant = str(uuid.uuid4())
        reponse = self.envoyer(
            {
                "type": "annotation", "uuid": identifiant,
                "donnees": {
                    "utilisateur": str(self.camille.profil.uuid), "partie": str(self.marche_trompette.uuid), "page": 0,
                    "type": "texte", "donnees": {"texte": "Doucement", "x": 0.1, "y": 0.1, "couleur": "#000000", "taille": 0.02},
                },
            }
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "applique", reponse)
        self.assertEqual(reponse["objet"]["donnees"]["donnees"]["texte"], "Doucement")
        self.assertIn(identifiant, self.recus(self.tirer(complet=True)))  # elle me suit, sans la partie
        droits.ouvrir_formation(self.camille, self.harmonie)
        self.assertTrue({identifiant, str(self.marche_trompette.uuid)} <= set(self.recus(self.tirer(complet=True))))

    def test_reglage_d_une_partie_fermee(self):
        droits.fermer_formation(self.camille, self.harmonie)
        reponse = self.envoyer(
            {
                "type": "partie", "uuid": str(self.marche_trompette.uuid), "base_revision": self.marche_trompette.revision,
                "donnees": {"pages": {"0": {"rotation": 90}}}, "base": {"pages": {"0": {"rotation": 0}}},
            }
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "applique", reponse)
        self.assertEqual(reponse["objet"]["donnees"]["fichier"]["nb_pages"], 1)
        self.assertEqual(Partie.objects.get(pk=self.marche_trompette.pk).pages[0]["rotation"], 90)

    def test_refus_sans_montrer_ce_qui_est_cache(self):
        """L'annotation d'un autre, hors du cercle : refusée, sans son contenu."""
        de_sacha = self.annoter(self.sacha, self.swing_trompette, texte="Secret du big band")
        reponse = self.envoyer(
            {
                "type": "annotation", "uuid": str(de_sacha.uuid), "base_revision": de_sacha.revision,
                "donnees": {"page": 1}, "base": {"page": 0},
            }
        )  # fmt: skip
        self.assertEqual((reponse["statut"], reponse["erreur"]), ("refuse", "proprietaire"))
        self.assertNu(reponse["objet"], de_sacha)
        # Dans le cercle et sur un morceau visible, la version du NAS est jointe comme avant.
        self.partager(self.camille, self.sacha)
        visible = self.annoter(self.sacha, self.marche_trompette, texte="Respirer")
        reponse = self.envoyer({"type": "annotation", "uuid": str(visible.uuid), "supprime": True, "base_revision": visible.revision})
        self.assertEqual(reponse["statut"], "refuse")
        self.assertEqual(reponse["objet"]["donnees"]["donnees"]["texte"], "Respirer")

    def test_setlist_d_une_formation_fermee_entre_temps(self):
        """Modifiée hors ligne alors que la formation se fermait : ma version devient une setlist à moi, l'autre se retire."""
        setlist = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.admin, notes="Rendez-vous à 19 h")
        droits.fermer_formation(self.camille, self.harmonie)
        reponse = self.envoyer(
            {
                "type": "setlist", "uuid": str(setlist.uuid), "base_revision": setlist.revision,
                "donnees": {"lieu": "Salle des fêtes"}, "base": {"lieu": ""},
            }
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "conflit", reponse)
        self.assertNu(reponse["objet"], setlist)
        copie = Setlist.objets_actifs.get(proprietaire=self.camille)
        self.assertEqual((copie.lieu, len(copie.elements)), ("Salle des fêtes", 1))
        recus = self.recus(self.tirer(complet=True))
        self.assertIn(str(copie.uuid), recus)
        self.assertNotIn(str(setlist.uuid), recus)
        self.assertNotIn(str(self.marche.uuid), recus)

    def test_setlist_creee_avec_un_morceau_cache(self):
        """
        Son uuid s'apprend par une pierre tombale : le citer n'ouvre rien, même au nom d'un administrateur, ou d'un
        autre utilisateur qui, lui, voit le big band (Lou, qui n'en sait rien).
        """
        self.partager(self.camille, self.admin)
        droits.ouvrir_formation(self.sacha, self.harmonie)
        droits.fermer_formation(self.sacha, self.big_band)
        lou = creer_compte("lou", administrateur=False)
        for ensemble in (self.harmonie, self.big_band):
            droits.ouvrir_formation(lou, ensemble)
        for proprietaire in (self.camille, self.admin, lou):
            element = {"cle": "a", "type": "oeuvre", "oeuvre": str(self.swing.uuid)}
            reponse = self.envoyer(
                {
                    "type": "setlist", "uuid": str(uuid.uuid4()),
                    "donnees": {
                        "titre": "Bal", "ensemble": str(self.harmonie.uuid), "elements": [element],
                        "proprietaire": str(proprietaire.profil.uuid),
                    },
                }
            )  # fmt: skip
            self.assertEqual(reponse["statut"], "applique", reponse)
            # Elle aurait pu recevoir une telle setlist, donc la rendre après une restauration (test_setlist_deposee).
            self.assertEqual(reponse["objet"]["donnees"]["proprietaire"], str(proprietaire.profil.uuid))
            for compte in (self.camille, self.sacha):
                self.assertNotIn(str(self.swing.uuid), self.recus(self.tirer(compte, complet=True)))
                self.assertFalse(droits.est_visible(compte, self.swing))

    def test_setlist_que_l_administrateur_cree_pour_un_autre(self):
        """Sa tablette rend par exemple, après une restauration, une setlist que le NAS a perdue : rien à confirmer."""
        reponse = self.envoyer(
            {
                "type": "setlist", "uuid": str(uuid.uuid4()),
                "donnees": {"titre": "Bal", "ensemble": str(self.harmonie.uuid), "proprietaire": str(self.camille.profil.uuid)},
            },
            self.admin,
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "applique", reponse)
        setlist = Setlist.objects.get()
        self.assertEqual((setlist.proprietaire, setlist.deposee_par), (self.camille, None))

    def test_setlist_visible_d_un_autre(self):
        """Encore visible : la réponse porte la version du NAS, que la tablette reprend."""
        setlist = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.admin)
        reponse = self.envoyer(
            {"type": "setlist", "uuid": str(setlist.uuid), "base_revision": setlist.revision, "donnees": {"elements": []},
             "base": {"elements": setlist.elements}}
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "conflit")
        self.assertEqual(len(reponse["objet"]["donnees"]["elements"]), 1)


class PerteDepuisUneTabletteTests(Base):
    """
    La vieille setlist de l'administrateur montre « Swing » à l'harmonie ; Camille l'a reprise dans la sienne, demain. Une
    tablette ne peut rien demander : ce qu'elle a changé est écrit, et l'historique du NAS dit ce qui s'est perdu (§4.7).
    """

    def setUp(self):
        super().setUp()
        self.appareil = Appareil.objects.create(utilisateur=self.admin, nom="Liseuse", jeton_empreinte="cd" * 32)
        self.vieille = self.setlist(self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.admin)
        self.demain = self.setlist(
            self.marche, self.swing, ensemble=self.harmonie, proprietaire=self.camille,
            date=timezone.localdate() + datetime.timedelta(days=1),
        )  # fmt: skip

    def changer(self, setlist, donnees=None, **champs):
        """Renvoie les lignes d'historique que ce changement a écrites."""
        deja = set(Historique.objects.values_list("pk", flat=True))
        setlist.refresh_from_db()
        actuelles = {"titre": setlist.titre, "elements": setlist.elements, "ensemble": str(self.harmonie.uuid)}
        base = {cle: actuelles[cle] for cle in donnees or {}}
        changement = {"type": "setlist", "uuid": str(setlist.uuid), "base_revision": setlist.revision, "donnees": donnees or {}, "base": base}
        reponse = self.envoyer(changement | champs, self.admin)
        self.assertEqual(reponse["statut"], "applique", reponse)
        return list(Historique.objects.exclude(pk__in=deja).order_by("pk"))

    def test_note_en_clair(self):
        sans_swing = self.vieille.elements[:1]
        for cas, quoi, donnees, champs in (
            ("morceau retiré", "modifiée", {"elements": sans_swing}, {}),
            ("autre formation", "modifiée", {"ensemble": str(self.big_band.uuid)}, {}),
            ("jetée", "mise à la corbeille", None, {"supprime": True}),
        ):
            with self.subTest(cas), transaction.atomic():
                geste, perte, _synchro = self.changer(self.vieille, donnees, **champs)
                self.assertEqual(geste.utilisateur, self.admin)
                self.assertEqual((perte.action, perte.appareil, perte.objet_uuid), ("perte", self.appareil, self.vieille.uuid))
                self.assertIn(f"La setlist « Concert », {quoi} depuis « Liseuse », montrait des morceaux d'une autre setlist à venir.", perte.resume)
                self.assertIn(
                    f"« Concert » ({self.demain.date:%d/%m/%Y}) : « Swing » n'est plus visible pour camille.", perte.resume
                )
                self.assertIn("au répertoire de la formation concernée", perte.resume)
                # Elle nomme des morceaux et des personnes : un simple utilisateur ne la lit pas.
                self.assertFalse(droits.est_visible(self.camille, perte))
                self.assertTrue(droits.est_visible(self.admin, perte))
                transaction.set_rollback(True)

    def test_rien_a_noter(self):
        for cas, setlist, donnees, champs in (
            ("le morceau est au répertoire", self.vieille, {"elements": self.vieille.elements[1:]}, {}),
            ("seulement l'ordre", self.vieille, {"elements": self.vieille.elements[::-1]}, {}),
            ("un autre champ", self.vieille, {"titre": "Vieux concert"}, {}),
            ("la setlist à venir elle-même", self.demain, None, {"supprime": True}),
        ):
            with self.subTest(cas), transaction.atomic():
                self.assertEqual([ligne.action for ligne in self.changer(setlist, donnees, **champs) if ligne.action == "perte"], [])
                transaction.set_rollback(True)


class TitreDUneRecueTests(Base):
    """
    Une setlist de Sacha, à l'harmonie, cite une partition reçue que ni lui ni Camille ne voient (plus). Son titre
    reste dans la setlist de Sacha ; la tablette de Camille lit « Pas dans vos groupes », sans jamais le renvoyer.
    """

    def setUp(self):
        super().setUp()
        self.recue = self.importer(self.admin, "Hymne caché.pdf")
        self.element = {"cle": uuid.uuid4().hex, "type": "fichier", "import": str(self.recue.uuid), "titre": "Hymne caché"}
        self.concert = self.setlist(self.marche, ensemble=self.harmonie, proprietaire=self.sacha, elements=[self.element])

    def tablette(self, compte):
        appareil = Appareil.objects.create(utilisateur=compte, nom=f"Tablette de {compte}", jeton_empreinte=uuid.uuid4().hex * 2)
        return TabletteSimulee(SimpleNamespace(horloge=Horloge(timezone.now())), appareil.nom, appareil, compte)

    def titre(self, elements):
        return next(e["titre"] for e in elements if e["type"] == "fichier")

    def assertIntacte(self, revision):
        """Ni changée, ni copiée, ni marquée d'un conflit sur le NAS."""
        self.concert.refresh_from_db()
        self.assertEqual((self.concert.revision, self.titre(self.concert.elements)), (revision, "Hymne caché"))
        self.assertEqual(Setlist.objects.count(), 1)
        self.assertFalse(Historique.objects.filter(action="conflit").exists())

    def test_masque_dans_la_setlist_d_un_autre_seulement(self):
        for compte, attendu in ((self.camille, "Pas dans vos groupes"), (self.sacha, "Hymne caché"), (self.admin, "Hymne caché")):
            recu = self.recus(self.tirer(compte))[str(self.concert.uuid)]
            self.assertEqual(self.titre(recu["donnees"]["elements"]), attendu, compte)
        self.assertNotIn("Hymne", json.dumps(self.tirer(), ensure_ascii=False))
        # Une partition que la tablette de Sacha n'a pas encore envoyée : le NAS ne la connaît pas, il n'a rien à cacher.
        self.concert.elements = [self.element | {"import": str(uuid.uuid4()), "titre": "Pas encore envoyée"}]
        self.concert.save()
        recu = self.recus(self.tirer())[str(self.concert.uuid)]
        self.assertEqual(self.titre(recu["donnees"]["elements"]), "Pas encore envoyée")

    def test_la_tablette_ne_croit_pas_l_avoir_changee(self):
        revision, tablette = self.concert.revision, self.tablette(self.camille)
        tablette.synchroniser()
        self.assertEqual(tablette.synchroniser(), [])  # rien à envoyer
        # Après une restauration du NAS, elle rend toutes les setlists qu'elle a, celles des autres comprises.
        ligne = tablette.lignes[str(self.concert.uuid)]
        for base in (None, revision):
            tablette._rejouer(ligne, base, None if base is None else ligne.donnees)
            ligne.donnees = ligne.donnees | {"notes": ""}
            [reponse] = [r for r in tablette.envoyer() if r["uuid"] == ligne.uuid]
            self.assertEqual((reponse["statut"], reponse["message"]), ("applique", ""))
            self.assertIntacte(revision)
            self.assertFalse(ligne.en_attente)

    def test_une_tablette_qui_avait_recu_le_titre(self):
        """L'appli installée avant ce masque : renvoyer le titre qu'elle connaissait n'est pas un changement non plus."""
        revision = self.concert.revision
        reponse = self.envoyer(
            {"type": "setlist", "uuid": str(self.concert.uuid), "base_revision": None, "donnees": {"elements": self.concert.elements}}
        )
        self.assertEqual(reponse["statut"], "applique", reponse)
        self.assertEqual(self.titre(reponse["objet"]["donnees"]["elements"]), "Pas dans vos groupes")
        self.assertIntacte(revision)

    def test_la_partition_devient_visible_entre_temps(self):
        """Le titre masqué que la tablette rend n'est jamais pris pour un changement."""
        tablette = self.tablette(self.camille)
        tablette.synchroniser()
        self.recue.utilisateur = self.camille
        self.recue.save()
        ligne = tablette.lignes[str(self.concert.uuid)]
        tablette._rejouer(ligne, None, None)
        [reponse] = tablette.envoyer()
        self.assertEqual(reponse["statut"], "applique")
        self.assertEqual(self.titre(ligne.donnees["elements"]), "Hymne caché")
        self.assertIntacte(self.concert.revision)

    def test_sa_version_gardee_ne_le_dit_pas(self):
        """Elle n'a changé que le nom : sa copie part du contenu du NAS, sans ce qu'elle ne voit pas."""
        reponse = self.envoyer(
            {"type": "setlist", "uuid": str(self.concert.uuid), "base_revision": self.concert.revision, "donnees": {"titre": "Bal"},
             "base": {"titre": "Concert"}}
        )  # fmt: skip
        self.assertEqual(reponse["statut"], "conflit")
        self.assertNotIn("Hymne", json.dumps(reponse, ensure_ascii=False))
        copie = Setlist.objects.get(proprietaire=self.camille)
        self.assertEqual([e["type"] for e in copie.elements], ["oeuvre", "fichier"])
        self.assertEqual(self.titre(copie.elements), "Pas dans vos groupes")

    def test_dans_sa_propre_setlist_rien_ne_change(self):
        tablette = self.tablette(self.sacha)
        tablette.synchroniser()
        ligne = tablette.lignes[str(self.concert.uuid)]
        tablette.modifier(ligne.uuid, {"titre": "Concert d'été", "elements": list(reversed(ligne.donnees["elements"]))})
        [reponse] = [r for r in tablette.synchroniser() if r["uuid"] == ligne.uuid]
        self.assertEqual(reponse["statut"], "applique")
        self.concert.refresh_from_db()
        self.assertEqual((self.concert.titre, self.concert.elements[0]), ("Concert d'été", self.element))
        self.assertEqual(self.titre(ligne.donnees["elements"]), "Hymne caché")

    def promue(self):
        """La tablette de Camille a reçu le titre masqué ; devenue administratrice, elle refait un tirage complet."""
        tablette = self.tablette(self.camille)
        tablette.synchroniser()
        changer_compte(self.camille, par=self.admin, administrateur=True)
        self.camille = type(self.camille).objects.get(pk=self.camille.pk)
        tablette.compte = self.camille
        tablette.synchroniser()
        ligne = tablette.lignes[str(self.concert.uuid)]
        self.assertEqual(self.titre(ligne.donnees["elements"]), "Pas dans vos groupes")  # même révision : sautée
        return tablette, ligne

    def test_une_utilisatrice_devenue_administratrice(self):
        """Elle change l'ordre des morceaux : le titre masqué qu'elle rend n'est pas une saisie, le NAS garde le vrai."""
        tablette, ligne = self.promue()
        tablette.modifier(ligne.uuid, {"elements": list(reversed(ligne.donnees["elements"]))})
        [reponse] = tablette.envoyer()
        self.assertEqual((reponse["statut"], reponse["message"]), ("applique", ""))
        self.concert.refresh_from_db()
        self.assertEqual(self.concert.elements[0], self.element)
        self.assertEqual(self.titre(ligne.donnees["elements"]), "Hymne caché")

    def test_devenue_administratrice_avec_un_changement_entre_temps(self):
        """Seul le titre du NAS diffère de sa base masquée : ni conflit, ni copie."""
        tablette, ligne = self.promue()
        self.concert.lieu = "Salle B"
        self.concert.save()
        tablette.modifier(ligne.uuid, {"elements": list(reversed(ligne.donnees["elements"]))})
        [reponse] = tablette.envoyer()
        self.assertEqual((reponse["statut"], reponse["message"]), ("applique", ""))
        self.concert.refresh_from_db()
        self.assertEqual((self.concert.elements[0], self.concert.lieu), (self.element, "Salle B"))
        self.assertEqual(Setlist.objects.count(), 1)

    def test_le_nas_n_a_que_le_titre_masque(self):
        """La setlist est revenue au NAS par la tablette de Camille : celle de Sacha y remet le vrai titre, sans conflit."""
        de_sacha, de_camille = self.tablette(self.sacha), self.tablette(self.camille)
        for tablette in (de_sacha, de_camille):
            tablette.synchroniser()
        with revisions.effacement_autorise():
            self.concert.delete()
        for tablette in (de_camille, de_sacha):
            ligne = tablette.lignes[str(self.concert.uuid)]
            tablette._rejouer(ligne, None if tablette is de_camille else 0, None if tablette is de_camille else ligne.donnees)
            [reponse] = tablette.envoyer()
            self.assertEqual((reponse["statut"], reponse["message"]), ("applique", ""))
            retrouvee = Setlist.objects.get()
            attendu = "Pas dans vos groupes" if tablette is de_camille else "Hymne caché"
            self.assertEqual((retrouvee.proprietaire, self.titre(retrouvee.elements)), (self.sacha, attendu))
        self.assertFalse(Historique.objects.filter(action="conflit").exists())
        self.assertNotIn("Hymne", json.dumps(self.tirer(), ensure_ascii=False))
