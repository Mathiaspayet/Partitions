"""
Deux tablettes qui envoient en même temps (deux vrais processus, base SQLite sur disque) pendant
qu'une troisième tire sans arrêt (architecture §4.0.1, §6.2, §6.4) :

- chaque tablette crée des annotations et modifie la même setlist (même champ, même base) ;
- chaque lot est envoyé deux fois (coupure : la tablette n'a pas reçu la réponse) ;
- aucune erreur serveur, aucune annotation perdue ni en double, chaque renvoi reconnu, chaque conflit
  de setlist donne une copie « (version de …) », et le lecteur a tout reçu.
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
from django.test import TestCase

DOSSIER_SERVEUR = Path(settings.BASE_DIR)

PREPARATION = textwrap.dedent(
    """
    import json, os, uuid, django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from bibliotheque import setlists
    from bibliotheque.models import Fichier, Oeuvre, Partie
    from bibliotheque.tests.outils import creer_compte
    from synchro.models import Appareil
    camille = creer_compte("camille")
    appareils = {}
    for nom in ("Tablette de Camille", "Liseuse de Camille"):
        appareils[nom] = Appareil.objects.create(utilisateur=camille, nom=nom, jeton_empreinte=uuid.uuid4().hex * 2).pk
    oeuvre = Oeuvre(titre="Africa"); oeuvre.save()
    fichier = Fichier.objects.create(sha256="ab" * 32, chemin="Bibliothèque/Essai/a.pdf", taille=1, mtime=0.0, nb_pages=2)
    partie = Partie(oeuvre=oeuvre, fichier=fichier); partie.save()
    setlist = setlists.enregistrer_setlist({"titre": "Concert", "lieu": "Salle A"}, par=camille, via="web")
    print(json.dumps({"profil": str(camille.profil.uuid), "partie": str(partie.uuid), "setlist": str(setlist.uuid),
                      "base": setlist.revision, "appareils": appareils}))
    """
)

# Une tablette : « nombre » lots, chacun envoyé deux fois (le second simule une coupure).
TABLETTE = textwrap.dedent(
    """
    import json, os, sys, uuid, django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.contrib.auth import get_user_model
    from bibliotheque import echanges
    from synchro.models import Appareil
    contexte, nom, nombre = json.loads(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    camille = get_user_model().objects.get(username="camille")
    appareil = Appareil.objects.get(pk=contexte["appareils"][nom])
    bilan = {"statuts": {}, "renvois_differents": 0, "annotations": [], "conflits_setlist": 0}
    for numero in range(nombre):
        annotation = {
            "type": "annotation", "uuid": str(uuid.uuid4()), "id_changement": str(uuid.uuid4()),
            "supprime": False, "base_revision": None, "age_ms": 0,
            "donnees": {"utilisateur": contexte["profil"], "partie": contexte["partie"], "page": numero % 2,
                        "type": "trait", "donnees": {"points": [[0.1, 0.1, 1.0]], "auteur": nom}},
        }
        setlist = {
            "type": "setlist", "uuid": contexte["setlist"], "id_changement": str(uuid.uuid4()),
            "supprime": False, "base_revision": contexte["base"], "age_ms": numero % 7,
            "donnees": {"lieu": f"Salle {nom} {numero}"}, "base": {"lieu": "Salle A"},
        }
        lot = [annotation, setlist]
        premiere = echanges.appliquer_changements(lot, utilisateur=camille, appareil=appareil, via="tablette",
                                                  horloge_envoi=None)["resultats"]
        seconde = echanges.appliquer_changements(lot, utilisateur=camille, appareil=appareil, via="tablette",
                                                 horloge_envoi=None)["resultats"]
        for resultat in premiere + seconde:
            bilan["statuts"][resultat["statut"]] = bilan["statuts"].get(resultat["statut"], 0) + 1
            if resultat["statut"] == "refuse":
                bilan.setdefault("refus", []).append(resultat)
        # Renvoi de l'annotation : même réponse. Renvoi de la setlist : « applique » (étape 2), avec la
        # révision actuelle, qui a pu bouger si l'autre tablette l'a modifiée entre-temps.
        if (premiere[0]["statut"], premiere[0]["revision"]) != (seconde[0]["statut"], seconde[0]["revision"]):
            bilan["renvois_differents"] += 1
        if seconde[1]["statut"] != "applique":
            bilan["renvois_differents"] += 1
        bilan["annotations"].append(annotation["uuid"])
        if premiere[1]["statut"] == "conflit":
            bilan["conflits_setlist"] += 1
    print(json.dumps(bilan))
    """
)

# Le lecteur : tire page par page (limite 25) jusqu'à avoir vu toutes les annotations attendues.
LECTEUR = textwrap.dedent(
    """
    import json, os, sys, time, django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.contrib.auth import get_user_model
    from bibliotheque import echanges
    attendus = int(sys.argv[1])
    camille = get_user_model().objects.get(username="camille")
    curseur, vues, tirages, recul = 0, set(), 0, 0
    fin = time.monotonic() + 240
    while len(vues) < attendus and time.monotonic() < fin:
        page = echanges.tirer(curseur, 25, compte=camille)
        tirages += 1
        if page["revision"] < curseur:
            recul += 1
        for objet in page["objets"]:
            if objet["type"] == "annotation":
                vues.add(objet["uuid"])
        curseur = max(curseur, page["revision"])
        if not page["encore"]:
            time.sleep(0.005)
    print(json.dumps({"vues": sorted(vues), "tirages": tirages, "recul": recul}))
    """
)

VERIFICATION = textwrap.dedent(
    """
    import json, os, django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from bibliotheque.models import Annotation, Historique, Setlist
    print(json.dumps({
        "annotations": [str(u) for u in Annotation.objects.values_list("uuid", flat=True)],
        "copies": Setlist.objects.filter(titre__startswith="Concert (version de").count(),
        "conflits_traces": Historique.objects.filter(action="conflit").count(),
        "lieu": Setlist.objects.get(titre="Concert").lieu,
    }))
    """
)


class EnvoisConcurrentsTests(TestCase):
    NOMBRE = 100  # lots par tablette

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="partitions-echanges-"))
        self.addCleanup(shutil.rmtree, self.dossier, ignore_errors=True)
        self.environnement = {
            **os.environ,
            "PARTITIONS_DONNEES": str(self.dossier / "donnees"),
            "PARTITIONS_BIBLIOTHEQUE": str(self.dossier / "bibliotheque"),
            "PARTITIONS_SAUVEGARDES": str(self.dossier / "sauvegardes"),
            "DJANGO_SECRET_KEY": "cle-des-tests-d-echanges",
            "PYTHONPATH": str(DOSSIER_SERVEUR),
        }

    def _python(self, *arguments):
        return subprocess.Popen(
            [sys.executable, *arguments],
            cwd=DOSSIER_SERVEUR,
            env=self.environnement,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def _attendre(self, processus, delai=300):
        sortie, erreurs = processus.communicate(timeout=delai)
        self.assertEqual(processus.returncode, 0, erreurs)
        return json.loads(sortie.strip().splitlines()[-1])

    def test_deux_tablettes_en_meme_temps(self):
        migration = self._python("manage.py", "migrate", "--no-input", "-v", "0")
        _, erreurs = migration.communicate(timeout=180)
        self.assertEqual(migration.returncode, 0, erreurs)
        contexte = self._attendre(self._python("-c", PREPARATION))

        lecteur = self._python("-c", LECTEUR, str(2 * self.NOMBRE))
        tablettes = [
            self._python("-c", TABLETTE, json.dumps(contexte), nom, str(self.NOMBRE))
            for nom in ("Tablette de Camille", "Liseuse de Camille")
        ]
        bilans = [self._attendre(tablette) for tablette in tablettes]
        lecture = self._attendre(lecteur)
        serveur = self._attendre(self._python("-c", VERIFICATION))

        envoyees = set()
        for bilan in bilans:
            self.assertNotIn("refuse", bilan["statuts"], bilan.get("refus"))
            self.assertEqual(bilan["renvois_differents"], 0, "un renvoi a donné une autre réponse")
            envoyees.update(bilan["annotations"])
        self.assertEqual(len(envoyees), 2 * self.NOMBRE)

        # Aucune annotation perdue ni en double, et le lecteur les a toutes vues, sans reculer.
        self.assertEqual(sorted(serveur["annotations"]), sorted(envoyees))
        self.assertEqual(set(lecture["vues"]), envoyees)
        self.assertEqual(lecture["recul"], 0)

        # Chaque conflit sur le lieu est tracé et sa version perdante (celle de la tablette, ou celle
        # du serveur quand la tablette gagne) est devenue une copie ; jamais deux copies d'un renvoi.
        conflits = sum(bilan["conflits_setlist"] for bilan in bilans)
        self.assertGreater(serveur["conflits_traces"], 0)
        self.assertGreaterEqual(serveur["conflits_traces"], conflits)
        self.assertEqual(serveur["copies"], serveur["conflits_traces"])
        self.assertTrue(serveur["lieu"].startswith("Salle "))
