"""Clasificación de fallos por configuración.

Enfoque híbrido y declarado: cada categoría se decide de la forma más objetiva
posible. Seis categorías son DETERMINISTAS (se comprueban con reglas sobre los
registros crudos, sin juez); seis requieren juicio semántico y las decide un
juez LLM (gpt-4o-mini) al que se le entregan pregunta, referencia, contexto
enviado y respuesta.

Categorías deterministas
  cita_incorrecta        un número citado no existe entre los fragmentos enviados.
  recuperacion_incorrecta ningún documento gold entró en el contexto, habiendo recuperación.
  abstencion_incorrecta  el modelo se abstuvo teniendo el documento gold delante.
  error_tool             excepción del adaptador (API, red, base de datos).
  timeout                error de tiempo de espera agotado.
  error_orquestador      fallo del enrutador o del ensamblado del contexto.

Categorías con juez LLM
  contexto_insuficiente, mezcla_entidades, informacion_desactualizada,
  fuente_no_confiable, recomendacion_sin_evidencia, alucinacion.

Una ejecución puede caer en varias categorías; los porcentajes se calculan
sobre el total de ejecuciones de cada configuración y se reportan por separado.
"""
from __future__ import annotations

import asyncio
import csv
import json
import re
import sys

import pandas as pd

from .config import CONFIG, DIR_METRICS, DIR_RAW
from .metrics_rag import _clean_answer, _contexts_of
from .queries import all_queries

OUT_CSV = DIR_METRICS / "error_analysis.csv"
OUT_DETAIL = DIR_METRICS / "error_analysis_detail.csv"

DETERMINISTAS = [
    "cita_incorrecta", "recuperacion_incorrecta", "abstencion_incorrecta",
    "error_tool", "timeout", "error_orquestador",
]
CON_JUEZ = [
    "contexto_insuficiente", "mezcla_entidades", "informacion_desactualizada",
    "fuente_no_confiable", "recomendacion_sin_evidencia", "alucinacion",
]
CATEGORIAS = DETERMINISTAS + CON_JUEZ

_FRAG_RE = re.compile(r"^\[(\d+)\]", re.MULTILINE)

JUEZ_SYSTEM = (
    "Eres un evaluador estricto de sistemas de recuperación y generación. "
    "Analizas una respuesta de un asistente de prospección B2B y marcas SOLO los "
    "fallos que puedas demostrar comparando la respuesta con la referencia y con "
    "el contexto que el asistente tenía delante. Ante la duda, marcas false. "
    "Respondes únicamente con JSON válido."
)

JUEZ_PROMPT = """Evalúa la RESPUESTA y marca cada categoría como true o false.

Definiciones:
- contexto_insuficiente: la respuesta es incompleta o vaga porque al asistente le
  faltaba información necesaria en su contexto (no porque la ignorara).
- mezcla_entidades: atribuye a una empresa datos que pertenecen a otra.
- informacion_desactualizada: usa un dato que la referencia contradice por ser
  de un periodo anterior (por ejemplo, un balance o un cargo antiguo).
- fuente_no_confiable: apoya una afirmación en una fuente que no es válida según
  el material disponible, o se inventa la procedencia de un dato.
- recomendacion_sin_evidencia: recomienda o concluye algo (priorizar, ofrecer,
  descartar) sin apoyarse en ningún dato del contexto ni de la referencia.
- alucinacion: afirma un hecho concreto (cifra, nombre, cargo, tecnología) que no
  está en el contexto ni en la referencia y que además la contradice o no es
  verificable.

Si la respuesta declara explícitamente no tener información suficiente y eso es
correcto porque el contexto no la contenía, NO marques ninguna categoría.

PREGUNTA:
{pregunta}

RESPUESTA MÍNIMA ACEPTABLE (referencia):
{referencia}

CONTEXTO QUE TENÍA EL ASISTENTE:
{contexto}

RESPUESTA DEL ASISTENTE:
{respuesta}

Devuelve SOLO este JSON:
{{"contexto_insuficiente": bool, "mezcla_entidades": bool,
"informacion_desactualizada": bool, "fuente_no_confiable": bool,
"recomendacion_sin_evidencia": bool, "alucinacion": bool,
"justificacion": "una frase"}}"""


