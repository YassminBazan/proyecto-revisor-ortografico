# Sistema de Revisión Ortográfica de Piezas Gráficas (EP3)

Sistema de IA contenerizado para validar ortografía en afiches y banners antes de su publicación, exponiendo decisiones explicables (`APROBAR`, `CORREGIR`, `REVISION_MANUAL`) mediante una API REST segura y un dashboard en Streamlit.

## Arquitectura

```text
Dashboard (:8501) ──────────────────► API REST (:8000, FastAPI) ──► Modelo (:8080, Tesseract + wordfreq)
Cliente externo ──HTTPS (:8443)──► Gateway (nginx TLS) ──► API REST (xN réplicas) ──► Modelo (xN réplicas)
```

## Levantar todo en 3 pasos

1. **Configurar variables de entorno (sin subir `.env` al repositorio):**
   ```powershell
   copy .env.example .env
   ```
   Edita `.env` y define tu `API_KEY` y `LIMITE_POR_MINUTO`.

2. **Construir y levantar los contenedores:**
   ```powershell
   docker compose up --build -d
   ```

3. **Acceder y verificar:**
   * **Dashboard (Streamlit):** `http://localhost:8501`
   * **API HTTPS (Gateway nginx):** `https://localhost:8443/salud`
   * **Documentación Swagger:** `https://localhost:8443/docs`
   * **Verificar contrato:**
     ```powershell
     python verificar_contrato.py --url https://localhost:8443 --clave TU_CLAVE --limite 20
     ```

## Pruebas y carga

* **Pruebas funcionales y de seguridad (`pytest`):**
  ```powershell
  python -m pytest pruebas/test_api.py -v
  ```
* **Escalar réplicas y prueba de carga (`Locust`):**
  ```powershell
  $env:LIMITE_POR_MINUTO="5000"
  docker compose up -d --scale modelo=2 --scale api=2
  python -m locust -f pruebas/locustfile.py --host https://localhost:8443 --headless -u 10 -r 5 -t 30s --csv resultados/carga_2x2
  ```

## Créditos y licencias

* Vocabulario en español basado en `wordfreq` (licencia CC BY-SA 4.0).
