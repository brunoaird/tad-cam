#!/bin/bash
# Met le serveur TAD-CAM à jour avec la dernière image publiée.
# Usage : ./mise-a-jour.sh   (lancé aussi chaque nuit par tadcam-maj.timer)
set -euo pipefail
cd "$(dirname "$0")"
docker compose pull --quiet
docker compose up -d --no-build
docker image prune -f >/dev/null
echo "TAD-CAM à jour : $(docker inspect -f '{{.Image}}' tadcam | cut -c8-19)"
