"""
Données des tests de bout en bout de la page de vérification d'un import, ajoutées aux données de
démonstration (lancé par serveur_essai.py, base jetable ; identifiants fixes dans import-donnees.json).

- « Défilé de printemps » (Jean Martin) avec une partie Clarinette en Sib 1 ;
- un import « à vérifier » de deux pages, rattaché à cette œuvre, dont la partie est proposée comme
  nouvelle version de la clarinette (comme le propose l'analyse pour un morceau déjà connu).
"""
import json
import os
import sys
import uuid
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "serveur"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.db import transaction  # noqa: E402

from bibliotheque import fichiers  # noqa: E402
from bibliotheque.management.commands.donnees_demo import pdf_de_partie  # noqa: E402
from bibliotheque.models import Fichier, Instrument, Oeuvre, Partie  # noqa: E402
from importation import services  # noqa: E402
from importation.models import Import  # noqa: E402
from importation.tests.test_services_outils import (  # noqa: E402
    analyse_ecrite,
    oeuvre_proposee,
    proposition,
    segment_propose,
)

DONNEES = json.loads((ICI / "import-donnees.json").read_text(encoding="utf-8"))
TITRE, COMPOSITEUR, LIBELLE = "Défilé de printemps", "Jean Martin", "Clarinette en Sib 1"


def main():
    contenu = pdf_de_partie(TITRE, COMPOSITEUR, LIBELLE, 2, "defile/clarinette")
    chemin = fichiers.ecrire_nouveau(fichiers.chemin_partie(TITRE, COMPOSITEUR, LIBELLE), contenu)
    absolu = fichiers.chemin_absolu(chemin)
    with transaction.atomic():
        oeuvre = Oeuvre(uuid=uuid.UUID(DONNEES["oeuvre"]), titre=TITRE, compositeur=COMPOSITEUR)
        oeuvre.save()
        fichier = Fichier.objects.create(
            sha256=fichiers.sha256_fichier(absolu), chemin=chemin, taille=absolu.stat().st_size,
            mtime=absolu.stat().st_mtime, nb_pages=2,
        )
        partie = Partie(
            uuid=uuid.UUID(DONNEES["partie"]), oeuvre=oeuvre, fichier=fichier, libelle=LIBELLE,
            instrument=Instrument.objets_actifs.get(nom="Clarinette"), transposition="sib", pupitre="1",
            pages=[{"rotation": 0}, {"rotation": 0}],
        )
        partie.save()

    autre_version = pdf_de_partie(TITRE, COMPOSITEUR, LIBELLE, 2, "defile/clarinette/2026")
    original = fichiers.ecrire_nouveau(fichiers.chemin_original("Defile 2026.pdf"), autre_version)
    proposee = proposition(
        oeuvres=[oeuvre_proposee("o1", titre=TITRE, compositeur=COMPOSITEUR, existante=DONNEES["oeuvre"])],
        segments=[segment_propose(0, 1, instrument="Clarinette", transposition="sib", pupitre="1",
                                  confiance=1.0, remplace=DONNEES["partie"])],
    )
    with transaction.atomic():
        Import.objects.create(
            uuid=uuid.UUID(DONNEES["import"]), source=Import.Source.WEB, nom_origine="Defile 2026.pdf",
            originaux=[{"chemin": original, "sha256": fichiers.sha256_fichier(fichiers.chemin_absolu(original)),
                        "taille": len(autre_version)}],
            chemin_pdf=original, nb_pages=2, etat=Import.Etat.A_VERIFIER,
            analyse=analyse_ecrite(2), proposition=services.verifier_proposition(proposee, 2),
        )


if __name__ == "__main__":
    main()
