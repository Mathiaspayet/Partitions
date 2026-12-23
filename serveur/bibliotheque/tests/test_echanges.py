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

from bibliotheque import corbeille, droits, echanges, identifiants, setlists
from bibliotheque.models import (
    Annotation,
    ChoixPartie,
    Favori,
    Historique,
    Lecture,
    MorceauArchive,
    Partie,
    Reglage,
    Repertoire,
    Setlist,
)
from comptes.models import EtatCompte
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
        morceau_archive = MorceauArchive(utilisateur=self.camille, ensemble=self.ensemble, oeuvre=self.oeuvre)
        morceau_archive.save()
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
            "morceau_archive": morceau_archive,
        }
        self.assertEqual(set(objets), set(echanges.SERIALISEURS))
        for type_objet, objet in objets.items():
            with self.subTest(type=type_objet):
                relu = echanges.relire(type(objet), pk=objet.pk)
                serialise = echanges.serialiser(relu)
                self.assertEqual(serialise["type"], type_objet)
                json.dumps(serialise)  # tout est transportable en JSON

        self.assertEqual(echanges.donnees(pupitre)["utilisateur"], self.profil)
        self.assertEqual(
            echanges.donnees(morceau_archive),
            {"utilisateur": self.profil, "ensemble": str(self.ensemble.uuid), "oeuvre": str(self.oeuvre.uuid)},
        )
        self.assertEqual(echanges.donnees(self.partie.instrument)["groupe"], self.partie.instrument.groupe)
        # « Ajouté par » décide des droits sur le NAS : les tablettes n'en savent rien.
        for objet in (self.oeuvre, self.partie, self.ensemble, repertoire):
            self.assertNotIn("cree_par", echanges.donnees(objet))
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
        reponse = echanges.tirer(0, compte=self.camille)
        self.assertEqual(
            set(reponse),
            {"revision", "revision_serveur", "seuil", "epoque", "revision_restauration", "encore", "reinitialiser", "objets"},
        )
        self.assertEqual(reponse["epoque"], "epoque-des-essais")
        self.assertEqual(reponse["revision_restauration"], 0)  # §6.5 : jamais de restauration
        self.assertFalse(reponse["encore"])
        self.assertEqual(reponse["revision"], reponse["revision_serveur"])
        uuids = [objet["uuid"] for objet in reponse["objets"]]
        self.assertIn(str(self.partie.uuid), uuids)
        self.assertIn(str(self.camille.profil.uuid), uuids)

    def test_depuis_illisible_ou_negatif(self):
        self.assertEqual(echanges.tirer("n'importe quoi", compte=self.camille)["objets"], echanges.tirer(0, compte=self.camille)["objets"])
        self.assertEqual(echanges.tirer(-5, compte=self.camille)["objets"], echanges.tirer(0, compte=self.camille)["objets"])

    def test_curseur_au_dela_du_compteur(self):
        reponse = echanges.tirer(echanges.revisions.valeur_actuelle() + 1, compte=self.camille)
        self.assertTrue(reponse["reinitialiser"])
        self.assertEqual((reponse["revision"], reponse["objets"]), (0, []))
        # En mode complet, jamais de réinitialisation.
        self.assertFalse(echanges.tirer(echanges.revisions.valeur_actuelle() + 1, complet=True, compte=self.camille)["reinitialiser"])

    def test_page_exacte_sans_encore(self):
        debut = echanges.revisions.valeur_actuelle()
        self.annoter(3)
        reponse = echanges.tirer(debut, 3, compte=self.camille)
        self.assertEqual(len(reponse["objets"]), 3)
        self.assertFalse(reponse["encore"])
        reponse = echanges.tirer(debut, 2, compte=self.camille)
        self.assertTrue(reponse["encore"])
        self.assertEqual(reponse["revision"], reponse["objets"][-1]["revision"])

    def test_un_objet_plus_gros_que_la_limite_passe_seul(self):
        debut = echanges.revisions.valeur_actuelle()
        self.annoter(2, bourrage="x" * (echanges.TAILLE_MAX_TIRAGE + 10))
        reponse = echanges.tirer(debut, 1000, compte=self.camille)
        self.assertEqual(len(reponse["objets"]), 1)
        self.assertTrue(reponse["encore"])
        reponse = echanges.tirer(reponse["revision"], 1000, compte=self.camille)
        self.assertEqual(len(reponse["objets"]), 1)
        self.assertFalse(reponse["encore"])

    def test_nombre_de_requetes_independant_du_nombre_d_objets(self):
        """Les relations sont chargées d'avance : pas une requête par objet."""
        self.annoter(3)
        with CaptureQueriesContext(connection) as peu:
            echanges.tirer(0, compte=self.camille)
        self.annoter(40)
        with CaptureQueriesContext(connection) as beaucoup:
            echanges.tirer(0, compte=self.camille)
        self.assertEqual(len(peu), len(beaucoup))


