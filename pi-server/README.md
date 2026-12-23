# TAD-CAM : serveur web du Raspberry Pi

Le Pi détecte les caméras ESP32-CAM sur le réseau caméras, va chercher environ
une image par seconde sur chacune et affiche une page web aux spectateurs.
Le site et les images vivent dans un disque RAM (tmpfs) : rien n'use la carte SD.

```
 Spectateurs (Wi-Fi public)          Réseau caméras
        │                                  │
   eth0 │  page web + images        wlan0 ou eth0.20
        └────────► Raspberry Pi ◄──────────┘
                   (relaie les images,     ESP32-CAM : GET /info, GET /capture
                    jamais les requêtes)
```

Les spectateurs ne parlent qu'au Pi. Le Pi ne fait que servir des copies
d'images ; il n'existe aucun chemin pour qu'un spectateur envoie une requête à
une caméra.

## Contenu

| Fichier | Rôle |
|---|---|
| `tadcam_server.py` | Le serveur (Python 3 + aiohttp) |
| `static/` | La page des spectateurs (HTML, CSS, JS) |
| `tadcam.ini` | Configuration modèle |
| `systemd/tadcam.service` | Démarrage automatique |
| `install.sh` | Installation directe (sans Docker) |
| `Dockerfile`, `docker-compose.yml` | Installation avec Docker (recommandée) |
| `mise-a-jour.sh`, `systemd/tadcam-maj.*` | Mise à jour de l'image (à la main ou chaque nuit) |
| `.github/workflows/serveur-docker.yml` (racine du dépôt) | Construction automatique de l'image par GitHub |
| `outils/fausse_camera.py` | Fausse caméra pour tester sans ESP32 |

## Installation avec Docker (recommandée)

1. Raspberry Pi OS Lite 64 bits (Bookworm), avec les deux réseaux déjà
   configurés sur le Pi (eth0 = 192.168.10.2, eth0.20 = 192.168.20.2 ; voir le volet réseautique).
2. Installer Docker : `curl -fsSL https://get.docker.com | sudo sh`
   puis `sudo usermod -aG docker $USER` et se reconnecter.
   Installer Git aussi (absent de Raspberry Pi OS Lite) : `sudo apt install -y git`.
3. Sur le Pi : `git clone https://github.com/brunoaird/tad-cam.git` (dans `/home/pi`), puis dans `tad-cam/pi-server` :
   `./mise-a-jour.sh` (télécharge l'image publiée et démarre le serveur).
4. Logs : `docker compose logs -f`. Après une modification de `tadcam.ini` :
   `docker compose restart`.

### Mises à jour

L'image est construite automatiquement par GitHub à chaque changement du code
et publiée sur `ghcr.io`. Sur le Pi :

- À la main : `./mise-a-jour.sh` (pratique juste avant une compétition).
- Automatique chaque nuit à 4 h :
  ```
  sudo cp systemd/tadcam-maj.service systemd/tadcam-maj.timer /etc/systemd/system/
  sudo systemctl enable --now tadcam-maj.timer
  ```
  Le service tourne en tant qu'utilisateur `pi` : si le dépôt a été cloné par
  un autre utilisateur ou ailleurs que `/home/pi/tad-cam/pi-server`, adapter
  `User=` et le chemin dans `tadcam-maj.service`. Vérifier avec
  `sudo systemctl start tadcam-maj` puis `journalctl -u tadcam-maj`. Le Pi ne se met jamais à jour à l'allumage, donc pas
  de surprise pendant un tournoi.
- Revenir à une version précise : `TADCAM_IMAGE=ghcr.io/brunoaird/tadcam-serveur:1.0.0 docker compose up -d`.
- Sans Internet ou pour tester du code modifié : `docker compose up -d --build`
  construit l'image sur le Pi à partir du dossier.

Le conteneur utilise le réseau de l'hôte (`network_mode: host`) : il voit les
deux interfaces du Pi comme s'il tournait directement dessus, ce qui garde
l'écoute séparée par réseau, le scan et la vraie IP des caméras. Le disque RAM
est un tmpfs de 64 Mo déclaré dans le compose, rien à ajouter dans fstab. Le
conteneur tourne en lecture seule, sans privilèges sauf l'écoute sur le port 80,
et redémarre seul avec le Pi.

## Installation directe (sans Docker)

1. Raspberry Pi OS Lite (Bookworm recommandé), mis à jour.
2. Copier le dossier `pi-server` sur le Pi (clé USB, `scp`, etc.).
3. `cd pi-server && sudo ./install.sh`
4. Éditer `/etc/tadcam/tadcam.ini` :
   La config livrée suit déjà le plan réseau du projet :
   - `[spectateurs] ecoute = 192.168.10.2` (eth0, VLAN 10, réseau spectateurs).
   - `[cameras] sous_reseau = 192.168.20.0/24` et `plage_scan = 192.168.20.101-192.168.20.150` (plage DHCP des caméras, VLAN 20).
   - `[cameras] ecoute_annonce = 192.168.20.2` (eth0.20, réseau caméras).
   Ne change ces valeurs que si le plan réseau change. Important : l'interface caméras ne doit pas avoir de route par défaut.
5. `sudo systemctl restart tadcam` puis `journalctl -u tadcam -f` pour voir les caméras arriver.
6. Sur un téléphone branché au réseau spectateurs : `http://192.168.10.2/` (ou `http://tadcam.lan/`)

Le script ajoute cette ligne à `/etc/fstab` pour le disque RAM (64 Mo, largement
assez : une image fait environ 20 à 50 Ko) :

```
tmpfs /mnt/tadcam-ram tmpfs size=64M,mode=0755,uid=tadcam,gid=tadcam,noexec,nosuid,nodev 0 0
```

Au démarrage, le serveur copie `static/` dans `/mnt/tadcam-ram/www` et écrit les
images dans `/mnt/tadcam-ram/img/<ID>.jpg`. Chaque image est écrite puis renommée
d'un coup, donc personne ne voit jamais une image à moitié écrite.

## Détection des caméras

Deux moyens, actifs ensemble :

- **Scan** : toutes les 60 s, le Pi essaie `GET http://<ip>/info` sur chaque
  adresse de `plage_scan` (ou de tout le sous-réseau si vide), 64 à la fois. Une réponse
  JSON avec `"type": "tadcam"` ajoute la caméra.
- **Annonce** : la caméra envoie `POST http://<IP Pi caméras>:8081/announce`
  avec le même JSON. Elle apparaît alors en une seconde. Ce port n'écoute que
  sur l'adresse du réseau caméras ; un spectateur ne peut pas y inscrire de
  fausse caméra.

Une caméra sans image depuis 10 s s'affiche « hors ligne » (pastille rouge).
Après 10 min de silence, elle disparaît de la liste. Si elle change d'IP (bail
DHCP), elle est retrouvée par son ID.

