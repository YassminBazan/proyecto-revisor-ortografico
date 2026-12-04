"""
Dashboard (Streamlit) para el sistema de revision ortografica de piezas graficas.
Llama exclusivamente a la API REST (nunca al modelo directo).

Variables de entorno:
  API_URL  URL base de la API (ej. http://api:8000)
  API_KEY  Clave de autenticacion X-API-Key
"""
from __future__ import annotations

import io
import os

import pandas as pd
import requests
import streamlit as st
from PIL import Image, ImageDraw

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
CAB = {"X-API-Key": API_KEY}

SEMAFORO = {
    "APROBAR": ("🟢 APROBAR — Pieza lista para publicar", "success"),
    "REVISION_MANUAL": ("🟡 REVISION_MANUAL — No se leyo con seguridad, revisar a mano", "warning"),
    "CORREGIR": ("🔴 CORREGIR — Se detectaron faltas de ortografia", "error"),
}


def dibujar_cajas(imagen_bytes: bytes, faltas: list[dict], dudosas: list[dict]) -> Image.Image:
    img = Image.open(io.BytesIO(imagen_bytes)).convert("RGB")
    draw = ImageDraw.Draw(img)

    for item in faltas:
        caja = item.get("caja")
        if not caja:
            continue
        x, y = caja["x"], caja["y"]
        x2, y2 = x + caja["ancho"], y + caja["alto"]
        draw.rectangle([x, y, x2, y2], outline=(220, 38, 38), width=4)
        etiqueta = item.get("palabra", "")
        draw.rectangle([x, max(0, y - 22), x + max(80, len(etiqueta) * 9), y], fill=(220, 38, 38))
        draw.text((x + 4, max(0, y - 18)), etiqueta, fill=(255, 255, 255))

    for item in dudosas:
        caja = item.get("caja")
        if not caja:
            continue
        x, y = caja["x"], caja["y"]
        x2, y2 = x + caja["ancho"], y + caja["alto"]
        draw.rectangle([x, y, x2, y2], outline=(217, 119, 6), width=3)

    return img


st.set_page_config(page_title="Revisor Ortografico de Piezas Graficas", layout="wide")
st.title("Revisor Ortografico de Piezas Graficas")
st.caption("Direccion de Comunicaciones · Validacion previa a publicacion (consumiendo la API REST)")

archivo = st.file_uploader("Sube una pieza grafica (PNG o JPEG, max. 5 MB)", type=["png", "jpg", "jpeg"])

if archivo is not None and st.button("Revisar pieza grafica", type="primary"):
    datos = archivo.getvalue()
    tipo = archivo.type or ("image/png" if archivo.name.lower().endswith(".png") else "image/jpeg")

    try:
        r = requests.post(
            f"{API_URL}/v1/revisiones",
            files={"archivo": (archivo.name, datos, tipo)},
            headers=CAB,
            timeout=60,
            verify=False,
        )
    except requests.RequestException as e:
        st.error(f"No se pudo conectar con la API: {e}")
        st.stop()

    if r.status_code != 200:
        try:
            detalle = r.json().get("detail", r.text)
        except Exception:
            detalle = r.text
        st.error(f"La API respondio {r.status_code}: {detalle}")
        st.stop()

    res = r.json()
    decision = res.get("decision", "REVISION_MANUAL")
    titulo_sem, nivel = SEMAFORO.get(decision, (decision, "info"))
    getattr(st, nivel)(f"### {titulo_sem}\n\n{res.get('motivo_decision', '')}")

    resumen = res.get("resumen", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Palabras leidas", resumen.get("palabras_leidas", 0))
    c2.metric("Faltas detectadas", resumen.get("faltas", 0))
    c3.metric("Dudosas (OCR bajo)", resumen.get("dudosas", 0))
    c4.metric("Latencia API (ms)", res.get("latencia_ms", 0))

    faltas = res.get("faltas", [])
    dudosas = res.get("dudosas", [])

    col_img, col_tab = st.columns([1.1, 1])
    with col_img:
        st.markdown("**Pieza analizada (rojo = falta, amarillo = dudosa)**")
        img_anotada = dibujar_cajas(datos, faltas, dudosas)
        st.image(img_anotada, use_container_width=True)

    with col_tab:
        st.markdown("**Detalle de palabras marcadas**")
        if faltas:
            filas = [
                {
                    "Palabra": f.get("palabra", ""),
                    "Sugerencia": ", ".join(f.get("sugerencias", [])) or "—",
                    "Motivo": f.get("motivo", ""),
                }
                for f in faltas
            ]
            st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
        else:
            st.info("No se detectaron faltas ortograficas.")

        if dudosas:
            st.markdown("**Palabras dudosas (baja confianza OCR)**")
            filas_d = [
                {
                    "Palabra": d.get("palabra", ""),
                    "Confianza OCR": d.get("confianza_ocr", ""),
                    "Motivo": d.get("motivo", "Baja confianza de lectura OCR"),
                }
                for d in dudosas
            ]
            st.dataframe(pd.DataFrame(filas_d), use_container_width=True, hide_index=True)

    with st.expander("Texto detectado y respuesta JSON completa"):
        st.write(res.get("texto_detectado", ""))
        st.json(res)

st.divider()
st.markdown("### Historial reciente de revisiones")
try:
    h_resp = requests.get(f"{API_URL}/v1/revisiones", headers=CAB, timeout=5, verify=False)
    if h_resp.status_code == 200:
        hist = h_resp.json()
        if hist:
            filas_h = [
                {
                    "ID": item.get("id"),
                    "Fecha": item.get("fecha"),
                    "Archivo": item.get("archivo"),
                    "Decision": item.get("decision"),
                    "Faltas": (item.get("resumen") or {}).get("faltas", 0),
                    "Latencia (ms)": item.get("latencia_ms"),
                }
                for item in hist
            ]
            st.dataframe(pd.DataFrame(filas_h), use_container_width=True, hide_index=True)
        else:
            st.info("Aun no hay revisiones registradas.")
    else:
        st.info(f"No se pudo cargar el historial ({h_resp.status_code}).")
except requests.RequestException:
    st.info("Historial no disponible (API desconectada).")