class CorbeilleVideePendantUnTirageTests(TestCase):
    """
    Le worker vide la corbeille entre la lecture du seuil et les requêtes du tirage (pas de
    transaction de lecture commune) : la réponse ne doit jamais faire passer le curseur d'une tablette
    au-dessus du nouveau seuil sans réinitialisation, sinon elle garde pour toujours les œuvres et
    parties purgées (§6.2 étape 6, §6.3).
    """

    def setUp(self):
        self.camille = creer_compte("camille")
        self.oeuvre = creer_oeuvre("Africa")
        self.partie = creer_partie(self.oeuvre, "Trompette")
        self.curseur = echanges.revisions.valeur_actuelle()  # la tablette est à jour
        corbeille.mettre_a_la_corbeille(self.oeuvre, par=self.camille, via="web")
        creer_oeuvre("Arrivée après")

    def tirer_en_videant_la_corbeille(self, depuis, **options):
        """tirer(), la corbeille étant vidée juste après la première lecture du seuil."""
        lire = Reglage.lire
        deja = []

        def lire_puis_vider(cle, *args, **kwargs):
            valeur = lire(cle, *args, **kwargs)
            if cle == Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE and not deja:
                deja.append(True)
                corbeille.vider_corbeille(par=self.camille)
            return valeur

        with mock.patch.object(Reglage, "lire", side_effect=lire_puis_vider):
            reponse = echanges.tirer(depuis, **options, compte=self.camille)
        self.assertTrue(deja, "la corbeille a bien été vidée pendant le tirage")
        return reponse

    def seuil(self):
        return int(Reglage.lire(Reglage.PLUS_ANCIENNE_REVISION_CONSERVEE))

    def test_le_curseur_passe_sous_le_seuil_demande_une_reinitialisation(self):
        reponse = self.tirer_en_videant_la_corbeille(self.curseur)
        self.assertGreater(self.seuil(), self.curseur)
        self.assertTrue(reponse["reinitialiser"])
        self.assertEqual((reponse["revision"], reponse["objets"]), (0, []))
        self.assertEqual(reponse["seuil"], self.seuil())
        # Sans course, le tirage suivant redemande aussi la réinitialisation.
        self.assertTrue(echanges.tirer(self.curseur, compte=self.camille)["reinitialiser"])

    def test_mode_complet_renvoie_le_nouveau_seuil_avec_la_page(self):
        reponse = self.tirer_en_videant_la_corbeille(0, complet=True)
        self.assertFalse(reponse["reinitialiser"])
        self.assertEqual(reponse["seuil"], self.seuil())
        titres = [objet["donnees"].get("titre") for objet in reponse["objets"] if objet["type"] == "oeuvre"]
        self.assertEqual(titres, ["Arrivée après"], "une première page n'est jamais vide à tort")

    def test_mode_complet_en_cours_voit_le_seuil_changer(self):
        # Page déjà tirée avec l'ancien seuil (0) : la suivante annonce le nouveau, la tablette repart de 0.
        reponse = self.tirer_en_videant_la_corbeille(self.curseur, complet=True)
        self.assertNotEqual(reponse["seuil"], 0)
        self.assertEqual(reponse["seuil"], self.seuil())

    def test_curseur_a_jour_au_dela_du_nouveau_seuil(self):
        # Une tablette qui a déjà vu les pierres tombales purgées n'a rien à refaire.
        curseur = echanges.revisions.valeur_actuelle()
        reponse = self.tirer_en_videant_la_corbeille(curseur)
        self.assertFalse(reponse["reinitialiser"])
        self.assertLessEqual(self.seuil(), curseur)
        self.assertEqual(reponse["seuil"], self.seuil())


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
        # Sans propriétaire annoncé, elle est au compte de la tablette (avant les rôles : à personne).
        self.assertEqual(resultat["objet"]["donnees"]["proprietaire"], self.profil)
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


