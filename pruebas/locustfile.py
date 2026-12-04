"""
Prueba de carga con Locust (Hito 5).

Ejemplo de uso:
  locust -f pruebas/locustfile.py --host https://localhost:8443 --headless -u 10 -r 5 -t 30s --csv resultados/carga_1x1
"""
from __future__ import annotations

import os
import random
from pathlib import Path

import urllib3
from locust import HttpUser, between, task

urllib3.disable_warnings()

RAIZ = Path(__file__).resolve().parent.parent


def _cargar_clave() -> str:
    if os.getenv("API_KEY"):
        return os.environ["API_KEY"]
    env_file = RAIZ / ".env"
    if env_file.exists():
        for linea in env_file.read_text(encoding="utf-8").splitlines():
            if linea.startswith("API_KEY="):
                return linea.split("=", 1)[1].strip()
    raise RuntimeError("Defina API_KEY como variable de entorno o en el archivo .env antes de ejecutar Locust.")


CLAVE = {"X-API-Key": _cargar_clave()}
IMAGENES = [
    (p.name, p.read_bytes())
    for p in sorted((RAIZ / "datos" / "imagenes").glob("*.png"))[:12]
]


class ClienteRevisor(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self) -> None:
        self.client.verify = False  # certificado autofirmado del gateway

    @task(8)
    def revisar_imagen(self) -> None:
        nombre, datos = random.choice(IMAGENES)
        self.client.post(
            "/v1/revisiones",
            files={"archivo": (nombre, datos, "image/png")},
            headers=CLAVE,
            name="POST /v1/revisiones",
        )

    @task(1)
    def salud(self) -> None:
        self.client.get("/salud", name="GET /salud")
