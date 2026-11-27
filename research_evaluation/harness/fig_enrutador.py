"""Figura 9: de dónde sale la latencia extra de RAG-CAG (etapas y diferencia frente a RAG)."""
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from .config import DIR_FIGURES
from pathlib import Path

plt.rcParams.update({"figure.dpi": 300, "savefig.dpi": 300, "font.size": 10, "axes.titlesize": 11,
                     "axes.grid": True, "grid.alpha": 0.25, "grid.linestyle": "--", "axes.axisbelow": True})
RAW = Path(__file__).resolve().parent.parent / "02_raw_results/experiments_raw.jsonl"
runs = [json.loads(l) for l in open(RAW, encoding="utf8")]
CONF = ["LLM", "RAG", "RAG-CAG"]
ST = [("Enrutador", "router_latency_ms", "#f0a202"), ("Recuperación", "latencia_recuperacion_ms", "#2f7ed8"),
      ("Generación", "latencia_generacion_ms", "#9aa5b1")]
m = {c: {k: np.mean([r[k] for r in runs if r["configuracion"] == c]) for _, k, _ in ST} for c in CONF}
tot = {c: np.mean([r["latencia_total_ms"] for r in runs if r["configuracion"] == c]) for c in CONF}

fig, (a, b) = plt.subplots(1, 2, figsize=(11, 3.9), gridspec_kw={"width_ratios": [1.35, 1]})
y = np.arange(len(CONF))[::-1]
for i, c in enumerate(CONF):
    left = 0
    for name, k, col in ST:
        v = m[c][k]
        if v > 0:
            a.barh(y[i], v, left=left, color=col, edgecolor="black", linewidth=0.6, height=0.55,
                   label=name if i == 2 or (name == "Recuperación" and i == 1) else None)
            if v > 180:
                a.text(left + v / 2, y[i], f"{v:,.0f}", ha="center", va="center", fontsize=8.5,
                       color="black" if name != "Recuperación" else "white", fontweight="bold")
            left += v
    a.text(left + 40, y[i], f"{tot[c]:,.0f} ms", va="center", fontsize=9, fontweight="bold")
a.set_yticks(y, CONF); a.set_xlim(0, 3100); a.set_xlabel("Latencia media por etapa (ms)")
a.set_title("(a) Composición de la latencia total")
h, l = a.get_legend_handles_labels(); order = [l.index(n) for n, _, _ in ST]
a.legend([h[i] for i in order], [l[i] for i in order], loc="upper right", fontsize=8.5, frameon=True)

d = [m["RAG-CAG"][k] - m["RAG"][k] for _, k, _ in ST]
d.append((tot["RAG-CAG"] - tot["RAG"]) - sum(d))
labels = ["Enrutador", "Recupe-\nración", "Genera-\nción", "Otros*", "Diferencia\ntotal"]
cum = 0
for i, v in enumerate(d):
    col = "#d64545" if v > 0 else "#1f9d55"
    b.bar(i, v, bottom=cum, color=col, edgecolor="black", linewidth=0.6, width=0.6)
    b.text(i, cum + v + (15 if v > 0 else -15), f"{v:+,.0f}", ha="center", va="bottom" if v > 0 else "top",
           fontsize=9, fontweight="bold")
    if i < len(d) - 1:
        b.plot([i + 0.3, i + 0.7], [cum + v] * 2, color="black", linewidth=0.7, linestyle=":")
    cum += v
b.bar(4, cum, color="#5b6570", edgecolor="black", linewidth=0.6, width=0.6)
b.text(4, cum + 15, f"{cum:+,.0f}", ha="center", va="bottom", fontsize=9, fontweight="bold")
b.axhline(0, color="black", linewidth=0.8)
b.set_xticks(range(5), labels); b.set_ylim(-60, 640); b.set_ylabel("RAG-CAG − RAG (ms)")
b.set_title("(b) Diferencia de latencia media RAG-CAG frente a RAG")
fig.text(0.01, -0.03, "n = 135 ejecuciones por configuración. Medias sobre todas las ejecuciones (0 ms cuando la etapa no ocurre). "
         "Rojo = RAG-CAG tarda más; verde = tarda menos. *Otros: armado del contexto y sobrecarga del arnés.", fontsize=8, color="#555")
fig.tight_layout()
out = DIR_FIGURES / "fig9_latencia_enrutador.png"
fig.savefig(out, bbox_inches="tight"); print(out, d, cum)
