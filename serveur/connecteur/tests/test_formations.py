"""
Créer et modifier une formation, ajouter, modifier et retirer un pupitre par le connecteur
(enregistrer_ensemble, enregistrer_pupitre, architecture §14) : mêmes contrôles, même révision, même
historique et même corbeille que la page Formations du site, et les tablettes reçoivent le résultat.
Formations et comptes inventés.
"""
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from bibliotheque import corbeille, echanges, revisions
from bibliotheque.models import Ensemble, Historique, Instrument, Pupitre
from bibliotheque.tests.outils import creer_compte, creer_ensemble, creer_pupitre
from synchro.tests.outils import AvecTablette

from .. import lectures, mcp_outils
from .aides import AppelOutils


class Base(AppelOutils, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = self.nommer(creer_compte("camille"), "Camille")
        self.sacha = self.nommer(creer_compte("compte-de-sacha"), "Sacha")
        self.compte = self.camille

    @staticmethod
    def nommer(compte, nom):
        compte.profil.nom_affiche = nom
        compte.profil.save()
        return compte

    def dernier(self, objet):
        return Historique.objects.filter(objet_uuid=objet.uuid).order_by("-id").first()

    def rien_ecrit(self):
        """Contexte : ni révision ni ligne d'historique ne sont écrites."""
        test = self

        class Contexte:
            def __enter__(self):
                self.avant = (revisions.valeur_actuelle(), Historique.objects.count())

            def __exit__(self, erreur, *_):
                if erreur is None:
                    test.assertEqual((revisions.valeur_actuelle(), Historique.objects.count()), self.avant)

        return Contexte()


# ---------------------------------------------------------------------------
# Formations
# ---------------------------------------------------------------------------


class CreerEnsembleTests(Base):
    def test_creer(self):
        reponse = self.outil(
            "enregistrer_ensemble", nom="  Harmonie   des Tilleuls ", type="harmonie", couleur="#8E2C48",
            description="Répétition le mardi",
        )
        ensemble = Ensemble.objets_actifs.get()
        self.assertEqual(
            (ensemble.nom, ensemble.type, ensemble.couleur, ensemble.description, ensemble.archive),
            ("Harmonie des Tilleuls", "harmonie", "#8E2C48", "Répétition le mardi", False),
        )
        self.assertIn("« Harmonie des Tilleuls » créée", reponse["fait"])
        self.assertEqual(reponse["formation"]["uuid"], str(ensemble.uuid))
        self.assertEqual(reponse["formation"]["type"], "Harmonie")
        self.assertEqual(reponse["formation"]["membres"], [])
        self.assertIn("enregistrer_pupitre", reponse["a_faire"])
        ligne = self.dernier(ensemble)
        self.assertEqual((ligne.action, ligne.via, ligne.utilisateur), ("creer", "claude", self.camille))

    def test_memes_valeurs_par_defaut_que_le_site(self):
        self.outil("enregistrer_ensemble", nom="Quintette du Lac")
        self.client.force_login(self.camille)
        page = self.client.get(reverse("web:ensembles"))
        initiales = {nom: page.context["formulaire"][nom].value() or "" for nom in ("type", "couleur", "description")}
        self.client.post(reverse("web:ensembles"), {"nom": "Quintette du Bois", **initiales})
        champs = ("type", "couleur", "description", "archive")
        claude, site = (Ensemble.objets_actifs.filter(nom=nom).values(*champs).get() for nom in ("Quintette du Lac", "Quintette du Bois"))
        self.assertEqual(claude, site)

    def test_deja_la_malgre_majuscules_accents_et_espaces(self):
        ensemble = creer_ensemble("Harmonie des Érables", type="harmonie")
        for nom in ("Harmonie des Érables", "HARMONIE DES ERABLES", " harmonie  des  erables ", "Harmonie desÉrables"):
            with self.subTest(nom=nom), self.rien_ecrit():
                reponse = self.outil("enregistrer_ensemble", nom=nom, type="jazz")
                self.assertIn("Rien n'a été créé", reponse["fait"])
                self.assertIn("existe déjà", reponse["fait"])
                self.assertIn(str(ensemble.uuid), reponse["fait"])
                self.assertEqual(reponse["formation"]["uuid"], str(ensemble.uuid))
                self.assertEqual(reponse["formation"]["type"], "Harmonie")
        self.assertEqual(Ensemble.objects.count(), 1)

    def test_deja_la_mais_archivee(self):
        creer_ensemble("Big band du Moulin", archive=True)
        fait = self.outil("enregistrer_ensemble", nom="big band du moulin")["fait"]
        self.assertIn("archivée", fait)
        self.assertIn("archivee=false", fait)

    def test_un_nom_voisin_n_est_pas_le_meme(self):
        creer_ensemble("Harmonie des Érables")
        self.outil("enregistrer_ensemble", nom="Harmonie des Érables junior")
        self.assertEqual(Ensemble.objets_actifs.count(), 2)

    def test_la_ponctuation_et_les_symboles_comptent(self):
        """Seuls majuscules, accents et espaces sont ignorés : « 1+1 » n'est pas « 11 »."""
        for nom in ("Groupe 1+1", "Groupe 11", "Duo ♥", "Duo ★", "Trio Do-Ré", "Trio Do/Ré"):
            with self.subTest(nom=nom):
                self.assertIn("créée", self.outil("enregistrer_ensemble", nom=nom)["fait"])
        self.assertIn("existe déjà", self.outil("enregistrer_ensemble", nom="groupe 1 + 1")["fait"])
        self.assertEqual(Ensemble.objets_actifs.count(), 6)

    def test_le_meme_nom_tape_autrement(self):
        """Apostrophe droite ou courbe, œ ou oe, accent en un ou deux caractères : une question de clavier."""
        creer_ensemble("Chœur de l’Étang")
        for nom in ("Chœur de l'Étang", "CHOEUR DE L'ETANG", "Chœur de l’E\u0301tang"):
            with self.subTest(nom=nom), self.rien_ecrit():
                self.assertIn("existe déjà", self.outil("enregistrer_ensemble", nom=nom)["fait"])

    def test_noms_sans_lettre_latine_compares_tels_quels(self):
        """Un nom dont la forme normalisée est vide ne « ressemble » pas à tous les autres."""
        self.outil("enregistrer_ensemble", nom="★★")
        self.outil("enregistrer_ensemble", nom="♥")
        self.assertEqual(Ensemble.objets_actifs.count(), 2)
        self.assertIn("existe déjà", self.outil("enregistrer_ensemble", nom="♥")["fait"])

    def test_meme_nom_a_la_corbeille(self):
        ancienne = creer_ensemble("Fanfare du Port")
        corbeille.mettre_a_la_corbeille(ancienne, par=self.camille, via="web")
        with self.rien_ecrit():
            message = self.erreur("enregistrer_ensemble", nom="fanfare du port")
        self.assertIn("à la corbeille", message)
        self.assertIn("page Corbeille", message)
        self.assertIn("Rien n'a été créé", message)
        # Une formation active de ce nom passe avant celle de la corbeille.
        active = creer_ensemble("Fanfare du port")
        self.assertEqual(self.outil("enregistrer_ensemble", nom="Fanfare du Port")["formation"]["uuid"], str(active.uuid))

    def test_refus(self):
        for arguments, attendu in (
            ({}, "nom"),
            ({"type": "jazz"}, "nom"),
            ({"nom": "   "}, "nom"),
            ({"nom": "x" * 151}, "150"),
            ({"nom": "Trio", "type": "fanfare"}, "valeurs permises"),
            ({"nom": "Trio", "couleur": "rouge"}, "#RRGGBB"),
            ({"nom": "Trio", "couleur": "#12345"}, "#RRGGBB"),
            ({"nom": "Trio", "couleur": "#12345;"}, "#RRGGBB"),
        ):
            with self.subTest(arguments=arguments), self.rien_ecrit():
                self.assertIn(attendu, self.erreur("enregistrer_ensemble", **arguments))
        self.assertFalse(Ensemble.objects.exists())

    def test_formation_et_revision_dans_la_meme_transaction(self):
        """§4.0.1 : une seule révision ; si l'historique échoue, ni la formation ni la révision ne restent."""
        avant = revisions.valeur_actuelle()
        self.outil("enregistrer_ensemble", nom="Trio des Quais")
        self.assertEqual(Ensemble.objets_actifs.get().revision, avant + 1)
        self.assertEqual(revisions.valeur_actuelle(), avant + 1)
        with self.rien_ecrit(), mock.patch("web.ecritures.historique.tracer", side_effect=RuntimeError("panne")):
            with self.assertLogs("connecteur.mcp_outils", "ERROR"):
                self.erreur("enregistrer_ensemble", nom="Quatuor des Quais")
        self.assertEqual(Ensemble.objects.count(), 1)


class ModifierEnsembleTests(Base):
    def setUp(self):
        super().setUp()
        self.ensemble = creer_ensemble("Harmonie des Érables", type="harmonie", couleur="#123456", description="Mardi")

    def test_seulement_les_champs_donnes(self):
        reponse = self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), description="Jeudi")
        self.ensemble.refresh_from_db()
        self.assertEqual(
            (self.ensemble.nom, self.ensemble.type, self.ensemble.couleur, self.ensemble.description),
            ("Harmonie des Érables", "harmonie", "#123456", "Jeudi"),
        )
        self.assertIn("description", reponse["fait"])
        ligne = self.dernier(self.ensemble)
        self.assertEqual((ligne.action, ligne.via), ("modifier", "claude"))
        self.assertEqual(ligne.details, {"avant": {"description": "Mardi"}, "apres": {"description": "Jeudi"}})

    def test_par_son_nom_exact_et_renommer(self):
        self.outil("enregistrer_ensemble", uuid="harmonie des érables", nom="Harmonie du Vallon")
        self.ensemble.refresh_from_db()
        self.assertEqual(self.ensemble.nom, "Harmonie du Vallon")

    def test_corriger_la_casse_de_son_propre_nom(self):
        reponse = self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), nom="HARMONIE DES ÉRABLES")
        self.assertNotIn("remarque", reponse)
        self.ensemble.refresh_from_db()
        self.assertEqual(self.ensemble.nom, "HARMONIE DES ÉRABLES")

    def test_renommer_comme_une_autre(self):
        """Le site le permet : la réponse le signale seulement (le nom ne suffit plus à la désigner)."""
        autre = creer_ensemble("Harmonie du Vallon")
        reponse = self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), nom="Harmonie du Vallon")
        self.assertIn(str(autre.uuid), reponse["remarque"])
        message = self.erreur("enregistrer_ensemble", uuid="Harmonie du Vallon", type="jazz")
        self.assertIn("Plusieurs formations", message)
        self.assertIn(str(autre.uuid), message)
        self.assertIn(str(self.ensemble.uuid), message)

    def test_vider_la_description(self):
        self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), description="")
        self.ensemble.refresh_from_db()
        self.assertEqual(self.ensemble.description, "")

    def test_archiver_puis_sortir_des_archives(self):
        fait = self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), archivee=True)["fait"]
        self.assertIn("archivée", fait)
        self.ensemble.refresh_from_db()
        self.assertTrue(self.ensemble.archive)
        self.assertEqual(self.dernier(self.ensemble).resume, "Formation « Harmonie des Érables » archivée.")
        self.assertIn("sortie des archives", self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), archivee=False)["fait"])
        self.ensemble.refresh_from_db()
        self.assertFalse(self.ensemble.archive)

    def test_rien_ne_change(self):
        with self.rien_ecrit():
            fait = self.outil("enregistrer_ensemble", uuid=str(self.ensemble.uuid), nom="Harmonie des Érables", archivee=False)["fait"]
            self.assertIn("Rien n'a changé", fait)

    def test_refus(self):
        uuid = str(self.ensemble.uuid)
        for arguments, attendu in (
            ({"uuid": uuid}, "Rien à modifier"),
            ({"uuid": uuid, "nom": " "}, "nom"),
            ({"uuid": uuid, "couleur": ""}, "#RRGGBB"),
            ({"uuid": "Harmonie inconnue", "nom": "X"}, "inconnue"),
            ({"uuid": "00000000-0000-4000-8000-000000000000", "nom": "X"}, "inconnue"),
        ):
            with self.subTest(arguments=arguments), self.rien_ecrit():
                self.assertIn(attendu, self.erreur("enregistrer_ensemble", **arguments))

    def test_a_la_corbeille(self):
        corbeille.mettre_a_la_corbeille(self.ensemble, par=self.camille, via="web")
        self.assertIn("corbeille", self.erreur("enregistrer_ensemble", uuid=str(self.ensemble.uuid), nom="X"))


