"""
Données des tests de bout en bout de la page d'une formation, ajoutées aux données de démonstration (lancé par
serveur_essai.py, base jetable).

Une formation longue comme une vraie harmonie : « Orchestre d'essai », 40 morceaux (« Étude n° 01 » à
« Étude n° 40 ») de deux parties chacun. Avec les 4 morceaux du big band de démonstration, on ne verrait ni la page
qui saute, ni deux touchers plus rapides que le NAS. L'étude n° 01 est aussi au répertoire du « Quintette d'essai »,
pour la fiche d'un morceau joué par deux formations. Toutes les parties montrent le même PDF.
"""
import os
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "serveur"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.db import transaction  # noqa: E402

from bibliotheque import fichiers  # noqa: E402
from bibliotheque.management.commands.donnees_demo import pdf_de_partie  # noqa: E402
from bibliotheque.models import Ensemble, Fichier, Instrument, Oeuvre, Partie, Repertoire  # noqa: E402

NB_MORCEAUX = 40


def main():
    camille = get_user_model().objects.get(username="camille")
    contenu = pdf_de_partie("Étude", "Anonyme", "Saxophone alto", 1, "etude/saxophone")
    chemin = fichiers.ecrire_nouveau(fichiers.chemin_partie("Étude", "Anonyme", "Saxophone alto"), contenu)
    absolu = fichiers.chemin_absolu(chemin)
    fichier = Fichier.objects.create(
        sha256=fichiers.sha256_fichier(absolu), chemin=chemin, taille=len(contenu), mtime=absolu.stat().st_mtime, nb_pages=1,
    )
    alto, trompette = (Instrument.objets_actifs.get(nom=nom) for nom in ("Saxophone alto", "Trompette"))
    with transaction.atomic():
        orchestre = Ensemble(nom="Orchestre d'essai", type="orchestre", cree_par=camille)
        quintette = Ensemble(nom="Quintette d'essai", type="autre", cree_par=camille)
        orchestre.save()
        quintette.save()
        for numero in range(1, NB_MORCEAUX + 1):
            oeuvre = Oeuvre(titre=f"Étude n° {numero:02d}", compositeur="Anonyme", cree_par=camille)
            oeuvre.save()
            for ordre, instrument in enumerate((alto, trompette)):
                Partie(
                    oeuvre=oeuvre, fichier=fichier, instrument=instrument, transposition=instrument.transposition_defaut,
                    ordre=ordre, pages=[{"rotation": 0}], cree_par=camille,
                ).save()
            for formation in (orchestre, quintette) if numero == 1 else (orchestre,):
                Repertoire(ensemble=formation, oeuvre=oeuvre, statut=Repertoire.Statut.ACTUEL, cree_par=camille).save()


if __name__ == "__main__":
    main()
