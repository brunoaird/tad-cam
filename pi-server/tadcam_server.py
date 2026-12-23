#!/usr/bin/env python3
"""TAD-CAM : serveur web du Raspberry Pi.

- Détecte les caméras ESP32-CAM sur le réseau caméras (scan du sous-réseau
  + annonces envoyées par les caméras).
- Récupère environ 1 image/s par caméra et l'écrit dans le disque RAM.
- Sert la page des spectateurs (copiée dans le disque RAM au démarrage).

Les spectateurs ne parlent qu'au Pi : le Pi ne relaie jamais de requête
arbitraire vers une caméra, il ne sert que les images qu'il a déjà copiées.
"""

import argparse
import asyncio
import configparser
import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import time

from aiohttp import ClientSession, ClientTimeout, TCPConnector, web

log = logging.getLogger("tadcam")

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "spectateurs": {
        "ecoute": "0.0.0.0",
        "port": "80",
        "titre": "TAD-CAM",
    },
    "cameras": {
        "sous_reseau": "192.168.20.0/24",
        "plage_scan": "",
        "port_camera": "80",
        "ecoute_annonce": "",
        "port_annonce": "8081",
        "intervalle_scan": "60",
        "intervalle_image": "1.0",
        "delai_requete": "3.0",
        "hors_ligne_apres": "10",
        "oublier_apres": "600",
        "scan_simultane": "64",
    },
    "stockage": {
        "disque_ram": "/mnt/tadcam-ram",
        "site_source": os.path.join(HERE, "static"),
    },
}


def load_config(path):
    cfg = configparser.ConfigParser()
    cfg.optionxform = str  # garder la casse des ID de caméra
    cfg.read_dict(DEFAULTS)
    if path:
        if not cfg.read(path, encoding="utf-8"):
            log.warning("Fichier de configuration introuvable : %s (valeurs par défaut)", path)
    if not cfg.has_section("noms"):
        cfg.add_section("noms")
    return cfg


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


class Camera:
    def __init__(self, cam_id, ip, name, fw=""):
        self.id = cam_id
        self.ip = ip
        self.reported_name = name
        self.fw = fw
        self.seq = 0
        self.last_ok = 0.0
        self.last_seen = time.time()
        self.errors = 0
        self.task = None


