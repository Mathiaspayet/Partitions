"""
Sonde de santé du conteneur partitions-app (architecture §11.2) : la page /sante/ doit répondre 200
(appli et base en marche). Lancée par Docker toutes les 60 s : « python /app/sante_app.py ».
"""
import sys
import urllib.request

ADRESSE = "http://127.0.0.1:8000/sante/"

# Sans mandataire (proxy) : la sonde parle au conteneur lui-même.
ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with ouvreur.open(ADRESSE, timeout=8) as reponse:
        sys.exit(0 if reponse.status == 200 else 1)
except Exception as erreur:  # noqa: BLE001 - toute erreur = pas en bonne santé
    print(f"Sonde de santé : {erreur}", file=sys.stderr)
    sys.exit(1)
