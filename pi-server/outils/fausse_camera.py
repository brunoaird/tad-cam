#!/usr/bin/env python3
"""Fausse caméra TAD-CAM pour tester le Pi sans ESP32.

Sert /info et /capture comme le firmware. Nécessite Pillow (sudo apt install python3-pil).
Exemple (3 caméras sur la machine locale) :
    python3 fausse_camera.py --ip 127.0.0.11 --nom "Cible 1" &
    python3 fausse_camera.py --ip 127.0.0.12 --nom "Cible 2" &
puis dans tadcam.ini : sous_reseau = 127.0.0.8/28
"""
import argparse
import io
import time

from aiohttp import web
from PIL import Image, ImageDraw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ip", default="127.0.0.11")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--nom", default="Cible test")
    ap.add_argument("--annonce", help="URL d'annonce du Pi, ex. http://127.0.0.1:8081/announce")
    a = ap.parse_args()
    cam_id = "FAKE" + a.ip.replace(".", "")[-8:]
    info = {"type": "tadcam", "id": cam_id, "name": a.nom, "fw": "test"}

    async def get_info(_):
        return web.json_response(info)

    async def capture(_):
        img = Image.new("RGB", (640, 480), (30, 60, 30))
        d = ImageDraw.Draw(img)
        for r, col in ((200, "white"), (160, "black"), (120, "blue"), (80, "red"), (40, "yellow")):
            d.ellipse((320 - r, 240 - r, 320 + r, 240 + r), fill=col)
        d.text((10, 10), "%s  %s" % (a.nom, time.strftime("%H:%M:%S")), fill="white")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return web.Response(body=buf.getvalue(), content_type="image/jpeg")

    async def announcer(app):
        if not a.annonce:
            return
        import asyncio
        from aiohttp import ClientSession

        async def loop():
            async with ClientSession() as s:
                while True:
                    try:
                        await s.post(a.annonce, json=info)
                    except Exception:
                        pass
                    await asyncio.sleep(30)
        app["ann"] = asyncio.ensure_future(loop())

    app = web.Application()
    app.router.add_get("/info", get_info)
    app.router.add_get("/capture", capture)
    app.on_startup.append(announcer)
    web.run_app(app, host=a.ip, port=a.port, access_log=None, print=None)


if __name__ == "__main__":
    main()
