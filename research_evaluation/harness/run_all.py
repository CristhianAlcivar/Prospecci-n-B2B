"""Ejecuta el pipeline experimental completo en orden.

    python -m harness.run_all              # todo, desde el corpus
    python -m harness.run_all --desde-metricas   # reutiliza las corridas crudas

No borra nada de 02_raw_results salvo que se pida --limpiar: los datos crudos
son el activo que hay que conservar.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

from .config import DIR_RAW

PASOS_COMPLETOS = [
    ("Construir e indexar el corpus", ["-m", "harness.build_corpus", "--purge"]),
    ("Exportar las 45 consultas", ["-m", "harness.queries"]),
    ("Ejecutar el experimento", ["-m", "harness.run_experiment"]),
]
PASOS_ANALISIS = [
    ("Métricas RAGAS + trazabilidad", ["-m", "harness.metrics_rag"]),
    ("Análisis de errores", ["-m", "harness.error_analysis"]),
    ("Puntuación S de priorización", ["-m", "harness.prioritization"]),
    ("Desempeño de priorización", ["-m", "harness.prioritization_eval"]),
    ("Estadística descriptiva e inferencial", ["-m", "harness.statistics_tests"]),
    ("Figuras", ["-m", "harness.figures"]),
    ("Tablas del artículo", ["-m", "harness.tables"]),
    ("Plantilla de validación", ["-m", "harness.specialist_validation"]),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde-metricas", action="store_true",
                    help="salta corpus y ejecución; reutiliza experiments_raw")
    ap.add_argument("--limpiar", action="store_true",
                    help="borra los resultados crudos previos antes de ejecutar")
    args = ap.parse_args()

    if args.limpiar:
        for f in ("experiments_raw.csv", "experiments_raw.jsonl"):
            (DIR_RAW / f).unlink(missing_ok=True)
        print("Resultados crudos previos eliminados.")

    pasos = PASOS_ANALISIS if args.desde_metricas else PASOS_COMPLETOS + PASOS_ANALISIS
    fallos = []
    for i, (nombre, cmd) in enumerate(pasos, start=1):
        print(f"\n{'=' * 74}\n[{i}/{len(pasos)}] {nombre}\n{'=' * 74}", flush=True)
        t0 = time.time()
        r = subprocess.run([sys.executable, *cmd])
        dur = time.time() - t0
        if r.returncode not in (0, 2):  # 2 = plantilla vacía, es lo esperado
            fallos.append((nombre, r.returncode))
            print(f"  -> FALLÓ (código {r.returncode}) en {dur:.1f}s")
        else:
            print(f"  -> OK en {dur:.1f}s")

    print(f"\n{'=' * 74}")
    if fallos:
        print("Pasos fallidos:")
        for nombre, code in fallos:
            print(f"  - {nombre} (código {code})")
        return 1
    print("Pipeline completo sin fallos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
