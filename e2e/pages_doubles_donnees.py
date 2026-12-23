"""
Données des tests de bout en bout des pages doubles (deux pages côte à côte sur une feuille A3), ajoutées aux
données de démonstration (lancé par serveur_essai.py, base jetable ; identifiants fixes dans
pages-doubles-donnees.json).

- « Kiosque à musique » (Jean Martin), rangée avant que l'appli sache couper : une flûte de deux feuilles doubles
  avec une annotation de Camille sur la page 4, et un hautbois dont la feuille n'a pas été reconnue double ;
- un import « à vérifier » du même morceau : un basson de deux feuilles, la première avec sa page 1 à droite.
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

from django.contrib.auth import get_user_model  # noqa: E402

from bibliotheque import fichiers, parties  # noqa: E402
from bibliotheque.models import Annotation, Fichier, Instrument, Oeuvre, Partie  # noqa: E402
from importation import services  # noqa: E402
from importation.models import Import  # noqa: E402
from importation.tests.outils_pages_doubles import pdf_feuilles  # noqa: E402
from importation.tests.test_services_outils import (  # noqa: E402
    analyse_ecrite,
    oeuvre_proposee,
    proposition,
    segment_propose,
)

DONNEES = json.loads((ICI / "pages-doubles-donnees.json").read_text(encoding="utf-8"))
TITRE, COMPOSITEUR = "Kiosque à musique", "Jean Martin"


def importer(nom, feuilles, doubles, etat, **champs):
    """Un import dont l'analyse est écrite à la main (pas de Tesseract dans les tests de l'interface)."""
    contenu = pdf_feuilles(feuilles)
    original = fichiers.ecrire_nouveau(fichiers.chemin_original(f"{nom}.pdf"), contenu)
    segment = segment_propose(0, len(feuilles) - 1, instrument=nom, transposition="", cle="", pupitre="", confiance=1.0)
    proposee = proposition(
        oeuvres=[oeuvre_proposee("o1", titre=TITRE, compositeur=COMPOSITEUR, existante=DONNEES["oeuvre"])], segments=[segment]
    )
    return Import.objects.create(
        source=Import.Source.WEB, nom_origine=f"{nom}.pdf", chemin_pdf=original, nb_pages=len(feuilles), etat=etat,
        originaux=[{"chemin": original, "sha256": fichiers.sha256_fichier(fichiers.chemin_absolu(original)), "taille": len(contenu)}],
        analyse=analyse_ecrite(len(feuilles), {index: {"page_double": True} for index in doubles}),
        proposition=services.verifier_proposition(proposee, len(feuilles)), **champs,
    )  # fmt: skip


def ranger(oeuvre, nom, feuilles, doubles, identifiant):
    """Une partie rangée feuille entière, avec son import."""
    imp = importer(nom, feuilles, doubles, Import.Etat.VALIDE, parties=[identifiant])
    contenu = fichiers.chemin_absolu(imp.chemin_pdf).read_bytes()
    chemin = fichiers.ecrire_nouveau(fichiers.chemin_partie(TITRE, COMPOSITEUR, nom), contenu)
    absolu = fichiers.chemin_absolu(chemin)
    partie = Partie(
        uuid=uuid.UUID(identifiant), oeuvre=oeuvre, instrument=Instrument.objets_actifs.get(nom=nom),
        pages=[parties.page_vierge() for _ in feuilles],
        fichier=Fichier.objects.create(
            sha256=fichiers.sha256_fichier(absolu), chemin=chemin, taille=absolu.stat().st_size,
            mtime=absolu.stat().st_mtime, nb_pages=len(feuilles), import_origine=imp,
        ),
    )  # fmt: skip
    partie.save()
    return partie


def main():
    oeuvre = Oeuvre(uuid=uuid.UUID(DONNEES["oeuvre"]), titre=TITRE, compositeur=COMPOSITEUR)
    oeuvre.save()
    flute = ranger(oeuvre, "Flûte", [(1, 2), (3, 4)], [0, 1], DONNEES["flute"])
    ranger(oeuvre, "Hautbois", [(1, 2)], [], DONNEES["hautbois"])
    entoure = [[0.62 + 0.04 * x, 0.3 + 0.03 * y, 0.7] for x, y in ((0, 0), (1, -1), (2, 0), (1, 1), (0, 0))]
    Annotation(
        utilisateur=get_user_model().objects.get(username="camille"), partie=flute, page=1, type="trait",
        donnees={"points": entoure, "couleur": "#c0392b", "epaisseur": 0.003, "opacite": 1.0},
    ).save()  # fmt: skip
    importer("Basson", [(None, 1), (2, 3)], [1], Import.Etat.A_VERIFIER, uuid=uuid.UUID(DONNEES["import"]))


if __name__ == "__main__":
    main()
