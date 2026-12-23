#!/bin/bash
# Met le serveur TAD-CAM à jour avec la dernière image publiée.
# Usage : ./mise-a-jour.sh   (lancé aussi chaque nuit par tadcam-maj.timer)
set -euo pipefail
cd "$(dirname "$0")"
# Récupère aussi la dernière config Docker si le dossier vient de git clone
if [ -d ../.git ] || [ -d .git ]; then
  if ! git pull --ff-only --quiet; then
    echo "ATTENTION : git pull a échoué (modifications locales, pas d'Internet ou"
    echo "dossier appartenant à un autre utilisateur). Code non mis à jour, on continue." >&2
  fi
else
  echo "Dossier hors git : seule l'image Docker est mise à jour."
fi
docker compose pull --quiet
docker compose up -d --no-build
docker image prune -f >/dev/null
echo "TAD-CAM à jour : $(docker inspect -f '{{.Image}}' tadcam | cut -c8-19)"
