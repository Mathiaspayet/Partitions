"""
Vues fournies par le socle :
- bientot : page provisoire « Bientôt disponible » des noms d'URL réservés (§8.1) pas encore écrits ;
- accueil_provisoire : tableau de bord minimal, remplacé par le module web ;
- styles : référence des composants de la charte graphique (/aide/styles/), pour tous les modules.
"""
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse

from bibliotheque.models import Ensemble, Oeuvre, Partie, Pupitre, Setlist
from synchro.models import Appareil


@login_required
def bientot(request, **parametres):
    """Page provisoire : le module qui possède cette adresse ne l'a pas encore écrite."""
    nom = request.resolver_match.view_name if request.resolver_match else ""
    return render(request, "web/bientot.html", {"nom_vue": nom, "parametres": parametres})


def _etapes_demarrage():
    """Carte « Pour bien démarrer » : chaque étape et si elle est faite."""
    return [
        {
            "titre": "Ajouter le second compte",
            "texte": "Chacun garde ses parties, ses annotations et ses réglages.",
            "fait": get_user_model().objects.count() >= 2,
            "adresse": reverse("comptes:comptes"),
        },
        {
            "titre": "Créer vos formations et vos pupitres",
            "texte": "Harmonie, big band, groupe : dites quel instrument vous y jouez.",
            "fait": Pupitre.objets_actifs.exists(),
            "adresse": reverse("web:ensembles"),
        },
        {
            "titre": "Importer vos premières partitions",
            "texte": "Déposez des PDF ou des photos : Partitions les range pour vous.",
            "fait": Oeuvre.objets_actifs.exists(),
            "adresse": reverse("importation:deposer"),
        },
        {
            "titre": "Relier une tablette",
            "texte": "Vos partitions vous suivent, même sans réseau, sur scène.",
            "fait": Appareil.objects.filter(actif=True).exists(),
            "adresse": reverse("synchro:ajouter_tablette"),
        },
    ]


@login_required
def accueil_provisoire(request):
    compteurs = {
        "oeuvres": Oeuvre.objets_actifs.count(),
        "parties": Partie.objets_actifs.filter(remplacee_par__isnull=True).count(),
        "ensembles": Ensemble.objets_actifs.count(),
        "setlists": Setlist.objets_actifs.count(),
    }
    etapes = _etapes_demarrage()
    return render(
        request,
        "web/accueil_provisoire.html",
        {
            "compteurs": compteurs,
            "etapes": etapes,
            "etapes_restantes": sum(1 for etape in etapes if not etape["fait"]),
            "dernieres_oeuvres": Oeuvre.objets_actifs.order_by("-id")[:5],
            "sujet_aide": "demarrer",
        },
    )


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
