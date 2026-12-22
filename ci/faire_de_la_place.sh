#!/bin/bash
# Libère du disque sur la machine jetable de GitHub Actions avant de démarrer un émulateur Android.
# L'émulateur (API 34) refuse de démarrer sous 7,2 Go libres, une fois installé avec son image système (6 Go
# environ). Une construction Gradle en laisse un peu moins, et l'action attend alors 10 minutes un émulateur
# déjà mort : « Timeout waiting for emulator to boot ». On retire donc des outils livrés avec la machine et
# que ce projet n'utilise jamais. Usage, dans ci.yml seulement : ci/faire_de_la_place.sh
set -euo pipefail

# Ailleurs que sur une machine jetable, ce script effacerait des outils installés pour de bon.
if [ "${GITHUB_ACTIONS:-}" != "true" ]; then
  echo "Ce script efface des outils de la machine : il ne se lance que dans GitHub Actions." >&2
  exit 1
fi

MINIMUM_GO=15
libre() { df --output=avail -BG / | tail -n 1 | tr -dc '0-9'; }

avant="$(libre)"
sudo rm -rf /usr/share/dotnet /usr/share/swift /usr/local/.ghcup /opt/hostedtoolcache/CodeQL
apres="$(libre)"
echo "Place libre sur le disque : $avant Go avant, $apres Go après."
if [ "$apres" -lt "$MINIMUM_GO" ]; then
  echo "::error::Il ne reste que $apres Go sur la machine de GitHub, il en faut $MINIMUM_GO pour l'émulateur. Les outils à retirer ont dû changer de place : complétez la liste de ci/faire_de_la_place.sh."
  exit 1
fi
