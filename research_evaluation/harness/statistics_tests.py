"""Estadística descriptiva e inferencial del experimento.

Diseño: las tres configuraciones responden a las MISMAS 45 consultas, así que
las observaciones son relacionadas (medidas repetidas). Se promedian primero las
3 repeticiones de cada par (consulta, configuración) para obtener una
observación por consulta y configuración, que es lo que exige un diseño de
bloques completos.

Decisión de la prueba (no se aplica una prueba solo porque esté en el guion):
  1. Se comprueba la normalidad de las DIFERENCIAS por pares con Shapiro-Wilk.
  2. Solo si las tres configuraciones tienen datos definidos para la métrica se
     ejecuta Friedman (k=3). Faithfulness, Context Precision y Context Recall no
     están definidas sin contexto recuperado, así que en esas métricas se
     compara únicamente RAG vs RAG-CAG con Wilcoxon sobre los pares completos.
  3. Si Friedman resulta significativo (alfa = 0,05) se hacen comparaciones por
     pares con Wilcoxon signed-rank y corrección de Holm-Bonferroni.
Toda decisión queda registrada en la columna `decision` del CSV de salida.
"""
from __future__ import annotations

import csv
import itertools
import json
import sys

import numpy as np
import pandas as pd
from scipy import stats

from .config import DIR_METRICS, DIR_RAW, DIR_STATS

ALPHA = 0.05
CONFIGS = ["LLM", "RAG", "RAG-CAG"]

OUT_TESTS = DIR_STATS / "statistical_tests.csv"
OUT_DESC = DIR_STATS / "descriptive_statistics.csv"
OUT_SUMMARY = DIR_METRICS / "metrics_summary.csv"
OUT_PERF = DIR_METRICS / "performance_metrics.csv"


def load() -> pd.DataFrame:
    raw = pd.read_csv(DIR_RAW / "experiments_raw.csv")
    met = pd.read_csv(DIR_METRICS / "rag_metrics.csv")
    df = raw.merge(
        # `n_citas` ya viene en los datos crudos; sin excluirla aquí el merge la
        # duplicaría como n_citas_x / n_citas_y y rompería las métricas derivadas.
        met.drop(columns=[c for c in ("tipo", "configuracion", "repeticion",
                                      "query_id", "abstencion", "n_citas")
                          if c in met.columns]),
        on="run_id", how="left",
    )

    # --- métricas derivadas ------------------------------------------
    # Una configuración que se abstiene siempre nunca comete errores, pero
    # tampoco sirve. `respuesta_util` es la métrica que no premia esa
    # inutilidad: la ejecución respondió de forma sustantiva Y no se le detectó
    # ningún fallo. `abstencion_correcta` es su complemento honesto: abstenerse
    # cuando efectivamente no se disponía del documento necesario.
    det = DIR_METRICS / "error_analysis_detail.csv"
    if det.exists():
        e = pd.read_csv(det)[["run_id", "algun_fallo", "abstencion_incorrecta"]]
        df = df.merge(e, on="run_id", how="left")
        df["algun_fallo"] = df["algun_fallo"].fillna(False).astype(bool)
        df["abstencion_incorrecta"] = df["abstencion_incorrecta"].fillna(False).astype(bool)
    else:
        df["algun_fallo"] = False
        df["abstencion_incorrecta"] = False
    df["abstencion"] = df["abstencion"].astype(bool)
    df["respuesta_util"] = (~df["abstencion"]) & (~df["algun_fallo"])
    df["abstencion_correcta"] = df["abstencion"] & (~df["abstencion_incorrecta"])
    df["respuesta_sin_respaldo"] = (~df["abstencion"]) & (df["n_citas"].fillna(0) == 0)
    return df


METRICS = {
    "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer Relevancy",
    "context_precision": "Context Precision",
    "context_recall": "Context Recall",
    "cobertura_citas": "Cobertura de citas",
    "citas_validas": "Citas válidas",
    "recall_fuentes_gold": "Recall de fuentes esperadas",
    "respuesta_util": "Respuesta útil (responde y sin fallo)",
    "abstencion": "Tasa de abstención",
    "abstencion_correcta": "Tasa de abstención correcta",
    "respuesta_sin_respaldo": "Respuestas sin respaldo (sin cita)",
    "n_fragmentos_contexto": "Fragmentos de contexto",
    "n_documentos_recuperados": "Documentos recuperados",
    "latencia_total_ms": "Latencia total (ms)",
    "latencia_recuperacion_ms": "Latencia de recuperación (ms)",
    "latencia_generacion_ms": "Latencia de generación (ms)",
    "total_tokens": "Tokens totales",
    "input_tokens": "Tokens de entrada",
    "output_tokens": "Tokens de salida",
    "costo_usd": "Costo (USD)",
}


