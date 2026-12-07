"""Arranca Django con waitress en Windows (lo ejecuta el servicio GestionRH-web).

Escucha solo en 127.0.0.1: desde la red se entra por Caddy (HTTPS, puerto 443), que
reenvía aquí. Como Caddy está en la misma PC, se confía en sus cabeceras X-Forwarded-*
únicamente si vienen de 127.0.0.1: así Django ve la IP real de quien entra (registro de
accesos, límite de intentos) y sabe que la conexión original fue HTTPS.
"""

import os
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SRC))
os.chdir(SRC)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from waitress import serve  # noqa: E402

from config.wsgi import application  # noqa: E402

serve(
    application,
    host="127.0.0.1",
    port=int(os.environ.get("GESTIONRH_PUERTO", "8000")),
    threads=int(os.environ.get("GESTIONRH_HILOS", "8")),
    # Importaciones largas (licencias, planillas): no cortar conexiones lentas antes de 5 min.
    channel_timeout=300,
    trusted_proxy="127.0.0.1",
    trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
    clear_untrusted_proxy_headers=True,
    ident="gestion-rh",
)
