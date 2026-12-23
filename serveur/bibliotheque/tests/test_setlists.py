"""Setlists (architecture §5.4, §9) : enregistrer_setlist, éléments, historique, fichier reçu rangé."""
import datetime
import uuid

from django.test import TestCase

from bibliotheque import corbeille, setlists
from bibliotheque.models import Historique, Setlist

from .outils import creer_compte, creer_ensemble, creer_oeuvre


class ElementsTests(TestCase):
    def test_forme_canonique_et_cles_completees(self):
        oeuvre = str(uuid.uuid4())
        elements = setlists.valider_elements(
            [
                {"type": "oeuvre", "oeuvre": oeuvre.upper(), "note": "attaque franche", "enchainer": True},
                {"cle": "e1", "type": "pause", "texte": "Entracte"},
                {"type": "texte", "texte": "Annonce du chef"},
            ],
            completer_cles=True,
        )
        self.assertEqual([e["cle"] for e in elements], ["e2", "e1", "e3"])
        self.assertEqual(elements[0]["oeuvre"], oeuvre)

    def test_refus(self):
        cas = {
            "pas une liste": {"type": "pause"},
            "pas un objet": ["pause"],
            "sans clé": [{"type": "pause"}],
            "clé en double": [{"cle": "a", "type": "pause"}, {"cle": "a", "type": "pause"}],
            "type inconnu": [{"cle": "a", "type": "danse"}],
            "champ inconnu": [{"cle": "a", "type": "pause", "oeuvre": str(uuid.uuid4())}],
            "œuvre manquante": [{"cle": "a", "type": "oeuvre"}],
            "uuid illisible": [{"cle": "a", "type": "oeuvre", "oeuvre": "Africa"}],
            "enchaîner non booléen": [{"cle": "a", "type": "oeuvre", "oeuvre": str(uuid.uuid4()), "enchainer": "oui"}],
            "texte trop long": [{"cle": "a", "type": "pause", "texte": "x" * 201}],
            "fichier sans import": [{"cle": "a", "type": "fichier", "titre": "Photo"}],
            "trop d'éléments": [{"cle": f"e{n}", "type": "pause"} for n in range(setlists.NOMBRE_MAX_ELEMENTS + 1)],
        }
        for nom, elements in cas.items():
            with self.subTest(nom), self.assertRaises(setlists.SetlistInvalide) as erreur:
                setlists.valider_elements(elements)
            self.assertTrue(str(erreur.exception))


class EnregistrerTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.ensemble = creer_ensemble("Harmonie")
        self.oeuvre = creer_oeuvre("Africa")

    def creer(self, **donnees):
        valeurs = {"titre": "Concert de printemps", "ensemble": self.ensemble, "date": "2027-04-10", "heure": "20:30"}
        valeurs.update(donnees)
        return setlists.enregistrer_setlist(valeurs, par=self.camille, via="web")

    def test_creation(self):
        setlist = self.creer(elements=[{"type": "oeuvre", "oeuvre": str(self.oeuvre.uuid)}], lieu="Salle des fêtes")
        setlist.refresh_from_db()
        self.assertEqual(setlist.proprietaire, self.camille)
        self.assertEqual(setlist.date, datetime.date(2027, 4, 10))
        self.assertEqual(setlist.heure, datetime.time(20, 30))
        self.assertEqual(setlist.elements, [{"cle": "e1", "type": "oeuvre", "oeuvre": str(self.oeuvre.uuid)}])
        self.assertGreater(setlist.revision, 0)
        ligne = Historique.objects.get(action="creer", objet_uuid=setlist.uuid)
        self.assertEqual(ligne.resume, "Setlist « Concert de printemps » créée.")
        self.assertEqual(ligne.details["apres"]["ensemble"], str(self.ensemble.uuid))

    def test_proprietaire_par_uuid_de_profil(self):
        setlist = self.creer(proprietaire=str(self.sacha.profil.uuid))
        self.assertEqual(setlist.proprietaire, self.sacha)
        self.assertEqual(self.creer(proprietaire=None).proprietaire, None)
        with self.assertRaises(setlists.SetlistInvalide):
            self.creer(proprietaire=str(uuid.uuid4()))

    def test_un_simple_utilisateur_n_ecrit_qu_en_son_nom(self):
        """Au nom d'un autre, elle ouvrirait à toute la formation ce que voit cet autre (§4.7)."""
        lou = creer_compte("lou", administrateur=False)
        setlist = setlists.enregistrer_setlist({"titre": "Bal", "proprietaire": self.sacha}, par=lou, via="web")
        self.assertEqual(setlist.proprietaire, lou)
        setlists.enregistrer_setlist({"uuid": str(setlist.uuid), "lieu": "Kiosque", "proprietaire": self.sacha}, par=lou, via="web")
        setlist.refresh_from_db()
        self.assertEqual((setlist.lieu, setlist.proprietaire), ("Kiosque", lou))

    def test_modification_et_historique(self):
        setlist = self.creer()
        revision = setlist.revision
        modifiee = setlists.enregistrer_setlist(
            {"uuid": str(setlist.uuid), "lieu": "Kiosque", "heure": "21:00"}, par=self.sacha, via="claude"
        )
        self.assertGreater(modifiee.revision, revision)
        ligne = Historique.objects.get(action="modifier")
        self.assertEqual(ligne.via, "claude")
        self.assertEqual(ligne.resume, "Setlist « Concert de printemps » modifiée (heure, lieu).")
        self.assertEqual(ligne.details["avant"], {"heure": "20:30", "lieu": ""})
        self.assertEqual(ligne.details["apres"], {"heure": "21:00", "lieu": "Kiosque"})
        # Le propriétaire ne change pas parce qu'un autre compte modifie.
        self.assertEqual(Setlist.objects.get(pk=setlist.pk).proprietaire, self.camille)

    def test_rien_ne_change(self):
        setlist = self.creer()
        revision = setlist.revision
        setlists.enregistrer_setlist(
            {"uuid": str(setlist.uuid), "titre": "Concert de printemps", "heure": datetime.time(20, 30)},
            par=self.camille,
            via="web",
        )
        self.assertEqual(Setlist.objects.get(pk=setlist.pk).revision, revision)
        self.assertFalse(Historique.objects.filter(action="modifier").exists())

    def test_refus(self):
        cas = {
            "sans titre": {"titre": ""},
            "titre trop long": {"titre": "x" * 201},
            "champ inconnu": {"couleur": "rouge"},
            "type inconnu": {"type": "kermesse"},
            "date illisible": {"date": "10/04/2027"},
            "date avec heure": {"date": datetime.datetime(2027, 4, 10, 20, 0)},
            "heure illisible": {"heure": "20h30"},
            "heure impossible": {"heure": "25:00"},
            "formation inconnue": {"ensemble": str(uuid.uuid4())},
        }
        for nom, donnees in cas.items():
            with self.subTest(nom), self.assertRaises(setlists.SetlistInvalide):
                self.creer(**donnees)
        self.assertFalse(Setlist.objects.exists())

    def test_formation_a_la_corbeille(self):
        setlist = self.creer()
        corbeille.mettre_a_la_corbeille(self.ensemble, par=self.camille, via="web")
        # Retoucher la setlist sans changer de formation reste possible...
        setlists.enregistrer_setlist(
            {"uuid": str(setlist.uuid), "ensemble": str(self.ensemble.uuid), "lieu": "Kiosque"}, par=self.camille, via="web"
        )
        self.assertEqual(Setlist.objects.get(pk=setlist.pk).lieu, "Kiosque")
        # ... mais pas en choisir une qui est à la corbeille (uuid ou objet).
        with self.assertRaises(setlists.SetlistInvalide):
            self.creer(ensemble=self.ensemble)
        with self.assertRaises(setlists.SetlistInvalide):
            self.creer(ensemble=str(self.ensemble.uuid))

    def test_setlist_a_la_corbeille(self):
        setlist = self.creer()
        corbeille.mettre_a_la_corbeille(setlist, par=self.camille, via="web")
        with self.assertRaises(setlists.SetlistInvalide):
            setlists.enregistrer_setlist({"uuid": str(setlist.uuid), "lieu": "Kiosque"}, par=self.camille, via="web")
        with self.assertRaises(Setlist.DoesNotExist):
            setlists.enregistrer_setlist({"uuid": str(uuid.uuid4()), "lieu": "Kiosque"}, par=self.camille, via="web")


