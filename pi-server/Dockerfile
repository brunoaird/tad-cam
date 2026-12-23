# TAD-CAM : serveur HTTP en conteneur (Raspberry Pi arm64 ou armv7)
FROM python:3.11-slim-bookworm

RUN pip install --no-cache-dir "aiohttp>=3.8,<4"

WORKDIR /opt/tadcam
COPY tadcam_server.py ./
COPY static ./static
COPY tadcam.ini /etc/tadcam/tadcam.ini

ENV PYTHONUNBUFFERED=1
CMD ["python3", "/opt/tadcam/tadcam_server.py", "-c", "/etc/tadcam/tadcam.ini"]