### Contrat attendu du firmware ESP32-CAM

- `GET /info` → `{"type":"tadcam","id":"A1B2C3D4E5F6","name":"Cible 3","fw":"1.0.0"}`
  (`id` = adresse MAC sans deux-points)
- `GET /capture` → une image JPEG (`image/jpeg`), une par requête.
- Optionnel : `POST /announce` vers le Pi au démarrage puis toutes les 30 s.

## Nommer les cibles

Dans le fichier de config, section `[noms]` :

- Avec Docker : `tadcam.ini` dans le dossier `pi-server` (celui à côté de
  `docker-compose.yml`), puis `docker compose restart`.
- Sans Docker : `/etc/tadcam/tadcam.ini`, puis `sudo systemctl restart tadcam`.

```
[noms]
A1B2C3D4E5F6 = Cible 1
A1B2C3D4E5F7 = Cible 2
```

L'ID de chaque caméra s'affiche dans les logs à sa détection
(`docker compose logs tadcam | grep "Nouvelle caméra"` avec Docker,
`journalctl -u tadcam | grep "Nouvelle caméra"` sans Docker). Les cibles sont
triées dans l'ordre naturel (Cible 2 avant Cible 10).

On peut aussi donner le nom directement à la caméra (gardé dans sa mémoire) :
`curl "http://<ip caméra>/config?name=Cible%203"` depuis le Pi. Un nom dans
`[noms]` reste prioritaire sur celui de la caméra.

## Page des spectateurs

- Liste de toutes les cibles en vignettes, rafraîchies toutes les 5 s.
- Toucher une cible l'ouvre en grand ; l'image se met à jour chaque seconde.
- L'adresse `http://<Pi>/#cible=<ID>` mène directement à une cible (pratique pour
  un code QR collé sur la butte).
- Quand l'onglet est caché, la page arrête de télécharger.

## Pi 3 ou Pi 4 ?

À 1 image/s, le travail du Pi est surtout de servir des fichiers déjà en RAM.
Ordre de grandeur pour des images de ~30 Ko :

- 12 caméras = 12 requêtes/s vers les caméras, quasi rien pour le CPU.
- 50 spectateurs qui regardent chacun une cible = 50 images/s ≈ 1,5 Mo/s.

Un **Pi 3** suffit pour ça (son Ethernet 100 Mbit/s plafonne vers 10 Mo/s).
Le **Pi 4** donne de la marge (Ethernet gigabit, plus de RAM) si tu as beaucoup
de cibles, des images en haute résolution ou une grosse foule. Sur le Pi 3,
préfère un VLAN sur eth0 au Wi-Fi intégré pour le réseau caméras : le Wi-Fi du
Pi 3 est lent et partage le bus avec l'Ethernet.

## Tester sans ESP32

```
sudo apt install python3-pil
python3 outils/fausse_camera.py --ip 127.0.0.11 --nom "Cible 1" &
python3 outils/fausse_camera.py --ip 127.0.0.12 --nom "Cible 2" &
```

Puis dans une config de test : `sous_reseau = 127.0.0.8/29`, `plage_scan =` (vide), `ecoute = 127.0.0.1`,
`port = 8080`, `ecoute_annonce = 127.0.0.1`, et lancer `python3 tadcam_server.py -c test.ini`.

## Dépannage

Avec Docker (commandes lancées dans le dossier `pi-server`) :

- `docker compose logs -f` : détections, erreurs de caméra, scans.
- `docker compose ps` : le conteneur tourne (état « running »).
- `docker compose exec tadcam df -h /mnt/tadcam-ram` : le disque RAM est en place.
- Le conteneur redémarre en boucle : `docker compose logs` montre l'erreur.
  Souvent, l'IP de `ecoute` ou `ecoute_annonce` n'existe pas encore sur le Pi
  (interface eth0.20 pas configurée).

Sans Docker :

- `journalctl -u tadcam -f` : détections, erreurs de caméra, scans.
- `df -h /mnt/tadcam-ram` : le disque RAM est bien monté.
- Avertissement « n'est pas un tmpfs monté » : la ligne fstab manque ou
  `sudo mount /mnt/tadcam-ram` n'a pas été fait.

Dans les deux cas :

- `curl http://<ip caméra>/info` depuis le Pi : vérifie qu'une caméra répond.
- `curl http://<ip caméra>/status` : signal Wi-Fi (RSSI) et mémoire de la caméra.
