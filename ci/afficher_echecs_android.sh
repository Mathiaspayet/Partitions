#!/bin/bash
# Affiche dans le journal de la CI les tests sur émulateur qui ont échoué (nom du test et début de la trace),
# pour comprendre un échec sans télécharger le rapport. Usage : ci/afficher_echecs_android.sh [dossier android]
DOSSIER="${1:-android}"
trouve=0
while IFS= read -r -d '' f; do
  if grep -q '<failure' "$f"; then
    trouve=1
    echo "=== $f"
    python3 - "$f" <<'PY'
import sys, xml.etree.ElementTree as ET
for cas in ET.parse(sys.argv[1]).iter("testcase"):
    for echec in cas.findall("failure") + cas.findall("error"):
        print(f"ÉCHEC : {cas.get('classname')}.{cas.get('name')}")
        print("\n".join((echec.text or echec.get("message") or "").splitlines()[:25]))
        print()
PY
  fi
done < <(find "$DOSSIER" -path '*androidTest-results*' -name '*.xml' -print0 2>/dev/null)
[ "$trouve" = 1 ] || echo "Aucun résultat d'échec trouvé (l'émulateur n'a peut-être pas démarré)."