# ---------------------------------------------------------------------------
# Pupitres
# ---------------------------------------------------------------------------


class PupitreBase(Base):
    def setUp(self):
        super().setUp()
        self.harmonie = creer_ensemble("Harmonie des Érables", type="harmonie")

    def pupitre(self, **arguments):
        return self.outil("enregistrer_pupitre", **{"ensemble": "Harmonie des Érables", "compte": "Camille", **arguments})

    def refus(self, **arguments):
        with self.rien_ecrit():
            return self.erreur("enregistrer_pupitre", **{"ensemble": "Harmonie des Érables", "compte": "Camille", **arguments})

    def actifs(self, compte=None):
        return [str(p) for p in Pupitre.objets_actifs.filter(utilisateur=compte or self.camille).select_related("instrument").order_by("id")]


class AjouterPupitreTests(PupitreBase):
    def test_ajouter(self):
        reponse = self.pupitre(instrument="Trompette", transposition="sib", pupitre="2", principal=True)
        objet = Pupitre.objets_actifs.get()
        self.assertEqual((objet.ensemble, objet.utilisateur, objet.instrument.nom), (self.harmonie, self.camille, "Trompette"))
        self.assertEqual((objet.transposition, objet.cle, objet.pupitre, objet.principal), ("sib", "", "2", True))
        self.assertIn("Camille", reponse["fait"])
        self.assertIn("Trompette en Si♭ 2", reponse["fait"])
        self.assertEqual(reponse["pupitre"]["uuid"], str(objet.uuid))
        self.assertEqual(reponse["pupitre"]["compte"], "Camille")
        ligne = self.dernier(objet)
        self.assertEqual((ligne.action, ligne.via, ligne.utilisateur), ("pupitre", "claude", self.camille))

    def test_meme_resultat_que_le_site(self):
        self.pupitre(instrument="Clarinette", pupitre="1")
        self.client.force_login(self.sacha)
        self.client.post(
            reverse("web:ensemble", args=[self.harmonie.uuid]),
            {"action": "pupitre", "utilisateur": self.sacha.pk, "instrument": Instrument.objets_actifs.get(nom="Clarinette").pk,
             "transposition": "", "cle": "", "pupitre": "1"},
        )
        champs = ("ensemble", "instrument", "transposition", "cle", "pupitre", "principal", "supprime")
        claude, site = (Pupitre.objects.filter(utilisateur=compte).values(*champs).get() for compte in (self.camille, self.sacha))
        self.assertEqual(claude, site)
        lignes = Historique.objects.filter(action="pupitre").order_by("id")
        self.assertEqual([ligne.via for ligne in lignes], ["claude", "web"])
        self.assertEqual(lignes[0].resume.replace("Camille", "Sacha"), lignes[1].resume)

    def test_compte_par_nom_affiche_ou_identifiant(self):
        for designation in ("Sacha", "sacha", "compte-de-sacha"):
            with self.subTest(designation=designation):
                self.assertEqual(self.pupitre(compte=designation, instrument="Tuba")["pupitre"]["compte"], "Sacha")
        self.assertEqual(self.actifs(self.sacha), ["Tuba"])

    def test_compte_inconnu_ou_ambigu(self):
        message = self.refus(compte="Dominique", instrument="Tuba")
        self.assertIn("Camille, Sacha", message)
        self.assertIn("appli", message)
        self.sacha.is_active = False
        self.sacha.save()
        self.assertIn("inconnu", self.refus(compte="Sacha", instrument="Tuba"))
        self.nommer(creer_compte("dominique"), "camille")  # même nom affiché que l'autre compte
        message = self.refus(compte="Camille", instrument="Tuba")
        self.assertIn("Plusieurs comptes", message)
        self.assertIn("dominique", message)

    def test_l_uuid_departage_deux_comptes(self):
        """L'identifiant de l'un est le nom affiché de l'autre : la réponse au refus désigne bien chacun."""
        dominique = self.nommer(creer_compte("dominique"), "")
        self.nommer(self.sacha, "Dominique")
        message = self.refus(compte="dominique", instrument="Tuba")
        self.assertIn("compte-de-sacha", message)
        for compte, pupitre in ((dominique, "1"), (self.sacha, "2")):
            self.assertIn(str(compte.profil.uuid), message)
            self.pupitre(compte=str(compte.profil.uuid), instrument="Tuba", pupitre=pupitre)
            self.assertEqual(self.actifs(compte), [f"Tuba {pupitre}"])

    def test_synonyme_du_dictionnaire(self):
        reponse = self.pupitre(instrument="sax alto")
        self.assertEqual(self.actifs(), ["Saxophone alto"])
        self.assertIn("« sax alto »", reponse["remarque"])
        self.assertIn("Saxophone alto", reponse["remarque"])
        self.assertNotIn("remarque", self.pupitre(compte="Sacha", instrument="saxophone ALTO"))

    def test_instrument_inconnu_liste_les_choix_proches(self):
        message = self.refus(instrument="saxophone")
        for nom in ("Saxophone soprano", "Saxophone alto", "Saxophone ténor", "Saxophone baryton"):
            self.assertIn(nom, message)
        self.assertNotIn("Timbales", message)
        self.assertEqual(lectures.instruments_proches("saxophone", limite=1)[0][:9], "Saxophone")
        self.assertEqual(lectures.instruments_proches("saxophone")[-1], "Xylophone")  # ressemble, mais après les saxophones
        self.assertIn("Clarinette", self.refus(instrument="Clarinete en Si♭ 1"))
        self.assertIn("Trompette", self.refus(instrument="tronpette"))
        # Rien de proche : toute la liste, pour que Claude (ou la personne) choisisse.
        message = self.refus(instrument="xyzzy")
        self.assertIn("Piccolo", message)
        self.assertIn("Batterie", message)
        self.assertIn("inconnu", self.refus(instrument="  "))

    def test_instrument_ambigu(self):
        """Un synonyme partagé par deux instruments (dictionnaire complété) : jamais le premier venu."""
        for nom in ("Bugle", "Cornet"):
            objet = Instrument.objets_actifs.get(nom=nom)
            objet.synonymes = [*objet.synonymes, "petit cuivre"]
            objet.save()
        message = self.refus(instrument="Petit cuivre")
        self.assertIn("Bugle", message)
        self.assertIn("Cornet", message)
        self.assertIn("plusieurs instruments", message)

    def test_mot_qui_nomme_plusieurs_instruments(self):
        """« alto » est un synonyme du saxophone, mais aussi l'alto à cordes, la clarinette alto... : à la personne de dire."""
        for mot, choix in (
            ("alto", ("Saxophone alto", "Alto (cordes)", "Clarinette alto", "Flûte alto", "Saxhorn alto")),
            ("Basse", ("Guitare basse", "Clarinette basse", "Trombone basse", "Saxophone basse")),
        ):
            with self.subTest(mot=mot):
                message = self.refus(instrument=mot)
                self.assertIn("plusieurs instruments", message)
                for nom in choix:
                    self.assertIn(nom, message)
        self.pupitre(instrument="Alto (cordes)")
        self.pupitre(instrument="violon alto")  # le même, par un synonyme sans équivoque
        self.pupitre(instrument="ténor")  # un seul ténor dans la liste
        self.assertEqual(self.actifs(), ["Alto (cordes)", "Saxophone ténor"])

    def test_instrument_desactive(self):
        objet = Instrument.objets_actifs.get(nom="Triangle")
        objet.actif = False
        objet.save()
        self.assertIn("inconnu", self.refus(instrument="Triangle"))

    def test_pas_de_doublon_exact(self):
        premier = self.pupitre(instrument="Clarinette", transposition="sib", pupitre="1")["pupitre"]["uuid"]
        for arguments in (
            {"transposition": "sib", "pupitre": "1"},
            {"pupitre": "1"},  # transposition vide = celle de l'instrument (§7.1)
            {"transposition": "sib", "pupitre": " 1er "},
        ):
            with self.subTest(arguments=arguments), self.rien_ecrit():
                reponse = self.pupitre(instrument="cl.", **arguments)
                self.assertIn("Rien n'a changé", reponse["fait"])
                self.assertEqual(reponse["pupitre"]["uuid"], premier)
        self.assertEqual(self.actifs(), ["Clarinette en Si♭ 1"])
        # Déjà là mais « principal » donné : seul ce champ change.
        self.assertIn("principal", self.pupitre(instrument="Clarinette", pupitre="1", principal=True)["fait"])
        self.assertTrue(Pupitre.objets_actifs.get().principal)

    def test_deux_pupitres_du_meme_instrument_comme_sur_le_site(self):
        """Le site l'accepte : ajouté, et la réponse donne l'autre, au cas où ce serait un remplacement."""
        premier = self.pupitre(instrument="Trompette", pupitre="1")["pupitre"]["uuid"]
        reponse = self.pupitre(instrument="Trompette", pupitre="2")
        self.assertEqual(self.actifs(), ["Trompette 1", "Trompette 2"])
        self.assertIn(premier, reponse["remarque"])
        self.assertIn("Trompette 1", reponse["remarque"])

    def test_deux_pupitres_qui_ne_different_que_par_la_cle(self):
        """L'appli ne montre pas la clé habituelle de l'instrument ; les réponses, si : les deux se distinguent."""
        self.pupitre(instrument="Trombone", pupitre="1")
        reponse = self.pupitre(instrument="Trombone", pupitre="1", cle="fa")
        self.assertIn("Trombone 1 (clé de fa)", reponse["fait"])
        self.assertEqual(reponse["formation"]["membres"][0]["pupitres"], ["Trombone 1", "Trombone 1 (clé de fa)"])
        message = self.refus(instrument="Trombone", pupitre="1", retirer=True)
        self.assertIn("« Trombone 1 » (", message)
        self.assertIn("« Trombone 1 (clé de fa) » (", message)

    def test_formation_mise_a_la_corbeille_pendant_la_demande(self):
        """L'autre compte la met à la corbeille après sa lecture par l'outil : rien n'est écrit dedans."""
        vraie = lectures.comptes_designes

        def pendant(*arguments, **options):
            corbeille.mettre_a_la_corbeille(Ensemble.objects.get(pk=self.harmonie.pk), par=self.sacha, via="web")
            return vraie(*arguments, **options)

        with mock.patch("connecteur.lectures.comptes_designes", pendant):
            message = self.erreur("enregistrer_pupitre", ensemble="Harmonie des Érables", compte="Camille", instrument="Tuba")
        self.assertIn("corbeille", message)
        self.assertFalse(Pupitre.objects.exists())

    def test_plusieurs_principaux_comme_sur_le_site(self):
        self.pupitre(instrument="Flûte", principal=True)
        self.pupitre(instrument="Piccolo", principal=True)
        self.assertEqual(Pupitre.objets_actifs.filter(principal=True).count(), 2)

    def test_refus(self):
        self.assertIn("obligatoire", self.refus())
        self.assertIn("valeurs permises", self.refus(instrument="Tuba", transposition="do"))
        self.assertIn("valeurs permises", self.refus(instrument="Tuba", cle="sol2"))
        self.assertIn("20", self.refus(instrument="Tuba", pupitre="x" * 21))
        self.assertIn("inconnue", self.refus(ensemble="Fanfare", instrument="Tuba"))
        corbeille.mettre_a_la_corbeille(self.harmonie, par=self.camille, via="web")
        self.assertIn("corbeille", self.refus(ensemble=str(self.harmonie.uuid), instrument="Tuba"))


