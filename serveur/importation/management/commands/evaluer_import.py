"""
python manage.py evaluer_import <dossier> <verite>

Mesure la reconnaissance sur vos propres PDF (architecture §13) : pour chaque PDF du dossier qui a
une vérité « <verite>/<nom>.json » (format du jeu d'essai), analyse, découpe et affiche le score
(parties justes / parties attendues). Rien n'est importé ni écrit.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from importation import recette


class Command(BaseCommand):
    help = "Affiche le score de la reconnaissance pour chaque PDF d'un dossier qui a sa vérité."

    def add_arguments(self, parser):
        parser.add_argument("dossier", help="Dossier des PDF à mesurer.")
        parser.add_argument("verite", help="Dossier des vérités (<nom>.json).")
        parser.add_argument("--detail", action="store_true", help="Affiche aussi chaque partie manquée.")

    def handle(self, *args, dossier, verite, detail=False, **options):
        dossier, verite = Path(dossier), Path(verite)
        if not dossier.is_dir():
            raise CommandError(f"Le dossier {dossier} n'existe pas.")
        if not verite.is_dir():
            raise CommandError(f"Le dossier de vérités {verite} n'existe pas.")
        attendues = justes = 0
        bilans = []
        for pdf in sorted(dossier.glob("*.pdf")):
            chemin_verite = verite / f"{pdf.stem}.json"
            if not chemin_verite.exists():
                self.stdout.write(f"{pdf.name} : pas de vérité, ignoré.")
                continue
            resultat = recette.evaluer_fichier(pdf, chemin_verite)
            bilan = resultat["bilan"]
            bilans.append(bilan)
            attendues += bilan["attendues"]
            justes += bilan["justes"]
            pourcentage = 100 * bilan["justes"] / bilan["attendues"] if bilan["attendues"] else 100.0
            self.stdout.write(
                f"{pdf.name} : {bilan['justes']}/{bilan['attendues']} parties justes ({pourcentage:.0f} %), "
                f"{bilan['nb_oeuvres']} œuvre(s), {resultat['nb_pages']} pages analysées en {resultat['duree_s']:.1f} s"
            )
            if detail:
                for erreur in bilan["erreurs"]:
                    self.stdout.write(f"    manquée : {erreur}")
        if not bilans:
            self.stdout.write("Aucun PDF avec sa vérité dans ce dossier.")
            return
        retenus, bons = recette.calibration(bilans)
        self.stdout.write(
            f"Total : {justes}/{attendues} parties justes ({100 * justes / max(1, attendues):.1f} %). "
            f"Segments de confiance ≥ {recette.SEUIL_CONFIANCE} : {bons}/{retenus} justes."
        )
