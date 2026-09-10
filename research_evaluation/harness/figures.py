"""Figuras del artículo en PNG a 300 dpi.

Cada figura declara en su pie el n real de observaciones usadas. Las métricas
que no están definidas para una configuración (Faithfulness, Context Precision y
Context Recall en LLM, que no recupera nada) se dibujan como barra ausente con
la etiqueta "no definida", nunca como cero.
"""
from __future__ import annotations

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .config import DIR_FIGURES, DIR_METRICS, DIR_STATS  # noqa: E402

plt.rcParams.update({
    "figure.dpi": 300, "savefig.dpi": 300, "font.size": 10,
    "axes.titlesize": 11, "axes.labelsize": 10, "axes.grid": True,
    "grid.alpha": 0.25, "grid.linestyle": "--", "axes.axisbelow": True,
    "figure.autolayout": False,
})

CONFIGS = ["LLM", "RAG", "RAG-CAG"]
COLORS = {"LLM": "#9aa5b1", "RAG": "#2f7ed8", "RAG-CAG": "#1f9d55"}


def _desc() -> pd.DataFrame:
    return pd.read_csv(DIR_STATS / "descriptive_statistics.csv")


def _bar(ax, desc, metric, title, ylabel, *, pct=False, ylim=None):
    sub = desc[desc.metrica == metric].set_index("configuracion")
    means, sds, ns, present = [], [], [], []
    for c in CONFIGS:
        if c in sub.index and not pd.isna(sub.loc[c, "media"]):
            means.append(float(sub.loc[c, "media"]))
            sd = sub.loc[c, "desv_estandar"]
            sds.append(0.0 if pd.isna(sd) else float(sd))
            ns.append(int(sub.loc[c, "n"]))
            present.append(True)
        else:
            means.append(np.nan); sds.append(0.0); ns.append(0); present.append(False)

    x = np.arange(len(CONFIGS))
    for i, c in enumerate(CONFIGS):
        if present[i]:
            ax.bar(x[i], means[i], yerr=sds[i], capsize=4, color=COLORS[c],
                   edgecolor="black", linewidth=0.6, width=0.6)
            top = means[i] + sds[i]
            ax.text(x[i], top + (0.02 * (ylim[1] if ylim else max(means))),
                    f"{means[i]:.3f}" if pct else f"{means[i]:,.0f}",
                    ha="center", va="bottom", fontsize=9, fontweight="bold")
        else:
            ax.text(x[i], (ylim[1] * 0.05 if ylim else 0), "no definida",
                    ha="center", va="bottom", fontsize=9, style="italic", color="#777")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(CONFIGS, ns)])
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    if ylim:
        ax.set_ylim(*ylim)


def fig_quality(desc):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    _bar(axes[0], desc, "faithfulness", "Faithfulness (RAGAS)", "Puntuación 0-1",
         pct=True, ylim=(0, 1.15))
    _bar(axes[1], desc, "answer_relevancy", "Answer Relevancy (RAGAS)",
         "Puntuación 0-1", pct=True, ylim=(0, 1.15))
    fig.suptitle("Calidad de la respuesta por configuración (media ± DE)", y=0.99)
    fig.tight_layout(rect=(0, 0.03, 1, 0.96))
    fig.savefig(DIR_FIGURES / "fig1_faithfulness_relevancy.png", bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    _bar(ax, desc, "faithfulness", "Faithfulness (RAGAS)", "Puntuación 0-1",
         pct=True, ylim=(0, 1.15))
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig1a_faithfulness.png", bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    _bar(ax, desc, "answer_relevancy", "Answer Relevancy (RAGAS)", "Puntuación 0-1",
         pct=True, ylim=(0, 1.15))
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig1b_answer_relevancy.png", bbox_inches="tight")
    plt.close(fig)


def fig_context(desc):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    _bar(axes[0], desc, "context_precision", "Context Precision (RAGAS)",
         "Puntuación 0-1", pct=True, ylim=(0, 1.15))
    _bar(axes[1], desc, "context_recall", "Context Recall (RAGAS)",
         "Puntuación 0-1", pct=True, ylim=(0, 1.15))
    fig.suptitle("Calidad del contexto recuperado (media ± DE)", y=0.99)
    fig.tight_layout(rect=(0, 0.03, 1, 0.96))
    fig.savefig(DIR_FIGURES / "fig2_context_precision_recall.png", bbox_inches="tight")
    plt.close(fig)