class PartieMiseSeuleALaCorbeilleTests(TestCase):
    """
    Une partie mise seule à la corbeille (avec ses annotations dans son lot) ne sort jamais de la
    corbeille par un réglage de page venu du lecteur web ou d'une tablette (§6.4.1, §6.4.3 étape 6) :
    seule corbeille.restaurer() la rend, avec tout son lot. Défaut corrigé : deux rotations dans le
    lecteur web la faisaient revenir seule, et ses annotations devenaient introuvables.
    """

    def setUp(self):
        self.dominique = creer_compte("dominique")
        self.camille = creer_compte("camille_corbeille")
        self.appareil = creer_appareil(self.dominique, "Tablette de Dominique")
        self.oeuvre = creer_oeuvre("Marche")
        self.partie = creer_partie(
            self.oeuvre, fichier=creer_fichier(nb_pages=4), pages=[dict(echanges.PAGE_VIERGE) for _ in range(4)]
        )
        for compte in (self.dominique, self.camille):
            annotation = Annotation(utilisateur=compte, partie=self.partie, page=0, type="trait", donnees={"points": []})
            annotation.save()
        self.partie.refresh_from_db()
        self.revision_ouverture = self.partie.revision
        self.lot = corbeille.mettre_a_la_corbeille(self.partie, par=self.camille, via="web")

    def rotation(self, base_revision, page, valeur=90):
        return {
            "type": "partie",
            "uuid": str(self.partie.uuid),
            "id_changement": nouvel_id(),
            "supprime": False,
            "base_revision": base_revision,
            "modifie_le": "2026-12-21T20:15:03Z",
            "donnees": {"pages": {str(page): {"rotation": valeur}}},
            "base": {"pages": {str(page): {"rotation": 0}}},
        }

    def envoyer(self, changement, appareil=None):
        return echanges.appliquer_changements(
            [changement],
            utilisateur=self.dominique,
            appareil=appareil,
            via="tablette" if appareil is not None else "web",
            horloge_envoi=None,
        )["resultats"][0]

    def verifier_toujours_a_la_corbeille(self):
        self.partie.refresh_from_db()
        self.assertTrue(self.partie.supprime)
        self.assertTrue(self.partie.suppression_directe)
        self.assertEqual(self.partie.lot_suppression, self.lot)
        for annotation in Annotation.objects.filter(partie=self.partie):
            self.assertEqual((annotation.supprime, annotation.lot_suppression), (True, self.lot))
        self.assertIn(str(self.lot), corbeille.lots_a_vider())
        self.assertEqual(corbeille.tete_du_lot(self.lot), self.partie)

    def test_deux_rotations_du_lecteur_web(self):
        premiere = self.envoyer(self.rotation(self.revision_ouverture, 0))
        self.assertEqual(premiere["statut"], "applique", premiere)
        self.assertNotIn("annotation", premiere["message"])
        self.assertIn("corbeille", premiere["message"])
        self.assertTrue(premiere["objet"]["supprime"])
        # Le lecteur web reprend la révision de l'objet renvoyé (la pierre tombale) comme base.
        seconde = self.envoyer(self.rotation(premiere["objet"]["revision"], 1))
        self.assertEqual(seconde["statut"], "applique", seconde)
        self.assertTrue(seconde["objet"]["supprime"])
        self.verifier_toujours_a_la_corbeille()
        # Les réglages sont gardés avec la partie, et la restauration rend tout le lot.
        self.assertEqual(corbeille.restaurer(self.partie, par=self.dominique, via="web"), 3)
        self.partie.refresh_from_db()
        self.assertEqual([page["rotation"] for page in self.partie.pages], [90, 90, 0, 0])
        self.assertEqual(Annotation.objets_actifs.filter(partie=self.partie).count(), 2)

    def test_rebasage_d_une_tablette(self):
        """Une tablette qui renvoie un réglage sur la base de la pierre tombale (§12.3 règle 4)."""
        self.partie.refresh_from_db()
        resultat = self.envoyer(self.rotation(self.partie.revision, 2, 180), appareil=self.appareil)
        self.assertEqual(resultat["statut"], "applique", resultat)
        self.verifier_toujours_a_la_corbeille()
        self.partie.refresh_from_db()
        self.assertEqual(self.partie.pages[2]["rotation"], 180)

    def test_reglage_en_conflit_sur_la_meme_page(self):
        """La fusion par page s'applique comme pour une partie en cascade ; jamais « annotation effacée »."""
        corbeille.restaurer(self.partie, par=self.camille, via="web")
        self.partie.refresh_from_db()
        pages = [dict(page) for page in self.partie.pages]
        pages[0]["rotation"] = 270
        self.partie.pages = pages
        self.partie.save()
        lot = corbeille.mettre_a_la_corbeille(self.partie, par=self.camille, via="web")
        ancienne = {**self.rotation(self.revision_ouverture, 0), "modifie_le": "2020-01-01T00:00:00Z"}
        resultat = self.envoyer(ancienne)  # plus ancienne que le réglage du NAS : elle perd
        self.assertEqual(resultat["statut"], "conflit", resultat)
        self.assertNotIn("annotation", resultat["message"])
        self.partie.refresh_from_db()
        self.assertEqual((self.partie.supprime, self.partie.lot_suppression), (True, lot))


