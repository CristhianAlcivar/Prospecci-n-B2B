"""Instrumento de validación con especialistas: plantilla + cálculo de V de Aiken.

IMPORTANTE: este módulo NO genera valoraciones. Crea la plantilla vacía para que
entre 5 y 7 especialistas reales la completen, y calcula los estadísticos cuando
la plantilla tenga datos. Mientras la plantilla esté vacía, el script lo dice y
no produce ningún resultado.

V de Aiken (Aiken, 1985), para una escala Likert de 1 a 5:

        V = (X̄ - l) / (k - 1)

donde X̄ es la media de las valoraciones del ítem, l es el valor mínimo de la
escala (1) y k es el número de niveles (5), de modo que k - 1 = 4.

Se incluye además el intervalo de confianza al 95% de V por el método de
puntuación de Penfield & Giacobbi (2004), basado en la aproximación de Wilson.
"""
from __future__ import annotations

import math
import sys

import pandas as pd

from .config import DIR_VAL_ENVIAR, DIR_VAL_REALES

TEMPLATE_XLSX = DIR_VAL_ENVIAR / "specialist_validation_template.xlsx"
TEMPLATE_CSV = DIR_VAL_ENVIAR / "specialist_validation_template.csv"
RESULTS_CSV = DIR_VAL_REALES / "specialist_validation_results.csv"

CRITERIOS = [
    ("C1", "Pertinencia",
     "La propuesta responde a un problema real de la prospección comercial B2B."),
    ("C2", "Claridad",
     "La arquitectura y sus componentes están descritos de forma comprensible."),
    ("C3", "Utilidad operativa",
     "Los resultados del sistema son accionables para un ejecutivo de cuentas."),
    ("C4", "Trazabilidad",
     "Las afirmaciones del sistema pueden rastrearse hasta una fuente verificable."),
    ("C5", "Viabilidad técnica",
     "La arquitectura es implementable con la tecnología y los datos disponibles."),
    ("C6", "Escalabilidad",
     "La solución puede crecer en volumen de cuentas y de conocimiento."),
    ("C7", "Tratamiento ético de los datos",
     "El uso de datos respeta la privacidad y la normativa aplicable."),
]
N_ESPECIALISTAS = 7  # se admiten entre 5 y 7; sobran filas si son menos
ESCALA_MIN, ESCALA_NIVELES = 1, 5


def build_template() -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()

    # --- Hoja 1: perfil de los especialistas ---
    ws = wb.active
    ws.title = "Especialistas"
    headers = ["id_especialista", "nombre_o_codigo", "formacion", "cargo", "area",
               "anios_experiencia", "institucion", "fecha_valoracion"]
    ws.append(headers)
    for i in range(1, N_ESPECIALISTAS + 1):
        ws.append([f"E{i}", "", "", "", "", "", "", ""])

    # --- Hoja 2: valoraciones ---
    ws2 = wb.create_sheet("Valoraciones")
    ws2.append(["id_especialista", "criterio_id", "criterio", "definicion",
                "valoracion_1_a_5", "observacion_si_menor_o_igual_a_3"])
    for i in range(1, N_ESPECIALISTAS + 1):
        for cid, nombre, definicion in CRITERIOS:
            ws2.append([f"E{i}", cid, nombre, definicion, "", ""])

    dv = DataValidation(type="whole", operator="between", formula1=1, formula2=5,
                        allow_blank=True, showErrorMessage=True)
    dv.error = "La valoración debe ser un entero de 1 a 5."
    dv.prompt = "1 = muy bajo, 2 = bajo, 3 = medio, 4 = alto, 5 = muy alto"
    ws2.add_data_validation(dv)
    dv.add(f"E2:E{1 + N_ESPECIALISTAS * len(CRITERIOS)}")

    # --- Hoja 3: instrucciones ---
    ws3 = wb.create_sheet("Instrucciones")
    for line in [
        ["RÚBRICA DE VALIDACIÓN — Arquitectura híbrida RAG-CAG para prospección B2B"],
        [""],
        ["Escala Likert de cinco niveles:"],
        ["1 = muy bajo", "2 = bajo", "3 = medio", "4 = alto", "5 = muy alto"],
        [""],
        ["Instrucciones:"],
        ["1. Complete primero la hoja 'Especialistas' con su perfil."],
        ["2. Marque un nivel por criterio en la hoja 'Valoraciones'."],
        ["3. Escriba una observación cuando la calificación sea 3 o menor."],
        [""],
        ["Los resultados se consolidan con estadística descriptiva y V de Aiken."],
        ["Se requieren entre 5 y 7 especialistas."],
        [""],
        ["Cálculo aplicado: V = (media - 1) / 4, con IC 95% por Penfield & Giacobbi."],
    ]:
        ws3.append(line)

    for sheet in (ws, ws2, ws3):
        sheet["A1"].font = Font(bold=True)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="DDEBF7")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        for col, width in zip("ABCDEFGH", (16, 26, 26, 22, 18, 40, 22, 18)):
            sheet.column_dimensions[col].width = width

    wb.save(TEMPLATE_XLSX)

    rows = [{"id_especialista": f"E{i}", "criterio_id": cid, "criterio": nombre,
             "definicion": d, "valoracion_1_a_5": "", "observacion_si_menor_o_igual_a_3": ""}
            for i in range(1, N_ESPECIALISTAS + 1) for cid, nombre, d in CRITERIOS]
    pd.DataFrame(rows).to_csv(TEMPLATE_CSV, index=False, encoding="utf-8")
    print(f"Plantilla XLSX → {TEMPLATE_XLSX}")
    print(f"Plantilla CSV  → {TEMPLATE_CSV}")


