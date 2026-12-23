"""Le dictionnaire des instruments par Claude : lire, ajouter, modifier, et ce que l'import en fait."""
from django.test import TestCase

from bibliotheque import echanges, instruments, revisions
from bibliotheque.models import Historique, Instrument, Tache
from bibliotheque.tests.outils import creer_compte, creer_oeuvre, creer_partie
from importation.etiquettes import LONGUEUR_MAX_SYNONYME, lire_etiquette, oublier_dictionnaire

from .aides import AppelOutils


class ListerInstrumentsTests(AppelOutils, TestCase):
    def setUp(self):
        self.compte = creer_compte("camille")

    def test_toute_la_liste_dans_l_ordre_du_conducteur(self):
        resultat = self.outil("lister_instruments")
        self.assertEqual(resultat["total"], Instrument.objets_actifs.filter(actif=True).count())
        self.assertEqual(resultat["instruments"][0]["nom"], "Piccolo")
        clarinette = next(i for i in resultat["instruments"] if i["nom"] == "Clarinette")
        self.assertEqual((clarinette["transposition"], clarinette["cle"], clarinette["famille"]), ("sib", "sol", "bois"))
        self.assertIn("cl", clarinette["synonymes"])

    def test_par_un_synonyme_ou_une_ressemblance(self):
        self.assertEqual([i["nom"] for i in self.outil("lister_instruments", texte="Sax. alto")["instruments"]], ["Saxophone alto"])
        proches = self.outil("lister_instruments", texte="Saxophone contrebasse")
        self.assertIn("Saxophone basse", [i["nom"] for i in proches["instruments"]])
        self.assertIn("ressemblent", proches["remarque"])
        rien = self.outil("lister_instruments", texte="Theremin")
        self.assertEqual(rien["total"], 0)
        self.assertIn("aucun ne lui ressemble", rien["remarque"])

    def test_les_desactives_seulement_sur_demande(self):
        piccolo = Instrument.objects.get(nom="Piccolo")
        piccolo.actif = False
        piccolo.save()
        self.assertNotIn("Piccolo", [i["nom"] for i in self.outil("lister_instruments")["instruments"]])
        tous = self.outil("lister_instruments", desactives=True)["instruments"]
        self.assertFalse(next(i for i in tous if i["nom"] == "Piccolo")["actif"])