class ModifierPupitreTests(PupitreBase):
    def setUp(self):
        super().setUp()
        self.premier = creer_pupitre(self.harmonie, self.camille, "Trompette", transposition="sib", pupitre="1", principal=True)

    def test_seulement_les_champs_donnes(self):
        reponse = self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), pupitre="2")
        self.assertIn("Trompette en Si♭ 1", reponse["fait"])
        self.assertIn("Trompette en Si♭ 2", reponse["fait"])
        self.premier.refresh_from_db()
        self.assertEqual((self.premier.transposition, self.premier.pupitre, self.premier.principal), ("sib", "2", True))
        self.assertEqual(Pupitre.objects.count(), 1)
        ligne = self.dernier(self.premier)
        self.assertEqual((ligne.action, ligne.via), ("pupitre", "claude"))
        self.assertEqual(ligne.resume, reponse["fait"])  # la page Historique montre la phrase : l'avant et l'après
        self.assertEqual(ligne.details, {"avant": {"pupitre": "1"}, "apres": {"pupitre": "2"}})
        # Vider un champ et retirer « principal ».
        self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), transposition="", pupitre="", principal=False)
        self.premier.refresh_from_db()
        self.assertEqual((self.premier.transposition, self.premier.pupitre, self.premier.principal), ("", "", False))

    def test_la_phrase_montre_toujours_le_changement(self):
        """Même quand le libellé de l'appli ne le dit pas (clé habituelle de l'instrument, transposition « ut »...)."""
        for avant, champ, valeur, apres in (
            ("Trompette en Si♭ 1 (principal)", "cle", "sol", "Trompette en Si♭ 1 (clé de sol, principal)"),
            ("Trompette en Si♭ 1 (clé de sol, principal)", "cle", "tablature", "Trompette en Si♭ 1 (tablature, principal)"),
            ("Trompette en Si♭ 1 (tablature, principal)", "cle", "fa", "Trompette en Si♭ 1 (clé de fa) (principal)"),
            ("Trompette en Si♭ 1 (clé de fa) (principal)", "cle", "", "Trompette en Si♭ 1 (principal)"),
            ("Trompette en Si♭ 1 (principal)", "transposition", "", "Trompette 1 (principal)"),
            ("Trompette 1 (principal)", "transposition", "ut", "Trompette 1 (en Ut, principal)"),
            ("Trompette 1 (en Ut, principal)", "transposition", "autre", "Trompette 1 (autre transposition, principal)"),
        ):
            with self.subTest(champ=champ, valeur=valeur):
                reponse = self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), **{champ: valeur})
                self.assertIn(f"« {avant} » devient « {apres} »", reponse["fait"])
                self.assertEqual(self.dernier(self.premier).resume, reponse["fait"])

    def test_rien_ne_change(self):
        with self.rien_ecrit():
            reponse = self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), pupitre="1")
            self.assertIn("Rien n'a changé", reponse["fait"])

    def test_pas_de_doublon_par_modification(self):
        second = creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="2")
        message = self.refus(instrument="Trompette", uuid=str(self.premier.uuid), pupitre="2")
        self.assertIn(str(second.uuid), message)

    def test_doublon_deja_la_modifiable(self):
        """Le site laisse ajouter deux fois le même pupitre : modifier l'un d'eux reste possible."""
        creer_pupitre(self.harmonie, self.camille, "Trompette", transposition="sib", pupitre="1")
        self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), principal=False)
        self.premier.refresh_from_db()
        self.assertFalse(self.premier.principal)

    def test_le_pupitre_doit_etre_celui_qu_on_designe(self):
        uuid = str(self.premier.uuid)
        for arguments in (
            {"instrument": "Bugle"},  # un autre instrument est un autre pupitre
            {"instrument": "Trompette", "compte": "Sacha"},
            {"instrument": "Trompette", "ensemble": str(creer_ensemble("Big band du Moulin").uuid)},
        ):
            with self.subTest(arguments=arguments):
                message = self.refus(uuid=uuid, pupitre="2", **arguments)
                self.assertIn("Trompette en Si♭ 1", message)
                self.assertIn("Harmonie des Érables", message)
        self.assertIn("uuid", self.refus(instrument="Trompette", uuid="pas-un-uuid"))
        self.assertIn("voir_ensemble", self.refus(instrument="Trompette", uuid="00000000-0000-4000-8000-000000000000"))

    def test_voir_ensemble_donne_les_uuid(self):
        self.assertEqual(
            self.outil("voir_ensemble", uuid="Harmonie des Érables")["pupitres"],
            [{
                "uuid": str(self.premier.uuid), "compte": "Camille", "libelle": "Trompette en Si♭ 1", "instrument": "Trompette",
                "transposition": "sib", "cle": "", "pupitre": "1", "principal": True,
            }],
        )


