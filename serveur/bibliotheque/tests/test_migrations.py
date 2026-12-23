"""
Mise à jour d'une base remplie par l'ancienne version (migrations 0004 à 0006 de bibliotheque, 0002 de comptes) :
essai réel sur une base neuve, dans un autre processus, avec les modèles d'alors.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

DOSSIER_SERVEUR = Path(settings.BASE_DIR)

# La base d'avant : deux comptes, une harmonie où joue Camille, un duo sans pupitre, des morceaux archivés.
REMPLIR = textwrap.dedent(
    """
    import os, uuid
    import django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.utils import timezone

    executeur = MigrationExecutor(connection)
    avant = {"bibliotheque": "0003_donnees_initiales", "comptes": "0001_initial"}
    etapes = [(app, avant.get(app, nom)) for app, nom in executeur.loader.graph.leaf_nodes()]
    executeur.migrate(etapes)
    modele = executeur.loader.project_state(etapes).apps.get_model
    Compteur = modele("bibliotheque", "Compteur")

    def creer(nom_modele, app="bibliotheque", /, **champs):
        Modele = modele(app, nom_modele)
        if any(champ.name == "revision" for champ in Modele._meta.fields):
            compteur = Compteur.objects.get_or_create(id=1, defaults={"valeur": 0})[0]
            compteur.valeur += 1
            compteur.save()
            champs["revision"] = compteur.valeur
        return Modele.objects.create(**champs)

    camille = creer("User", "auth", username="camille", is_active=True)
    sacha = creer("User", "auth", username="sacha", is_active=True)
    for compte in (camille, sacha):
        creer("Profil", utilisateur=compte, nom_affiche=compte.username)
    creer("EtatCompte", "comptes", utilisateur=camille)  # Sacha n'en a pas encore

    harmonie, duo = creer("Ensemble", nom="Harmonie"), creer("Ensemble", nom="Duo")
    Instrument = modele("bibliotheque", "Instrument")
    trompette, cornet = Instrument.objects.get(nom="Trompette"), Instrument.objects.get(nom="Cornet")
    cornet.synonymes = [*cornet.synonymes, "cornet"]
    cornet.nom = "Petit cuivre de poche"
    cornet.save()
    creer("Instrument", nom="Kazoo", ordre=900)
    creer("Pupitre", ensemble=harmonie, utilisateur=camille, instrument=trompette)

    oeuvres = {nom: creer("Oeuvre", titre=nom) for nom in ("importee", "completee", "saisie", "inconnue", "retiree", "jetee")}
    def partie(oeuvre, numero, **champs):
        fichier = creer("Fichier", sha256=f"{numero:064d}", chemin=f"{numero}.pdf", taille=1, mtime=0.0, nb_pages=1)
        return creer("Partie", oeuvre=oeuvres[oeuvre], fichier=fichier, **champs)
    version_2 = partie("importee", 2)
    version_1 = partie("importee", 1, remplacee_par=version_2)
    ajoutee, ancienne = partie("completee", 3), partie("inconnue", 4)

    def historique(objet_type, objet, compte):
        creer("Historique", action="creer", objet_type=objet_type, objet_uuid=objet.uuid, utilisateur=compte, resume="Créé.")
    historique("ensemble", harmonie, sacha)
    historique("oeuvre", oeuvres["saisie"], sacha)
    historique("oeuvre", oeuvres["importee"], sacha)  # l'import, plus sûr, l'emporte
    for depose_par, valide_par, oeuvre, existante, rangee in (
        (camille, sacha, oeuvres["importee"], None, version_1),
        (None, sacha, oeuvres["completee"], str(oeuvres["completee"].uuid), ajoutee),
    ):
        creer("Import", "importation", source="web", nom_origine="essai.pdf", etat="valide", utilisateur=depose_par,
              valide_par=valide_par, valide_le=timezone.now(), oeuvres=[str(oeuvre.uuid)], parties=[str(rangee.uuid)],
              proposition={"oeuvres": [{"existante": existante}]})

    def au_repertoire(ensemble, oeuvre, statut="archive", **champs):
        creer("Repertoire", ensemble=ensemble, oeuvre=oeuvres[oeuvre], statut=statut, **champs)
    au_repertoire(harmonie, "importee")
    au_repertoire(duo, "importee")
    au_repertoire(harmonie, "saisie", statut="a_travailler")
    au_repertoire(harmonie, "retiree", supprime=True, suppression_directe=True, lot_suppression=uuid.uuid4())
    lot = uuid.uuid4()
    modele("bibliotheque", "Oeuvre").objects.filter(titre="jetee").update(
        supprime=True, suppression_directe=True, lot_suppression=lot)
    au_repertoire(harmonie, "jetee", supprime=True, lot_suppression=lot)
    """
)

# Après « manage.py migrate » : ce que voient les modèles d'aujourd'hui, avant et après avoir tout rejoué.
RELIRE = textwrap.dedent(
    """
    import importlib, json, os
    import django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.db import connection, transaction
    from django.db.migrations.executor import MigrationExecutor
    from bibliotheque import corbeille
    from bibliotheque.models import *
    from comptes.models import EtatCompte

    def nom(compte):
        return compte and compte.username

    def lire():
        revisions = [r for m in MODELES_SYNCHRONISABLES for r in m.objects.values_list("revision", flat=True)]
        return {
            "groupes": {i.nom: i.groupe for i in Instrument.objects.all()},
            "statuts": {f"{l.ensemble.nom}/{l.oeuvre.titre}": l.statut for l in Repertoire.objects.all()},
            "archives": sorted(
                [nom(a.utilisateur), a.ensemble.nom, a.oeuvre.titre, a.supprime,
                 a.uuid == MorceauArchive.uuid_pour(a.utilisateur, a.ensemble, a.oeuvre),
                 a.lot_suppression == a.oeuvre.lot_suppression]
                for a in MorceauArchive.objects.all()
            ),
            "oeuvres": {o.titre: nom(o.cree_par) for o in Oeuvre.objects.all()},
            "parties": {p.fichier.chemin: nom(p.cree_par) for p in Partie.objects.all()},
            "ensembles": {e.nom: nom(e.cree_par) for e in Ensemble.objects.all()},
            "repertoire": sorted({nom(l.cree_par) or "" for l in Repertoire.objects.all()}),
            "comptes": {
                nom(e.utilisateur): [e.administrateur, sorted(f.nom for f in e.formations.all()),
                                     [nom(autre.utilisateur) for autre in e.partage_avec.all()]]
                for e in EtatCompte.objects.all()
            },
            "revisions": [len(revisions), len(set(revisions)), min(revisions), max(revisions), Compteur.objects.get().valeur],
        }

    premiere = lire()
    executeur = MigrationExecutor(connection)
    apps = executeur.loader.project_state(executeur.loader.graph.leaf_nodes()).apps
    with transaction.atomic():
        for module, fonctions in (
            ("bibliotheque.migrations.0005_groupes_et_morceaux_archives", ("ranger_les_instruments", "rendre_les_archives_personnelles")),
            ("bibliotheque.migrations.0006_auteurs", ("remplir_les_auteurs",)),
            ("comptes.migrations.0002_roles_et_droits", ("garder_les_droits_actuels",)),
        ):
            for fonction in fonctions:
                getattr(importlib.import_module(module), fonction)(apps, None)
    seconde = lire()
    jetee = Oeuvre.objects.get(titre="jetee")
    corbeille.restaurer(jetee, par=None, via="systeme")
    revenue = MorceauArchive.objets_actifs.filter(oeuvre=jetee).count()
    print(json.dumps({"premiere": premiere, "seconde": seconde, "revenue": revenue}))
    """
)


class AncienneBaseTests(SimpleTestCase):
    """Le jour de l'installation, rien ne change pour les comptes déjà là."""

    maxDiff = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dossier = Path(tempfile.mkdtemp(prefix="partitions-migrations-"))
        cls.addClassCleanup(shutil.rmtree, cls.dossier, ignore_errors=True)
        cls.python("-c", REMPLIR)
        cls.python("manage.py", "migrate", "--no-input", "-v", "0")
        resultat = json.loads(cls.python("-c", RELIRE).splitlines()[-1])
        cls.base, cls.rejouee, cls.revenue = resultat["premiere"], resultat["seconde"], resultat["revenue"]

    @classmethod
    def python(cls, *arguments):
        environnement = {
            **os.environ,
            "PARTITIONS_DONNEES": str(cls.dossier / "donnees"),
            "PARTITIONS_BIBLIOTHEQUE": str(cls.dossier / "bibliotheque"),
            "PARTITIONS_SAUVEGARDES": str(cls.dossier / "sauvegardes"),
            "DJANGO_SECRET_KEY": "cle-des-tests-de-migration",
            "PYTHONPATH": str(DOSSIER_SERVEUR),
        }
        essai = subprocess.run(
            [sys.executable, *arguments], cwd=DOSSIER_SERVEUR, env=environnement, capture_output=True, text=True, timeout=180
        )
        if essai.returncode:
            raise AssertionError(essai.stderr)
        return essai.stdout

    def test_familles_des_instruments(self):
        groupes = self.base["groupes"]
        self.assertEqual(groupes["Saxophone alto"], "Saxophones")
        self.assertEqual(groupes["Trompette"], "Trompettes")
        self.assertEqual(groupes["Petit cuivre de poche"], "Trompettes")  # renommé : reconnu à son ancien nom
        self.assertEqual((groupes["Kazoo"], groupes["Piano"]), ("", ""))

    def test_archives_devenues_personnelles(self):
        self.assertEqual(
            self.base["statuts"],
            {"Harmonie/importee": "actuel", "Duo/importee": "actuel", "Harmonie/saisie": "a_travailler",
             "Harmonie/retiree": "actuel", "Harmonie/jetee": "actuel"},
        )
        self.assertEqual(
            self.base["archives"],
            [
                ["camille", "Duo", "importee", False, True, True],  # personne n'a de pupitre : pour tout le monde
                ["camille", "Harmonie", "importee", False, True, True],
                ["camille", "Harmonie", "jetee", True, True, True],  # à la corbeille avec son morceau, même lot
                ["sacha", "Duo", "importee", False, True, True],
            ],
        )
        self.assertEqual(self.revenue, 1)

    def test_auteurs(self):
        self.assertEqual(
            self.base["oeuvres"],
            {"importee": "camille", "completee": None, "saisie": "sacha", "inconnue": None, "retiree": None, "jetee": None},
        )
        self.assertEqual(self.base["parties"], {"1.pdf": "camille", "2.pdf": "camille", "3.pdf": "sacha", "4.pdf": None})
        self.assertEqual(self.base["ensembles"], {"Harmonie": "sacha", "Duo": None})
        self.assertEqual(self.base["repertoire"], [""])

    def test_comptes(self):
        self.assertEqual(
            self.base["comptes"],
            {"camille": [True, ["Duo", "Harmonie"], ["sacha"]], "sacha": [True, ["Duo", "Harmonie"], ["camille"]]},
        )

    def test_revisions(self):
        """Toute ligne écrite a sa révision neuve : les tablettes reçoivent les changements."""
        nombre, distinctes, plus_petite, plus_grande, compteur = self.base["revisions"]
        self.assertEqual(nombre, distinctes)
        self.assertGreater(plus_petite, 0)
        self.assertEqual(plus_grande, compteur)

    def test_rejouable(self):
        self.assertEqual(self.rejouee, self.base)
