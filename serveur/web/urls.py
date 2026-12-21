"""
Pages de l'application « web » (préfixes '' et 'aide/', architecture §8.1).

Les noms réservés sont tous déclarés ici dès le socle, pour que reverse() marche partout ;
ceux qui ne sont pas encore écrits mènent à la page provisoire « Bientôt disponible »
(vues_socle.bientot). Le module web remplace chaque vue provisoire par la sienne.
"""
from django.urls import path

from . import vues_socle

app_name = "web"

urlpatterns = [
    path("", vues_socle.accueil_provisoire, name="accueil"),
    path("bibliotheque/", vues_socle.bientot, name="bibliotheque"),
    path("oeuvres/<uuid:uuid>/", vues_socle.bientot, name="oeuvre"),
    path("oeuvres/<uuid:uuid>/livret/<uuid:utilisateur>/", vues_socle.bientot, name="livret_oeuvre"),
    path("parties/<uuid:uuid>/remplacer/", vues_socle.bientot, name="partie_remplacer"),
    path("parties/<uuid:uuid>/exporter-annote/", vues_socle.bientot, name="exporter_annote"),
    path("formations/", vues_socle.bientot, name="ensembles"),
    path("formations/<uuid:uuid>/", vues_socle.bientot, name="ensemble"),
    path("setlists/", vues_socle.bientot, name="setlists"),
    path("setlists/<uuid:uuid>/", vues_socle.bientot, name="setlist"),
    path("setlists/<uuid:uuid>/livret/<uuid:utilisateur>/", vues_socle.bientot, name="livret"),
    path("setlists/<uuid:uuid>/feuille/", vues_socle.bientot, name="feuille_setlist"),
    path("il-me-manque/", vues_socle.bientot, name="manquants"),
    path("reglages/", vues_socle.bientot, name="reglages"),
    path("corbeille/", vues_socle.bientot, name="corbeille"),
    path("historique/", vues_socle.bientot, name="historique"),
    path("aide/", vues_socle.bientot, name="aide"),
    # Référence des composants de la charte graphique (socle) : avant aide/<sujet>/.
    path("aide/styles/", vues_socle.styles, name="styles"),
    path("aide/<slug:sujet>/", vues_socle.bientot, name="aide_sujet"),
]