class RetirerPupitreTests(PupitreBase):
    def setUp(self):
        super().setUp()
        self.premier = creer_pupitre(self.harmonie, self.camille, "Trompette", transposition="sib", pupitre="1")

    def test_retirer_comme_le_site(self):
        reponse = self.pupitre(instrument="Trompette", retirer=True)
        self.assertIn("Pupitre retiré", reponse["fait"])
        self.assertIn("Trompette en Si♭ 1", reponse["fait"])
        self.premier.refresh_from_db()
        self.assertTrue(self.premier.supprime)  # corbeille : la ligne reste
        self.assertTrue(self.premier.suppression_directe)
        ligne = self.dernier(self.premier)
        self.assertEqual((ligne.action, ligne.via), ("pupitre", "claude"))
        # Les pupitres ne sont pas dans la page Corbeille : la réponse dit comment le remettre.
        self.assertNotIn("orbeille", reponse["fait"])
        self.assertIn("ajouter de nouveau", reponse["fait"])
        self.pupitre(instrument="Trompette", transposition="sib", pupitre="1")
        self.assertEqual(self.actifs(), ["Trompette en Si♭ 1"])

    def test_plusieurs_candidats(self):
        second = creer_pupitre(self.harmonie, self.camille, "Trompette", transposition="sib", pupitre="2")
        message = self.refus(instrument="Trompette", retirer=True)
        self.assertIn(str(self.premier.uuid), message)
        self.assertIn(str(second.uuid), message)
        self.pupitre(instrument="Trompette", pupitre="2", retirer=True)
        self.assertEqual(self.actifs(), ["Trompette en Si♭ 1"])
        troisieme = creer_pupitre(self.harmonie, self.camille, "Trompette", pupitre="3")
        self.pupitre(instrument="Trompette", uuid=str(troisieme.uuid), retirer=True)
        self.assertEqual(self.actifs(), ["Trompette en Si♭ 1"])

    def test_retirer_un_instrument_ou_un_compte_desactive(self):
        """Comme sur le site : le pupitre est encore là, il se retire, avec ou sans son uuid."""
        second = creer_pupitre(self.harmonie, self.sacha, "Tuba")
        objet = self.premier.instrument
        objet.actif = False
        objet.save()
        self.sacha.is_active = False
        self.sacha.save()
        self.pupitre(instrument="Trompette", uuid=str(self.premier.uuid), retirer=True)
        self.pupitre(compte="Sacha", instrument="tuba", retirer=True)
        for retire in (self.premier, second):
            retire.refresh_from_db()
            self.assertTrue(retire.supprime)
        # Plus rien à retirer ici : ils ne sont plus proposés, comme dans les listes du site.
        self.assertIn("Instrument « Trompette » inconnu", self.refus(instrument="Trompette", retirer=True))
        self.assertIn("Compte « Sacha » inconnu", self.refus(compte="Sacha", instrument="Tuba"))

    def test_rien_a_retirer(self):
        message = self.refus(instrument="Trompette", pupitre="2", retirer=True)
        self.assertIn("Rien n'a été retiré", message)
        self.assertIn("Trompette en Si♭ 1", message)
        message = self.refus(compte="Sacha", instrument="Trompette", retirer=True)
        self.assertIn("aucun pupitre", message)
        self.assertEqual(self.actifs(), ["Trompette en Si♭ 1"])