class AuteurDeLaVersionPerdanteTests(TestCase):
    """
    La copie de la version perdante d'une setlist porte le nom de son auteur (§6.4.3) : celui de la
    dernière écriture de contenu (création, modification), jamais celui de la tablette qui vient de
    la ressortir de la corbeille, ni d'un rejet ou d'une restauration.
    """

    def setUp(self):
        self.dominique = creer_compte("dominique_auteur")
        self.camille = creer_compte("camille_auteur")
        self.tablette = creer_appareil(self.dominique, "Tablette de Dominique")
        self.autre = creer_appareil(self.camille, "Liseuse de Camille")
        self.camille.profil.nom_affiche = "Camille"
        self.camille.profil.save()
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() - datetime.timedelta(minutes=30)):
            self.setlist = setlists.enregistrer_setlist({"titre": "Concert", "lieu": "Salle A"}, par=self.dominique, via="web")
        self.revision_vue = self.setlist.revision

    def envoyer(self, appareil, compte, donnees, base, base_revision):
        return echanges.appliquer_changements(
            [{"type": "setlist", "uuid": str(self.setlist.uuid), "id_changement": nouvel_id(), "age_ms": 0,
              "base_revision": base_revision, "donnees": donnees, "base": base}],
            utilisateur=compte, appareil=appareil, via="tablette", horloge_envoi=None,
        )["resultats"][0]

    def test_setlist_ressortie_de_la_corbeille_par_la_tablette_gagnante(self):
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() - datetime.timedelta(minutes=15)):
            setlists.enregistrer_setlist({"uuid": str(self.setlist.uuid), "lieu": "Salle C"}, par=self.camille, via="web")
        corbeille.mettre_a_la_corbeille(Setlist.objects.get(pk=self.setlist.pk), par=self.camille, via="web")
        # Une autre tablette voit son changement refusé : cela ne fait pas d'elle un auteur.
        self.envoyer(self.autre, self.camille, {"titre": ""}, {"titre": "Concert"}, self.revision_vue)
        resultat = self.envoyer(self.tablette, self.dominique, {"lieu": "Salle B"}, {"lieu": "Salle A"}, self.revision_vue)
        self.assertEqual(resultat["statut"], "applique", resultat)
        self.assertIn("Concert (version de Camille, site web)", resultat["message"])
        copie = Setlist.objects.get(titre="Concert (version de Camille, site web)")
        self.assertEqual(copie.lieu, "Salle C")
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.supprime, self.setlist.lieu), (False, "Salle B"))


