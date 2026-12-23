# TAD-CAM

Caméras ESP32-CAM au-dessus des cibles de tir à l'arc. Les spectateurs choisissent
une cible sur une page web servie par un Raspberry Pi pour voir les résultats en direct
(environ une image par seconde).

## Volets du projet

| Dossier | Volet |
|---|---|
| [`pi-server/`](pi-server/) | Serveur HTTP du Raspberry Pi (Docker) |

Les autres volets (firmware ESP32-CAM, support 3D, réseautique, électronique,
documentation) s'ajouteront dans leurs propres dossiers.

## Installer le serveur sur le Pi

```
git clone https://github.com/brunoaird/tad-cam.git
cd tad-cam/pi-server
./mise-a-jour.sh
```

L'image Docker est construite automatiquement par GitHub et publiée sur
`ghcr.io/brunoaird/tadcam-serveur`. Détails dans [pi-server/README.md](pi-server/README.md).