# ---------------------------------------------------------------------------
# Autour des deux outils
# ---------------------------------------------------------------------------


class TablettesTests(AvecTablette, Base):
    """La formation et le pupitre créés par Claude arrivent sur la tablette, comme ceux du site (§6.2)."""

    def test_la_tablette_recoit_la_formation_et_le_pupitre(self):
        jeton, _donnees = self.appairer(self.camille)
        depuis = self.api("get", "synchro", jeton).json()["revision"]
        formation = self.outil("enregistrer_ensemble", nom="Harmonie des Tilleuls", type="harmonie")["formation"]["uuid"]
        pupitre = self.outil("enregistrer_pupitre", ensemble=formation, compte="Camille", instrument="Clarinette", pupitre="2")
        tirage = self.api("get", "synchro", jeton, requete=f"depuis={depuis}").json()
        recus = {objet["type"]: objet for objet in tirage["objets"]}
        self.assertEqual(recus["ensemble"]["uuid"], formation)
        self.assertEqual(recus["ensemble"]["donnees"]["nom"], "Harmonie des Tilleuls")
        self.assertEqual(recus["pupitre"]["uuid"], pupitre["pupitre"]["uuid"])
        self.assertEqual(recus["pupitre"]["donnees"]["ensemble"], formation)
        self.assertFalse(tirage["encore"])
        # Le retrait arrive aussi : une pierre tombale, jamais une disparition muette.
        self.outil("enregistrer_pupitre", ensemble=formation, compte="Camille", instrument="Clarinette", retirer=True)
        suite = self.api("get", "synchro", jeton, requete=f"depuis={tirage['revision']}").json()
        self.assertEqual([(o["type"], o["supprime"]) for o in suite["objets"]], [("pupitre", True)])

    def test_une_revision_par_ecriture(self):
        avant = revisions.valeur_actuelle()
        formation = self.outil("enregistrer_ensemble", nom="Trio des Quais")["formation"]["uuid"]
        self.outil("enregistrer_ensemble", uuid=formation, type="jazz", couleur="#8E2C48")
        self.outil("enregistrer_pupitre", ensemble=formation, compte="Camille", instrument="Contrebasse")
        self.assertEqual(revisions.valeur_actuelle(), avant + 3)
        objets = echanges.tirer(avant, compte=self.compte)["objets"]
        self.assertEqual([(o["type"], o["revision"]) for o in objets], [("ensemble", avant + 2), ("pupitre", avant + 3)])