class TadCam:
    def __init__(self, cfg):
        self.cfg = cfg
        c = cfg["cameras"]
        self.subnet = ipaddress.ip_network(c["sous_reseau"], strict=False)
        self.scan_hosts = self.parse_range(c["plage_scan"].strip())
        self.cam_port = c.getint("port_camera")
        self.scan_interval = c.getfloat("intervalle_scan")
        self.img_interval = c.getfloat("intervalle_image")
        self.req_timeout = c.getfloat("delai_requete")
        self.offline_after = c.getfloat("hors_ligne_apres")
        self.forget_after = c.getfloat("oublier_apres")
        self.scan_parallel = c.getint("scan_simultane")

        self.ram = cfg["stockage"]["disque_ram"]
        self.www = os.path.join(self.ram, "www")
        self.img_dir = os.path.join(self.ram, "img")

        self.cameras = {}  # id -> Camera
        self.session = None
        self.own_ips = set()

    def parse_range(self, txt):
        """'192.168.20.101-192.168.20.150' -> liste d'IP ; vide -> tout le sous-réseau."""
        if not txt:
            return [str(h) for h in self.subnet.hosts()]
        a, b = [ipaddress.ip_address(x.strip()) for x in txt.split("-", 1)]
        if a not in self.subnet or b not in self.subnet or b < a:
            raise ValueError("plage_scan invalide ou hors de sous_reseau : " + txt)
        return [str(ipaddress.ip_address(i)) for i in range(int(a), int(b) + 1)]

    # ---------- noms ----------
    def display_name(self, cam):
        names = self.cfg["noms"]
        if cam.id in names and names[cam.id].strip():
            return names[cam.id].strip()
        if cam.reported_name:
            return cam.reported_name
        return "Caméra " + cam.id[-4:]

    # ---------- disque RAM ----------
    def prepare_ram(self):
        if not os.path.isdir(self.ram):
            os.makedirs(self.ram, exist_ok=True)
        if not os.path.ismount(self.ram):
            log.warning("%s n'est pas un tmpfs monté : les fichiers seront sur la carte SD. "
                        "Voir README (ligne fstab).", self.ram)
        if os.path.isdir(self.www):
            shutil.rmtree(self.www)
        shutil.copytree(self.cfg["stockage"]["site_source"], self.www)
        os.makedirs(self.img_dir, exist_ok=True)
        for f in os.listdir(self.img_dir):
            try:
                os.remove(os.path.join(self.img_dir, f))
            except OSError:
                pass
        log.info("Site copié dans %s", self.www)

    def write_image(self, cam, data):
        final = os.path.join(self.img_dir, cam.id + ".jpg")
        tmp = final + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, final)  # atomique : un spectateur ne voit jamais une image à moitié écrite

    # ---------- caméras ----------
    def valid_info(self, info):
        if not isinstance(info, dict) or info.get("type") != "tadcam":
            return None
        cam_id = str(info.get("id", "")).replace(":", "").upper()
        if not ID_RE.match(cam_id):
            return None
        name = str(info.get("name", ""))[:40]
        fw = str(info.get("fw", ""))[:20]
        return cam_id, name, fw

    def register(self, ip, info):
        parsed = self.valid_info(info)
        if not parsed:
            return False
        if ipaddress.ip_address(ip) not in self.subnet:
            log.warning("Annonce ignorée : %s hors du sous-réseau caméras", ip)
            return False
        cam_id, name, fw = parsed
        cam = self.cameras.get(cam_id)
        if cam is None:
            cam = Camera(cam_id, ip, name, fw)
            self.cameras[cam_id] = cam
            cam.task = asyncio.ensure_future(self.poll_loop(cam))
            log.info("Nouvelle caméra %s (%s) à %s", cam_id, name, ip)
        else:
            if cam.ip != ip:
                log.info("Caméra %s a changé d'adresse : %s -> %s", cam_id, cam.ip, ip)
            cam.ip = ip
            cam.reported_name = name
            cam.fw = fw
            cam.last_seen = time.time()
        return True

    async def probe(self, ip, sem):
        async with sem:
            try:
                url = "http://%s:%d/info" % (ip, self.cam_port)
                async with self.session.get(url, timeout=ClientTimeout(total=1.5)) as r:
                    if r.status != 200:
                        return
                    info = json.loads(await r.text())
            except Exception:
                return
            self.register(ip, info)

    async def scan_loop(self):
        while True:
            t0 = time.time()
            sem = asyncio.Semaphore(self.scan_parallel)
            known = {c.ip for c in self.cameras.values()}
            hosts = [h for h in self.scan_hosts
                     if h not in self.own_ips and h not in known]
            await asyncio.gather(*(self.probe(ip, sem) for ip in hosts))
            log.info("Scan terminé en %.1f s : %d caméra(s) connue(s)",
                     time.time() - t0, len(self.cameras))
            await asyncio.sleep(self.scan_interval)

    async def poll_loop(self, cam):
        url_tpl = "http://%s:%d/capture"
        while True:
            t0 = time.monotonic()
            try:
                url = url_tpl % (cam.ip, self.cam_port)
                async with self.session.get(url, timeout=ClientTimeout(total=self.req_timeout)) as r:
                    if r.status != 200:
                        raise IOError("HTTP %d" % r.status)
                    data = await r.read()
                if len(data) < 100 or data[:2] != b"\xff\xd8":
                    raise IOError("pas un JPEG")
                self.write_image(cam, data)
                cam.seq += 1
                cam.last_ok = cam.last_seen = time.time()
                cam.errors = 0
            except asyncio.CancelledError:
                raise
            except Exception as e:
                cam.errors += 1
                if cam.errors in (1, 10) or cam.errors % 60 == 0:
                    log.info("Caméra %s (%s) : erreur %s (x%d)", cam.id, cam.ip, e, cam.errors)
                if time.time() - cam.last_seen > self.forget_after:
                    log.info("Caméra %s oubliée (silencieuse depuis %ds)", cam.id, self.forget_after)
                    self.cameras.pop(cam.id, None)
                    try:
                        os.remove(os.path.join(self.img_dir, cam.id + ".jpg"))
                    except OSError:
                        pass
                    return
            # en cas d'erreurs répétées, on ralentit (max 5 s) pour ne pas saturer le Wi-Fi
            wait = self.img_interval if cam.errors < 3 else min(5.0, self.img_interval * cam.errors)
            await asyncio.sleep(max(0.05, wait - (time.monotonic() - t0)))

    # ---------- HTTP spectateurs ----------
    async def api_cameras(self, request):
        now = time.time()
        out = []
        for cam in self.cameras.values():
            out.append({
                "id": cam.id,
                "nom": self.display_name(cam),
                "en_ligne": cam.last_ok > 0 and now - cam.last_ok < self.offline_after,
                "age": round(now - cam.last_ok, 1) if cam.last_ok else None,
                "seq": cam.seq,
            })
        out.sort(key=lambda c: natural_key(c["nom"]))
        return web.json_response(
            {"titre": self.cfg["spectateurs"]["titre"], "cameras": out},
            headers={"Cache-Control": "no-store"})

    async def image(self, request):
        cam_id = request.match_info["id"]
        if not ID_RE.match(cam_id):
            raise web.HTTPNotFound()
        path = os.path.join(self.img_dir, cam_id + ".jpg")
        if not os.path.isfile(path):
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "no-store"})

    async def index(self, request):
        return web.FileResponse(os.path.join(self.www, "index.html"),
                                headers={"Cache-Control": "no-cache"})

    # ---------- HTTP annonces (réseau caméras seulement) ----------
    async def announce(self, request):
        try:
            info = await request.json()
        except Exception:
            raise web.HTTPBadRequest()
        ip = request.remote
        if not self.register(ip, info):
            raise web.HTTPBadRequest()
        return web.json_response({"ok": True})

    # ---------- démarrage ----------
    def detect_own_ips(self):
        ips = set()
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                ips.add(info[4][0])
        except OSError:
            pass
        ann = self.cfg["cameras"]["ecoute_annonce"].strip()
        if ann:
            ips.add(ann)
        return ips

    async def start(self):
        self.prepare_ram()
        self.own_ips = self.detect_own_ips()
        self.session = ClientSession(connector=TCPConnector(limit=0, force_close=True))

        # Site des spectateurs
        spect = web.Application()
        spect.router.add_get("/", self.index)
        spect.router.add_get("/api/cameras", self.api_cameras)
        spect.router.add_get("/img/{id}.jpg", self.image)
        spect.router.add_static("/static/", self.www)
        runner = web.AppRunner(spect, access_log=None)
        await runner.setup()
        s = self.cfg["spectateurs"]
        await web.TCPSite(runner, s["ecoute"], s.getint("port")).start()
        log.info("Page spectateurs sur http://%s:%s/", s["ecoute"], s["port"])

        # Récepteur d'annonces : uniquement sur l'adresse du réseau caméras
        ann_ip = self.cfg["cameras"]["ecoute_annonce"].strip()
        if ann_ip:
            app2 = web.Application(client_max_size=4096)
            app2.router.add_post("/announce", self.announce)
            runner2 = web.AppRunner(app2, access_log=None)
            await runner2.setup()
            port = self.cfg["cameras"].getint("port_annonce")
            await web.TCPSite(runner2, ann_ip, port).start()
            log.info("Annonces caméras acceptées sur http://%s:%d/announce", ann_ip, port)
        else:
            log.info("ecoute_annonce vide : détection par scan seulement")

        await self.scan_loop()


def main():
    ap = argparse.ArgumentParser(description="Serveur TAD-CAM")
    ap.add_argument("-c", "--config", default="/etc/tadcam/tadcam.ini")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    app = TadCam(load_config(args.config))
    try:
        asyncio.run(app.start())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