def aiken_v(valoraciones: list[float]) -> tuple[float, float, float]:
    """V de Aiken y su intervalo de confianza al 95% (Penfield & Giacobbi)."""
    n = len(valoraciones)
    if n == 0:
        return math.nan, math.nan, math.nan
    k = ESCALA_NIVELES - 1
    media = sum(valoraciones) / n
    V = (media - ESCALA_MIN) / k
    z = 1.96
    denom = 2 * n * k + z ** 2
    inner = 4 * n * k * V * (1 - V) + z ** 2
    lo = (2 * n * k * V + z ** 2 - z * math.sqrt(inner)) / denom
    hi = (2 * n * k * V + z ** 2 + z * math.sqrt(inner)) / denom
    # V está definida en [0, 1]; el intervalo se acota al mismo rango.
    lo = max(0.0, min(1.0, lo))
    hi = max(0.0, min(1.0, hi))
    return round(V, 4), round(lo, 4), round(hi, 4)


def compute() -> int:
    source = TEMPLATE_XLSX if TEMPLATE_XLSX.exists() else TEMPLATE_CSV
    if not source.exists():
        print("No existe la plantilla. Ejecuta primero con --plantilla.")
        return 1
    if source.suffix == ".xlsx":
        df = pd.read_excel(source, sheet_name="Valoraciones")
    else:
        df = pd.read_csv(source)

    df["valoracion_1_a_5"] = pd.to_numeric(df["valoracion_1_a_5"], errors="coerce")
    llenas = df.dropna(subset=["valoracion_1_a_5"])
    if llenas.empty:
        print("La plantilla está VACÍA: no hay valoraciones de especialistas.")
        print("Esta etapa requiere personas reales; no se generan valores.")
        print(f"Complete {source} y vuelva a ejecutar:")
        print("  python -m harness.specialist_validation --calcular")
        return 2

    n_esp = llenas["id_especialista"].nunique()
    rows = []
    for cid, nombre, _ in CRITERIOS:
        vals = llenas.loc[llenas.criterio_id == cid, "valoracion_1_a_5"].tolist()
        if not vals:
            continue
        s = pd.Series(vals)
        V, lo, hi = aiken_v(vals)
        rows.append({
            "criterio_id": cid, "criterio": nombre, "n_especialistas": len(vals),
            "media": round(float(s.mean()), 4),
            "mediana": round(float(s.median()), 4),
            "desv_estandar": round(float(s.std(ddof=1)), 4) if len(vals) > 1 else 0.0,
            "minimo": int(s.min()), "maximo": int(s.max()),
            "V_Aiken": V, "IC95_inferior": lo, "IC95_superior": hi,
        })
    todas = llenas["valoracion_1_a_5"].tolist()
    V, lo, hi = aiken_v(todas)
    rows.append({
        "criterio_id": "GLOBAL", "criterio": "Todos los criterios",
        "n_especialistas": n_esp, "media": round(float(pd.Series(todas).mean()), 4),
        "mediana": round(float(pd.Series(todas).median()), 4),
        "desv_estandar": round(float(pd.Series(todas).std(ddof=1)), 4),
        "minimo": int(min(todas)), "maximo": int(max(todas)),
        "V_Aiken": V, "IC95_inferior": lo, "IC95_superior": hi,
    })
    pd.DataFrame(rows).to_csv(RESULTS_CSV, index=False, encoding="utf-8")
    print(f"Resultados con {n_esp} especialistas → {RESULTS_CSV}")
    print(pd.DataFrame(rows).to_string(index=False))
    return 0


def main() -> int:
    args = set(sys.argv[1:])
    if "--calcular" in args:
        return compute()
    build_template()
    print("\nLa plantilla se crea VACÍA a propósito: las valoraciones deben "
          "provenir de especialistas reales.\nCuando esté completada, ejecute:")
    print("  python -m harness.specialist_validation --calcular")
    return 0


if __name__ == "__main__":
    sys.exit(main())