class RenvoisTests(Base):
    """Les réponses qui parlent de créer une formation ou un pupitre renvoient vers les nouveaux outils."""

    def test_aucune_formation(self):
        remarque = self.outil("lister_ensembles")["remarque"]
        self.assertIn("enregistrer_ensemble", remarque)
        self.assertIn("enregistrer_pupitre", remarque)

    def test_compte_sans_pupitre(self):
        self.assertTrue(any("enregistrer_pupitre" in ligne for ligne in self.outil("etat_bibliotheque")["a_faire"]))
        self.assertIn("enregistrer_pupitre", self.outil("manquants")["remarque"])

    def test_consignes_et_annonces(self):
        from .. import mcp

        self.assertIn("enregistrer_ensemble", mcp.INSTRUCTIONS)
        self.assertIn("enregistrer_pupitre", mcp.INSTRUCTIONS)
        schema = mcp_outils.OUTILS["enregistrer_ensemble"][0]["inputSchema"]
        self.assertEqual(schema["properties"]["type"]["enum"], list(Ensemble.Type.values))
        schema = mcp_outils.OUTILS["enregistrer_pupitre"][0]["inputSchema"]
        self.assertEqual(schema["required"], ["ensemble", "compte", "instrument"])


class InstrumentsTests(TestCase):
    def test_instruments_nommes(self):
        def noms(texte):
            return [i.nom for i in lectures.instruments_nommes(texte)]

        self.assertEqual(noms("Clarinette"), ["Clarinette"])
        self.assertEqual(noms("Sax. A."), ["Saxophone alto"])
        # Le nom passe avant un synonyme : « Baryton » est un instrument, pas le saxophone.
        self.assertEqual(noms("baryton"), ["Baryton"])
        self.assertEqual(noms("saxophone"), [])
        # Plusieurs sens : celui du dictionnaire d'abord (chercher_oeuvres, modifier_partie s'en servent).
        self.assertEqual(noms("alto")[0], "Saxophone alto")
        self.assertIn("Alto (cordes)", noms("alto"))
        self.assertEqual(lectures.instrument_par_nom("basse").nom, "Guitare basse")
        self.assertEqual(noms(""), [])
