"""Tablas 1-6 listas para el manuscrito.

Cada valor lleva el n de observaciones con el que se calculó. Las celdas de una
métrica no definida para una configuración se marcan como "no definida" y nunca
como 0. Se generan en CSV (para hoja de cálculo) y en Markdown (para pegar).
"""
from __future__ import annotations

import sys

import pandas as pd

from .config import DIR_METRICS, DIR_STATS, DIR_TABLES

CONFIGS = ["LLM", "RAG", "RAG-CAG"]
ND = "no definida"


def _fmt(row, dec=4) -> str:
    if row is None or len(row) == 0 or pd.isna(row.media.iloc[0]):
        return ND
    m, s, n = row.media.iloc[0], row.desv_estandar.iloc[0], int(row.n.iloc[0])
    if pd.isna(s):
        return f"{m:.{dec}f} (n={n})"
    return f"{m:.{dec}f} ± {s:.{dec}f} (n={n})"


def _pick(desc, metric, config):
    r = desc[(desc.metrica == metric) & (desc.configuracion == config)]
    return r if len(r) else None


def tabla1(desc) -> pd.DataFrame:
    filas = [
        ("Faithfulness (RAGAS)", "faithfulness", 4),
        ("Answer Relevancy (RAGAS)", "answer_relevancy", 4),
        ("Cobertura de citas", "cobertura_citas", 4),
        ("Citas válidas (proporción)", "citas_validas", 4),
        ("Recall de fuentes esperadas", "recall_fuentes_gold", 4),
    ]
    rows = []
    for label, metric, dec in filas:
        row = {"Métrica": label}
        for c in CONFIGS:
            row[c] = _fmt(_pick(desc, metric, c), dec)
        rows.append(row)
    return pd.DataFrame(rows)


def tabla2(desc) -> pd.DataFrame:
    filas = [
        ("Context Precision (RAGAS)", "context_precision"),
        ("Context Recall (RAGAS)", "context_recall"),
        ("Recall de fuentes esperadas", "recall_fuentes_gold"),
        ("Fragmentos de contexto (media)", "n_fragmentos_contexto"),
    ]
    rows = []
    for label, metric in filas:
        row = {"Métrica de recuperación": label}
        for c in CONFIGS:
            row[c] = _fmt(_pick(desc, metric, c))
        rows.append(row)
    return pd.DataFrame(rows)


def tabla3() -> pd.DataFrame:
    perf = pd.read_csv(DIR_METRICS / "performance_metrics.csv").set_index("configuracion")
    filas = [
        ("Latencia media (ms)", "latencia_media_ms", "{:,.0f}"),
        ("Latencia mediana (ms)", "latencia_mediana_ms", "{:,.0f}"),
        ("Desviación estándar (ms)", "latencia_sd_ms", "{:,.0f}"),
        ("Rango intercuartílico (ms)", "latencia_iqr_ms", "{:,.0f}"),
        ("P95 de latencia (ms)", "latencia_p95_ms", "{:,.0f}"),
        ("Latencia de recuperación (ms)", "latencia_recuperacion_media_ms", "{:,.0f}"),
        ("Latencia de generación (ms)", "latencia_generacion_media_ms", "{:,.0f}"),
        ("Recuperaciones ejecutadas (%)", "tasa_recuperacion", "{:.1%}"),
        ("Tokens promedio por consulta", "tokens_promedio", "{:,.0f}"),
        ("Tokens de entrada (media)", "tokens_entrada_promedio", "{:,.0f}"),
        ("Tokens de salida (media)", "tokens_salida_promedio", "{:,.0f}"),
        ("Entrada servida desde caché (%)", "tasa_cacheo_entrada", "{:.1%}"),
        ("Tokens totales del experimento", "tokens_totales", "{:,.0f}"),
        ("Costo promedio por consulta (USD)", "costo_promedio_usd", "${:.6f}"),
        ("Costo total experimental (USD)", "costo_total_usd", "${:.4f}"),
    ]
    rows = []
    for label, col, fmt in filas:
        row = {"Indicador": label}
        for c in CONFIGS:
            row[c] = fmt.format(perf.loc[c, col]) if c in perf.index else ND
        rows.append(row)
    n = {c: int(perf.loc[c, "n_ejecuciones"]) for c in CONFIGS if c in perf.index}
    rows.append({"Indicador": "n (ejecuciones)", **{c: str(n.get(c, 0)) for c in CONFIGS}})
    return pd.DataFrame(rows)