def _numeric(s: pd.Series) -> pd.Series:
    """Serie en coma flotante. Las métricas derivadas son booleanas y numpy no
    admite cuantiles sobre booleanos, así que se convierten explícitamente."""
    out = pd.to_numeric(s, errors="coerce")
    return out.astype(float) if out.dtype == bool else out.astype("float64")


def _iqr(s: pd.Series) -> float:
    s = s.dropna()
    if s.empty:
        return float("nan")
    return float(s.quantile(0.75) - s.quantile(0.25))


def descriptives(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for metric, label in METRICS.items():
        if metric not in df.columns:
            continue
        for config in CONFIGS:
            s = _numeric(df.loc[df.configuracion == config, metric])
            valid = s.dropna()
            rows.append({
                "metrica": metric, "etiqueta": label, "configuracion": config,
                "n": int(valid.shape[0]),
                "n_total_ejecuciones": int(s.shape[0]),
                "media": round(float(valid.mean()), 6) if len(valid) else np.nan,
                "mediana": round(float(valid.median()), 6) if len(valid) else np.nan,
                "desv_estandar": round(float(valid.std(ddof=1)), 6) if len(valid) > 1 else np.nan,
                "iqr": round(_iqr(valid), 6) if len(valid) else np.nan,
                "min": round(float(valid.min()), 6) if len(valid) else np.nan,
                "max": round(float(valid.max()), 6) if len(valid) else np.nan,
                "p95": round(float(valid.quantile(0.95)), 6) if len(valid) >= 20 else np.nan,
            })
    return pd.DataFrame(rows)


def paired_matrix(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Una fila por consulta, una columna por configuración (media de repeticiones)."""
    sub = df[["query_id", "configuracion", metric]].copy()
    sub[metric] = _numeric(sub[metric])
    return sub.pivot_table(index="query_id", columns="configuracion",
                           values=metric, aggfunc="mean")


def holm(pvals: list[float]) -> list[float]:
    """Corrección de Holm-Bonferroni; devuelve p ajustadas en el orden original."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = (m - rank) * pvals[idx]
        running = max(running, val)
        adj[idx] = min(1.0, running)
    return adj


def run_tests(df: pd.DataFrame) -> list[dict]:
    out: list[dict] = []
    for metric, label in METRICS.items():
        if metric not in df.columns:
            continue
        mat = paired_matrix(df, metric)
        present = [c for c in CONFIGS if c in mat.columns and mat[c].notna().any()]

        # --- normalidad de las diferencias por pares (para documentar la decisión) ---
        normal_flags = []
        for a, b in itertools.combinations(present, 2):
            pair = mat[[a, b]].dropna()
            if len(pair) >= 3:
                diff = pair[a] - pair[b]
                if float(diff.std(ddof=1) or 0) == 0:
                    normal_flags.append((f"{a} vs {b}", None, "diferencias constantes"))
                else:
                    W, p = stats.shapiro(diff)
                    normal_flags.append((f"{a} vs {b}", round(float(p), 6),
                                         "normal" if p > ALPHA else "no normal"))
        normalidad = json.dumps(
            [{"par": n, "shapiro_p": p, "veredicto": v} for n, p, v in normal_flags],
            ensure_ascii=False,
        )

        # --- ¿es aplicable Friedman con k=3? ---
        complete = mat[present].dropna() if len(present) == 3 else pd.DataFrame()
        if len(present) == 3 and len(complete) >= 6:
            chi2, p = stats.friedmanchisquare(*[complete[c].values for c in present])
            # Kendall's W como tamaño del efecto para Friedman.
            n, k = complete.shape
            kendall_w = float(chi2) / (n * (k - 1)) if n and k > 1 else np.nan
            decision = (
                f"Friedman aplicado: las 3 configuraciones tienen valores definidos "
                f"en {n} consultas pareadas. Datos ordinales/no garantizados normales "
                f"→ prueba no paramétrica de medidas repetidas."
            )
            out.append({
                "metrica": metric, "etiqueta": label, "prueba": "Friedman",
                "configuraciones": " vs ".join(present), "n_pares": int(n),
                "estadistico": round(float(chi2), 6), "p_valor": round(float(p), 8),
                "p_ajustada": "", "significativo": bool(p < ALPHA),
                "tamano_efecto": round(kendall_w, 6), "tipo_efecto": "Kendall W",
                "normalidad_shapiro": normalidad, "decision": decision,
            })
            if p < ALPHA:
                pairs, stats_, ps = [], [], []
                for a, b in itertools.combinations(present, 2):
                    pair = complete[[a, b]].dropna()
                    if (pair[a] - pair[b]).abs().sum() == 0:
                        pairs.append((a, b)); stats_.append(np.nan); ps.append(1.0)
                        continue
                    W, pw = stats.wilcoxon(pair[a], pair[b], zero_method="wilcox")
                    pairs.append((a, b)); stats_.append(float(W)); ps.append(float(pw))
                adj = holm(ps)
                for (a, b), W, pw, pa in zip(pairs, stats_, ps, adj):
                    pair = complete[[a, b]].dropna()
                    diff = pair[a] - pair[b]
                    r = float(abs(diff.mean()) / diff.std(ddof=1)) if diff.std(ddof=1) else np.nan
                    out.append({
                        "metrica": metric, "etiqueta": label,
                        "prueba": "Wilcoxon signed-rank (post-hoc)",
                        "configuraciones": f"{a} vs {b}", "n_pares": int(len(pair)),
                        "estadistico": round(W, 6) if W == W else "",
                        "p_valor": round(pw, 8), "p_ajustada": round(pa, 8),
                        "significativo": bool(pa < ALPHA),
                        "tamano_efecto": round(r, 6) if r == r else "",
                        "tipo_efecto": "d de Cohen (pareada)",
                        "normalidad_shapiro": normalidad,
                        "decision": "Post-hoc tras Friedman significativo; "
                                    "corrección de Holm-Bonferroni sobre 3 comparaciones.",
                    })
        else:
            # Friedman no aplicable: se compara solo el par con datos definidos.
            motivo = (
                "Friedman NO aplicable: la métrica no está definida para todas las "
                "configuraciones (requiere contexto recuperado, que LLM nunca tiene y "
                "RAG-CAG no siempre)." if len(present) < 3 else
                f"Friedman NO aplicable: solo {len(complete)} consultas tienen valor "
                "definido en las tres configuraciones."
            )
            candidatos = [c for c in present if c != "LLM"] or present
            done = False
            for a, b in itertools.combinations(candidatos, 2):
                pair = mat[[a, b]].dropna()
                if len(pair) < 6:
                    continue
                if (pair[a] - pair[b]).abs().sum() == 0:
                    W, pw = np.nan, 1.0
                else:
                    W, pw = stats.wilcoxon(pair[a], pair[b], zero_method="wilcox")
                diff = pair[a] - pair[b]
                r = float(abs(diff.mean()) / diff.std(ddof=1)) if diff.std(ddof=1) else np.nan
                out.append({
                    "metrica": metric, "etiqueta": label,
                    "prueba": "Wilcoxon signed-rank (par único)",
                    "configuraciones": f"{a} vs {b}", "n_pares": int(len(pair)),
                    "estadistico": round(float(W), 6) if W == W else "",
                    "p_valor": round(float(pw), 8), "p_ajustada": "",
                    "significativo": bool(pw < ALPHA),
                    "tamano_efecto": round(r, 6) if r == r else "",
                    "tipo_efecto": "d de Cohen (pareada)",
                    "normalidad_shapiro": normalidad,
                    "decision": motivo + " Se compara el único par con datos suficientes; "
                                "sin corrección múltiple porque es una sola comparación.",
                })
                done = True
            if not done:
                out.append({
                    "metrica": metric, "etiqueta": label, "prueba": "no ejecutada",
                    "configuraciones": " vs ".join(present), "n_pares": 0,
                    "estadistico": "", "p_valor": "", "p_ajustada": "",
                    "significativo": False, "tamano_efecto": "", "tipo_efecto": "",
                    "normalidad_shapiro": normalidad,
                    "decision": motivo + " No hay pares suficientes (n>=6) para una "
                                "prueba con potencia mínima.",
                })
    return out


def performance(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for config in CONFIGS:
        sub = df[df.configuracion == config]
        lat = pd.to_numeric(sub.latencia_total_ms, errors="coerce").dropna()
        rec = pd.to_numeric(sub.latencia_recuperacion_ms, errors="coerce").dropna()
        gen = pd.to_numeric(sub.latencia_generacion_ms, errors="coerce").dropna()
        tot = pd.to_numeric(sub.total_tokens, errors="coerce").dropna()
        inp = pd.to_numeric(sub.input_tokens, errors="coerce").dropna()
        outp = pd.to_numeric(sub.output_tokens, errors="coerce").dropna()
        cch = pd.to_numeric(sub.cached_input_tokens, errors="coerce").dropna()
        cost = pd.to_numeric(sub.costo_usd, errors="coerce").dropna()
        rows.append({
            "configuracion": config, "n_ejecuciones": int(len(sub)),
            "latencia_media_ms": round(float(lat.mean()), 2),
            "latencia_mediana_ms": round(float(lat.median()), 2),
            "latencia_sd_ms": round(float(lat.std(ddof=1)), 2),
            "latencia_iqr_ms": round(_iqr(lat), 2),
            "latencia_p95_ms": round(float(lat.quantile(0.95)), 2),
            "latencia_recuperacion_media_ms": round(float(rec.mean()), 2),
            "latencia_generacion_media_ms": round(float(gen.mean()), 2),
            "recuperaciones_ejecutadas": int(sub.recuperacion_ejecutada.sum()),
            "tasa_recuperacion": round(float(sub.recuperacion_ejecutada.mean()), 4),
            "tokens_promedio": round(float(tot.mean()), 2),
            "tokens_totales": int(tot.sum()),
            "tokens_entrada_promedio": round(float(inp.mean()), 2),
            "tokens_salida_promedio": round(float(outp.mean()), 2),
            "tokens_cacheados_promedio": round(float(cch.mean()), 2),
            "tasa_cacheo_entrada": round(float(cch.sum() / inp.sum()), 4) if inp.sum() else 0.0,
            "costo_promedio_usd": round(float(cost.mean()), 8),
            "costo_total_usd": round(float(cost.sum()), 6),
        })
    return pd.DataFrame(rows)


def summary(desc: pd.DataFrame) -> pd.DataFrame:
    keep = ["faithfulness", "answer_relevancy", "context_precision", "context_recall",
            "cobertura_citas", "citas_validas", "recall_fuentes_gold",
            "latencia_total_ms", "total_tokens", "costo_usd"]
    d = desc[desc.metrica.isin(keep)].copy()
    d["valor_reportable"] = d.apply(
        lambda r: "" if pd.isna(r.media) else f"{r.media:.4f} ± {r.desv_estandar:.4f} (n={r.n})"
        if not pd.isna(r.desv_estandar) else f"{r.media:.4f} (n={r.n})", axis=1)
    return d


def main() -> int:
    df = load()
    print(f"Ejecuciones cargadas: {len(df)}")

    desc = descriptives(df)
    desc.to_csv(OUT_DESC, index=False, encoding="utf-8")
    print(f"Descriptivos → {OUT_DESC}")

    perf = performance(df)
    perf.to_csv(OUT_PERF, index=False, encoding="utf-8")
    print(f"Rendimiento → {OUT_PERF}")

    summary(desc).to_csv(OUT_SUMMARY, index=False, encoding="utf-8")
    print(f"Resumen de métricas → {OUT_SUMMARY}")

    tests = run_tests(df)
    names = ["metrica", "etiqueta", "prueba", "configuraciones", "n_pares",
             "estadistico", "p_valor", "p_ajustada", "significativo",
             "tamano_efecto", "tipo_efecto", "normalidad_shapiro", "decision"]
    with OUT_TESTS.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=names)
        w.writeheader()
        w.writerows(tests)
    print(f"Pruebas estadísticas → {OUT_TESTS} ({len(tests)} filas)")

    print("\nRendimiento por configuración:")
    print(perf[["configuracion", "latencia_media_ms", "latencia_mediana_ms",
                "latencia_p95_ms", "tokens_promedio", "tasa_recuperacion",
                "costo_promedio_usd"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
