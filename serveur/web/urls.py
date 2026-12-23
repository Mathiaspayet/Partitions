"""
Pages de l'application « web » (préfixes '' et 'aide/', architecture §8.1).

Noms réservés de §8.1, plus un nom propre au module : web:telecharger (le PDF d'un livret ou d'un
export annoté fabriqué par le worker).
"""
from django.urls import path

from . import vues_socle
from .vues import accueil, bibliotheque, divers, exports, formations, setlists

app_name = "web"

urlpatterns = [
    path("", accueil.accueil, name="accueil"),
    path("bibliotheque/", bibliotheque.bibliotheque, name="bibliotheque"),
    path("oeuvres/<uuid:uuid>/", bibliotheque.oeuvre, name="oeuvre"),
    path("oeuvres/<uuid:uuid>/pages-doubles/", bibliotheque.oeuvre_decoupe, name="oeuvre_decoupe"),
    path("oeuvres/<uuid:uuid>/livret/<uuid:utilisateur>/", exports.livret_oeuvre, name="livret_oeuvre"),
    path("parties/<uuid:uuid>/remplacer/", bibliotheque.partie_remplacer, name="partie_remplacer"),
    path("parties/<uuid:uuid>/exporter-annote/", exports.exporter_annote, name="exporter_annote"),
    path("exports/<int:pk>/", exports.telecharger, name="telecharger"),
    path("formations/", formations.ensembles, name="ensembles"),
    path("formations/<uuid:uuid>/", formations.ensemble, name="ensemble"),
    path("setlists/", setlists.setlists, name="setlists"),
    path("setlists/<uuid:uuid>/", setlists.setlist, name="setlist"),
    path("setlists/<uuid:uuid>/livret/<uuid:utilisateur>/", exports.livret, name="livret"),
    path("setlists/<uuid:uuid>/feuille/", setlists.feuille_setlist, name="feuille_setlist"),
    path("il-me-manque/", divers.manquants, name="manquants"),
    path("reglages/", divers.reglages, name="reglages"),
    path("corbeille/", divers.page_corbeille, name="corbeille"),
    path("historique/", divers.historique, name="historique"),
    path("aide/", divers.aide, name="aide"),
    # Référence des composants de la charte graphique (socle) : avant aide/<sujet>/.
    path("aide/styles/", vues_socle.styles, name="styles"),
    path("aide/<slug:sujet>/", divers.aide_sujet, name="aide_sujet"),
]