class RevisionAttendueTests(TestCase):
    """
    Celui qui écrit dit quelle version il a lue (revision_attendue : Claude, page web qui recalcule la
    liste) : si la setlist a changé depuis, rien n'est écrit et l'erreur dit qui l'a changée (CC-01).
    """

    def setUp(self):
        self.camille = creer_compte("camille")
        self.sacha = creer_compte("sacha")
        self.sacha.profil.nom_affiche = "Sacha"
        self.sacha.profil.save()
        self.setlist = setlists.enregistrer_setlist({"titre": "Fête de la musique"}, par=self.camille, via="web")

    def test_revision_a_jour(self):
        modifiee = setlists.enregistrer_setlist(
            {"uuid": str(self.setlist.uuid), "lieu": "Kiosque"}, par=self.camille, via="claude", revision_attendue=self.setlist.revision
        )
        self.assertEqual(modifiee.lieu, "Kiosque")

    def test_setlist_changee_depuis_la_lecture(self):
        lue = self.setlist.revision
        setlists.enregistrer_setlist({"uuid": str(self.setlist.uuid), "elements": [{"type": "pause", "texte": "Entracte"}]},
                                     par=self.sacha, via="web")
        avant = Setlist.objects.get(pk=self.setlist.pk)
        with self.assertRaises(setlists.SetlistModifieeEntretemps) as refus:
            setlists.enregistrer_setlist(
                {"uuid": str(self.setlist.uuid), "elements": []}, par=self.camille, via="claude", revision_attendue=lue
            )
        self.assertIsInstance(refus.exception, setlists.SetlistInvalide)  # même traitement que tout refus
        message = str(refus.exception)
        self.assertIn("« Fête de la musique » a été modifiée entre-temps", message)
        self.assertIn("par Sacha, depuis le site web", message)
        self.assertIn("rien n'a été enregistré", message)
        apres = Setlist.objects.get(pk=self.setlist.pk)
        self.assertEqual((apres.revision, apres.elements), (avant.revision, avant.elements))
        self.assertFalse(Historique.objects.filter(via="claude").exists())


class FichierRecuTests(TestCase):
    def test_l_element_fichier_devient_une_oeuvre(self):
        camille = creer_compte("camille")
        oeuvre = creer_oeuvre("Partition photographiée")
        recu = str(uuid.uuid4())
        concerne = setlists.enregistrer_setlist(
            {
                "titre": "Bal",
                "elements": [
                    {"cle": "e1", "type": "pause"},
                    {"cle": "x9", "type": "fichier", "import": recu, "titre": "Photo du 12"},
                ],
            },
            par=camille,
            via="web",
        )
        autre = setlists.enregistrer_setlist({"titre": "Autre", "elements": [{"type": "pause"}]}, par=camille, via="web")
        revision_autre = autre.revision

        self.assertEqual(setlists.remplacer_fichier_recu(recu, oeuvre.uuid), 1)

        concerne.refresh_from_db()
        self.assertEqual(concerne.elements[1], {"cle": "x9", "type": "oeuvre", "oeuvre": str(oeuvre.uuid)})
        self.assertEqual(concerne.elements[0], {"cle": "e1", "type": "pause"})
        self.assertEqual(Setlist.objects.get(pk=autre.pk).revision, revision_autre)
        self.assertEqual(Historique.objects.filter(action="modifier", via="systeme").count(), 1)
        self.assertEqual(setlists.remplacer_fichier_recu(recu, oeuvre.uuid), 0)


