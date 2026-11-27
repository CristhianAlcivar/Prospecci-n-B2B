"""Métricas de calidad con RAGAS 0.4.3 + métricas de trazabilidad propias.

RAGAS (juez: gpt-4o-mini) calcula sobre cada ejecución:
  * Faithfulness        — proporción de afirmaciones respaldadas por el contexto.
  * Answer Relevancy    — pertinencia de la respuesta respecto a la pregunta.
  * Context Precision   — con referencia; qué parte del contexto recuperado es útil.
  * Context Recall      — con referencia; qué parte de la referencia está cubierta.

Nota metodológica importante: Faithfulness, Context Precision y Context Recall
NO están definidas sin contexto recuperado. La configuración LLM no recupera
nada, y RAG-CAG no recupera cuando su enrutador decide que no hace falta. En
esos casos se reporta NaN y se documenta el n real de cada celda, en lugar de
imputar un cero que favorecería o penalizaría artificialmente a una
configuración. Answer Relevancy sí es comparable en las tres, porque no depende
del contexto.

Para la configuración RAG-CAG el "contexto" son los fragmentos CAG precargados
MÁS los recuperados: es lo que el modelo tuvo realmente delante.

Métricas propias (deterministas, sin juez):
  * cobertura_citas          — ¿la respuesta cita al menos una fuente cuando había contexto?
  * citas_validas            — ¿los números citados existen en el contexto enviado?
  * abstencion               — ¿el modelo declaró no tener información suficiente?
  * abstencion_correcta      — abstuvo Y realmente no tenía el conocimiento necesario.
  * fuentes_esperadas_recuperadas — recall de documentos gold a nivel de doc_id.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import re
import sys

from .config import CONFIG, DIR_ABL_METRICS, DIR_ABL_RAW, DIR_METRICS, DIR_RAW, openai_client
from .queries import all_queries
from .runner import CAG_CONFIGS, SYSTEM_PROMPT  # noqa: F401  (documenta el prompt evaluado)

OUT_CSV = DIR_METRICS / "rag_metrics.csv"
# Diario incremental: cada fila se persiste en cuanto se calcula, así una
# interrupción no tira a la basura las llamadas al juez ya pagadas, y una nueva
# ejecución reanuda donde se quedó en vez de empezar de cero.
JOURNAL = DIR_METRICS / "rag_metrics_journal.jsonl"
RAW_JSONL = DIR_RAW / "experiments_raw.jsonl"
_STABLE_IDS = {f"EST-{i:02d}" for i in range(1, 13)}
_FRAG_RE = re.compile(r"^\[(\d+)\]", re.MULTILINE)


def _load_journal() -> dict[str, dict]:
    if not JOURNAL.exists():
        return {}
    done: dict[str, dict] = {}
    for line in JOURNAL.open(encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # línea truncada por una interrupción: se recalcula
        done[row["run_id"]] = row
    return done


def _load_runs() -> list[dict]:
    path = RAW_JSONL
    if not path.exists():
        raise SystemExit(f"No hay resultados crudos en {path}. Ejecuta run_experiment primero.")
    return [json.loads(line) for line in path.open(encoding="utf-8")]


def _contexts_of(run: dict) -> list[str]:
    """Los fragmentos numerados que el modelo tuvo delante, tal cual se enviaron."""
    ctx = run.get("contexto_enviado") or ""
    # Cortar la sección de pregunta: no es contexto recuperado.
    ctx = ctx.split("## PREGUNTA")[0]
    parts = []
    positions = [m.start() for m in _FRAG_RE.finditer(ctx)]
    for i, start in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(ctx)
        parts.append(ctx[start:end].strip())
    return [p for p in parts if p]


def _clean_answer(text: str) -> str:
    """Quita las dos líneas de control para no penalizar la relevancia."""
    text = re.sub(r"^PRIORIDAD:.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^CITAS:.*$", "", text, flags=re.MULTILINE)
    return text.strip()


def _traceability(run: dict, query, contexts: list[str]) -> dict:
    n_ctx = len(contexts)
    citados = [int(x) for x in re.findall(r"\d+", run.get("citas") or "")]
    disponibles = set()
    for c in contexts:
        m = _FRAG_RE.match(c)
        if m:
            disponibles.add(int(m.group(1)))
    validas = [c for c in citados if c in disponibles]

    recuperados = set()
    try:
        for d in json.loads(run.get("documentos_recuperados") or "[]"):
            recuperados.add(d.get("doc_id"))
    except json.JSONDecodeError:
        pass
    # Con precarga CAG los documentos estables no se "recuperan": están en el
    # contexto por construcción. Contarlos como acierto infla el recall de las
    # condiciones con CAG (en la v1, 0,933 frente a 0,771 si solo se miran las
    # fuentes dinámicas). Por eso se separan tres medidas:
    #   recall_fuentes_gold       disponibles en contexto (incluye precargadas)
    #   recall_fuentes_dinamicas  solo fuentes gold dinámicas y RECUPERADAS:
    #                             comparable entre todas las condiciones
    #   recall_fuentes_estables   solo fuentes gold estables (1 por diseño con CAG)
    precargadas = _STABLE_IDS if run["configuracion"] in CAG_CONFIGS else set()
    disponibles_doc = recuperados | precargadas

    esperadas = set(query.fuentes_esperadas)
    hit = esperadas & disponibles_doc
    esp_dyn = esperadas - _STABLE_IDS
    esp_est = esperadas & _STABLE_IDS

    return {
        "n_fragmentos_contexto": n_ctx,
        "cobertura_citas": (1.0 if citados else 0.0) if n_ctx else math.nan,
        "n_citas": len(citados),
        "citas_validas": (len(validas) / len(citados)) if citados else math.nan,
        "fuentes_esperadas": len(esperadas),
        "fuentes_esperadas_recuperadas": len(hit),
        "recall_fuentes_gold": (len(hit) / len(esperadas)) if esperadas else math.nan,
        "recall_fuentes_dinamicas": (len(esp_dyn & recuperados) / len(esp_dyn))
                                    if esp_dyn else math.nan,
        "recall_fuentes_estables": (len(esp_est & disponibles_doc) / len(esp_est))
                                   if esp_est else math.nan,
        "estables_precargadas": bool(precargadas),
    }


async def _score_all(runs: list[dict], limit: int | None,
                     retry_failed: bool = False) -> list[dict]:
    from openai import AsyncOpenAI
    from ragas.embeddings import embedding_factory
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        AnswerRelevancy,
        ContextPrecisionWithReference,
        ContextRecall,
        Faithfulness,
    )

    client = AsyncOpenAI(timeout=180.0, max_retries=4)
    judge = llm_factory(CONFIG.judge_model, client=client,
                        max_tokens=CONFIG.judge_max_tokens)
    emb = embedding_factory("openai", model=CONFIG.embedding_model, client=client)

    m_faith = Faithfulness(llm=judge)
    m_rel = AnswerRelevancy(llm=judge, embeddings=emb)
    m_prec = ContextPrecisionWithReference(llm=judge)
    m_rec = ContextRecall(llm=judge)

    qmap = {q.query_id: q for q in all_queries()}
    # El juez hace varias llamadas por métrica; con el diario incremental una
    # interrupción no cuesta nada, así que se puede subir la concurrencia.
    sem = asyncio.Semaphore(int(os.environ.get("RAGAS_CONCURRENCY", "12")))
    journal = JOURNAL.open("a", encoding="utf-8")
    lock = asyncio.Lock()

    async def one(run: dict, idx: int) -> dict:
        q = qmap[run["query_id"]]
        contexts = _contexts_of(run)
        answer = _clean_answer(run.get("respuesta") or "")
        row = {
            "run_id": run["run_id"],
            "query_id": run["query_id"],
            "tipo": run["tipo"],
            "configuracion": run["configuracion"],
            "repeticion": run["repeticion"],
            "abstencion": run["abstencion"],
            "error_ejecucion": run["error"],
            **_traceability(run, q, contexts),
        }
        if run["error"] or not answer:
            row.update(faithfulness=math.nan, answer_relevancy=math.nan,
                       context_precision=math.nan, context_recall=math.nan,
                       error_metrica="ejecución sin respuesta")
            await _persist(row, idx)
            return row

        async with sem:
            errs = []
            # Answer Relevancy: comparable en LAS TRES configuraciones.
            try:
                row["answer_relevancy"] = (await m_rel.ascore(
                    user_input=q.pregunta, response=answer)).value
            except Exception as exc:
                row["answer_relevancy"] = math.nan
                errs.append(f"rel:{type(exc).__name__}")

            if contexts:
                try:
                    row["faithfulness"] = (await m_faith.ascore(
                        user_input=q.pregunta, response=answer,
                        retrieved_contexts=contexts)).value
                except Exception as exc:
                    row["faithfulness"] = math.nan
                    errs.append(f"faith:{type(exc).__name__}")
                try:
                    row["context_precision"] = (await m_prec.ascore(
                        user_input=q.pregunta, reference=q.respuesta_minima,
                        retrieved_contexts=contexts)).value
                except Exception as exc:
                    row["context_precision"] = math.nan
                    errs.append(f"prec:{type(exc).__name__}")
                try:
                    row["context_recall"] = (await m_rec.ascore(
                        user_input=q.pregunta, retrieved_contexts=contexts,
                        reference=q.respuesta_minima)).value
                except Exception as exc:
                    row["context_recall"] = math.nan
                    errs.append(f"rec:{type(exc).__name__}")
            else:
                # Sin contexto estas tres métricas no están definidas.
                row.update(faithfulness=math.nan, context_precision=math.nan,
                           context_recall=math.nan)
            row["error_metrica"] = ";".join(errs)
        await _persist(row, idx)
        return row

    async def _persist(row: dict, idx: int) -> None:
        async with lock:
            journal.write(json.dumps(
                {k: (None if isinstance(v, float) and math.isnan(v) else v)
                 for k, v in row.items()}, ensure_ascii=False) + "\n")
            journal.flush()
        if idx % 20 == 0:
            print(f"  evaluadas {idx}/{len(runs)}", flush=True)

    done = _load_journal()
    if retry_failed:
        # Una fila cuyo juez falló (p. ej. por agotarse la cuota de la API)
        # quedó en el diario con métricas nulas. Se descarta para recalcularla,
        # sin volver a pagar las que sí se resolvieron.
        fallidas = {
            rid for rid, row in done.items()
            if (row.get("error_metrica") or "")
            and row.get("error_metrica") != "ejecución sin respuesta"
        }
        for rid in fallidas:
            done.pop(rid, None)
        if fallidas:
            print(f"  reintentando {len(fallidas)} filas con métricas fallidas", flush=True)

    todo = runs[:limit] if limit else runs
    pendientes = [r for r in todo if r["run_id"] not in done]
    if done:
        print(f"  reanudando: {len(done)} ya evaluadas, {len(pendientes)} pendientes",
              flush=True)
    try:
        await asyncio.gather(*(one(r, i + 1) for i, r in enumerate(pendientes)))
    finally:
        journal.close()
    # Se releen del diario para que el resultado sea el mismo tanto si la
    # ejecución fue de una sola vez como si se reanudó tras una interrupción.
    final = _load_journal()
    return [final[r["run_id"]] for r in todo if r["run_id"] in final]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--reintentar-fallidas", action="store_true",
                    dest="retry_failed",
                    help="recalcula solo las filas cuyo juez falló")
    ap.add_argument("--estudio", choices=["v1", "ablacion"], default="v1")
    args = ap.parse_args()

    global OUT_CSV, JOURNAL, RAW_JSONL
    if args.estudio == "ablacion":
        OUT_CSV = DIR_ABL_METRICS / "rag_metrics.csv"
        JOURNAL = DIR_ABL_METRICS / "rag_metrics_journal.jsonl"
        RAW_JSONL = DIR_ABL_RAW / "experiments_raw.jsonl"

    runs = _load_runs()
    print(f"Evaluando {len(runs)} ejecuciones con RAGAS {_ragas_version()} "
          f"(juez: {CONFIG.judge_model})")
    rows = asyncio.run(_score_all(runs, args.limit, args.retry_failed))

    names = [
        "run_id", "query_id", "tipo", "configuracion", "repeticion",
        "faithfulness", "answer_relevancy", "context_precision", "context_recall",
        "n_fragmentos_contexto", "cobertura_citas", "n_citas", "citas_validas",
        "fuentes_esperadas", "fuentes_esperadas_recuperadas", "recall_fuentes_gold",
        "recall_fuentes_dinamicas", "recall_fuentes_estables", "estables_precargadas",
        "abstencion", "error_ejecucion", "error_metrica",
    ]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=names, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if isinstance(v, float) and math.isnan(v) else v)
                        for k, v in r.items()})
    print(f"\nMétricas escritas en {OUT_CSV} ({len(rows)} filas)")
    fallidas = [r for r in rows if (r.get("error_metrica") or "")
                and r.get("error_metrica") != "ejecución sin respuesta"]
    if fallidas:
        # Un promedio sobre n distintos es lo que objetó el editor: no se
        # da el cálculo por bueno mientras quede una sola fila sin juez.
        print(f"ATENCIÓN: {len(fallidas)} filas con métricas fallidas. Repite con "
              f"--reintentar-fallidas hasta que este número sea 0.")
        return 2
    return 0


def _ragas_version() -> str:
    import ragas

    return ragas.__version__


if __name__ == "__main__":
    sys.exit(main())
