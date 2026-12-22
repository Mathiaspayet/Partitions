"""
Adresses de Partitions (architecture §8.1).

Chaque application déclare ses pages dans son propre urls.py, avec un espace de noms
(« web:accueil », « importation:verifier »...). Ce fichier ne fait que les brancher sous leur
préfixe :

    préfixe            application   fichier                     espace de noms
    ''                 web           web/urls.py                 web          (et 'aide/')
    comptes/           comptes       comptes/urls.py             comptes
    import/            importation   importation/urls.py         importation
    tablettes/         synchro       synchro/urls.py             synchro      (pages)
    api/v1/            synchro       synchro/urls_api.py         api          (API des tablettes)
    lecteur/           lecteur       lecteur/urls.py             lecteur      (et lecteur/api/)
    fichiers/          lecteur       lecteur/urls_fichiers.py    fichiers     (PDF et miniatures)
    mcp, oauth/,       connecteur    connecteur/urls.py          connecteur
    .well-known/
    etat/, sante/      exploitation  exploitation/urls.py        exploitation

Les applications qui ont plusieurs préfixes portant des noms réservés (web, connecteur,
exploitation) sont branchées à la racine : leurs routes écrivent elles-mêmes leur préfixe.
Un test (web/tests/test_adresses.py) vérifie que chaque nom réservé du §8.1 existe et commence
par le bon préfixe.
"""
from django.urls import include, path

urlpatterns = [
    path("comptes/", include("comptes.urls")),
    path("import/", include("importation.urls")),
    path("tablettes/", include("synchro.urls")),
    path("api/v1/", include("synchro.urls_api")),
    path("lecteur/", include("lecteur.urls")),
    path("fichiers/", include("lecteur.urls_fichiers")),
    # Racine : connecteur (mcp, oauth/, .well-known/), exploitation (etat/, sante/), puis web.
    path("", include("connecteur.urls")),
    path("", include("exploitation.urls")),
    path("", include("web.urls")),
]