class FicheOuverteDepuisUnMomentTests(TestCase):
    """
    Une page web envoie tous les champs de sa fiche, avec les valeurs affichées à son chargement
    (« base »). Seuls les champs que la personne a changés s'écrivent : un champ modifié entre-temps
    par une tablette n'est pas remis à l'ancienne valeur (§6.4.3 : un conflit de setlist ne perd rien).
    """

    def setUp(self):
        from synchro.models import Appareil

        self.dominique = creer_compte("dominique")
        self.camille = creer_compte("camille")
        self.appareil = Appareil.objects.create(
            utilisateur=self.camille, nom="Tablette de Camille", jeton_empreinte=uuid.uuid4().hex * 2
        )
        self.setlist = setlists.enregistrer_setlist(
            {"titre": "Concert de printemps", "lieu": "Salle des fêtes", "heure": "20:00", "date": "2027-04-10"},
            par=self.dominique,
            via="web",
        )
        # Ce que la page de Dominique affiche (et renverra telle quelle dans les champs qu'il ne touche pas).
        self.affiche = {
            "titre": "Concert de printemps", "type": "concert", "ensemble": None, "date": datetime.date(2027, 4, 10),
            "heure": datetime.time(20, 0), "lieu": "Salle des fêtes", "notes": "",
        }

    def tablette_change_le_lieu(self, lieu="Église Saint-Martin"):
        from bibliotheque import echanges

        self.setlist.refresh_from_db()
        resultat = echanges.appliquer_changements(
            [{"type": "setlist", "uuid": str(self.setlist.uuid), "id_changement": str(uuid.uuid4()),
              "base_revision": self.setlist.revision, "age_ms": 0,
              "donnees": {"lieu": lieu}, "base": {"lieu": "Salle des fêtes"}}],
            utilisateur=self.camille, appareil=self.appareil, via="tablette", horloge_envoi=None,
        )["resultats"][0]
        self.assertEqual(resultat["statut"], "applique")

    def enregistrer_la_page(self, **changes):
        envoye = {**self.affiche, **changes}
        return setlists.enregistrer_setlist(
            {"uuid": str(self.setlist.uuid), **envoye}, par=self.dominique, via="web", base=self.affiche
        )

    def test_un_champ_change_par_une_tablette_reste(self):
        self.tablette_change_le_lieu()
        enregistree = self.enregistrer_la_page(heure="20:30")
        self.setlist.refresh_from_db()
        self.assertEqual(self.setlist.lieu, "Église Saint-Martin")
        self.assertEqual(self.setlist.heure, datetime.time(20, 30))
        self.assertIsNone(enregistree.version_gardee)
        self.assertEqual(Setlist.objects.count(), 1)
        derniere = Historique.objects.filter(objet_uuid=self.setlist.uuid, action="modifier").order_by("-id").first()
        self.assertEqual(derniere.details["apres"], {"heure": "20:30"})

    def test_rien_de_change_par_la_personne(self):
        self.tablette_change_le_lieu()
        self.setlist.refresh_from_db()
        revision = self.setlist.revision
        self.enregistrer_la_page()
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.revision, self.setlist.lieu), (revision, "Église Saint-Martin"))

    def test_le_meme_champ_change_des_deux_cotes(self):
        """La personne (la plus récente) gagne ; la version de la tablette est gardée dans une copie."""
        self.tablette_change_le_lieu()
        enregistree = self.enregistrer_la_page(lieu="Salle polyvalente")
        self.setlist.refresh_from_db()
        self.assertEqual(self.setlist.lieu, "Salle polyvalente")
        copie = enregistree.version_gardee
        self.assertIsNotNone(copie)
        self.assertEqual(copie.titre, "Concert de printemps (version de Tablette de Camille)")
        self.assertEqual(copie.lieu, "Église Saint-Martin")
        self.assertEqual(copie.date, datetime.date(2027, 4, 10))
        conflit = Historique.objects.get(action="conflit", objet_uuid=self.setlist.uuid)
        self.assertEqual(conflit.details["champs"], ["lieu"])
        self.assertEqual(conflit.details["copie"], str(copie.uuid))

    def test_sans_base_tous_les_champs_donnes_s_ecrivent(self):
        """Sans « base », le contrat ne change pas : les champs donnés sont écrits (Claude, worker)."""
        self.tablette_change_le_lieu()
        setlists.enregistrer_setlist({"uuid": str(self.setlist.uuid), "lieu": "Salle B"}, par=self.dominique, via="claude")
        self.setlist.refresh_from_db()
        self.assertEqual(self.setlist.lieu, "Salle B")
