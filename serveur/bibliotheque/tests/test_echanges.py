"""
Échanges de synchro (architecture §6.2, §6.4) : tests unitaires de bibliotheque/echanges.py.

Les grands cas (conflits, corbeille, tablettes hors ligne) sont dans les scénarios partagés
contrats/synchro/*.json (test_echanges_scenarios) ; ici, les détails : format des objets, dates,
bornes du tirage, validation de chaque champ, isolement d'une erreur, historique.
"""
import datetime
import json
import uuid
from unittest import mock

from django.conf import settings
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from bibliotheque import corbeille, echanges, identifiants, setlists
from bibliotheque.models import (
    Annotation,
    ChoixPartie,
    Favori,
    Historique,
    Lecture,
    Reglage,
    Repertoire,
    Setlist,
)
from synchro.models import Appareil

from .outils import creer_compte, creer_ensemble, creer_fichier, creer_oeuvre, creer_partie, creer_pupitre

UTC = datetime.timezone.utc


def nouvel_id():
    return str(uuid.uuid4())


def creer_appareil(compte, nom="Tablette d'essai"):
    return Appareil.objects.create(utilisateur=compte, nom=nom, jeton_empreinte=uuid.uuid4().hex * 2)


class DatesTests(TestCase):
    def test_texte_en_utc_avec_millisecondes_seulement_si_utiles(self):
        paris = datetime.timezone(datetime.timedelta(hours=1))
        self.assertEqual(
            echanges.texte_date_heure(datetime.datetime(2026, 12, 21, 20, 15, 3, tzinfo=paris)), "2026-12-21T19:15:03Z"
        )
        self.assertEqual(
            echanges.texte_date_heure(datetime.datetime(2026, 12, 21, 19, 15, 3, 120999, tzinfo=UTC)),
            "2026-12-21T19:15:03.120Z",
        )
        self.assertIsNone(echanges.texte_date_heure(None))

    def test_lecture_avec_fuseau_obligatoire(self):
        self.assertEqual(
            echanges.lire_date_heure("2026-12-21T20:15:03+01:00"), datetime.datetime(2026, 12, 21, 19, 15, 3, tzinfo=UTC)
        )
        self.assertEqual(echanges.lire_date_heure("2026-12-21T19:15:03.123456Z").microsecond, 123000)
        for mauvais in ("2026-12-21T19:15:03", "hier", 12, None):
            with self.subTest(mauvais=mauvais), self.assertRaises(ValueError):
                echanges.lire_date_heure(mauvais)

    def test_aller_retour(self):
        texte = "2026-12-21T19:15:03.007Z"
        self.assertEqual(echanges.texte_date_heure(echanges.lire_date_heure(texte)), texte)