def fig_latency(df, desc):
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4))
    data = [pd.to_numeric(df.loc[df.configuracion == c, "latencia_total_ms"],
                          errors="coerce").dropna() for c in CONFIGS]
    bp = axes[0].boxplot(data, patch_artist=True, tick_labels=[
        f"{c}\n(n={len(d)})" for c, d in zip(CONFIGS, data)], showfliers=True)
    for patch, c in zip(bp["boxes"], CONFIGS):
        patch.set_facecolor(COLORS[c]); patch.set_alpha(0.75)
    for med in bp["medians"]:
        med.set_color("black"); med.set_linewidth(1.4)
    axes[0].set_title("Distribución de la latencia total")
    axes[0].set_ylabel("Latencia (ms)")

    x = np.arange(len(CONFIGS)); w = 0.38
    rec, gen = [], []
    for c in CONFIGS:
        s = desc[(desc.metrica == "latencia_recuperacion_ms") & (desc.configuracion == c)]
        g = desc[(desc.metrica == "latencia_generacion_ms") & (desc.configuracion == c)]
        rec.append(float(s.media.iloc[0]) if len(s) else 0.0)
        gen.append(float(g.media.iloc[0]) if len(g) else 0.0)
    axes[1].bar(x - w / 2, rec, w, label="Recuperación", color="#f0a202",
                edgecolor="black", linewidth=0.6)
    axes[1].bar(x + w / 2, gen, w, label="Generación", color="#2f7ed8",
                edgecolor="black", linewidth=0.6)
    for i in range(len(CONFIGS)):
        axes[1].text(x[i] - w / 2, rec[i], f"{rec[i]:,.0f}", ha="center",
                     va="bottom", fontsize=8)
        axes[1].text(x[i] + w / 2, gen[i], f"{gen[i]:,.0f}", ha="center",
                     va="bottom", fontsize=8)
    axes[1].set_xticks(x); axes[1].set_xticklabels(CONFIGS)
    axes[1].set_title("Latencia media por etapa")
    axes[1].set_ylabel("Latencia (ms)")
    axes[1].legend(frameon=False)
    fig.suptitle("Latencia por configuración", y=0.99)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(DIR_FIGURES / "fig3_latencia.png", bbox_inches="tight")
    plt.close(fig)


