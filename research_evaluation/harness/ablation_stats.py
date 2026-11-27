"""Estadística del estudio de ablación (C0..C5) — respuesta al editor de IJDSA.

    python -m harness.ablation_stats
    python -m harness.ablation_stats --permitir-incompletos   # solo para inspección

Responde a cuatro objeciones concretas del editor:

1. "El diseño no aísla la contribución del mecanismo híbrido": se prueban
   contrastes PLANIFICADOS entre condiciones que difieren en un solo
   componente (ver `CONTRASTS`), no un ómnibus contra todo.
2. "Promedios calculados con distinto número de muestras": para cada métrica se
   usan solo las consultas con dato en TODAS las condiciones comparadas, así que
   n es idéntico en cada celda. Además, por defecto el script se niega a correr
   si queda alguna fila con el juez fallido.
3. "El control LLM-only se abstiene siempre e infla la significancia": C0 se
   reporta solo de forma descriptiva y NO entra en Friedman ni en los contrastes.
4. "Faithfulness / Answer Relevancy no difieren": se reportan tamaños de efecto
   con IC bootstrap al 95 %, para poder afirmar equivalencia práctica (o no) en
   lugar de solo "no significativo".

Unidad de análisis: la consulta. Se promedian las repeticiones de cada par
(consulta, condición) antes de probar, como exige un diseño de bloques.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd
from scipy import stats

from .config import DIR_ABL_METRICS, DIR_ABL_RAW, DIR_ABL_STATS, DIR_ABLATION

ALPHA = 0.05
N_BOOT = 10_000
SEED = 20261002

REFERENCE = "C0_LLM"
INFERENTIAL = ["C1_RAG", "C2_RAG_COND", "C3_CAG", "C4_CAG_RAGDYN", "C5_RAG_CAG"]
ALL_CONFIGS = [REFERENCE, *INFERENTIAL]

# (a, b, qué componente aísla). Diferencia reportada = b - a.
CONTRASTS = [
    ("C2_RAG_COND", "C5_RAG_CAG", "precarga CAG (frente a recuperar lo estable)"),
    ("C4_CAG_RAGDYN", "C5_RAG_CAG", "enrutador"),
    ("C3_CAG", "C5_RAG_CAG", "recuperación dinámica"),
    ("C1_RAG", "C2_RAG_COND", "enrutador + filtros por metadata, sin CAG"),
    ("C1_RAG", "C5_RAG_CAG", "efecto total del mecanismo híbrido"),
]

QUALITY = ["faithfulness", "answer_relevancy", "context_precision", "context_recall",
           "recall_fuentes_dinamicas", "citas_validas", "abstencion"]
EFFICIENCY = ["latencia_total_ms", "router_latency_ms", "latencia_recuperacion_ms",
              "total_tokens", "contexto_chars", "costo_usd"]
METRICS = QUALITY + EFFICIENCY


def load() -> pd.DataFrame:
    raw_p = DIR_ABL_RAW / "experiments_raw.csv"
    met_p = DIR_ABL_METRICS / "rag_metrics.csv"
    if not raw_p.exists() or not met_p.exists():
        raise SystemExit("Faltan datos del estudio de ablación. Ejecuta antes:\n"
                         "  python -m harness.run_experiment --estudio ablacion\n"
                         "  python -m harness.metrics_rag --estudio ablacion")
    raw = pd.read_csv(raw_p)
    met = pd.read_csv(met_p)
    keep_raw = ["run_id", "router_decision", "recuperacion_ejecutada",
                *[m for m in EFFICIENCY if m in raw.columns]]
    df = met.merge(raw[keep_raw], on="run_id", how="left")
    df["abstencion"] = df["abstencion"].astype(str).str.lower().isin(["true", "1"]).astype(float)
    for m in METRICS:
        df[m] = pd.to_numeric(df[m], errors="coerce")
    return df[df["configuracion"].isin(ALL_CONFIGS)]


def completeness(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cfg, g in df.groupby("configuracion"):
        err = g["error_metrica"].fillna("")
        rows.append({
            "configuracion": cfg,
            "ejecuciones": len(g),
            "consultas": g["query_id"].nunique(),
            "errores_ejecucion": int(g["error_ejecucion"].fillna("").astype(bool).sum()),
            "fallos_juez": int(((err != "") & (err != "ejecución sin respuesta")).sum()),
            **{f"n_{m}": int(g[m].notna().sum()) for m in QUALITY},
        })
    return pd.DataFrame(rows).set_index("configuracion").reindex(ALL_CONFIGS).reset_index()


def per_query(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Matriz consulta × condición con la media de las repeticiones."""
    return df.pivot_table(index="query_id", columns="configuracion",
                          values=metric, aggfunc="mean")


