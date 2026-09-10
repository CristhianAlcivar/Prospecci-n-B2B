"""Desempeño de la priorización comercial por configuración.

Compara la banda que CADA configuración generó (línea `PRIORIDAD:` de su
respuesta) contra la clasificación de referencia de la consulta.

Sobre la referencia (y su limitación, que se declara en el reporte): la banda de
referencia se calcula con la política determinista del prototipo
(`AccountScoringPolicy`) sobre los datos reales de cada empresa. Es una
referencia BASADA EN REGLAS, no un etiquetado por especialistas humanos. Por
tanto mide si una configuración es capaz de recuperar y aplicar la regla de
negocio documentada, no si la regla es comercialmente acertada. El etiquetado
humano es la etapa de validación con especialistas, todavía pendiente.

Métricas: accuracy, macro F1 y correlación de Spearman entre la banda generada y
la de referencia, tratando las bandas como una escala ordinal (C=1 … A+=4).
"""
from __future__ import annotations

import csv
import sys

import numpy as np
import pandas as pd
from scipy import stats

from .config import DIR_METRICS, DIR_RAW
from .queries import all_queries

OUT = DIR_METRICS / "prioritization_metrics.csv"
OUT_CONF = DIR_METRICS / "prioritization_confusion.csv"

ORDINAL = {"C": 1, "B": 2, "A": 3, "A+": 4}
BANDS = ["C", "B", "A", "A+"]
CONFIGS = ["LLM", "RAG", "RAG-CAG"]


def macro_f1(y_true: list[str], y_pred: list[str], labels: list[str]) -> tuple[float, dict]:
    per = {}
    f1s = []
    for lab in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        support = sum(1 for t in y_true if t == lab)
        per[lab] = {"precision": round(prec, 4), "recall": round(rec, 4),
                    "f1": round(f1, 4), "soporte": support}
        # Solo las clases presentes en la referencia entran en la macro media:
        # promediar un F1 = 0 de una clase que nunca aparece hunde la métrica
        # sin que ello signifique un error del sistema.
        if support > 0:
            f1s.append(f1)
    return (round(float(np.mean(f1s)), 4) if f1s else float("nan")), per


def main() -> int:
    df = pd.read_csv(DIR_RAW / "experiments_raw.csv")
    qmap = {q.query_id: q for q in all_queries()}
    ref = {qid: q.prioridad_referencia for qid, q in qmap.items() if q.prioridad_referencia}
    print(f"Consultas con clasificación de referencia: {len(ref)} "
          f"({', '.join(sorted(ref))})")

    rows, conf_rows = [], []
    for config in CONFIGS:
        sub = df[(df.configuracion == config) & (df.query_id.isin(ref))].copy()
        sub["referencia"] = sub.query_id.map(ref)
        sub["generada"] = sub.prioridad_generada.fillna("NA").astype(str).str.upper()

        n_total = len(sub)
        # "NA" = el modelo no emitió banda. Se cuenta aparte y se excluye de
        # accuracy/F1/Spearman, porque no es una clasificación errónea sino una
        # ausencia de clasificación; contarla como error mezclaría dos fallos
        # distintos. Su porcentaje se reporta como `tasa_sin_banda`.
        evaluables = sub[sub.generada.isin(BANDS)]
        n_eval = len(evaluables)
        y_true = evaluables.referencia.tolist()
        y_pred = evaluables.generada.tolist()

        if n_eval:
            acc = sum(1 for t, p in zip(y_true, y_pred) if t == p) / n_eval
            f1, per = macro_f1(y_true, y_pred, BANDS)
            xs = [ORDINAL[t] for t in y_true]
            ys = [ORDINAL[p] for p in y_pred]
            if len(set(xs)) > 1 and len(set(ys)) > 1:
                rho, pval = stats.spearmanr(xs, ys)
            else:
                rho, pval = float("nan"), float("nan")
            # Error ordinal medio: cuántas bandas se desvía en promedio.
            mae = float(np.mean([abs(ORDINAL[t] - ORDINAL[p])
                                 for t, p in zip(y_true, y_pred)]))
        else:
            acc = f1 = rho = pval = mae = float("nan")
            per = {}

        n_niveles_ref = len(set(y_true))
        n_niveles_gen = len(set(y_pred))
        # Con dos niveles distintos o menos, una rho de Spearman de 1,0 es un
        # artefacto del diseño y no evidencia de acuerdo: se marca para que no
        # se lea como un resultado fuerte.
        aviso = ""
        if n_eval and min(n_niveles_ref, n_niveles_gen) <= 2:
            aviso = (f"Spearman poco informativa: solo {n_niveles_ref} niveles en la "
                     f"referencia y {n_niveles_gen} en lo generado, con n={n_eval}.")
        if n_eval and n_eval < 15:
            aviso += (f" Muestra pequeña (n={n_eval}): los intervalos de estas "
                      "métricas son amplios.")

        rows.append({
            "configuracion": config,
            "n_ejecuciones_con_referencia": n_total,
            "n_evaluables_con_banda": n_eval,
            "n_niveles_referencia": n_niveles_ref,
            "n_niveles_generados": n_niveles_gen,
            "aviso_interpretacion": aviso.strip(),
            "tasa_sin_banda": round(1 - n_eval / n_total, 4) if n_total else np.nan,
            "accuracy": round(acc, 4) if acc == acc else "",
            "macro_f1": f1 if f1 == f1 else "",
            "spearman_rho": round(float(rho), 4) if rho == rho else "",
            "spearman_p": round(float(pval), 6) if pval == pval else "",
            "error_ordinal_medio_bandas": round(mae, 4) if mae == mae else "",
            "detalle_por_banda": str(per),
            "nota_referencia": "Referencia basada en reglas (AccountScoringPolicy "
                               "del prototipo sobre datos reales), no etiquetado humano.",
        })

        for t in BANDS:
            for p in BANDS + ["NA"]:
                c = sum(1 for a, b in zip(sub.referencia, sub.generada)
                        if a == t and b == p)
                if c:
                    conf_rows.append({"configuracion": config, "referencia": t,
                                      "generada": p, "casos": c})

    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with OUT_CONF.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["configuracion", "referencia", "generada", "casos"])
        w.writeheader(); w.writerows(conf_rows)

    print(f"\nDesempeño de priorización → {OUT}")
    print(pd.DataFrame(rows)[[
        "configuracion", "n_evaluables_con_banda", "tasa_sin_banda", "accuracy",
        "macro_f1", "spearman_rho", "error_ordinal_medio_bandas"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