def tabla4() -> pd.DataFrame:
    p = pd.read_csv(DIR_METRICS / "prioritization_metrics.csv").set_index("configuracion")
    filas = [
        ("Ejecuciones con referencia", "n_ejecuciones_con_referencia", "{:.0f}"),
        ("Ejecuciones que emitieron banda", "n_evaluables_con_banda", "{:.0f}"),
        ("Sin banda emitida (%)", "tasa_sin_banda", "{:.1%}"),
        ("Accuracy", "accuracy", "{:.4f}"),
        ("Macro F1", "macro_f1", "{:.4f}"),
        ("Spearman ρ", "spearman_rho", "{:.4f}"),
        ("Spearman p", "spearman_p", "{:.4f}"),
        ("Error ordinal medio (bandas)", "error_ordinal_medio_bandas", "{:.4f}"),
    ]
    rows = []
    for label, col, fmt in filas:
        row = {"Indicador de priorización": label}
        for c in CONFIGS:
            if c not in p.index:
                row[c] = ND
                continue
            v = p.loc[c, col]
            row[c] = ND if (pd.isna(v) or v == "") else fmt.format(float(v))
        rows.append(row)
    return pd.DataFrame(rows)


def tabla5() -> pd.DataFrame:
    e = pd.read_csv(DIR_METRICS / "error_analysis.csv")
    piv_c = e.pivot(index="categoria", columns="configuracion", values="casos")
    piv_p = e.pivot(index="categoria", columns="configuracion", values="porcentaje")
    metodo = e.drop_duplicates("categoria").set_index("categoria")["metodo"]
    n = e.drop_duplicates("configuracion").set_index("configuracion")["n_ejecuciones"]

    orden = [c for c in piv_c.index if c != "TOTAL_con_algun_fallo"]
    orden = sorted(orden, key=lambda c: -piv_c.loc[c].sum())
    orden.append("TOTAL_con_algun_fallo")

    rows = []
    for cat in orden:
        row = {"Categoría de error": cat.replace("_", " "),
               "Método": metodo.get(cat, "")}
        for c in CONFIGS:
            if c in piv_c.columns:
                row[c] = f"{int(piv_c.loc[cat, c])} ({piv_p.loc[cat, c]:.1f}%)"
            else:
                row[c] = ND
        rows.append(row)
    rows.append({"Categoría de error": "n (ejecuciones)", "Método": "",
                 **{c: str(int(n.get(c, 0))) for c in CONFIGS}})
    return pd.DataFrame(rows)


def tabla6() -> pd.DataFrame:
    t = pd.read_csv(DIR_STATS / "statistical_tests.csv")
    t = t[t.prueba != "no ejecutada"].copy()
    out = t[["etiqueta", "prueba", "configuraciones", "n_pares", "estadistico",
             "p_valor", "p_ajustada", "significativo", "tamano_efecto", "tipo_efecto"]]
    out = out.rename(columns={
        "etiqueta": "Métrica", "prueba": "Prueba",
        "configuraciones": "Comparación", "n_pares": "n (pares)",
        "estadistico": "Estadístico", "p_valor": "p", "p_ajustada": "p ajustada (Holm)",
        "significativo": "Significativo (α=0,05)", "tamano_efecto": "Tamaño del efecto",
        "tipo_efecto": "Tipo",
    })
    return out


def main() -> int:
    desc = pd.read_csv(DIR_STATS / "descriptive_statistics.csv")
    tablas = {
        "tabla1_desempeno_general": ("Tabla 1. Desempeño de LLM, RAG y RAG-CAG", tabla1(desc)),
        "tabla2_metricas_recuperacion": ("Tabla 2. Métricas de recuperación", tabla2(desc)),
        "tabla3_latencia_tokens_costo": ("Tabla 3. Latencia, tokens y costo", tabla3()),
        "tabla4_priorizacion": ("Tabla 4. Desempeño de priorización", tabla4()),
        "tabla5_errores": ("Tabla 5. Análisis de errores", tabla5()),
        "tabla6_pruebas_estadisticas": ("Tabla 6. Pruebas estadísticas", tabla6()),
    }
    md_all = ["# Tablas para el manuscrito\n",
              "Todos los valores incluyen el número de observaciones (n) con el que "
              "se calcularon. \"no definida\" indica que la métrica no aplica a esa "
              "configuración, no un valor cero.\n"]
    for name, (title, df) in tablas.items():
        df.to_csv(DIR_TABLES / f"{name}.csv", index=False, encoding="utf-8")
        md_all.append(f"\n## {title}\n")
        md_all.append(df.to_markdown(index=False))
        md_all.append("")
        print(f"  {name}.csv  ({len(df)} filas)")
    (DIR_TABLES / "tablas_articulo.md").write_text("\n".join(md_all), encoding="utf-8")
    print(f"\nTablas → {DIR_TABLES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