def descriptives(df: pd.DataFrame, by_tipo: bool = False) -> pd.DataFrame:
    keys = ["tipo", "configuracion"] if by_tipo else ["configuracion"]
    rows = []
    for key, g in df.groupby(keys):
        key = key if isinstance(key, tuple) else (key,)
        base = dict(zip(keys, key))
        for m in METRICS:
            s = g.groupby("query_id")[m].mean().dropna()
            rows.append({**base, "metrica": m, "n_consultas": len(s),
                         "media": s.mean(), "de": s.std(ddof=1),
                         "mediana": s.median()})
    return pd.DataFrame(rows)


def holm(pvals: list[float]) -> list[float]:
    order = np.argsort(pvals)
    m = len(pvals)
    adj = np.empty(m)
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, (m - rank) * pvals[idx])
        adj[idx] = min(1.0, running)
    return adj.tolist()


def _boot_ci(diff: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    idx = rng.integers(0, len(diff), size=(N_BOOT, len(diff)))
    means = diff[idx].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _rank_biserial(diff: np.ndarray) -> float:
    d = diff[diff != 0]
    if len(d) == 0:
        return 0.0
    ranks = stats.rankdata(np.abs(d))
    return float((ranks[d > 0].sum() - ranks[d < 0].sum()) / ranks.sum())


def tests(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(SEED)
    omni, contr = [], []
    for m in METRICS:
        mat = per_query(df, m).reindex(columns=INFERENTIAL)
        # Mismo n en todas las celdas: solo consultas con dato en las 5 condiciones.
        complete = mat.dropna()
        n = len(complete)
        row = {"metrica": m, "n_consultas": n, "k": len(INFERENTIAL)}
        if n >= 5 and complete.nunique().sum() > len(INFERENTIAL):
            chi2, p = stats.friedmanchisquare(*[complete[c].values for c in INFERENTIAL])
            row.update(chi2=chi2, p=p, kendall_w=chi2 / (n * (len(INFERENTIAL) - 1)))
        else:
            row.update(chi2=np.nan, p=np.nan, kendall_w=np.nan,
                       nota="sin variación o n insuficiente")
        omni.append(row)

        ps, block = [], []
        for a, b, what in CONTRASTS:
            diff = (complete[b] - complete[a]).to_numpy(dtype=float)
            r = {"metrica": m, "contraste": f"{b} − {a}", "aisla": what,
                 "n_consultas": n,
                 "media_a": complete[a].mean(), "media_b": complete[b].mean(),
                 "dif_media": diff.mean() if n else np.nan}
            if n >= 5 and np.any(diff != 0):
                w = stats.wilcoxon(diff, zero_method="wilcox")
                sd = diff.std(ddof=1)
                lo, hi = _boot_ci(diff, rng)
                r.update(W=w.statistic, p=w.pvalue,
                         d_z=diff.mean() / sd if sd > 0 else np.nan,
                         r_rb=_rank_biserial(diff), ic95_lo=lo, ic95_hi=hi)
            else:
                r.update(W=np.nan, p=1.0 if n else np.nan, d_z=0.0, r_rb=0.0,
                         ic95_lo=0.0, ic95_hi=0.0)
            ps.append(r["p"])
            block.append(r)
        valid = [i for i, p in enumerate(ps) if not np.isnan(p)]
        adj = holm([ps[i] for i in valid]) if valid else []
        for i, r in enumerate(block):
            r["p_holm"] = adj[valid.index(i)] if i in valid else np.nan
            r["significativo"] = bool(r["p_holm"] < ALPHA) if not np.isnan(r["p_holm"]) else False
        contr.extend(block)
    return pd.DataFrame(omni), pd.DataFrame(contr)


def router_agreement(df: pd.DataFrame) -> pd.DataFrame:
    """¿El enrutador decide igual en C2 y C5? Si no, C2 vs C5 no aísla solo CAG."""
    g = df[df["configuracion"].isin(["C2_RAG_COND", "C5_RAG_CAG"])]
    piv = g.pivot_table(index=["query_id", "repeticion"], columns="configuracion",
                        values="router_decision", aggfunc="first").dropna()
    same = (piv["C2_RAG_COND"] == piv["C5_RAG_CAG"]) if len(piv) else pd.Series(dtype=bool)
    return pd.DataFrame([{
        "pares": len(piv), "coinciden": int(same.sum()),
        "proporcion": float(same.mean()) if len(piv) else np.nan,
    }])


def _fmt(x, nd=3):
    return "—" if pd.isna(x) else f"{x:.{nd}f}"


def report(comp, desc, omni, contr, agree) -> str:
    out = ["# Estudio de ablación RAG-CAG", "",
           "Generado por `python -m harness.ablation_stats`. Unidad de análisis: la "
           "consulta (media de las repeticiones). C0_LLM es solo referencia "
           "descriptiva y no entra en las pruebas.", "",
           "## Completitud", "",
           comp.to_markdown(index=False), "",
           "## Medias por condición (calidad)", ""]
    q = desc[desc["metrica"].isin(QUALITY)].pivot(index="metrica",
                                                  columns="configuracion", values="media")
    out += [q.reindex(columns=ALL_CONFIGS).map(_fmt).to_markdown(), "",
            "## Medias por condición (eficiencia)", ""]
    e = desc[desc["metrica"].isin(EFFICIENCY)].pivot(index="metrica",
                                                     columns="configuracion", values="media")
    e = e.reindex(columns=ALL_CONFIGS)
    e = e.apply(lambda row: row.map(lambda x: _fmt(x, 6 if row.name == "costo_usd" else 1)),
                axis=1)
    out += [e.to_markdown(), "",
            "## Friedman (C1..C5, n idéntico por métrica)", "",
            omni.map(lambda x: _fmt(x, 4) if isinstance(x, float) else x).to_markdown(index=False),
            "", "## Contrastes planificados (Wilcoxon pareado, Holm por métrica)", ""]
    cols = ["metrica", "contraste", "aisla", "n_consultas", "dif_media", "ic95_lo",
            "ic95_hi", "d_z", "r_rb", "p", "p_holm", "significativo"]
    out += [contr[cols].map(lambda x: _fmt(x, 4) if isinstance(x, float) else x)
            .to_markdown(index=False), "",
            "## Coincidencia del enrutador entre C2 y C5", "",
            agree.to_markdown(index=False), "",
            "Si la coincidencia no es 1,0, parte de la diferencia C2–C5 se debe a "
            "decisiones de enrutado distintas y no solo a la precarga."]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--permitir-incompletos", action="store_true",
                    help="calcula aunque queden filas con el juez fallido")
    args = ap.parse_args()

    df = load()
    comp = completeness(df)
    comp.to_csv(DIR_ABL_STATS / "completitud.csv", index=False)
    print(comp.to_string(index=False))
    if comp["fallos_juez"].fillna(0).sum() and not args.permitir_incompletos:
        print("\nHay filas con el juez fallido. Ejecuta\n"
              "  python -m harness.metrics_rag --estudio ablacion --reintentar-fallidas\n"
              "hasta que no quede ninguna (o usa --permitir-incompletos para inspeccionar).")
        return 2

    desc = descriptives(df)
    desc.to_csv(DIR_ABL_STATS / "descriptivos.csv", index=False)
    descriptives(df, by_tipo=True).to_csv(DIR_ABL_STATS / "descriptivos_por_tipo.csv",
                                          index=False)
    omni, contr = tests(df)
    omni.to_csv(DIR_ABL_STATS / "friedman.csv", index=False)
    contr.to_csv(DIR_ABL_STATS / "contrastes.csv", index=False)
    agree = router_agreement(df)
    agree.to_csv(DIR_ABL_STATS / "coincidencia_enrutador.csv", index=False)

    md = DIR_ABLATION / "REPORTE_ABLACION.md"
    md.write_text(report(comp, desc, omni, contr, agree), encoding="utf-8")
    print(f"\nResultados en {DIR_ABL_STATS}\nReporte: {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
