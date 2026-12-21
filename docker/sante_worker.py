"""
Sonde de santé du conteneur partitions-worker (architecture §11.2) : son signe de vie (fichier touché
toutes les 30 s par le worker) doit dater de moins de 180 s. Lancée par Docker : « python /app/sante_worker.py ».
"""
import os
import sys
import time

FICHIER = os.environ.get("PARTITIONS_FICHIER_SIGNE_DE_VIE", "/tmp/partitions-signe-de-vie")
AGE_MAX_SECONDES = 180

try:
    age = time.time() - os.path.getmtime(FICHIER)
except OSError:
    print("Pas encore de signe de vie du worker.", file=sys.stderr)
    sys.exit(1)
if age >= AGE_MAX_SECONDES:
    print(f"Dernier signe de vie du worker il y a {int(age)} s.", file=sys.stderr)
    sys.exit(1)
sys.exit(0)
