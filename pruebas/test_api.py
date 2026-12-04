"""
Pruebas de integracion y seguridad de la API REST (Hito 6 - minimo 10 casos).
Ejecutar con el sistema levantado (docker compose up):
  pytest pruebas/test_api.py -v
"""
from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
import requests
import urllib3
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter

from app.api import crear_app

urllib3.disable_warnings()

RAIZ = Path(__file__).resolve().parent.parent
IMGS = RAIZ / "datos" / "imagenes"


def _cargar_clave() -> str:
    if os.getenv("API_KEY"):
        return os.environ["API_KEY"]
    env_file = RAIZ / ".env"
    if env_file.exists():
        for linea in env_file.read_text(encoding="utf-8").splitlines():
            if linea.startswith("API_KEY="):
                return linea.split("=", 1)[1].strip()
    raise RuntimeError("Defina API_KEY como variable de entorno o en el archivo .env antes de ejecutar pytest.")


BASE_URL = os.getenv("API_URL", "https://localhost:8443").rstrip("/")
API_KEY = _cargar_clave()
HEADERS = {"X-API-Key": API_KEY}


def _req(metodo: str, ruta: str, **kwargs) -> requests.Response:
    return requests.request(metodo, f"{BASE_URL}{ruta}", timeout=60, verify=False, **kwargs)


def test_01_salud_responde_200_sin_clave():
    r = _req("GET", "/salud")
    assert r.status_code == 200
    assert r.json()["estado"] == "ok"


def test_02_imagen_con_falta():
    datos = (IMGS / "img_000.png").read_bytes()
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("img_000.png", datos, "image/png")})
    assert r.status_code == 200
    j = r.json()
    assert j["decision"] == "CORREGIR"
    assert j["resumen"]["faltas"] >= 1
    assert "id" in j and "latencia_ms" in j


def test_03_imagen_sin_falta():
    datos = (IMGS / "img_006.png").read_bytes()
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("img_006.png", datos, "image/png")})
    assert r.status_code == 200
    j = r.json()
    assert j["decision"] == "APROBAR"
    assert j["resumen"]["faltas"] == 0


def test_04_tilde_omitida():
    datos = (IMGS / "img_143.png").read_bytes()
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("img_143.png", datos, "image/png")})
    assert r.status_code == 200
    j = r.json()
    assert j["decision"] == "CORREGIR"
    tipos = [f.get("tipo") for f in j["faltas"]]
    assert "tilde" in tipos


def test_05_imagen_borrosa():
    with Image.open(IMGS / "img_006.png") as img:
        borrosa = img.filter(ImageFilter.GaussianBlur(radius=6))
        buf = io.BytesIO()
        borrosa.save(buf, format="PNG")
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("borrosa.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    j = r.json()
    assert j["decision"] in ("REVISION_MANUAL", "CORREGIR")


def test_06_archivo_tipo_no_soportado_415():
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("nota.txt", b"hola mundo", "text/plain")})
    assert r.status_code == 415


def test_07_archivo_corrupto_no_imagen_400():
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("falsa.png", b"no soy png", "image/png")})
    assert r.status_code == 400


def test_08_sin_archivo_422():
    r = _req("POST", "/v1/revisiones", headers=HEADERS)
    assert r.status_code == 422


def test_09_sin_clave_401():
    datos = (IMGS / "img_006.png").read_bytes()
    r = _req("POST", "/v1/revisiones", files={"archivo": ("img_006.png", datos, "image/png")})
    assert r.status_code == 401


def test_10_clave_mala_401():
    datos = (IMGS / "img_006.png").read_bytes()
    r = _req("POST", "/v1/revisiones", headers={"X-API-Key": "clave-incorrecta"},
             files={"archivo": ("img_006.png", datos, "image/png")})
    assert r.status_code == 401


def test_11_imagen_muy_grande_413():
    grande = b"\x89PNG" + b"0" * (6 * 1024 * 1024)
    r = _req("POST", "/v1/revisiones", headers=HEADERS, files={"archivo": ("grande.png", grande, "image/png")})
    assert r.status_code == 413


def test_12_limite_excedido_429():
    class _BackendDummy:
        nombre = "dummy"
        def predecir(self, contenido, content_type):
            return {"decision": "APROBAR", "motivo_decision": "ok", "resumen": {"faltas": 0}, "faltas": [], "dudosas": []}

    app = crear_app(_BackendDummy(), api_key="clave-test-rate", limite_por_minuto=3)
    client = TestClient(app)
    h = {"X-API-Key": "clave-test-rate"}
    codigos = [client.get("/v1/revisiones", headers=h).status_code for _ in range(4)]
    assert codigos[:3] == [200, 200, 200]
    assert codigos[3] == 429


def test_13_historial_y_metricas():
    hist = _req("GET", "/v1/revisiones", headers=HEADERS)
    assert hist.status_code == 200
    assert isinstance(hist.json(), list)
    assert len(hist.json()) >= 1

    met = _req("GET", "/v1/metricas", headers=HEADERS)
    assert met.status_code == 200
    lat = met.json().get("latencia_ms", {})
    assert all(k in lat for k in ("p50", "p95", "p99"))
