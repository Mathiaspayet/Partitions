"""
Informations disponibles dans toutes les pages (processeur de contexte « web.contexte.partitions »).

- rubrique : l'entrée du menu à mettre en valeur (accueil, bibliotheque, import, formations, setlists,
  tablettes, reglages, compte, plus, aide) ;
- sujet_aide : le sujet d'aide du bouton « ? » (une vue peut le fixer elle-même dans son contexte) ;
- version, version_date : la version installée, sa date et son heure ; profil : le Profil de la personne connectée ;
- apparence : les couleurs choisies sur cet appareil (web.apparence), leurs trois choix, et nuit : quand la feuille
  de nuit s'applique ;
- est_administrateur : le rôle ; mode_jeu : la présentation courte (web.mode, jamais un droit) ;
- nb_a_verifier : imports que cette personne a à vérifier (pastille d'Import, point sur « Plus »).
"""
from datetime import datetime

from django.conf import settings

from . import apparence

# (espace de noms, nom de vue ou None pour « tous ») -> rubrique du menu
RUBRIQUES = {
    ("web", "accueil"): "accueil",
    ("web", "ensembles"): "formations",
    ("web", "ensemble"): "formations",
    ("web", "acces_formation"): "formations",
    ("web", "setlists"): "setlists",
    ("web", "setlist"): "setlists",
    ("web", "livret"): "setlists",
    ("web", "feuille_setlist"): "setlists",
    ("web", "mon_compte"): "compte",
    ("web", "plus"): "plus",
    ("web", "reglages"): "reglages",
    ("web", "corbeille"): "reglages",
    ("web", "historique"): "reglages",
    ("web", "aide"): "aide",
    ("web", "aide_sujet"): "aide",
    ("web", "styles"): "aide",
    ("web", None): "bibliotheque",
    ("importation", None): "import",
    ("synchro", None): "tablettes",
    ("lecteur", None): "bibliotheque",
    ("comptes", None): "reglages",
    ("connecteur", None): "reglages",
    ("exploitation", None): "reglages",
}

# Sujets d'aide (aide/*.md, §8.2) choisis d'après la page ouverte.
SUJETS_AIDE = {
    ("importation", "verifier"): "verifier",
    ("importation", None): "importer",
    ("web", "ensembles"): "formations",
    ("web", "ensemble"): "formations",
    ("web", "acces_formation"): "formations",
    ("web", "setlists"): "setlists",
    ("web", "setlist"): "setlists",
    ("web", "livret"): "ipad",
    ("web", "feuille_setlist"): "setlists",
    ("synchro", None): "tablettes",
    ("lecteur", None): "ipad",
    ("exploitation", "sauvegardes"): "sauvegardes",
    ("exploitation", None): "probleme",
}


def _chercher(table, espace, nom):
    return table.get((espace, nom), table.get((espace, None)))


def date_version():
    """La date et l'heure de la version installée, ou None (développement, valeur illisible)."""
    try:
        return datetime.fromisoformat(settings.BUILD_DATE)
    except ValueError:
        return None


def partitions(request):
    correspondance = getattr(request, "resolver_match", None)
    espace = correspondance.namespace if correspondance else ""
    nom = correspondance.url_name if correspondance else ""
    choisie = apparence.retenue(request)
    contexte = {
        "apparence": choisie,
        "choix_apparence": apparence.CHOIX,
        "nuit": apparence.MEDIA_NUIT[choisie],
        "version": settings.BUILD_VERSION[:7] if len(settings.BUILD_VERSION) == 40 else settings.BUILD_VERSION,
        "version_date": date_version(),
        "rubrique": _chercher(RUBRIQUES, espace, nom) or "",
        "sujet_aide": _chercher(SUJETS_AIDE, espace, nom) or "",
    }
    utilisateur = getattr(request, "user", None)
    if utilisateur is not None and utilisateur.is_authenticated:
        from bibliotheque import droits  # ici : ce module est chargé avant les modèles
        from bibliotheque.models import Profil
        from importation.models import Import

        from . import mode

        regard = droits.Regard(utilisateur)
        contexte["profil"] = Profil.objects.filter(utilisateur=utilisateur).first()
        contexte["est_administrateur"] = regard.administrateur
        contexte["mode_jeu"] = mode.est_en_mode_jeu(request, administrateur=regard.administrateur)
        contexte["nb_a_verifier"] = droits.imports_a_traiter(regard).filter(etat=Import.Etat.A_VERIFIER).count()
    return contexte
