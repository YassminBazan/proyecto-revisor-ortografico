import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import calcular_metricas, cargar_etiquetas, ocr_de_todas  # noqa: E402
from app.modelo import RevisorOrtografico  # noqa: E402

base = RevisorOrtografico.cargar("/opt/ml/model")
filas = cargar_etiquetas("datos", "test")
ocr = ocr_de_todas(filas, "datos", psm=base.params["psm"], idioma=base.params["idioma_ocr"])

print("=== ERRORES DEL MODELO BASE EN TEST ===")
for fila in filas:
    res = base.revisar_palabras(ocr[fila["archivo"]])
    esp = {w.lower() for w in fila["palabras_con_falta"].split("|") if w}
    det = {f["palabra"].lower() for f in res["faltas"]}
    fp = det - esp
    fn = esp - det
    if fp or fn:
        print(
            f"- {fila['archivo']} ({fila['dificultad']}): "
            f"FP={fp or '{}'}, FN={fn or '{}'}, decision={res['decision']}, "
            f"ocr={[(p.texto, round(p.conf, 1)) for p in ocr[fila['archivo']]]}"
        )

print("\n=== COMPARACION ANTES vs DESPUES ===")
experimentos = [
    ("Base (conf=0, zipf=1.5)", {}),
    ("Exp A (conf_ocr_min=65)", {"conf_ocr_min": 65}),
    ("Exp B (conf_ocr_min=70)", {"conf_ocr_min": 70}),
    ("Exp C (umbral_zipf=2.0)", {"umbral_zipf": 2.0}),
    ("Exp D (umbral_zipf=2.5)", {"umbral_zipf": 2.5}),
    ("Exp E (conf=65, zipf=2.0)", {"conf_ocr_min": 65, "umbral_zipf": 2.0}),
]
for nombre, cambios in experimentos:
    rev = RevisorOrtografico.cargar("/opt/ml/model")
    rev.params = {**base.params, **cambios}
    m = calcular_metricas(rev, filas, ocr, con_sugerencias=True)["todas"]
    i, w = m["imagen"], m["palabra"]
    print(
        f"{nombre:32} | IMG acc={i['accuracy']:.3f} prec={i['precision']:.3f} rec={i['recall']:.3f} F1={i['f1']:.3f} "
        f"| PAL prec={w['precision']:.3f} rec={w['recall']:.3f} F1={w['f1']:.3f} sug={w['sugerencia_top1']:.3f} "
        f"(TP={w['tp']} FP={w['fp']} FN={w['fn']})"
    )
