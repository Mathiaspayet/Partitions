"""
Réponses de référence de l'API v1 (architecture §6.7) : contrats/api_v1/*.json.

Un scénario fixe (un compte, une formation, une œuvre, une partie, un objet de chaque type
synchronisable) appelle chaque route de l'API ; chaque réponse est comparée à sa référence figée.
L'API n'évolue que par ajouts : la réponse réelle doit contenir toutes les clés de la référence, avec
le même type JSON (des clés nouvelles sont permises). Les mêmes fichiers servent de jeu d'essai au
noyau Kotlin de l'appli (lecture de chaque « reponse »).

Pour réécrire les références après un ajout voulu (depuis serveur/) :

    PARTITIONS_ECRIRE_CONTRATS_API=1 python manage.py test synchro.tests.test_contrats_api

Les valeurs qui changent à chaque essai sont remplacées : uuid -> 00000000-0000-4000-8000-00000000000N
(dans l'ordre d'apparition), date et heure -> 2026-12-21T19:00:00Z, jeton -> texte fixe.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from bibliotheque import appairage as regles
from bibliotheque.models import Annotation, ChoixPartie, Favori, Lecture, MorceauArchive, Repertoire, Setlist
from bibliotheque.tests.outils import creer_ensemble, creer_oeuvre, creer_partie, creer_pupitre
from synchro.models import Appareil

from .outils import AvecTablette, DossiersTemporaires, creer_compte, entete_jeton, pdf_contrat, ranger_pdf

ECRIRE = os.environ.get("PARTITIONS_ECRIRE_CONTRATS_API") == "1"
ADRESSES = ["http://192.168.1.20:8050", "https://partitions.exemple.org"]

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_DATE_HEURE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
JETON_FIXE = "jeton-de-la-tablette-43-caracteres-0000000"
DATE_HEURE_FIXE = "2026-12-21T19:00:00Z"

# Annotation envoyée par la tablette (uuid fixes : ils apparaissent dans les références).
ANNOTATION = "a0000000-0000-4000-8000-0000000000a1"
CHANGEMENT = "a0000000-0000-4000-8000-0000000000c1"
IMPORT = "a0000000-0000-4000-8000-0000000000e1"
PARTIE_RECUE = "a0000000-0000-4000-8000-0000000000e2"


def dossier_contrats():
    return Path(settings.PARTITIONS_CONTRATS) / "api_v1"


class Normaliseur:
    """Remplace les valeurs qui changent d'un essai à l'autre (même uuid -> même remplaçant)."""

    def __init__(self):
        self.uuids = {}

    def __call__(self, valeur):
        if isinstance(valeur, dict):
            return {cle: self(sous_valeur) for cle, sous_valeur in valeur.items()}
        if isinstance(valeur, list):
            return [self(element) for element in valeur]
        if isinstance(valeur, str):
            if valeur in (ANNOTATION, CHANGEMENT, IMPORT, PARTIE_RECUE):
                return valeur
            if _UUID.match(valeur):
                if valeur not in self.uuids:
                    self.uuids[valeur] = f"00000000-0000-4000-8000-{len(self.uuids) + 1:012d}"
                return self.uuids[valeur]
            if _DATE_HEURE.match(valeur):
                return DATE_HEURE_FIXE
        return valeur


def type_json(valeur):
    if valeur is None:
        return "null"
    if isinstance(valeur, bool):
        return "booleen"
    if isinstance(valeur, (int, float)):
        return "nombre"
    if isinstance(valeur, str):
        return "texte"
    if isinstance(valeur, list):
        return "liste"
    return "objet"


def ecarts(reference, reel, chemin="reponse"):
    """Les écarts de forme entre la référence et la réponse réelle (liste vide : compatible)."""
    if type_json(reference) != type_json(reel):
        return [f"{chemin} : {type_json(reel)} au lieu de {type_json(reference)}"]
    trouves = []
    if isinstance(reference, dict):
        for cle, valeur in reference.items():
            if cle not in reel:
                trouves.append(f"{chemin}.{cle} : clé disparue")
            else:
                trouves.extend(ecarts(valeur, reel[cle], f"{chemin}.{cle}"))
    elif isinstance(reference, list):
        if len(reference) != len(reel):
            trouves.append(f"{chemin} : {len(reel)} éléments au lieu de {len(reference)}")
        for rang, (attendu, obtenu) in enumerate(zip(reference, reel, strict=False)):
            trouves.extend(ecarts(attendu, obtenu, f"{chemin}[{rang}]"))
    return trouves


def un_objet_par_type(objets):
    """Le tirage réduit au premier objet de chaque type, triés par type (la référence en garde un par type)."""
    premiers = {}
    for objet in objets:
        premiers.setdefault(objet["type"], objet)
    return [premiers[cle] for cle in sorted(premiers)]


@override_settings(PARTITIONS_ADRESSES=ADRESSES, BUILD_VERSION="2026.12.21")
class ReponsesDeReferenceTests(AvecTablette, DossiersTemporaires, TestCase):
    def setUp(self):
        super().setUp()
        self.camille = creer_compte("camille")
        self.ensemble = creer_ensemble("Harmonie")
        creer_pupitre(self.ensemble, self.camille, "Clarinette", pupitre="1")
        self.oeuvre = creer_oeuvre("Africa", compositeur="Toto")
        Repertoire(ensemble=self.ensemble, oeuvre=self.oeuvre).save()
        self.fichier = ranger_pdf(self.bibliotheque, "Africa (Toto)/Africa - Clarinette 1.pdf")
        self.partie = creer_partie(self.oeuvre, "Clarinette", fichier=self.fichier, pupitre="1")
        ChoixPartie(utilisateur=self.camille, oeuvre=self.oeuvre, ensemble=self.ensemble, partie=self.partie).save()
        Lecture(utilisateur=self.camille, partie=self.partie, derniere_position=2).save()
        Setlist(
            titre="Concert de printemps",
            ensemble=self.ensemble,
            date=datetime.date(2027, 3, 20),
            heure=datetime.time(20, 30),
            lieu="Salle des fêtes",
            elements=[
                {"cle": "e1", "type": "oeuvre", "oeuvre": str(self.oeuvre.uuid), "note": "", "enchainer": True},
                {"cle": "e2", "type": "pause", "texte": "Entracte"},
            ],
            proprietaire=self.camille,
        ).save()
        Favori(utilisateur=self.camille, oeuvre=self.oeuvre).save()
        MorceauArchive(utilisateur=self.camille, ensemble=self.ensemble, oeuvre=self.oeuvre).save()
        self.apk = Path(tempfile.mkdtemp(prefix="partitions-apk-"))
        self.addCleanup(shutil.rmtree, self.apk, ignore_errors=True)
        octets = b"PK\x03\x04" + b"apk" * 1000
        (self.apk / "partitions.apk").write_bytes(octets)
        (self.apk / "version.json").write_text(
            json.dumps({"version_code": 57, "version_nom": "1.4.0", "sha256": hashlib.sha256(octets).hexdigest(),
                        "taille": len(octets)}),
            encoding="utf-8",
        )

    def scenario(self):
        """{nom du fichier: {"description", "requete", "statut", "reponse"}} pour chaque route."""
        cas = {}

        def noter(nom, description, requete, reponse, corps=None):
            cas[nom] = {
                "description": description,
                "requete": requete,
                "statut": reponse.status_code,
                "reponse": corps if corps is not None else reponse.json(),
            }

        # Appairage.
        from synchro import services

        code, _objet = services.creer_code(self.camille)
        corps = {"code": regles.afficher_code(code), "nom": "Liseuse de Camille", "modele": "Boox Note Air", "version_app": "57"}
        reponse = self.client.post(reverse("api:appairage"), corps, content_type="application/json", REMOTE_ADDR="192.168.1.30")
        jeton = reponse.json()["jeton"]
        noter(
            "appairage",
            "Appairage d'une tablette avec le code affiché sur le site (§6.6). Le jeton n'est donné qu'ici, une seule fois.",
            {"methode": "POST", "chemin": "/api/v1/appairage", "corps": {**corps, "code": "K7QM-4XZP"}},
            reponse,
            {**reponse.json(), "jeton": JETON_FIXE},
        )
        appareil = Appareil.objects.get(uuid=reponse.json()["appareil"]["uuid"])

        # Preuve d'identité : vecteur « jeton 1, défi 1 » de contrats/appairage.json.
        with open(Path(settings.PARTITIONS_CONTRATS) / "appairage.json", encoding="utf-8") as flux:
            vecteur = json.load(flux)["preuves"][0]
        temoin = Appareil.objects.create(
            utilisateur=self.camille, nom="Témoin", jeton_empreinte=regles.empreinte(vecteur["entree"]["jeton"])
        )
        corps = {"appareil": str(temoin.uuid), "defi": vecteur["entree"]["defi"]}
        noter(
            "identite",
            "Preuve d'identité du NAS avant d'envoyer le jeton en http (§6.6) ; vecteur « jeton 1, défi 1 » de contrats/appairage.json.",
            {"methode": "POST", "chemin": "/api/v1/identite", "corps": corps},
            self.client.post(reverse("api:identite"), corps, content_type="application/json"),
        )

        entetes = {"Authorization": "Bearer <jeton>", "X-Version-App": "57"}
        noter(
            "moi",
            "Qui je suis et l'état du serveur (§6.1, §6.7).",
            {"methode": "GET", "chemin": "/api/v1/moi", "entetes": entetes},
            self.api("GET", "moi", jeton, HTTP_X_VERSION_APP="57"),
        )
        corps = {"perimetre": "mes_parties", "inclure_autre_compte": False,
                 "etat": {"en_attente": 0, "rejets": 0, "fichiers_manquants": 0, "place_libre": 12884901888,
                          "setlists": [{"uuid": "<uuid de la setlist>", "manquants": 0}]}}
        noter(
            "moi_modifier",
            "La tablette envoie ses réglages et son état à la fin d'une synchro réussie (même réponse que GET /moi).",
            {"methode": "PATCH", "chemin": "/api/v1/moi", "entetes": entetes, "corps": corps},
            self.api("PATCH", "moi", jeton, donnees=corps),
        )

        corps = {
            "horloge_envoi": "2026-12-21T19:00:05Z",
            "changements": [
                {
                    "type": "annotation", "uuid": ANNOTATION, "id_changement": CHANGEMENT, "supprime": False,
                    "base_revision": None, "modifie_le": "2026-12-21T18:58:00Z", "age_ms": 125000,
                    "donnees": {
                        "utilisateur": str(self.camille.profil.uuid), "partie": str(self.partie.uuid), "page": 0,
                        "type": "trait", "cree_le_client": "2026-12-21T18:58:00Z",
                        "donnees": {"points": [[0.1, 0.1, 1.0], [0.2, 0.25, 0.8]], "couleur": "#000000",
                                    "epaisseur": 0.003, "opacite": 1.0},
                    },
                }
            ],
        }
        noter(
            "synchro_envoi",
            "Envoi d'une annotation créée hors ligne (§6.4) : un résultat par changement.",
            {"methode": "POST", "chemin": "/api/v1/synchro", "entetes": entetes, "corps": corps},
            self.api("POST", "synchro", jeton, donnees=corps),
        )
        self.assertTrue(Annotation.objets_actifs.filter(uuid=ANNOTATION).exists())

        tirage = self.api("GET", "synchro", jeton, requete="depuis=0&limite=1000")
        reduit = {**tirage.json(), "objets": un_objet_par_type(tirage.json()["objets"])}
        noter(
            "synchro_tirage",
            "Tirage complet (§6.2), réduit ici au premier objet de chaque type, triés par type.",
            {"methode": "GET", "chemin": "/api/v1/synchro?depuis=0&limite=1000", "entetes": entetes},
            tirage,
            reduit,
        )

        reponse = self.client.post(
            reverse("api:imports"),
            {"fichier": SimpleUploadedFile("scan.pdf", pdf_contrat("partie-essai.pdf"), "application/pdf"),
             "uuid": IMPORT, "uuid_partie": PARTIE_RECUE, "nom": "Scan du 21 décembre.pdf"},
            **entete_jeton(jeton),
        )
        noter(
            "imports_envoi",
            "Une partition reçue sur la tablette part au NAS (multipart/form-data, un fichier par requête) ; "
            "201 à la réception, 200 avec le même import si l'envoi est rejoué.",
            {"methode": "POST", "chemin": "/api/v1/imports", "entetes": entetes, "format": "multipart/form-data",
             "corps": {"fichier": "<octets du PDF>", "uuid": IMPORT, "uuid_partie": PARTIE_RECUE,
                       "nom": "Scan du 21 décembre.pdf"}},
            reponse,
        )
        noter(
            "imports_etat",
            "État des imports envoyés par la tablette (uuids inconnus ou d'un autre compte ignorés).",
            {"methode": "GET", "chemin": f"/api/v1/imports?uuids={IMPORT}", "entetes": entetes},
            self.api("GET", "imports", jeton, requete=f"uuids={IMPORT}"),
        )

        with override_settings(PARTITIONS_APK=str(self.apk)):
            noter(
                "application",
                "Version de l'appli disponible sur le NAS (mise à jour, §12.11) ; 404 « fichier_introuvable » sans APK.",
                {"methode": "GET", "chemin": "/api/v1/application", "entetes": entetes},
                self.api("GET", "application", jeton),
            )

        corps = {"evenements": [
            {"quand": "2026-12-21T18:59:00Z", "niveau": "info", "message": "Synchro terminée", "details": {"objets": 12}},
            {"quand": "2026-12-21T18:59:30Z", "niveau": "attention", "message": "Fichier en attente", "details": None},
        ]}
        noter(
            "journal",
            "Événements du journal de la tablette (500 au plus par envoi).",
            {"methode": "POST", "chemin": "/api/v1/journal", "entetes": entetes, "corps": corps},
            self.api("POST", "journal", jeton, donnees=corps),
        )

        services.revoquer(appareil, par=self.camille)
        reponse = self.api("GET", "moi", jeton)
        noter(
            "erreur",
            "Corps d'une erreur (§6.1) : code de contrats/erreurs.json, message, numéro de détail. Ici : tablette déconnectée.",
            {"methode": "GET", "chemin": "/api/v1/moi", "entetes": entetes},
            reponse,
            {**reponse.json(), "detail": "4F2A"},
        )
        return cas

    def test_reponses_de_reference(self):
        cas = self.scenario()
        normaliser = Normaliseur()
        dossier = dossier_contrats()
        if ECRIRE:
            dossier.mkdir(exist_ok=True)
            for nom, contenu in cas.items():
                document = {"version": 1, **normaliser(contenu)}
                texte = json.dumps(document, ensure_ascii=False, indent=1) + "\n"
                (dossier / f"{nom}.json").write_text(texte, encoding="utf-8")
        self.assertEqual(
            {chemin.stem for chemin in dossier.glob("*.json")}, set(cas),
            "Un fichier de contrats/api_v1/ ne correspond à aucune route (ou manque).",
        )
        for nom, contenu in cas.items():
            with self.subTest(nom=nom):
                reference = json.loads((dossier / f"{nom}.json").read_text(encoding="utf-8"))
                self.assertEqual(reference["statut"], contenu["statut"])
                self.assertEqual(ecarts(reference["reponse"], contenu["reponse"]), [])
                self.assertEqual(reference["requete"]["methode"], contenu["requete"]["methode"])

    def test_le_tirage_de_reference_a_un_objet_de_chaque_type(self):
        from bibliotheque.models import MODELES_SYNCHRONISABLES

        reference = json.loads((dossier_contrats() / "synchro_tirage.json").read_text(encoding="utf-8"))
        types = [objet["type"] for objet in reference["reponse"]["objets"]]
        self.assertEqual(types, sorted(modele.TYPE_SYNCHRO for modele in MODELES_SYNCHRONISABLES))

    def test_comparaison(self):
        self.assertEqual(ecarts({"a": 1, "b": [1]}, {"a": 2, "b": [3], "c": "ajout permis"}), [])
        self.assertEqual(ecarts({"a": 1}, {}), ["reponse.a : clé disparue"])
        self.assertEqual(ecarts({"a": 1}, {"a": "1"}), ["reponse.a : texte au lieu de nombre"])
        self.assertEqual(ecarts([1, 2], [1]), ["reponse : 1 éléments au lieu de 2"])
