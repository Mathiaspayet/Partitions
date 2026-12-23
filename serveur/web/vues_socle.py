"""
Vues fournies par le socle :
- bientot : page provisoire « Bientôt disponible » des noms d'URL réservés (§8.1) pas encore écrits ;
- styles : référence des composants de la charte graphique (/aide/styles/), pour tous les modules.
"""
import re
from pathlib import Path

from django.contrib.auth.decorators import login_required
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


@login_required
def styles(request):
    """Référence des composants : chaque nouvelle page du site les réutilise tels quels."""
    exemple = {
        "titre": "Le Beau Danube bleu",
        "compositeur": "Johann Strauss II",
    }
    return render(
        request,
        "web/styles.html",
        {"sujet_aide": "demarrer", "icones": _noms_icones(), "exemple": exemple},
    )
