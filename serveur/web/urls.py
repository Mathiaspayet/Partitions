"""
Pages de l'application « web » (préfixes '' et 'aide/', architecture §8.1).

Noms réservés de §8.1, plus des noms propres au module : web:telecharger (le PDF d'un livret ou d'un
export annoté fabriqué par le worker), web:ajouter_a_une_setlist, web:acces_formation, web:mon_compte, web:plus, web:mode, web:apparence et web:manifeste (§8.2).
"""
from django.urls import path

from . import vues_socle
from .vues import acces, accueil, bibliotheque, divers, exports, formations, presentation, setlists

app_name = "web"

urlpatterns = [
    path("", accueil.accueil, name="accueil"),
    path("bibliotheque/", bibliotheque.bibliotheque, name="bibliotheque"),
    path("oeuvres/<uuid:uuid>/", bibliotheque.oeuvre, name="oeuvre"),
    path("oeuvres/<uuid:uuid>/pages-doubles/", bibliotheque.oeuvre_decoupe, name="oeuvre_decoupe"),
    path("oeuvres/<uuid:uuid>/setlist/", setlists.ajouter_a_une_setlist, name="ajouter_a_une_setlist"),
    path("oeuvres/<uuid:uuid>/livret/<uuid:utilisateur>/", exports.livret_oeuvre, name="livret_oeuvre"),
    path("parties/<uuid:uuid>/remplacer/", bibliotheque.partie_remplacer, name="partie_remplacer"),
    path("parties/<uuid:uuid>/exporter-annote/", exports.exporter_annote, name="exporter_annote"),
    path("exports/<int:pk>/", exports.telecharger, name="telecharger"),
    path("formations/", formations.ensembles, name="ensembles"),
    path("formations/<uuid:uuid>/", formations.ensemble, name="ensemble"),
    path("formations/<uuid:uuid>/acces/", acces.acces_formation, name="acces_formation"),
    path("setlists/", setlists.setlists, name="setlists"),
    path("setlists/<uuid:uuid>/", setlists.setlist, name="setlist"),
    path("setlists/<uuid:uuid>/livret/<uuid:utilisateur>/", exports.livret, name="livret"),
    path("setlists/<uuid:uuid>/feuille/", setlists.feuille_setlist, name="feuille_setlist"),
    path("il-me-manque/", divers.manquants, name="manquants"),
    path("mon-compte/", divers.mon_compte, name="mon_compte"),
    path("plus/", divers.plus, name="plus"),
    path("mode/", presentation.changer_mode, name="mode"),
    path("apparence/", presentation.changer_apparence, name="apparence"),
    path("manifeste.webmanifest", presentation.manifeste, name="manifeste"),
    path("reglages/", divers.reglages, name="reglages"),
    path("corbeille/", divers.page_corbeille, name="corbeille"),
    path("historique/", divers.historique, name="historique"),
    path("aide/", divers.aide, name="aide"),
    # Référence des composants de la charte graphique (socle) : avant aide/<sujet>/.
    path("aide/styles/", vues_socle.styles, name="styles"),
    path("aide/<slug:sujet>/", divers.aide_sujet, name="aide_sujet"),
]
