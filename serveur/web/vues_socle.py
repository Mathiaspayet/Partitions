"""
Vues fournies par le socle :
- bientot : page provisoire « Bientôt disponible » des noms d'URL réservés (§8.1) pas encore écrits ;
- styles : référence des composants de la charte graphique (/aide/styles/), pour tous les modules.
"""
import re
from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.shortcuts import render


@login_required
def bientot(request, **parametres):
    """Page provisoire : le module qui possède cette adresse ne l'a pas encore écrite."""
    nom = request.resolver_match.view_name if request.resolver_match else ""
    return render(request, "web/bientot.html", {"nom_vue": nom, "parametres": parametres})


def _noms_icones():
    """Les noms des icônes du sprite (web/icones.html), pour la page de référence."""
    chemin = Path(__file__).resolve().parent / "templates" / "web" / "icones.html"
    return re.findall(r'<symbol id="i-([a-z_]+)"', chemin.read_text(encoding="utf-8"))


def _couleurs():
    """Les couleurs de la charte et leur rôle, lus dans la feuille de style : la page de référence ne peut pas mentir."""
    css = Path(finders.find("web/partitions.css")).read_text(encoding="utf-8")
    jour = css[css.index("\n:root {") : css.index("\n}", css.index("\n:root {"))]
    return re.findall(r"^  --([a-z0-9-]+): (?:#[0-9a-f]{6}|rgba\([^)]*\)); +/\* (.+?) \*/$", jour, re.M)


@login_required
def styles(request):
    """Référence des composants : chaque nouvelle page du site les réutilise tels quels."""
    exemple = {
        "titre": "Le Beau Danube bleu",
        "compositeur": "Johann Strauss II",
    }
    formations = [
        {"sigle": "HM", "nom": "Harmonie municipale", "couleur": "#1F4E79"},
        {"sigle": "BB", "nom": "Big band du jeudi", "couleur": "#00897B"},
        {"sigle": "QS", "nom": "Quatuor de saxophones", "couleur": "#C62828"},
        {"sigle": "TJ", "nom": "Trio jazz", "couleur": "#F9A825"},
    ]
    return render(
        request,
        "web/styles.html",
        {"sujet_aide": "demarrer", "icones": _noms_icones(), "couleurs": _couleurs(), "exemple": exemple, "formations": formations},
    )
