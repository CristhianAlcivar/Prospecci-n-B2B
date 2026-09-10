"""Vuelca en consola TODOS los números del experimento, para redactar el
reporte a partir de ellos y no de memoria."""
from __future__ import annotations

import pandas as pd

from .config import DIR_METRICS, DIR_QUERIES, DIR_STATS

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 40)


def main() -> int:
    print("=" * 100)
    print("CORPUS")
    m = pd.read_csv(DIR_QUERIES / "corpus_manifest.csv")
    print(m.groupby("knowledge_class").agg(
        documentos=("doc_id", "count"), chunks=("chunks", "sum"),
        caracteres=("chars", "sum")).to_string())
    print(f"TOTAL: {len(m)} documentos, {m.chunks.sum()} chunks, {m.chars.sum():,} caracteres")

    print("\n" + "=" * 100)
    print("DESCRIPTIVOS POR MÉTRICA Y CONFIGURACIÓN")
    d = pd.read_csv(DIR_STATS / "descriptive_statistics.csv")
    for metric in d.metrica.unique():
        sub = d[d.metrica == metric]
        print(f"\n--- {sub.etiqueta.iloc[0]} ({metric})")
        print(sub[["configuracion", "n", "media", "mediana", "desv_estandar",
                   "iqr", "min", "max", "p95"]].to_string(index=False))

    print("\n" + "=" * 100)
    print("RENDIMIENTO")
    print(pd.read_csv(DIR_METRICS / "performance_metrics.csv").T.to_string())

    print("\n" + "=" * 100)
    print("PRUEBAS ESTADÍSTICAS")
    t = pd.read_csv(DIR_STATS / "statistical_tests.csv")
    print(t[["etiqueta", "prueba", "configuraciones", "n_pares", "estadistico",
             "p_valor", "p_ajustada", "significativo", "tamano_efecto"]].to_string(index=False))
    print("\nDecisiones documentadas:")
    for _, r in t.drop_duplicates("metrica").iterrows():
        print(f"  [{r.metrica}] {r.decision}")

    print("\n" + "=" * 100)
    print("PRIORIZACIÓN")
    print(pd.read_csv(DIR_METRICS / "prioritization_metrics.csv").T.to_string())

    print("\n" + "=" * 100)
    print("ERRORES")
    e = pd.read_csv(DIR_METRICS / "error_analysis.csv")
    print(e.pivot(index="categoria", columns="configuracion", values="porcentaje").to_string())

    print("\n" + "=" * 100)
    print("MÉTRICAS POR TIPO DE CONSULTA")
    met = pd.read_csv(DIR_METRICS / "rag_metrics.csv")
    for col in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
        print(f"\n--- {col}")
        print(met.pivot_table(index="tipo", columns="configuracion", values=col,
                              aggfunc=["mean", "count"]).round(4).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
