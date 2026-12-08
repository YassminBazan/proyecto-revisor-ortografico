"""
API REST del sistema de revision ortografica de piezas graficas.

Configuracion por variables de entorno:
  API_KEY            Clave esperada en el encabezado X-API-Key (obligatoria)
  LIMITE_POR_MINUTO  Maximo de solicitudes por minuto por clave (default: 60)
  BACKEND            'http' (modelo en contenedor) o 'local' (en memoria)
  MODELO_URL         URL base del servicio del modelo (ej. http://modelo:8080)

El TLS (https) y el balanceo entre replicas los provee el gateway (nginx).
"""
from __future__ import annotations

import io
import os
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024  # 5 MB
TIPOS_PERMITIDOS = {"image/png", "image/jpeg"}


class BackendLocal:
    nombre = "local"

    def __init__(self) -> None:
        from app.modelo import RevisorOrtografico
        self._revisor = RevisorOrtografico.cargar()

    def predecir(self, contenido: bytes, content_type: str) -> dict:  # noqa: ARG002
        imagen = Image.open(io.BytesIO(contenido))
        imagen.load()
        return self._revisor.revisar(imagen)


class BackendHttp:
    nombre = "http"

    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    def predecir(self, contenido: bytes, content_type: str) -> dict:
        import requests
        r = requests.post(
            f"{self.url}/invocations",
            data=contenido,
            headers={"Content-Type": content_type},
            timeout=60,
        )
        r.raise_for_status()
        return r.json()


def percentil(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    v = sorted(vals)
    idx = min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))
    return round(v[idx], 1)


def crear_app(backend, api_key: str, limite_por_minuto: int = 60) -> FastAPI:
    if not api_key:
        raise ValueError("API_KEY no puede estar vacia.")

    app = FastAPI(
        title="API de Revision Ortografica",
        version="1.0.0",
        description="Valida piezas graficas (PNG/JPEG), consulta el modelo de IA y entrega decisiones explicables.",
    )
    est = {
        "ok": 0,
        "e4": 0,
        "e5": 0,
        "lat": deque(maxlen=2000),
        "hist": deque(maxlen=200),
        "ventanas": defaultdict(deque),
    }

    def autenticar(request: Request) -> None:
        clave = request.headers.get("x-api-key", "")
        if not clave or not secrets.compare_digest(clave.encode("utf-8"), api_key.encode("utf-8")):
            est["e4"] += 1
            raise HTTPException(status_code=401, detail="Falta la clave X-API-Key o es incorrecta.")
        v = est["ventanas"][clave]
        ahora = time.time()
        while v and ahora - v[0] > 60.0:
            v.popleft()
        if len(v) >= limite_por_minuto:
            est["e4"] += 1
            raise HTTPException(
                status_code=429,
                detail="Demasiadas solicitudes por minuto.",
                headers={"Retry-After": "60"},
            )
        v.append(ahora)

    @app.get("/salud", tags=["operacion"], summary="Estado de salud de la API")
    def salud() -> dict:
        return {"estado": "ok", "backend": backend.nombre}

    @app.post(
        "/v1/revisiones",
        tags=["revisiones"],
        summary="Revisar ortografia de una imagen",
        dependencies=[Depends(autenticar)],
    )
    async def revisar_imagen(archivo: UploadFile = File(...)) -> dict:
        tipo = (archivo.content_type or "").split(";")[0].strip().lower()
        if tipo not in TIPOS_PERMITIDOS:
            est["e4"] += 1
            raise HTTPException(
                status_code=415,
                detail=f"Tipo de archivo no soportado: '{tipo}'. Solo se acepta image/png o image/jpeg.",
            )

        contenido = await archivo.read()
        if len(contenido) > MAX_BYTES:
            est["e4"] += 1
            raise HTTPException(status_code=413, detail="La imagen supera el tamano maximo permitido de 5 MB.")

        try:
            with Image.open(io.BytesIO(contenido)) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            est["e4"] += 1
            raise HTTPException(status_code=400, detail="El archivo no corresponde a una imagen PNG o JPEG valida.")

        t0 = time.perf_counter()
        try:
            res = await run_in_threadpool(backend.predecir, contenido, tipo)
        except Exception as e:  # noqa: BLE001
            est["e5"] += 1
            raise HTTPException(status_code=502, detail=f"El modelo no respondio: {type(e).__name__}")
        
        ms = (time.perf_counter() - t0) * 1000.0
        est["lat"].append(ms)
        est["ok"] += 1

        rev_id = uuid.uuid4().hex[:12]
        fecha = datetime.now(timezone.utc).isoformat(timespec="seconds")
        salida = {
            "id": rev_id,
            "fecha": fecha,
            "latencia_ms": round(ms, 1),
            **res,
        }
        est["hist"].appendleft(
            {
                "id": rev_id,
                "fecha": fecha,
                "archivo": archivo.filename or "imagen",
                "decision": res.get("decision"),
                "resumen": res.get("resumen"),
                "latencia_ms": round(ms, 1),
            }
        )
        return salida

    @app.get(
        "/v1/revisiones",
        tags=["revisiones"],
        summary="Historial reciente de revisiones",
        dependencies=[Depends(autenticar)],
    )
    def historial(limite: int = 20) -> list[dict]:
        return list(est["hist"])[: max(1, min(limite, 200))]

    @app.get(
        "/v1/metricas",
        tags=["operacion"],
        summary="Metricas operativas y percentiles de latencia",
        dependencies=[Depends(autenticar)],
    )
    def metricas() -> dict:
        lat = list(est["lat"])
        total = est["ok"] + est["e4"] + est["e5"]
        return {
            "solicitudes_ok": est["ok"],
            "errores_4xx": est["e4"],
            "errores_5xx": est["e5"],
            "tasa_error": round((est["e4"] + est["e5"]) / total, 4) if total else 0.0,
            "latencia_ms": {
                "p50": percentil(lat, 50),
                "p95": percentil(lat, 95),
                "p99": percentil(lat, 99),
            },
        }

    return app


def crear_app_desde_entorno() -> FastAPI:
    modo = os.getenv("BACKEND", "http").strip().lower()
    if modo == "local":
        backend = BackendLocal()
    else:
        modelo_url = os.getenv("MODELO_URL", "http://modelo:8080")
        backend = BackendHttp(modelo_url)
    api_key = os.environ["API_KEY"]
    limite = int(os.getenv("LIMITE_POR_MINUTO", "60"))
    return crear_app(backend, api_key, limite)
