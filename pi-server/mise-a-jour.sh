#!/bin/bash
# Met le serveur TAD-CAM à jour avec la dernière image publiée.
# Usage : ./mise-a-jour.sh   (lancé aussi chaque nuit par tadcam-maj.timer)
set -euo pipefail
cd "$(dirname "$0")"
# Récupère aussi la dernière config Docker si le dossier vient de git clone
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git pull --ff-only --quiet || echo "git pull impossible (modifications locales?), on continue"
fi
docker compose pull --quiet
docker compose up -d --no-build
docker image prune -f >/dev/null
echo "TAD-CAM à jour : $(docker inspect -f '{{.Image}}' tadcam | cut -c8-19)"