class EnregistrerInstrumentTests(AppelOutils, TestCase):
    def setUp(self):
        self.compte = creer_compte("camille")
        oublier_dictionnaire()  # les révisions repartent en arrière entre deux tests, jamais en vrai
        self.addCleanup(oublier_dictionnaire)

    def test_un_nom_deja_pris_est_dit_avant_ce_qui_manque(self):
        self.assertIn("« Saxophone alto »", self.erreur("enregistrer_instrument", nom="Sax alto"))

    def test_un_instrument_cree_est_reconnu_a_l_import(self):
        self.assertIsNone(lire_etiquette("Theremin 1"))
        resultat = self.outil(
            "enregistrer_instrument",
            nom="Thérémine", famille="autre", transposition="ut", cle="sol", synonymes=["Theremin", "Ther.", "Ätherwellengeige"],
        )  # fmt: skip
        self.assertIn("ajouté", resultat["fait"])
        self.assertNotIn("non_reconnu_a_l_import", resultat)
        self.assertEqual(resultat["instrument"]["synonymes"], ["theremin", "ther", "atherwellengeige"])
        for ecriture in ("Thérémine", "THEREMIN 1", "Ther. 2", "theremin_1", "Ätherwellengeige"):
            with self.subTest(ecriture=ecriture):
                self.assertEqual(lire_etiquette(ecriture)["instrument"], "Thérémine")

    def test_un_instrument_cree_part_aux_tablettes(self):
        avant = revisions.valeur_actuelle()
        self.outil("enregistrer_instrument", nom="Flugabone", famille="cuivres", transposition="sib", cle="sol")
        page = echanges.tirer(avant, compte=self.compte)
        self.assertEqual([(o["type"], o["donnees"]["nom"]) for o in page["objets"]], [("instrument", "Flugabone")])
        self.assertGreater(page["objets"][0]["revision"], avant)
        self.assertEqual(page["objets"][0]["donnees"]["transposition_defaut"], "sib")

    def test_trace_dans_l_historique_et_place_dans_le_conducteur(self):
        uuid = self.outil("enregistrer_instrument", nom="Flugabone", famille="cuivres", transposition="sib")["instrument"]["uuid"]
        ligne = Historique.objects.get(objet_uuid=uuid)
        self.assertEqual((ligne.action, ligne.via, ligne.utilisateur), ("creer", "claude", self.compte))
        noms = list(Instrument.objets_actifs.order_by("ordre", "nom").values_list("nom", flat=True))
        self.assertEqual(noms.index("Flugabone"), noms.index("Tuba") + 1)

    def test_creation_sans_nom_ni_famille(self):
        self.assertIn("nom", self.erreur("enregistrer_instrument", famille="bois"))
        self.assertIn("cuivres", self.erreur("enregistrer_instrument", nom="Flugabone"))
        self.assertIn("lettre", self.erreur("enregistrer_instrument", nom="…", famille="bois"))
        self.assertFalse(Instrument.objects.filter(nom="Flugabone").exists())

    def test_doublon_de_nom_ou_de_synonyme_refuse_en_nommant_l_existant(self):
        cas = [
            ({"nom": "clarinette"}, "Clarinette"),
            ({"nom": "CLARINET"}, "Clarinette"),  # le nom est un synonyme d'un autre
            ({"nom": "Flugabone", "synonymes": ["flug", "Trompette"]}, "Trompette"),  # le synonyme est le nom d'un autre
            ({"nom": "Flugabone", "synonymes": ["Tpt."]}, "Trompette"),  # synonyme de synonyme
        ]
        for valeurs, existant in cas:
            with self.subTest(valeurs=valeurs):
                message = self.erreur("enregistrer_instrument", famille="cuivres", **valeurs)
                self.assertIn(f"« {existant} »", message)
                self.assertIn(str(Instrument.objects.get(nom=existant).uuid), message)
        self.assertFalse(Historique.objects.filter(objet_type="instrument").exists())

    def test_doublon_d_un_instrument_desactive(self):
        piccolo = Instrument.objects.get(nom="Piccolo")
        self.outil("enregistrer_instrument", uuid=str(piccolo.uuid), actif=False)
        self.assertIsNone(lire_etiquette("Ottavino"))
        message = self.erreur("enregistrer_instrument", nom="Ottavino", famille="bois")
        self.assertIn("désactivé", message)
        self.assertIn("Réactivez", message)
        self.outil("enregistrer_instrument", uuid=str(piccolo.uuid), actif=True)
        self.assertEqual(lire_etiquette("Ottavino")["instrument"], "Piccolo")

    def test_modifier_ne_change_que_ce_qui_est_donne(self):
        cornet = Instrument.objects.get(nom="Cornet")
        revision, synonymes = cornet.revision, cornet.synonymes
        resultat = self.outil("enregistrer_instrument", uuid=str(cornet.uuid), synonymes=[*synonymes, "Cnt. solo"])
        self.assertIn("synonymes", resultat["fait"])
        cornet.refresh_from_db()
        self.assertGreater(cornet.revision, revision)
        self.assertEqual(cornet.synonymes, [*synonymes, "cnt solo"])
        self.assertEqual((cornet.nom, cornet.transposition_defaut), ("Cornet", "sib"))
        ligne = Historique.objects.get(objet_uuid=cornet.uuid)
        self.assertEqual(ligne.details["avant"], {"synonymes": synonymes})
        # Rejouer la même demande n'écrit rien.
        revision = cornet.revision
        self.assertIn("Rien n'a changé", self.outil("enregistrer_instrument", uuid=str(cornet.uuid), synonymes=cornet.synonymes)["fait"])
        cornet.refresh_from_db()
        self.assertEqual(cornet.revision, revision)
        self.assertIn("au moins une valeur", self.erreur("enregistrer_instrument", uuid=str(cornet.uuid)))

    def test_groupe_dont_les_parties_se_montrent_ensemble(self):
        alto = self.outil("lister_instruments", texte="Saxophone alto")["instruments"][0]
        self.assertEqual(alto["groupe"], "Saxophones")
        # Un groupe déjà écrit est repris tel quel, jamais doublé par une majuscule.
        resultat = self.outil("enregistrer_instrument", nom="Saxello", famille="bois", transposition="sib", groupe="saxophones")
        self.assertEqual(resultat["instrument"]["groupe"], "Saxophones")
        uuid = resultat["instrument"]["uuid"]
        self.assertIn("groupe", self.outil("enregistrer_instrument", uuid=uuid, groupe="")["fait"])
        self.assertEqual(Instrument.objects.get(uuid=uuid).groupe, "")
        self.assertIn("50 caractères", self.erreur("enregistrer_instrument", uuid=uuid, groupe="x" * 51))

    def test_renommer_garde_l_ancien_nom_et_range_les_fichiers(self):
        cornet = Instrument.objects.get(nom="Cornet")
        self.outil("enregistrer_instrument", uuid=str(cornet.uuid), nom="Cornet à pistons")
        self.assertFalse(Tache.objects.filter(type="renommer_fichiers").exists())  # aucune partie de cornet
        self.assertEqual(lire_etiquette("Cornet 1")["instrument"], "Cornet à pistons")
        creer_partie(creer_oeuvre(), "Cornet à pistons")
        self.outil("enregistrer_instrument", uuid=str(cornet.uuid), nom="Cornet")
        cornet.refresh_from_db()
        self.assertIn("cornet a pistons", cornet.synonymes)
        self.assertTrue(Tache.objects.filter(type="renommer_fichiers").exists())

    def test_synonyme_que_l_import_ne_reconnaitrait_pas(self):
        message = self.erreur("enregistrer_instrument", nom="Flugabone", famille="cuivres", synonymes=["un très long nom de fanfare"])
        self.assertIn("4 mots", message)
        resultat = self.outil("enregistrer_instrument", nom="Trompette à coulisse de la Renaissance", famille="cuivres")
        self.assertEqual(resultat["non_reconnu_a_l_import"], ["Trompette à coulisse de la Renaissance"])
        self.assertIn("plus court", resultat["conseil"])
        self.assertIn("en ut", resultat["remarque"])
        self.assertEqual(instruments.MOTS_MAX, LONGUEUR_MAX_SYNONYME)

    def test_un_mot_des_etiquettes_n_est_pas_un_instrument(self):
        """« solo », « 1 », « partie » : l'import les verrait partout, et lirait cet instrument à la place des autres."""
        for valeurs in (
            {"nom": "Solo"}, {"nom": "1st"}, {"nom": "Score"}, {"nom": "Conducteur"}, {"nom": "Sib"}, {"nom": "Partie de"},
            *({"nom": "Flugabone", "synonymes": [mot]} for mot in ("solo", "1", "1st", "sib", "partie", "de", "full score", "Clef de sol", "b")),
        ):  # fmt: skip
            with self.subTest(valeurs=valeurs):
                message = self.erreur("enregistrer_instrument", famille="cuivres", **valeurs)
                self.assertIn("étiquettes", message)
        self.assertFalse(Instrument.objects.filter(nom__in=["Solo", "Flugabone"]).exists())
        self.assertEqual(lire_etiquette("Clarinette solo")["instrument"], "Clarinette")
        # Accompagné d'un vrai mot, il ne gêne personne.
        self.outil("enregistrer_instrument", nom="Flugabone", famille="cuivres", synonymes=["flug solo", "flugabone sib"])
        # Un instrument du dictionnaire de départ qui en porterait déjà un reste modifiable.
        chant = str(Instrument.objects.get(nom="Chant").uuid)
        self.assertIn("modifié", self.outil("enregistrer_instrument", uuid=chant, synonymes=["voix", "chant solo", "c h"])["fait"])
        self.assertIn("étiquettes", self.erreur("enregistrer_instrument", uuid=chant, synonymes=["voix", "solo"]))

    def test_ceux_du_dictionnaire_de_depart(self):
        """Choisis un par un, et essayés avec les étiquettes de contrats/ : la règle ne doit pas en gêner d'autres."""
        genants = {
            (instrument.nom, forme) for instrument in Instrument.objets_actifs.all()
            for forme in instruments.formes(instrument) if instruments.mot_d_etiquette(forme)
        }  # fmt: skip
        self.assertEqual(
            genants,
            {
                ("Chant", "voix"), ("Chant", "voce"), ("Chant", "stimme"), ("Contrebasse", "db"),
                # Notes seulement après « in » : « As » (la bémol), « Bs » (« B♭ » mal lu). Voir test_etiquettes.
                ("Saxophone alto", "as"), ("Saxophone baryton", "bs"),
            },
        )  # fmt: skip

    def test_valeurs_inconnues(self):
        self.assertIn("valeurs permises", self.erreur("enregistrer_instrument", nom="Flugabone", famille="vents"))
        self.assertIn("uuid", self.erreur("enregistrer_instrument", uuid="pas-un-uuid", nom="Flugabone"))
        self.assertIn("lister_instruments", self.erreur("enregistrer_instrument", uuid="0" * 32, nom="Flugabone"))
        self.assertIn("ordre", self.erreur("enregistrer_instrument", nom="Flugabone", famille="bois", ordre=-1))