class SerialisationTests(TestCase):
    """Chaque type au format de §6.2 : références par uuid, personnes par l'uuid de leur Profil."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.profil = str(self.camille.profil.uuid)
        self.ensemble = creer_ensemble("Harmonie", type="harmonie")
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto", etiquettes=["pop"])
        self.partie = creer_partie(self.oeuvre, "Trompette", transposition="sib", fichier=creer_fichier(nb_pages=2))

    def test_enveloppe(self):
        objet = echanges.serialiser(self.oeuvre)
        self.assertEqual(set(objet), {"type", "uuid", "revision", "supprime", "modifie_le_contenu", "donnees"})
        self.assertEqual(objet["type"], "oeuvre")
        self.assertEqual(objet["uuid"], str(self.oeuvre.uuid))
        self.assertEqual(objet["revision"], self.oeuvre.revision)
        self.assertNotIn("titre_tri", objet["donnees"])
        self.assertEqual(objet["donnees"]["etiquettes"], ["pop"])

    def test_tous_les_types(self):
        pupitre = creer_pupitre(self.ensemble, self.camille, "Trompette", pupitre="2")
        repertoire = Repertoire(ensemble=self.ensemble, oeuvre=self.oeuvre)
        repertoire.save()
        choix = ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.ensemble, partie=self.partie)
        choix.save()
        lecture = Lecture(utilisateur=self.camille, partie=self.partie, derniere_position=1)
        lecture.save()
        favori = Favori(utilisateur=self.camille, oeuvre=self.oeuvre)
        favori.save()
        setlist = setlists.enregistrer_setlist(
            {"titre": "Concert", "ensemble": self.ensemble, "date": "2027-04-10", "heure": "20:30"},
            par=self.camille,
            via="web",
        )
        annotation = Annotation(
            utilisateur=self.camille,
            partie=self.partie,
            page=1,
            type="texte",
            donnees={"texte": "rit."},
            cree_le_client=datetime.datetime(2026, 12, 21, 19, 0, tzinfo=UTC),
        )
        annotation.save()
        objets = {
            "utilisateur": self.camille.profil,
            "instrument": self.partie.instrument,
            "ensemble": self.ensemble,
            "pupitre": pupitre,
            "oeuvre": self.oeuvre,
            "repertoire": repertoire,
            "partie": self.partie,
            "choix_partie": choix,
            "lecture": lecture,
            "setlist": setlist,
            "annotation": annotation,
            "favori": favori,
        }
        self.assertEqual(set(objets), set(echanges.SERIALISEURS))
        for type_objet, objet in objets.items():
            with self.subTest(type=type_objet):
                relu = echanges.relire(type(objet), pk=objet.pk)
                serialise = echanges.serialiser(relu)
                self.assertEqual(serialise["type"], type_objet)
                json.dumps(serialise)  # tout est transportable en JSON

        self.assertEqual(echanges.donnees(pupitre)["utilisateur"], self.profil)
        self.assertEqual(echanges.donnees(pupitre)["instrument"], str(self.partie.instrument.uuid))
        donnees_partie = echanges.donnees(self.partie)
        self.assertEqual(
            donnees_partie["fichier"], {"sha256": self.partie.fichier.sha256, "taille": 1000, "nb_pages": 2}
        )
        self.assertEqual(donnees_partie["oeuvre"], str(self.oeuvre.uuid))
        self.assertIsNone(donnees_partie["remplacee_par"])
        donnees_setlist = echanges.donnees(setlist)
        self.assertEqual((donnees_setlist["date"], donnees_setlist["heure"]), ("2027-04-10", "20:30"))
        self.assertEqual(donnees_setlist["proprietaire"], self.profil)
        self.assertEqual(echanges.donnees(annotation)["cree_le_client"], "2026-12-21T19:00:00Z")
        self.assertEqual(echanges.donnees(choix)["ensemble"], str(self.ensemble.uuid))
        self.assertEqual(echanges.donnees(favori), {"utilisateur": self.profil, "oeuvre": str(self.oeuvre.uuid)})


class TirageTests(TestCase):
    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.partie = creer_partie(self.oeuvre, "Trompette")

    def annoter(self, nombre, **donnees):
        for _ in range(nombre):
            annotation = Annotation(
                utilisateur=self.camille, partie=self.partie, page=0, type="trait", donnees=donnees or {"points": []}
            )
            annotation.save()

    def test_borner_limite(self):
        self.assertEqual(echanges.borner_limite(None), 500)
        self.assertEqual(echanges.borner_limite("abc"), 500)
        self.assertEqual(echanges.borner_limite(0), 1)
        self.assertEqual(echanges.borner_limite("20"), 20)
        self.assertEqual(echanges.borner_limite(5000), 1000)

    def test_reponse_complete(self):
        Reglage.ecrire(Reglage.EPOQUE, "epoque-des-essais")
        reponse = echanges.tirer(0)
        self.assertEqual(
            set(reponse), {"revision", "revision_serveur", "seuil", "epoque", "encore", "reinitialiser", "objets"}
        )
        self.assertEqual(reponse["epoque"], "epoque-des-essais")
        self.assertFalse(reponse["encore"])
        self.assertEqual(reponse["revision"], reponse["revision_serveur"])
        uuids = [objet["uuid"] for objet in reponse["objets"]]
        self.assertIn(str(self.partie.uuid), uuids)
        self.assertIn(str(self.camille.profil.uuid), uuids)

    def test_depuis_illisible_ou_negatif(self):
        self.assertEqual(echanges.tirer("n'importe quoi")["objets"], echanges.tirer(0)["objets"])
        self.assertEqual(echanges.tirer(-5)["objets"], echanges.tirer(0)["objets"])

    def test_curseur_au_dela_du_compteur(self):
        reponse = echanges.tirer(echanges.revisions.valeur_actuelle() + 1)
        self.assertTrue(reponse["reinitialiser"])
        self.assertEqual((reponse["revision"], reponse["objets"]), (0, []))
        # En mode complet, jamais de réinitialisation.
        self.assertFalse(echanges.tirer(echanges.revisions.valeur_actuelle() + 1, complet=True)["reinitialiser"])

    def test_page_exacte_sans_encore(self):
        debut = echanges.revisions.valeur_actuelle()
        self.annoter(3)
        reponse = echanges.tirer(debut, 3)
        self.assertEqual(len(reponse["objets"]), 3)
        self.assertFalse(reponse["encore"])
        reponse = echanges.tirer(debut, 2)
        self.assertTrue(reponse["encore"])
        self.assertEqual(reponse["revision"], reponse["objets"][-1]["revision"])

    def test_un_objet_plus_gros_que_la_limite_passe_seul(self):
        debut = echanges.revisions.valeur_actuelle()
        self.annoter(2, bourrage="x" * (echanges.TAILLE_MAX_TIRAGE + 10))
        reponse = echanges.tirer(debut, 1000)
        self.assertEqual(len(reponse["objets"]), 1)
        self.assertTrue(reponse["encore"])
        reponse = echanges.tirer(reponse["revision"], 1000)
        self.assertEqual(len(reponse["objets"]), 1)
        self.assertFalse(reponse["encore"])

    def test_nombre_de_requetes_independant_du_nombre_d_objets(self):
        """Les relations sont chargées d'avance : pas une requête par objet."""
        self.annoter(3)
        with CaptureQueriesContext(connection) as peu:
            echanges.tirer(0)
        self.annoter(40)
        with CaptureQueriesContext(connection) as beaucoup:
            echanges.tirer(0)
        self.assertEqual(len(peu), len(beaucoup))