class NomDeLaCopieVenueDuWebTests(TestCase):
    """
    La copie gardée lors d'un conflit porte le nom de qui a écrit la version perdue (§6.4.3) : l'appareil,
    « Claude », ou, pour le site et le lecteur web, le compte : « (version de Sacha, site web) ».
    """

    def setUp(self):
        self.sacha = creer_compte("sacha_copie")
        self.camille = creer_compte("camille_copie")
        for compte, nom in ((self.sacha, "Sacha"), (self.camille, "Camille")):
            compte.profil.nom_affiche = nom
            compte.profil.save()
        self.tablette = creer_appareil(self.camille, "Tablette de Camille")
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() - datetime.timedelta(minutes=20)):
            self.setlist = setlists.enregistrer_setlist({"titre": "Concert", "lieu": "Salle A"}, par=self.camille, via="web")
        self.base = self.setlist.revision

    def envoyer(self, donnees, *, compte, appareil, via, age_ms):
        return echanges.appliquer_changements(
            [{"type": "setlist", "uuid": str(self.setlist.uuid), "id_changement": nouvel_id(), "age_ms": age_ms,
              "base_revision": self.base, "donnees": donnees, "base": {"lieu": "Salle A"}}],
            utilisateur=compte, appareil=appareil, via=via, horloge_envoi=None,
        )["resultats"][0]

    def ecrire_il_y_a_10_minutes(self, par, via):
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() - datetime.timedelta(minutes=10)):
            setlists.enregistrer_setlist({"uuid": str(self.setlist.uuid), "lieu": "Salle du site"}, par=par, via=via)

    def test_version_du_site_qui_perd(self):
        self.ecrire_il_y_a_10_minutes(self.sacha, "web")
        resultat = self.envoyer({"lieu": "Salle B"}, compte=self.camille, appareil=self.tablette, via="tablette", age_ms=0)
        self.assertIn("« Concert (version de Sacha, site web) »", resultat["message"])
        self.assertEqual(Setlist.objects.get(titre="Concert (version de Sacha, site web)").lieu, "Salle du site")
        self.assertFalse(Setlist.objects.filter(titre__contains="(version de web)").exists())

    def test_version_de_claude_qui_perd(self):
        self.ecrire_il_y_a_10_minutes(self.sacha, "claude")
        resultat = self.envoyer({"lieu": "Salle B"}, compte=self.camille, appareil=self.tablette, via="tablette", age_ms=0)
        self.assertIn("« Concert (version de Claude) »", resultat["message"])

    def test_version_du_lecteur_web_qui_perd(self):
        self.envoyer({"lieu": "Salle B"}, compte=self.camille, appareil=self.tablette, via="tablette", age_ms=0)
        resultat = self.envoyer({"lieu": "Salle C"}, compte=self.sacha, appareil=None, via="web", age_ms=3_600_000)
        self.assertEqual(resultat["statut"], "conflit", resultat)
        self.assertIn("« Concert (version de Sacha, site web) »", resultat["message"])
        conflit = Historique.objects.get(action="conflit", objet_uuid=self.setlist.uuid)
        self.assertIn("« Sacha, site web »", conflit.resume)

    def test_fiche_ouverte_sur_le_site(self):
        """Conflit sur une fiche web ouverte depuis un moment : l'ancienne version du site porte le nom de son compte."""
        self.ecrire_il_y_a_10_minutes(self.sacha, "web")
        enregistree = setlists.enregistrer_setlist(
            {"uuid": str(self.setlist.uuid), "lieu": "Salle de Camille"}, par=self.camille, via="web",
            base={"lieu": "Salle A"},
        )
        self.assertEqual(enregistree.version_gardee.titre, "Concert (version de Sacha, site web)")

    def test_nom_source(self):
        self.assertEqual(setlists.nom_source(appareil=self.tablette, via="tablette", par=self.camille), "Tablette de Camille")
        self.assertEqual(setlists.nom_source(appareil=None, via="claude", par=self.sacha), "Claude")
        self.assertEqual(setlists.nom_source(appareil=None, via="web", par=self.sacha), "Sacha, site web")
        self.assertEqual(setlists.nom_source(appareil=None, via="web", par=None), "site web")


