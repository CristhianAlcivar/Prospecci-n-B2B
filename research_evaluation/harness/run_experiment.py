"""Ejecuta el experimento completo y guarda TODAS las corridas crudas.

    python -m harness.run_experiment                 # 45 x 3 configs x 3 reps
    python -m harness.run_experiment --repeticiones 1
    python -m harness.run_experiment --solo E01,D01,M01
    python -m harness.run_experiment --estudio ablacion   # C0..C5, en 10_ablation/

Cada ejecución se registra individualmente en 02_raw_results/experiments_raw.csv
(y en un JSONL con el contexto íntegro enviado al modelo). Nada se agrega ni se
promedia en este paso: los datos crudos se conservan tal cual.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, fields

from .config import CONFIG, DIR_ABL_RAW, DIR_RAW
from .queries import all_queries
from .runner import ABLATION_CONFIGS, ExperimentRunner, RunResult

CSV_PATH = DIR_RAW / "experiments_raw.csv"
JSONL_PATH = DIR_RAW / "experiments_raw.jsonl"
# El contexto íntegro vive solo en el JSONL: en el CSV inflaría cada fila a
# decenas de miles de caracteres y lo haría inmanejable en una hoja de cálculo.
CSV_SKIP = {"contexto_enviado"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeticiones", type=int, default=CONFIG.repetitions)
    ap.add_argument("--solo", type=str, default="")
    ap.add_argument("--configs", type=str, default="")
    ap.add_argument("--estudio", choices=["v1", "ablacion"], default="v1",
                    help="v1 = LLM/RAG/RAG-CAG del artículo; ablacion = C0..C5")
    args = ap.parse_args()

    global CSV_PATH, JSONL_PATH
    if args.estudio == "ablacion":
        CSV_PATH = DIR_ABL_RAW / "experiments_raw.csv"
        JSONL_PATH = DIR_ABL_RAW / "experiments_raw.jsonl"
        default_configs = ABLATION_CONFIGS
    else:
        default_configs = CONFIG.configurations
    if not args.configs:
        args.configs = ",".join(default_configs)

    queries = all_queries()
    if args.solo:
        wanted = {s.strip() for s in args.solo.split(",") if s.strip()}
        queries = [q for q in queries if q.query_id in wanted]
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]

    total = len(queries) * len(configs) * args.repeticiones
    print(f"Ejecuciones planificadas: {total} "
          f"({len(queries)} consultas x {len(configs)} configuraciones x "
          f"{args.repeticiones} repeticiones)")
    print(f"Modelo: {CONFIG.llm_model} · temperatura {CONFIG.temperature} · "
          f"max_tokens {CONFIG.max_tokens} · seed {CONFIG.seed}")
    print(f"Embeddings: {CONFIG.embedding_model} ({CONFIG.embedding_dim}d) · "
          f"top_k {CONFIG.top_k} · min_score {CONFIG.min_score}\n")

    runner = ExperimentRunner()
    print(f"CAG: {runner.n_cag_fragments} documentos estables precargados "
          f"({len(runner.cag_block):,} caracteres)\n")

    names = [f.name for f in fields(RunResult)]
    csv_names = [n for n in names if n not in CSV_SKIP]
    new_file = not CSV_PATH.exists()
    fh_csv = CSV_PATH.open("a", newline="", encoding="utf-8")
    writer = csv.DictWriter(fh_csv, fieldnames=csv_names)
    if new_file:
        writer.writeheader()
    fh_jsonl = JSONL_PATH.open("a", encoding="utf-8")

    done = errors = 0
    cost = 0.0
    try:
        for rep in range(1, args.repeticiones + 1):
            for config in configs:
                for q in queries:
                    r = runner.run_one(q, config, rep)
                    row = asdict(r)
                    writer.writerow({k: v for k, v in row.items() if k in csv_names})
                    fh_jsonl.write(json.dumps(row, ensure_ascii=False) + "\n")
                    fh_csv.flush()
                    fh_jsonl.flush()
                    done += 1
                    cost += r.costo_usd
                    if r.error:
                        errors += 1
                        print(f"  [{done}/{total}] {config:13s} {q.query_id} ERROR: {r.error[:90]}")
                    elif done % 15 == 0 or done == total:
                        print(f"  [{done}/{total}] rep {rep} · {config:13s} · "
                              f"último {q.query_id} · coste acumulado ${cost:.4f}")
    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario; lo ejecutado queda guardado.")
    finally:
        fh_csv.close()
        fh_jsonl.close()

    print(f"\nCompletadas {done} ejecuciones ({errors} con error).")
    print(f"Coste estimado del experimento: ${cost:.4f} USD")
    print(f"Datos crudos: {CSV_PATH}")
    print(f"Contextos íntegros: {JSONL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