class EnvoiTests(TestCase):
    """appliquer_changements : arguments, isolement des erreurs, validation, historique."""

    def setUp(self):
        self.camille = creer_compte("camille")
        self.camille.profil.nom_affiche = "Camille"
        self.camille.profil.save()
        self.sacha = creer_compte("sacha")
        self.profil = str(self.camille.profil.uuid)
        self.appareil = creer_appareil(self.camille, "Tablette de Camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.partie = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=3))

    def envoyer(self, *changements, appareil="defaut", compte=None, horloge=None, via=None):
        appareil = self.appareil if appareil == "defaut" else appareil
        reponse = echanges.appliquer_changements(
            json.loads(json.dumps(list(changements))),
            utilisateur=compte or self.camille,
            appareil=appareil,
            via=via or ("tablette" if appareil is not None else "web"),
            horloge_envoi=horloge,
        )
        return reponse["resultats"]

    def annotation(self, identifiant=None, **donnees):
        valeurs = {
            "utilisateur": self.profil,
            "partie": str(self.partie.uuid),
            "page": 0,
            "type": "trait",
            "donnees": {"points": [[0.1, 0.2, 1.0]], "couleur": "#C00000", "epaisseur": 0.003, "opacite": 1.0},
        }
        valeurs.update(donnees)
        return {
            "type": "annotation",
            "uuid": identifiant or nouvel_id(),
            "id_changement": nouvel_id(),
            "supprime": False,
            "base_revision": None,
            "modifie_le": None,
            "age_ms": 0,
            "donnees": valeurs,
        }

    # --- arguments ---

    def test_arguments_invalides(self):
        with self.assertRaises(ValueError):
            echanges.appliquer_changements({"a": 1}, utilisateur=self.camille, appareil=None, via="web", horloge_envoi=None)
        with self.assertRaises(ValueError):
            echanges.appliquer_changements([], utilisateur=None, appareil=None, via="web", horloge_envoi=None)
        with self.assertRaises(ValueError):
            echanges.appliquer_changements([], utilisateur=self.camille, appareil=None, via="pigeon", horloge_envoi=None)

    def test_plus_de_200_changements(self):
        with self.assertRaises(echanges.RequeteTropGrosse):
            self.envoyer(*[self.annotation() for _ in range(201)])
        self.assertFalse(Annotation.objects.exists())
        self.assertEqual(len(self.envoyer(*[self.annotation() for _ in range(200)])), 200)

    def test_envoi_vide(self):
        self.assertEqual(self.envoyer(), [])
        self.assertFalse(Historique.objects.filter(action="synchro").exists())

    # --- horloge ---

    def test_decalage_d_horloge(self):
        maintenant = timezone.now()
        avance = maintenant + datetime.timedelta(minutes=5)
        with mock.patch.object(timezone, "now", return_value=maintenant):
            self.envoyer(self.annotation(), horloge=echanges.texte_date_heure(avance))
        self.appareil.refresh_from_db()
        self.assertEqual(self.appareil.decalage_horloge_s, -300)
        # Sans horloge (ou illisible), le décalage connu ne change pas.
        self.envoyer(self.annotation(), horloge="pas une date")
        self.appareil.refresh_from_db()
        self.assertEqual(self.appareil.decalage_horloge_s, -300)

    def test_date_d_un_changement(self):
        maintenant = datetime.datetime(2026, 12, 22, 19, 0, tzinfo=UTC)
        contexte = echanges.Contexte(self.camille, self.appareil, "tablette", maintenant, maintenant + datetime.timedelta(hours=1))

        def date(**champs):
            changement = echanges.valider_forme({**self.annotation(), **champs})
            return contexte.date_du(changement)

        self.assertEqual(date(age_ms=60_000), maintenant - datetime.timedelta(minutes=1))
        # Sans age_ms : modifie_le recalé de l'avance de la tablette (1 h).
        self.assertEqual(date(age_ms=None, modifie_le="2026-12-22T19:30:00Z"), datetime.datetime(2026, 12, 22, 18, 30, tzinfo=UTC))
        # Jamais dans le futur.
        self.assertEqual(date(age_ms=None, modifie_le="2027-01-01T00:00:00Z"), maintenant)
        self.assertEqual(date(age_ms=None, modifie_le=None), maintenant)

    # --- création, renvoi, historique ---

    def test_creation_puis_renvoi_identique(self):
        changement = self.annotation()
        premier = self.envoyer(changement)[0]
        self.assertEqual(premier["statut"], "applique")
        self.assertEqual(premier["id_changement"], changement["id_changement"])
        self.assertEqual(premier["message"], "")
        ligne = Annotation.objects.get(uuid=changement["uuid"])
        self.assertEqual(str(ligne.dernier_changement), changement["id_changement"])
        lignes_historique = Historique.objects.count()
        second = self.envoyer(changement)[0]
        self.assertEqual(second["revision"], premier["revision"])
        self.assertEqual(second["objet"], premier["objet"])
        self.assertEqual(Historique.objects.count(), lignes_historique, "un renvoi n'écrit rien")
        self.assertEqual(Annotation.objects.count(), 1)

    def test_une_ligne_de_synchro_par_envoi(self):
        self.envoyer(self.annotation(), self.annotation(), self.annotation(page=-1))
        ligne = Historique.objects.get(action="synchro")
        self.assertEqual(ligne.appareil, self.appareil)
        self.assertIn("Tablette de Camille", ligne.resume)
        self.assertIn("2 annotations", ligne.resume)
        self.envoyer(self.annotation(), appareil=None)
        ligne = Historique.objects.filter(action="synchro").latest("id")
        self.assertEqual(ligne.via, "web")
        self.assertIn("lecteur web", ligne.resume)

    def test_un_refus_est_trace_avec_le_changement_complet(self):
        changement = self.annotation(page=-3)
        resultat = self.envoyer(changement)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"))
        self.assertIn("n'a pas été acceptée", resultat["message"])
        self.assertIn("« page »", resultat["message"])
        rejet = Historique.objects.get(action="rejet")
        self.assertEqual(str(rejet.objet_uuid), changement["uuid"])
        self.assertEqual(rejet.details["changement"]["donnees"]["page"], -3)

    def test_une_erreur_imprevue_ne_bloque_que_son_changement(self):
        bon, mauvais = self.annotation(), self.annotation()
        original = echanges._creer

        def creer(changement, *arguments):
            if changement.uuid == mauvais["uuid"]:
                raise RuntimeError("panne simulée")
            return original(changement, *arguments)

        with mock.patch.object(echanges, "_creer", side_effect=creer), self.assertLogs("partitions", "ERROR") as journal:
            resultats = self.envoyer(mauvais, bon)
        self.assertEqual((resultats[0]["statut"], resultats[0]["erreur"]), ("refuse", "erreur_serveur"))
        self.assertRegex(resultats[0]["message"], r"détail n° [0-9A-F]{4}")
        self.assertIn("panne simulée", "\n".join(journal.output))
        self.assertEqual(resultats[1]["statut"], "applique")
        self.assertFalse(Annotation.objects.filter(uuid=mauvais["uuid"]).exists())
        self.assertTrue(Annotation.objects.filter(uuid=bon["uuid"]).exists())

    def test_un_changement_qui_n_est_pas_un_objet(self):
        resultats = self.envoyer("bonjour", 12, self.annotation())
        self.assertEqual([r["statut"] for r in resultats], ["refuse", "refuse", "applique"])
        self.assertIsNone(resultats[0]["uuid"])

    # --- validation (étape 1) ---

    def test_formes_refusees(self):
        cas = {
            "clé inconnue": {"couleur": "#000"},
            "uuid illisible": {"uuid": "pas-un-uuid"},
            "id_changement absent": {"id_changement": None},
            "supprime non booléen": {"supprime": "oui"},
            "base_revision négative": {"base_revision": -1},
            "base_revision booléenne": {"base_revision": True},
            "age_ms négatif": {"age_ms": -5},
            "modifie_le illisible": {"modifie_le": "hier soir"},
            "donnees qui n'est pas un objet": {"donnees": ["a"]},
            "type d'objet non modifiable": {"type": "oeuvre"},
            "type inconnu": {"type": "pizza"},
        }
        for nom, modification in cas.items():
            with self.subTest(nom):
                resultat = self.envoyer({**self.annotation(), **modification})[0]
                self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"), resultat)

    def test_champs_refuses(self):
        cas = {
            "champ inconnu": {"epaisseur": 2},
            "page négative": {"page": -1},
            "page non entière": {"page": 1.5},
            "type d'annotation inconnu": {"type": "graffiti"},
            "dessin qui n'est pas un objet": {"donnees": "trait"},
            "dessin trop gros": {"donnees": {"points": "x" * (echanges.TAILLE_MAX_JSON + 1)}},
            "date du client illisible": {"cree_le_client": "jeudi"},
            "personne illisible": {"utilisateur": "camille"},
        }
        for nom, donnees in cas.items():
            with self.subTest(nom):
                resultat = self.envoyer(self.annotation(**donnees))[0]
                self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"), resultat)
        self.assertFalse(Annotation.objects.exists())

    def test_base_sans_donnee_correspondante(self):
        changement = {**self.annotation(), "base": {"page": 0}, "donnees": {"type": "trait"}}
        self.assertEqual(self.envoyer(changement)[0]["erreur"], "changement_invalide")

    def test_annotation_au_nom_d_un_compte_inconnu(self):
        resultat = self.envoyer(self.annotation(utilisateur=nouvel_id()))[0]
        self.assertEqual(resultat["erreur"], "proprietaire")

    def test_date_du_client_normalisee(self):
        resultat = self.envoyer(self.annotation(cree_le_client="2026-12-21T20:15:03.5+01:00"))[0]
        self.assertEqual(resultat["objet"]["donnees"]["cree_le_client"], "2026-12-21T19:15:03.500Z")

    def test_identite_fixee_a_la_creation(self):
        changement = self.annotation()
        resultat = self.envoyer(changement)[0]
        autre_partie = creer_partie(self.oeuvre, "Clarinette")
        modification = {
            **self.annotation(changement["uuid"]),
            "base_revision": resultat["revision"],
            "donnees": {"partie": str(autre_partie.uuid)},
            "base": {"partie": str(self.partie.uuid)},
        }
        resultat = self.envoyer(modification)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"))
        self.assertEqual(resultat["objet"]["donnees"]["partie"], str(self.partie.uuid))

    def test_le_compte_de_l_autre_ne_peut_rien_ecrire_a_sa_place(self):
        changement = self.annotation()
        self.envoyer(changement)
        gomme = {**self.annotation(changement["uuid"]), "supprime": True, "donnees": {}, "base_revision": 10**6}
        resultat = self.envoyer(gomme, compte=self.sacha, appareil=None)[0]
        self.assertEqual(resultat["erreur"], "proprietaire")
        self.assertFalse(Annotation.objects.get(uuid=changement["uuid"]).supprime)

    def test_setlist_valeurs_refusees(self):
        base = {"type": "setlist", "id_changement": None, "supprime": False, "base_revision": None, "age_ms": 0}
        cas = {
            "titre vide": {"titre": "  "},
            "titre trop long": {"titre": "x" * 201},
            "heure impossible": {"titre": "Bal", "heure": "25:00"},
            "heure avec secondes": {"titre": "Bal", "heure": "20:00:00"},
            "date impossible": {"titre": "Bal", "date": "2027-13-01"},
            "type inconnu": {"titre": "Bal", "type": "kermesse"},
            "élément inconnu": {"titre": "Bal", "elements": [{"cle": "e1", "type": "danse"}]},
            "clés en double": {
                "titre": "Bal",
                "elements": [{"cle": "e1", "type": "pause"}, {"cle": "e1", "type": "pause"}],
            },
            "propriétaire inconnu": {"titre": "Bal", "proprietaire": nouvel_id()},
        }
        for nom, donnees in cas.items():
            with self.subTest(nom):
                changement = {**base, "uuid": nouvel_id(), "id_changement": nouvel_id(), "donnees": donnees}
                resultat = self.envoyer(changement)[0]
                self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"), resultat)
        self.assertFalse(Setlist.objects.exists())

    def test_creation_incomplete(self):
        changement = {**self.annotation(), "donnees": {"utilisateur": self.profil, "partie": str(self.partie.uuid)}}
        resultat = self.envoyer(changement)[0]
        self.assertEqual(resultat["erreur"], "changement_invalide")
        self.assertIn("création incomplète", resultat["message"])

    def test_modification_d_un_objet_inconnu(self):
        """Quelques champs avec leur base, objet absent du NAS : « objet_efface » (renvoi en entier)."""
        changement = {**self.annotation(), "base_revision": 12, "donnees": {"page": 2}, "base": {"page": 0}}
        resultat = self.envoyer(changement)[0]
        self.assertEqual(resultat["erreur"], "objet_efface")
        self.assertNotIn("objet", resultat)

    def _message_du_contrat(self, code):
        contrat = json.loads((settings.PARTITIONS_CONTRATS / "erreurs.json").read_text(encoding="utf-8"))
        return next(e["message"] for e in contrat["par_changement"] if e["code"] == code)

    def test_parent_efface_definitivement_dit_ce_qui_s_est_passe(self):
        """
        Le NAS ne répond « parent_efface » que pour un parent purgé (corbeille vidée) : le message ne parle
        pas de corbeille (elle est vide) et n'ajoute pas de précision qui le répète.
        """
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.sacha, via="web")
        corbeille.vider_corbeille(par=self.sacha)
        resultat = self.envoyer(self.annotation())[0]
        self.assertEqual(resultat["erreur"], "parent_efface")
        self.assertEqual(resultat["message"], self._message_du_contrat("parent_efface"))
        self.assertIn("définitivement", resultat["message"])
        self.assertNotIn("corbeille", resultat["message"])
        rejet = Historique.objects.get(action="rejet")
        self.assertIn(resultat["message"], rejet.resume)

    def test_objet_efface_d_une_partie_purgee(self):
        changement = {
            "type": "partie", "uuid": nouvel_id(), "id_changement": nouvel_id(), "supprime": False,
            "base_revision": 3, "donnees": {"pages": {"0": {"rotation": 90}}}, "base": {"pages": {"0": {"rotation": 0}}},
        }  # fmt: skip
        resultat = self.envoyer(changement)[0]
        self.assertEqual(resultat["erreur"], "objet_efface")
        self.assertEqual(resultat["message"], self._message_du_contrat("objet_efface"))
        self.assertNotIn("corbeille", resultat["message"])

    def test_uuid_deterministe_verifie(self):
        bon = identifiants.uuid_favori(self.profil, self.oeuvre.uuid)
        changement = {
            "type": "favori",
            "id_changement": nouvel_id(),
            "supprime": False,
            "base_revision": None,
            "donnees": {"utilisateur": self.profil, "oeuvre": str(self.oeuvre.uuid)},
        }
        self.assertEqual(self.envoyer({**changement, "uuid": nouvel_id()})[0]["erreur"], "changement_invalide")
        self.assertEqual(self.envoyer({**changement, "uuid": str(bon).upper()})[0]["statut"], "applique")
        self.assertEqual(str(Favori.objects.get().uuid), str(bon))

    def test_partie_seuls_les_reglages(self):
        base = {"type": "partie", "uuid": str(self.partie.uuid), "supprime": False, "base_revision": self.partie.revision}
        cas = {
            "réglage automatique": {"pages": {"0": {"rognage_auto": [0, 0, 1, 1]}}},
            "rotation de travers": {"pages": {"0": {"rotation": 45}}},
            "rognage à l'envers": {"pages": {"0": {"rognage": [0.5, 0, 0.2, 1]}}},
            "coupure hors page": {"pages": {"0": {"coupure": 1.5}}},
            "numéro de page avec un zéro": {"pages": {"01": {"rotation": 90}}},
            "page vide": {"pages": {"0": {}}},
            "ordre avec une page négative": {"ordre_lecture": [0, -1]},
            "rognage indépendant non booléen": {"rognage_independant": 1},
        }
        for nom, donnees in cas.items():
            with self.subTest(nom):
                resultat = self.envoyer({**base, "id_changement": nouvel_id(), "donnees": donnees})[0]
                self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "changement_invalide"), resultat)
                self.assertEqual(resultat["objet"]["uuid"], str(self.partie.uuid))
        resultat = self.envoyer(
            {
                **base,
                "id_changement": nouvel_id(),
                "donnees": {"pages": {"2": {"rognage": [0.1, 0.1, 0.9, 0.9], "coupure": 0.5}}},
                "base": {"pages": {"2": {"rognage": None, "coupure": None}}},
            }
        )[0]
        self.assertEqual(resultat["statut"], "applique")
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pages[2]["rognage"], [0.1, 0.1, 0.9, 0.9])
        self.assertEqual(self.partie.pages[2]["coupure"], 0.5)
        self.assertEqual(self.partie.pages[2]["rotation"], 0)

    def test_reglages_d_une_partie_a_la_corbeille(self):
        """La partie reste dans la corbeille, avec ses nouveaux réglages (la restauration les rendra)."""
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.sacha, via="web")
        self.partie.refresh_from_db()
        resultat = self.envoyer(
            {
                "type": "partie",
                "uuid": str(self.partie.uuid),
                "id_changement": nouvel_id(),
                "base_revision": self.partie.revision,
                "donnees": {"rognage_independant": True},
                "base": {"rognage_independant": False},
            }
        )[0]
        self.assertEqual(resultat["statut"], "applique")
        self.assertTrue(resultat["objet"]["supprime"])
        self.assertTrue(resultat["objet"]["donnees"]["rognage_independant"])

    def test_choix_de_partie_tacet_et_ensemble(self):
        ensemble = creer_ensemble("Harmonie")
        identifiant = identifiants.uuid_choix_partie(self.profil, self.oeuvre.uuid, ensemble.uuid)
        resultat = self.envoyer(
            {
                "type": "choix_partie",
                "uuid": str(identifiant),
                "id_changement": nouvel_id(),
                "donnees": {"utilisateur": self.profil, "oeuvre": str(self.oeuvre.uuid), "ensemble": str(ensemble.uuid), "partie": None},
            }
        )[0]
        self.assertEqual(resultat["statut"], "applique")
        self.assertIsNone(ChoixPartie.objects.get().partie)

    def test_lecture_et_minutage(self):
        identifiant = identifiants.uuid_lecture(self.profil, self.partie.uuid)
        changement = {
            "type": "lecture",
            "uuid": str(identifiant),
            "id_changement": nouvel_id(),
            "donnees": {"utilisateur": self.profil, "partie": str(self.partie.uuid), "derniere_position": 2, "minutage": {"0": 12.5}},
        }
        self.assertEqual(self.envoyer(changement)[0]["statut"], "applique")
        lecture = Lecture.objects.get()
        self.assertEqual((lecture.derniere_position, lecture.minutage), (2, {"0": 12.5}))
        changement = {**changement, "id_changement": nouvel_id(), "donnees": {"derniere_position": "trois"}}
        self.assertEqual(self.envoyer(changement)[0]["erreur"], "changement_invalide")

    def test_setlist_tracee_a_chaque_ecriture(self):
        identifiant = nouvel_id()
        creation = {
            "type": "setlist",
            "uuid": identifiant,
            "id_changement": nouvel_id(),
            "donnees": {"titre": "Bal", "date": "2027-07-14", "elements": [{"cle": "e1", "type": "pause"}]},
        }
        resultat = self.envoyer(creation)[0]
        self.assertEqual(resultat["statut"], "applique")
        self.assertEqual(resultat["objet"]["donnees"]["proprietaire"], None)
        ligne = Historique.objects.get(action="creer", objet_uuid=identifiant)
        self.assertEqual(ligne.details["id_changement"], creation["id_changement"])
        self.assertIn("Tablette de Camille", ligne.resume)
        suppression = {
            "type": "setlist",
            "uuid": identifiant,
            "id_changement": nouvel_id(),
            "supprime": True,
            "base_revision": resultat["revision"],
            "donnees": {},
        }
        self.assertTrue(self.envoyer(suppression)[0]["objet"]["supprime"])
        self.assertTrue(Historique.objects.filter(action="corbeille", objet_uuid=identifiant).exists())
        setlist = Setlist.objects.get(uuid=identifiant)
        self.assertTrue(setlist.suppression_directe)