class SetlistDUnAutreTests(TestCase):
    """
    Un simple utilisateur lit la setlist d'un autre, il ne la change pas (§4.7). Depuis une tablette, c'est un
    « conflit », jamais un refus : la tablette reprend la version du NAS et rien de ce qu'il a écrit ne se perd.
    """

    def setUp(self):
        self.camille = creer_compte("camille_setlist")
        self.sacha = creer_compte("sacha_setlist", administrateur=False)
        self.tablette = creer_appareil(self.sacha, "Tablette de Sacha")
        self.harmonie = creer_ensemble("Harmonie")
        droits.ouvrir_formation(self.sacha, self.harmonie)
        self.elements = [{"cle": "e1", "type": "pause"}, {"cle": "e2", "type": "texte", "texte": "Discours"}]
        self.setlist = setlists.enregistrer_setlist(
            {"titre": "Concert", "ensemble": self.harmonie, "elements": self.elements}, par=self.camille, via="web"
        )

    def envoyer(self, *, compte=None, setlist=None, supprime=False, id_changement=None, **donnees):
        setlist = setlist or self.setlist
        setlist.refresh_from_db()
        return echanges.appliquer_changements(
            [{"type": "setlist", "uuid": str(setlist.uuid), "id_changement": id_changement or nouvel_id(), "age_ms": 0,
              "supprime": supprime, "base_revision": setlist.revision, "donnees": donnees}],
            utilisateur=compte or self.sacha, appareil=self.tablette, via="tablette", horloge_envoi=None,
        )["resultats"][0]

    def test_vider_la_setlist_d_un_autre(self):
        identifiant = nouvel_id()
        resultat = self.envoyer(elements=[], id_changement=identifiant)
        self.assertEqual(resultat["statut"], "conflit", resultat)
        self.assertEqual(resultat["objet"]["donnees"]["elements"], self.elements)  # la tablette reprend la version du NAS
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.elements, self.setlist.proprietaire), (self.elements, self.camille))
        copie = Setlist.objects.get(titre="Concert (version de Tablette de Sacha)")
        self.assertEqual((copie.elements, copie.proprietaire, copie.ensemble), ([], self.sacha, self.harmonie))
        self.assertIn(f"« {copie.titre} », qui est à vous", resultat["message"])
        # Réponse perdue, envoi refait : ni second conflit, ni seconde copie.
        self.assertEqual(self.envoyer(elements=[], id_changement=identifiant)["statut"], "applique")
        self.assertEqual(Setlist.objects.filter(titre__contains="(version de").count(), 1)
        self.assertEqual(Historique.objects.filter(action="conflit", objet_uuid=self.setlist.uuid).count(), 1)
        # Sa copie est à lui : il la change comme il veut.
        self.assertEqual(self.envoyer(setlist=copie, lieu="Salle B")["statut"], "applique")

    def test_supprimer_la_setlist_d_un_autre(self):
        resultat = self.envoyer(supprime=True)
        self.assertEqual((resultat["statut"], resultat["objet"]["supprime"]), ("conflit", False), resultat)
        self.assertIn("elle n'a pas été supprimée", resultat["message"])
        self.assertFalse(Setlist.objects.filter(titre__contains="(version de").exists())
        self.assertFalse(Historique.objects.filter(action="rejet").exists())

    def test_setlist_que_son_proprietaire_a_mise_a_la_corbeille(self):
        corbeille.mettre_a_la_corbeille(self.setlist, par=self.camille, via="web")
        self.assertEqual(self.envoyer(supprime=True)["statut"], "applique")  # il la voulait supprimée : elle l'est
        resultat = self.envoyer(lieu="Salle B")
        self.assertEqual((resultat["statut"], resultat["objet"]["supprime"]), ("conflit", True), resultat)
        self.assertTrue(Setlist.objects.filter(titre__contains="(version de", supprime=False, lieu="Salle B").exists())

    def test_l_administrateur_et_le_proprietaire_changent_la_leur(self):
        self.assertEqual(self.envoyer(compte=self.camille, lieu="Salle B")["statut"], "applique")
        sienne = setlists.enregistrer_setlist({"titre": "Répétition"}, par=self.sacha, via="web")
        self.assertEqual(self.envoyer(setlist=sienne, lieu="Salle C")["statut"], "applique")
        self.assertEqual(self.envoyer(compte=self.camille, setlist=sienne, lieu="Salle D")["statut"], "applique")
        self.assertTrue(self.envoyer(setlist=sienne, supprime=True)["objet"]["supprime"])

    def test_le_proprietaire_ne_change_jamais_depuis_une_tablette(self):
        """Se dire propriétaire donnerait le droit de la vider : le champ est ignoré, le reste s'applique."""
        profil = str(self.sacha.profil.uuid)
        self.assertEqual(self.envoyer(proprietaire=profil)["statut"], "applique")
        resultat = self.envoyer(compte=self.camille, proprietaire=profil, lieu="Salle B")
        self.assertEqual(resultat["statut"], "applique")
        self.setlist.refresh_from_db()
        self.assertEqual((self.setlist.proprietaire, self.setlist.lieu), (self.camille, "Salle B"))


