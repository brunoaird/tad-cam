#!/bin/bash
# Installation de TAD-CAM sur Raspberry Pi OS (Bookworm ou Bullseye).
# Usage : sudo ./install.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Lancer avec sudo : sudo ./install.sh" >&2
  exit 1
fi

SRC="$(cd "$(dirname "$0")" && pwd)"
RAM=/mnt/tadcam-ram
RAM_SIZE=64M

echo "==> Paquets"
apt-get update
apt-get install -y python3 python3-aiohttp

echo "==> Utilisateur système tadcam"
id tadcam >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin tadcam

echo "==> Fichiers dans /opt/tadcam"
mkdir -p /opt/tadcam
cp -r "$SRC/tadcam_server.py" "$SRC/static" /opt/tadcam/
chmod 755 /opt/tadcam/tadcam_server.py

echo "==> Configuration /etc/tadcam/tadcam.ini"
mkdir -p /etc/tadcam
if [ ! -f /etc/tadcam/tadcam.ini ]; then
  cp "$SRC/tadcam.ini" /etc/tadcam/tadcam.ini
else
  echo "    (déjà présente, conservée)"
fi

echo "==> Disque RAM $RAM ($RAM_SIZE)"
mkdir -p "$RAM"
if ! grep -q " $RAM " /etc/fstab; then
  echo "tmpfs $RAM tmpfs size=$RAM_SIZE,mode=0755,uid=tadcam,gid=tadcam,noexec,nosuid,nodev 0 0" >> /etc/fstab
fi
systemctl daemon-reload
mountpoint -q "$RAM" || mount "$RAM"

echo "==> Service systemd"
cp "$SRC/systemd/tadcam.service" /etc/systemd/system/tadcam.service
systemctl daemon-reload
systemctl enable --now tadcam.service

echo
echo "Installé. Étapes suivantes :"
echo "  1. Ajuster /etc/tadcam/tadcam.ini (sous-réseau caméras, IP d'écoute)"
echo "  2. sudo systemctl restart tadcam"
echo "  3. Suivre les logs : journalctl -u tadcam -f"
