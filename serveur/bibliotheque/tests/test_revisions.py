"""
Révisions (§4.0.1) : attribuées dans la transaction de l'écriture, jamais nulles, jamais réutilisées,
et une tablette qui tire « tout ce qui a une révision > N » ne rate jamais rien, même quand deux
processus écrivent en même temps (essai réel avec deux processus et une base SQLite sur disque).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.db import transaction
from django.test import TestCase

from bibliotheque import revisions
from bibliotheque.models import Compteur, Oeuvre

from .outils import creer_oeuvre

DOSSIER_SERVEUR = Path(settings.BASE_DIR)


class RevisionsTests(TestCase):
    def test_hors_transaction_refuse(self):
        # Un TestCase tourne entier dans une transaction : on simule une connexion hors transaction.
        hors_transaction = mock.Mock(in_atomic_block=False)
        with mock.patch.object(revisions.transaction, "get_connection", return_value=hors_transaction):
            with self.assertRaises(RuntimeError):
                revisions.prochaine()

    def test_strictement_croissantes(self):
        with transaction.atomic():
            valeurs = [revisions.prochaine() for _ in range(5)]
        self.assertEqual(valeurs, sorted(set(valeurs)))
        self.assertEqual(revisions.valeur_actuelle(), valeurs[-1])

    def test_transaction_annulee_ne_laisse_rien(self):
        avant = revisions.valeur_actuelle()
        try:
            with transaction.atomic():
                creer_oeuvre("Annulée")
                raise ValueError("annulation")
        except ValueError:
            pass
        self.assertFalse(Oeuvre.objects.filter(titre="Annulée").exists())
        self.assertEqual(revisions.valeur_actuelle(), avant)

    def test_compteur_absent_recree_au_dessus_des_revisions(self):
        oeuvre = creer_oeuvre("Avant")
        Compteur.objects.all().delete()
        nouvelle = creer_oeuvre("Après")
        self.assertGreater(nouvelle.revision, oeuvre.revision)

    def test_enregistrer_tous(self):
        objets = revisions.enregistrer_tous([Oeuvre(titre=f"Lot {numero}") for numero in range(3)])
        valeurs = [objet.revision for objet in objets]
        self.assertEqual(len(set(valeurs)), 3)
        self.assertTrue(all(valeur > 0 for valeur in valeurs))


# Script lancé dans un processus séparé : écrit « nombre » objets, un save() par objet.
ECRIVAIN = textwrap.dedent(
    """
    import os, sys
    import django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from bibliotheque.models import Ensemble, Oeuvre
    nom, nombre = sys.argv[1], int(sys.argv[2])
    for numero in range(nombre):
        if nom == "b" and numero % 2:
            Ensemble(nom=f"{nom} {numero}").save()
        else:
            Oeuvre(titre=f"{nom} {numero}").save()
    """
)

# Script « tablette » : tire sans arrêt ce qui a une révision > N, comme GET /api/v1/synchro.
LECTEUR = textwrap.dedent(
    """
    import json, os, sys, time
    import django
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()
    from django.db import connection
    attendus = int(sys.argv[1])
    vu, recus, retards, tirages = 0, {}, 0, 0
    fin = time.monotonic() + 120
    while len(recus) < attendus and time.monotonic() < fin:
        with connection.cursor() as curseur:
            curseur.execute(
                "SELECT uuid, revision FROM bibliotheque_oeuvre WHERE revision > %s AND titre NOT LIKE 'init%%' "
                "UNION ALL SELECT uuid, revision FROM bibliotheque_ensemble WHERE revision > %s",
                [vu, vu],
            )
            lignes = curseur.fetchall()
        tirages += 1
        for identifiant, revision in lignes:
            if identifiant in recus:
                retards += 1
            recus[identifiant] = revision
        if lignes:
            vu = max(revision for _, revision in lignes)
        time.sleep(0.002)
    print(json.dumps({"recus": len(recus), "retards": retards, "tirages": tirages, "vu": vu}))
    """
)


class DeuxProcessusTests(TestCase):
    """Deux écrivains en parallèle et un lecteur qui tire par révision : il doit tout recevoir."""

    NOMBRE = 1000  # par écrivain (architecture §4.0.1)

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="partitions-revisions-"))
        self.addCleanup(shutil.rmtree, self.dossier, ignore_errors=True)
        self.environnement = {
            **os.environ,
            "PARTITIONS_DONNEES": str(self.dossier / "donnees"),
            "PARTITIONS_BIBLIOTHEQUE": str(self.dossier / "bibliotheque"),
            "PARTITIONS_SAUVEGARDES": str(self.dossier / "sauvegardes"),
            "DJANGO_SECRET_KEY": "cle-des-tests-de-revisions",
            "PYTHONPATH": str(DOSSIER_SERVEUR),
        }

    def _python(self, *arguments, **options):
        return subprocess.Popen(
            [sys.executable, *arguments],
            cwd=DOSSIER_SERVEUR,
            env=self.environnement,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            **options,
        )

    def test_aucune_ecriture_manquee(self):
        migration = self._python("manage.py", "migrate", "--no-input", "-v", "0")
        _, erreurs = migration.communicate(timeout=180)
        self.assertEqual(migration.returncode, 0, erreurs)

        lecteur = self._python("-c", LECTEUR, str(2 * self.NOMBRE))
        ecrivains = [self._python("-c", ECRIVAIN, nom, str(self.NOMBRE)) for nom in ("a", "b")]
        for ecrivain in ecrivains:
            _, erreurs = ecrivain.communicate(timeout=180)
            self.assertEqual(ecrivain.returncode, 0, erreurs)
        sortie, erreurs = lecteur.communicate(timeout=180)
        self.assertEqual(lecteur.returncode, 0, erreurs)
        bilan = json.loads(sortie)

        # Le lecteur a reçu chaque objet, jamais deux fois (aucune révision donnée « en retard »).
        self.assertEqual(bilan["recus"], 2 * self.NOMBRE, bilan)
        self.assertEqual(bilan["retards"], 0, bilan)
        self.assertGreater(bilan["tirages"], 1)

        # Dans la base : révisions toutes différentes, aucune à 0, compteur = la plus haute.
        verification = self._python(
            "-c",
            textwrap.dedent(
                """
                import json, os, django
                os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
                django.setup()
                from bibliotheque.models import Compteur, Instrument, MODELES_SYNCHRONISABLES
                valeurs = []
                for modele in MODELES_SYNCHRONISABLES:
                    valeurs += list(modele.objects.values_list("revision", flat=True))
                migrations = max(Instrument.objects.values_list("revision", flat=True))
                print(json.dumps(
                    {"valeurs": valeurs, "compteur": Compteur.objects.get(pk=1).valeur, "migrations": migrations}
                ))
                """
            ),
        )
        sortie, erreurs = verification.communicate(timeout=120)
        self.assertEqual(verification.returncode, 0, erreurs)
        resultat = json.loads(sortie)
        valeurs = resultat["valeurs"]
        self.assertEqual(len(valeurs), len(set(valeurs)))
        self.assertNotIn(0, valeurs)
        self.assertEqual(resultat["compteur"], max(valeurs))
        # Rien n'a été perdu : après la dernière révision des migrations (qui réécrivent des instruments, donc
        # laissent des trous), chaque révision a servi exactement une fois.
        debut = resultat["migrations"]
        self.assertEqual(sorted(v for v in valeurs if v > debut), list(range(debut + 1, max(valeurs) + 1)))
        self.assertGreaterEqual(max(valeurs) - debut, 2 * self.NOMBRE)