class RestitutionApresRestaurationTests(TestCase):
    """
    Exception étroite à §6.4.1 (§6.5, §12.3 règle 8 c) : après une restauration de la base, une tablette
    rend au NAS les annotations, favoris, choix, lectures et archivages d'un AUTRE compte dont elle a la seule copie.
    Seulement avec la marque « restitution » d'une tablette, et seulement pour un uuid inconnu du NAS.
    """

    def setUp(self):
        self.camille = creer_compte("camille_restitution")
        self.sacha = creer_compte("sacha_restitution", partage_avec=[self.camille])
        self.tablette_sacha = creer_appareil(self.sacha, "Tablette de Sacha")
        self.oeuvre = creer_oeuvre("Africa")
        self.partie = creer_partie(self.oeuvre, "Trompette", fichier=creer_fichier(nb_pages=2))
        self.profil_camille = str(self.camille.profil.uuid)

    def annotation(self, identifiant=None, **donnees):
        return {
            "type": "annotation", "uuid": identifiant or nouvel_id(), "id_changement": nouvel_id(), "supprime": False,
            "base_revision": None, "modifie_le": None, "age_ms": None,
            "donnees": {"utilisateur": self.profil_camille, "partie": str(self.partie.uuid), "page": 0, "type": "texte",
                        "donnees": {"texte": "rit.", "x": 0.1, "y": 0.1, "taille": 0.02, "couleur": "#C00000"}, **donnees},
        }

    def envoyer(self, *changements, restitution=True, appareil="tablette"):
        appareil = self.tablette_sacha if appareil == "tablette" else appareil
        return echanges.appliquer_changements(
            json.loads(json.dumps(list(changements))), utilisateur=self.sacha, appareil=appareil,
            via="tablette" if appareil is not None else "web", horloge_envoi=None, restitution=restitution,
        )["resultats"]

    def test_uuid_inconnu_rendu_au_nom_de_son_auteur_et_trace(self):
        changement = self.annotation()
        resultat = self.envoyer(changement)[0]
        self.assertEqual(resultat["statut"], "applique", resultat)
        ligne = Annotation.objects.get(uuid=changement["uuid"])
        self.assertEqual((ligne.utilisateur, ligne.supprime, ligne.donnees["texte"]), (self.camille, False, "rit."))
        trace = Historique.objects.get(action="creer", objet_uuid=ligne.uuid)
        self.assertEqual((trace.utilisateur, trace.appareil, trace.via), (self.sacha, self.tablette_sacha, "tablette"))
        self.assertIn("restituée par « Tablette de Sacha » après une restauration", trace.resume)
        self.assertEqual(trace.details["restitution"], True)
        self.assertEqual(trace.details["restituee_par"], "Tablette de Sacha")
        # Renvoi identique (réponse perdue) : rien de plus.
        self.assertEqual(self.envoyer(changement)[0]["statut"], "applique")
        self.assertEqual(Historique.objects.filter(action="creer", objet_uuid=ligne.uuid).count(), 1)

    def correction_de_l_auteur(self, changement, *, age_ms):
        """La tablette de Camille renvoie sa correction, base inconnue (§12.3 règle 8 b), datée de sa vraie modification."""
        donnees = {**changement["donnees"], "donnees": {**changement["donnees"]["donnees"], "texte": "rit. molto"}}
        return echanges.appliquer_changements(
            [{**changement, "id_changement": nouvel_id(), "base_revision": 0, "base": {}, "age_ms": age_ms, "donnees": donnees}],
            utilisateur=self.camille, appareil=creer_appareil(self.camille, "Tablette de Camille"), via="tablette", horloge_envoi=None,
        )["resultats"][0]

    def test_date_donnee_par_le_nas_gardee_telle_quelle(self):
        """La tablette rend l'objet avec la date que le NAS lui avait donnée : la correction de l'auteur, plus récente, gagne."""
        ecrite_le = timezone.now() - datetime.timedelta(hours=4)
        changement = {**self.annotation(), "modifie_le": echanges.texte_date_heure(ecrite_le)}
        self.assertEqual(self.envoyer(changement)[0]["statut"], "applique")
        ligne = Annotation.objects.get(uuid=changement["uuid"])
        self.assertEqual(echanges.texte_date_heure(ligne.modifie_le_contenu), changement["modifie_le"])
        # Une correction plus ancienne que la copie rendue perd, une plus récente gagne : les deux sont tracées.
        self.assertEqual(self.correction_de_l_auteur(changement, age_ms=5 * 3_600_000)["statut"], "conflit")
        resultat = self.correction_de_l_auteur(changement, age_ms=3 * 3_600_000)
        self.assertEqual((resultat["statut"], resultat["objet"]["donnees"]["donnees"]["texte"]), ("applique", "rit. molto"))
        self.assertEqual(Historique.objects.filter(action="conflit", objet_uuid=ligne.uuid).count(), 2)

    def test_copie_rendue_sans_date_ne_gagne_jamais_contre_son_auteur(self):
        """
        Copie reçue avant que la tablette ne garde les dates du NAS : elle arrive sans date. La dater de sa
        réception la ferait passer devant la correction que Camille a faite ce matin sur sa tablette.
        """
        changement = self.annotation()
        resultat = self.envoyer(changement)[0]
        self.assertEqual((resultat["statut"], resultat["objet"]["modifie_le_contenu"]), ("applique", None))
        resultat = self.correction_de_l_auteur(changement, age_ms=3 * 3_600_000)
        self.assertEqual((resultat["statut"], resultat["objet"]["donnees"]["donnees"]["texte"]), ("applique", "rit. molto"))

    def test_favori_choix_lecture_et_archivage_aussi(self):
        ensemble = creer_ensemble("Harmonie")
        archive = {"utilisateur": self.profil_camille, "ensemble": str(ensemble.uuid), "oeuvre": str(self.oeuvre.uuid)}
        favori = {"utilisateur": self.profil_camille, "oeuvre": str(self.oeuvre.uuid)}
        lecture = {"utilisateur": self.profil_camille, "partie": str(self.partie.uuid), "derniere_position": 1}
        choix = {"utilisateur": self.profil_camille, "oeuvre": str(self.oeuvre.uuid), "ensemble": None, "partie": str(self.partie.uuid)}
        changements = [
            {"type": "favori", "uuid": str(identifiants.uuid_favori(self.profil_camille, self.oeuvre.uuid)), "donnees": favori},
            {"type": "lecture", "uuid": str(identifiants.uuid_lecture(self.profil_camille, self.partie.uuid)), "donnees": lecture},
            {"type": "choix_partie", "uuid": str(identifiants.uuid_choix_partie(self.profil_camille, self.oeuvre.uuid, None)),
             "donnees": choix},
            {"type": "morceau_archive",
             "uuid": str(identifiants.uuid_morceau_archive(self.profil_camille, ensemble.uuid, self.oeuvre.uuid)), "donnees": archive},
        ]
        for changement in changements:
            changement.update({"id_changement": nouvel_id(), "supprime": False, "base_revision": None, "modifie_le": None, "age_ms": None})
        resultats = self.envoyer(*changements)
        self.assertEqual([r["statut"] for r in resultats], ["applique"] * 4, resultats)
        self.assertEqual(Favori.objects.get().utilisateur, self.camille)
        self.assertEqual(MorceauArchive.objects.get().utilisateur, self.camille)
        trace = Historique.objects.get(action="creer", objet_type="morceau_archive")
        self.assertTrue(trace.resume.startswith("Morceau archivé de « camille_restitution » restitué"), trace.resume)
        self.assertEqual(Lecture.objects.get().utilisateur, self.camille)
        self.assertEqual(ChoixPartie.objects.get().utilisateur, self.camille)

    def test_sans_la_marque_proprietaire(self):
        changement = self.annotation()
        resultat = self.envoyer(changement, restitution=False)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "proprietaire"))
        self.assertFalse(Annotation.objects.exists())

    def test_compte_qui_ne_partage_pas_proprietaire(self):
        """La tablette de Sacha n'a jamais reçu les annotations de quelqu'un hors de son cercle : elle ne peut pas les rendre."""
        EtatCompte.de(self.sacha).partage_avec.clear()
        resultat = self.envoyer(self.annotation())[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "proprietaire"))
        self.assertFalse(Annotation.objects.exists())

    def test_marque_ignoree_pour_le_lecteur_web(self):
        resultat = self.envoyer(self.annotation(), appareil=None)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "proprietaire"))
        self.assertFalse(Annotation.objects.exists())

    def test_uuid_connu_d_un_autre_compte_proprietaire(self):
        """Même effacée (pierre tombale), une annotation connue du NAS n'est jamais recréée ni modifiée."""
        changement = self.annotation()
        echanges.appliquer_changements(
            [changement], utilisateur=self.camille, appareil=None, via="web", horloge_envoi=None,
        )
        ligne = Annotation.objects.get(uuid=changement["uuid"])
        corbeille.mettre_a_la_corbeille(ligne, par=self.camille, via="web")
        renvoi = {**self.annotation(changement["uuid"]), "donnees": {**changement["donnees"], "page": 1}}
        resultat = self.envoyer(renvoi)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "proprietaire"))
        self.assertTrue(resultat["objet"]["supprime"])
        ligne.refresh_from_db()
        self.assertEqual((ligne.supprime, ligne.page), (True, 0))

    def test_suppression_ou_modification_jamais_restituees(self):
        effacee = {**self.annotation(), "supprime": True}
        modifiee = {**self.annotation(), "base_revision": 12, "base": {"page": 1}}
        resultats = self.envoyer(effacee, modifiee)
        self.assertEqual(resultats[0]["statut"], "applique")  # suppression d'un inconnu : rien n'est créé
        self.assertEqual((resultats[1]["statut"], resultats[1]["erreur"]), ("refuse", "proprietaire"))
        self.assertFalse(Annotation.objects.exists())

    def test_compte_inconnu_proprietaire(self):
        resultat = self.envoyer(self.annotation(utilisateur=str(uuid.uuid4())))[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "proprietaire"))

    def test_setlist_ou_partie_hors_de_l_exception(self):
        """Une partie ne se crée jamais depuis une tablette, même marquée « restitution »."""
        partie = {"type": "partie", "uuid": nouvel_id(), "id_changement": nouvel_id(), "supprime": False,
                  "base_revision": None, "modifie_le": None, "age_ms": None, "donnees": {"notes": "x"}}
        resultat = self.envoyer(partie)[0]
        self.assertEqual(resultat["statut"], "refuse")
        self.assertEqual(Partie.objects.filter(uuid=partie["uuid"]).count(), 0)

    def test_parent_purge_rejet_garde(self):
        changement = self.annotation(partie=str(uuid.uuid4()))
        resultat = self.envoyer(changement)[0]
        self.assertEqual((resultat["statut"], resultat["erreur"]), ("refuse", "parent_efface"))
        self.assertTrue(Historique.objects.filter(action="rejet", objet_uuid=changement["uuid"]).exists())