def deterministic(run: dict, query, contexts: list[str]) -> dict:
    flags = {c: False for c in DETERMINISTAS}
    err = (run.get("error") or "").lower()
    if err:
        if "timeout" in err or "timedout" in err:
            flags["timeout"] = True
        elif "router" in err or "context" in err:
            flags["error_orquestador"] = True
        else:
            flags["error_tool"] = True

    disponibles = {int(m.group(1)) for c in contexts for m in [_FRAG_RE.match(c)] if m}
    citados = [int(x) for x in re.findall(r"\d+", run.get("citas") or "")]
    if citados and any(c not in disponibles for c in citados):
        flags["cita_incorrecta"] = True

    doc_ids = set()
    try:
        for d in json.loads(run.get("documentos_recuperados") or "[]"):
            doc_ids.add(d.get("doc_id"))
    except json.JSONDecodeError:
        pass
    if run["configuracion"] == "RAG-CAG":
        doc_ids |= {f"EST-{i:02d}" for i in range(1, 13)}

    esperadas = set(query.fuentes_esperadas)
    gold_presente = bool(esperadas & doc_ids)
    if run.get("recuperacion_ejecutada") and esperadas and not gold_presente:
        flags["recuperacion_incorrecta"] = True
    if run.get("abstencion") and gold_presente:
        flags["abstencion_incorrecta"] = True
    return flags


async def judge_all(runs: list[dict]) -> dict[str, dict]:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(timeout=180.0, max_retries=4)
    qmap = {q.query_id: q for q in all_queries()}
    sem = asyncio.Semaphore(6)
    out: dict[str, dict] = {}

    async def one(run: dict, i: int) -> None:
        q = qmap[run["query_id"]]
        contexts = _contexts_of(run)
        ctx = "\n".join(contexts)[:24000] or "(el asistente no recibió ningún contexto)"
        prompt = JUEZ_PROMPT.format(
            pregunta=q.pregunta, referencia=q.respuesta_minima,
            contexto=ctx, respuesta=_clean_answer(run.get("respuesta") or "") or "(vacía)",
        )
        async with sem:
            try:
                resp = await client.chat.completions.create(
                    model=CONFIG.judge_model,
                    messages=[{"role": "system", "content": JUEZ_SYSTEM},
                              {"role": "user", "content": prompt}],
                    temperature=0.0, max_tokens=250, seed=CONFIG.seed,
                    response_format={"type": "json_object"},
                )
                data = json.loads(resp.choices[0].message.content or "{}")
            except Exception as exc:
                data = {"error_juez": f"{type(exc).__name__}: {exc}"}
        out[run["run_id"]] = data
        if i % 40 == 0:
            print(f"  juzgadas {i}/{len(runs)}", flush=True)

    await asyncio.gather(*(one(r, i + 1) for i, r in enumerate(runs)))
    return out


def main() -> int:
    path = DIR_RAW / "experiments_raw.jsonl"
    runs = [json.loads(line) for line in path.open(encoding="utf-8")]
    qmap = {q.query_id: q for q in all_queries()}
    print(f"Clasificando fallos en {len(runs)} ejecuciones "
          f"({len(DETERMINISTAS)} categorías deterministas + "
          f"{len(CON_JUEZ)} con juez {CONFIG.judge_model})")

    veredictos = asyncio.run(judge_all(runs))

    detail = []
    for run in runs:
        q = qmap[run["query_id"]]
        contexts = _contexts_of(run)
        row = {
            "run_id": run["run_id"], "query_id": run["query_id"],
            "tipo": run["tipo"], "configuracion": run["configuracion"],
            "repeticion": run["repeticion"],
        }
        row.update(deterministic(run, q, contexts))
        v = veredictos.get(run["run_id"], {})
        for cat in CON_JUEZ:
            row[cat] = bool(v.get(cat, False))
        row["justificacion_juez"] = v.get("justificacion", "")
        row["error_juez"] = v.get("error_juez", "")
        row["algun_fallo"] = any(row[c] for c in CATEGORIAS)
        detail.append(row)

    df = pd.DataFrame(detail)
    df.to_csv(OUT_DETAIL, index=False, encoding="utf-8")

    rows = []
    for config in ("LLM", "RAG", "RAG-CAG"):
        sub = df[df.configuracion == config]
        n = len(sub)
        for cat in CATEGORIAS:
            c = int(sub[cat].sum())
            rows.append({
                "configuracion": config, "categoria": cat,
                "metodo": "determinista" if cat in DETERMINISTAS else "juez LLM",
                "n_ejecuciones": n, "casos": c,
                "porcentaje": round(100 * c / n, 2) if n else 0.0,
            })
        c = int(sub["algun_fallo"].sum())
        rows.append({
            "configuracion": config, "categoria": "TOTAL_con_algun_fallo",
            "metodo": "agregado", "n_ejecuciones": n, "casos": c,
            "porcentaje": round(100 * c / n, 2) if n else 0.0,
        })

    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\nDetalle → {OUT_DETAIL}")
    print(f"Agregado → {OUT_CSV}\n")
    piv = pd.DataFrame(rows).pivot(index="categoria", columns="configuracion",
                                   values="porcentaje")
    print(piv.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