def fig_tokens(desc):
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    x = np.arange(len(CONFIGS)); w = 0.38
    inp, out = [], []
    for c in CONFIGS:
        i = desc[(desc.metrica == "input_tokens") & (desc.configuracion == c)]
        o = desc[(desc.metrica == "output_tokens") & (desc.configuracion == c)]
        inp.append(float(i.media.iloc[0]) if len(i) else 0.0)
        out.append(float(o.media.iloc[0]) if len(o) else 0.0)
    axes[0].bar(x - w / 2, inp, w, label="Entrada", color="#5b8def",
                edgecolor="black", linewidth=0.6)
    axes[0].bar(x + w / 2, out, w, label="Salida", color="#f2545b",
                edgecolor="black", linewidth=0.6)
    for i in range(len(CONFIGS)):
        axes[0].text(x[i] - w / 2, inp[i], f"{inp[i]:,.0f}", ha="center",
                     va="bottom", fontsize=8)
        axes[0].text(x[i] + w / 2, out[i], f"{out[i]:,.0f}", ha="center",
                     va="bottom", fontsize=8)
    axes[0].set_xticks(x); axes[0].set_xticklabels(CONFIGS)
    axes[0].set_title("Tokens promedio por consulta")
    axes[0].set_ylabel("Tokens")
    axes[0].legend(frameon=False)

    _bar(axes[1], desc, "costo_usd", "Costo promedio por consulta", "USD")
    for t in axes[1].texts:
        try:
            t.set_text(f"${float(t.get_text().replace(',', '')):.6f}")
        except ValueError:
            pass
    fig.suptitle("Consumo de tokens y costo por configuración", y=0.99)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(DIR_FIGURES / "fig4_tokens_costo.png", bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    sub = desc[desc.metrica == "costo_usd"].set_index("configuracion")
    vals = [float(sub.loc[c, "media"]) for c in CONFIGS if c in sub.index]
    ax.bar(CONFIGS, vals, color=[COLORS[c] for c in CONFIGS],
           edgecolor="black", linewidth=0.6, width=0.6)
    for i, v in enumerate(vals):
        ax.text(i, v, f"${v:.6f}", ha="center", va="bottom", fontsize=9,
                fontweight="bold")
    ax.set_title("Costo promedio por consulta")
    ax.set_ylabel("USD")
    ax.set_ylim(0, max(vals) * 1.25)
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig5_costo.png", bbox_inches="tight")
    plt.close(fig)


def fig_errors():
    path = DIR_METRICS / "error_analysis.csv"
    if not path.exists():
        print("  (sin error_analysis.csv; se omite la figura de errores)")
        return
    df = pd.read_csv(path)
    df = df[df.categoria != "TOTAL_con_algun_fallo"]
    piv = df.pivot(index="categoria", columns="configuracion", values="porcentaje")
    piv = piv.reindex(columns=[c for c in CONFIGS if c in piv.columns])
    piv = piv.loc[piv.sum(axis=1).sort_values(ascending=True).index]
    piv = piv[piv.sum(axis=1) > 0]
    if piv.empty:
        print("  (no se registraron fallos; se omite la figura de errores)")
        return

    fig, ax = plt.subplots(figsize=(9, max(4.2, 0.42 * len(piv) + 1.6)))
    y = np.arange(len(piv)); h = 0.26
    for i, c in enumerate(piv.columns):
        ax.barh(y + (i - 1) * h, piv[c].values, h, label=c, color=COLORS[c],
                edgecolor="black", linewidth=0.5)
    ax.set_yticks(y)
    ax.set_yticklabels([c.replace("_", " ") for c in piv.index])
    ax.set_xlabel("% de ejecuciones de la configuración")
    ax.set_title("Errores por categoría y arquitectura")
    ax.legend(frameon=False, ncols=3, loc="lower right")
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig6_errores.png", bbox_inches="tight")
    plt.close(fig)


def fig_by_type(df):
    """Answer Relevancy por tipo de consulta: donde CAG debería notarse."""
    met = pd.read_csv(DIR_METRICS / "rag_metrics.csv")
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    tipos = ["estable", "dinamica", "mixta"]
    x = np.arange(len(tipos)); w = 0.26
    for i, c in enumerate(CONFIGS):
        vals, ns = [], []
        for t in tipos:
            s = pd.to_numeric(
                met[(met.configuracion == c) & (met.tipo == t)]["answer_relevancy"],
                errors="coerce").dropna()
            vals.append(float(s.mean()) if len(s) else np.nan)
            ns.append(len(s))
        ax.bar(x + (i - 1) * w, vals, w, label=f"{c}", color=COLORS[c],
               edgecolor="black", linewidth=0.5)
        for j, v in enumerate(vals):
            if v == v:
                ax.text(x[j] + (i - 1) * w, v, f"{v:.2f}", ha="center",
                        va="bottom", fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels(["Conocimiento\nestable", "Conocimiento\ndinámico", "Mixtas"])
    ax.set_ylabel("Answer Relevancy (0-1)")
    ax.set_ylim(0, 1.15)
    ax.set_title("Answer Relevancy por tipo de consulta")
    ax.legend(frameon=False, ncols=3)
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig7_relevancia_por_tipo.png", bbox_inches="tight")
    plt.close(fig)


def fig_retrieval_rate(df):
    """Cuántas veces recupera cada configuración: el efecto de la caché CAG."""
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    tipos = ["estable", "dinamica", "mixta"]
    x = np.arange(len(tipos)); w = 0.26
    for i, c in enumerate(CONFIGS):
        vals = []
        for t in tipos:
            sub = df[(df.configuracion == c) & (df.tipo == t)]
            vals.append(100 * float(sub.recuperacion_ejecutada.mean()) if len(sub) else 0.0)
        ax.bar(x + (i - 1) * w, vals, w, label=c, color=COLORS[c],
               edgecolor="black", linewidth=0.5)
        for j, v in enumerate(vals):
            ax.text(x[j] + (i - 1) * w, v, f"{v:.0f}%", ha="center",
                    va="bottom", fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels(["Conocimiento\nestable", "Conocimiento\ndinámico", "Mixtas"])
    ax.set_ylabel("% de ejecuciones con recuperación")
    ax.set_ylim(0, 118)
    ax.set_title("Recuperaciones ejecutadas por tipo de consulta")
    ax.legend(frameon=False, ncols=3)
    fig.tight_layout()
    fig.savefig(DIR_FIGURES / "fig8_tasa_recuperacion.png", bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    from .statistics_tests import load

    df = load()
    desc = _desc()
    fig_quality(desc)
    fig_context(desc)
    fig_latency(df, desc)
    fig_tokens(desc)
    fig_by_type(df)
    fig_retrieval_rate(df)
    fig_errors()
    figs = sorted(DIR_FIGURES.glob("*.png"))
    print(f"{len(figs)} figuras generadas a 300 dpi en {DIR_FIGURES}:")
    for f in figs:
        print(f"  {f.name}  ({f.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
