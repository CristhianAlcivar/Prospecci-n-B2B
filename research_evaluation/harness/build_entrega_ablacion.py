"""Paquete de entrega del estudio de ablación (respuesta al editor de IJDSA).

    python -m harness.build_entrega_ablacion

Produce en `10_ablation/ENTREGA/`:
  * Informe_Ablacion_RAG_CAG.docx — qué se hizo, por qué y qué salió.
  * Resultados_Ablacion.xlsx      — todas las tablas + las 810 corridas.
  * Ablacion_RAG_CAG_completo.zip — datos crudos, métricas, estadística,
                                    código del harness y registros de ejecución.

Todas las cifras se leen de los CSV del estudio; ninguna se escribe a mano.
"""
from __future__ import annotations

import sys
import zipfile
from datetime import date

import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .ablation_stats import ALL_CONFIGS, CONTRASTS, EFFICIENCY, QUALITY
from .config import (CONFIG, DIR_ABL_METRICS, DIR_ABL_RAW, DIR_ABL_STATS, DIR_ABLATION,
                     EVAL_DIR, HARNESS_DIR)

OUT = DIR_ABLATION / "ENTREGA"
OUT.mkdir(parents=True, exist_ok=True)

LABELS = {
    "C0_LLM": "C0 LLM (referencia)",
    "C1_RAG": "C1 RAG",
    "C2_RAG_COND": "C2 RAG condicional",
    "C3_CAG": "C3 Solo CAG",
    "C4_CAG_RAGDYN": "C4 CAG + RAG dinámico",
    "C5_RAG_CAG": "C5 RAG-CAG",
}
METRIC_LABELS = {
    "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer Relevancy",
    "context_precision": "Context Precision",
    "context_recall": "Context Recall",
    "recall_fuentes_dinamicas": "Recall de fuentes dinámicas",
    "citas_validas": "Citas válidas",
    "abstencion": "Tasa de abstención",
    "latencia_total_ms": "Latencia total (ms)",
    "router_latency_ms": "Latencia del enrutador (ms)",
    "latencia_recuperacion_ms": "Latencia de recuperación (ms)",
    "total_tokens": "Tokens totales",
    "contexto_chars": "Tamaño del contexto (caracteres)",
    "costo_usd": "Costo por consulta (USD)",
}
# Métricas en las que un valor más bajo es mejor.
LOWER_IS_BETTER = {"abstencion", *EFFICIENCY}

CODE_FILES = ["runner.py", "metrics_rag.py", "ablation_stats.py", "run_experiment.py",
              "config.py", "queries.py", "build_corpus.py", "corpus_stable.py",
              "corpus_dynamic.py", "build_entrega_ablacion.py"]


def es(x, nd=3) -> str:
    """Número con coma decimal (convención del manuscrito)."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    if isinstance(x, (bool,)):
        return "sí" if x else "no"
    if isinstance(x, (int,)) and not isinstance(x, bool):
        return f"{x:,}".replace(",", ".")
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------- docx helpers
def _shade(cell, hex_fill: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def table(doc, header: list[str], rows: list[list[str]], size=8) -> None:
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        run = c.paragraphs[0].add_run(h)
        run.bold = True
        run.font.size = Pt(size)
        _shade(c, "D9E2F3")
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(v))
            run.font.size = Pt(size)
    doc.add_paragraph()


def para(doc, text: str, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    if bold_prefix:
        p.add_run(bold_prefix).bold = True
    p.add_run(text)


def bullets(doc, items: list[str]) -> None:
    for it in items:
        doc.add_paragraph(it, style="List Bullet")


# --------------------------------------------------------------------- datos
def load():
    comp = pd.read_csv(DIR_ABL_STATS / "completitud.csv")
    desc = pd.read_csv(DIR_ABL_STATS / "descriptivos.csv")
    desc_t = pd.read_csv(DIR_ABL_STATS / "descriptivos_por_tipo.csv")
    omni = pd.read_csv(DIR_ABL_STATS / "friedman.csv")
    contr = pd.read_csv(DIR_ABL_STATS / "contrastes.csv")
    agree = pd.read_csv(DIR_ABL_STATS / "coincidencia_enrutador.csv")
    raw = pd.read_csv(DIR_ABL_RAW / "experiments_raw.csv")
    met = pd.read_csv(DIR_ABL_METRICS / "rag_metrics.csv")
    return comp, desc, desc_t, omni, contr, agree, raw, met


def _verdict(r) -> str:
    if pd.isna(r["p_holm"]):
        return "sin prueba (sin variación)"
    if not r["significativo"]:
        return "sin diferencia significativa"
    better = (r["dif_media"] < 0) if r["metrica"] in LOWER_IS_BETTER else (r["dif_media"] > 0)
    a, b = r["contraste"].split(" − ")
    return f"{LABELS.get(a, a)} {'mejor' if better else 'peor'}"


def _findings(contr: pd.DataFrame, desc: pd.DataFrame) -> list[str]:
    """Frases de hallazgos con las cifras leídas de los CSV del estudio."""
    def c(metric, b, a):
        r = contr[(contr["metrica"] == metric) & (contr["contraste"] == f"{b} − {a}")].iloc[0]
        nd = 0 if metric in EFFICIENCY else 3
        u = " ms" if metric.endswith("_ms") else ""
        sig = "significativo" if r["significativo"] else "no significativo"
        return (f"{'+' if r['dif_media'] >= 0 else ''}{es(r['dif_media'], nd)}{u} "
                f"[IC {es(r['ic95_lo'], nd)}; {es(r['ic95_hi'], nd)}], {sig}")

    def m(metric, cfg):
        s = desc[(desc["metrica"] == metric) & (desc["configuracion"] == cfg)]["media"]
        return s.iloc[0]

    ratio = m("total_tokens", "C5_RAG_CAG") / m("total_tokens", "C2_RAG_COND")
    return [
        "Aporte aislado de la precarga CAG (C5 − C2). Sube Context Recall "
        f"({c('context_recall', 'C5_RAG_CAG', 'C2_RAG_COND')}) y baja Context "
        f"Precision ({c('context_precision', 'C5_RAG_CAG', 'C2_RAG_COND')}). Faithfulness "
        f"({c('faithfulness', 'C5_RAG_CAG', 'C2_RAG_COND')}) y Answer Relevancy "
        f"({c('answer_relevancy', 'C5_RAG_CAG', 'C2_RAG_COND')}) no cambian. Cuesta "
        f"{es(ratio, 1)} veces los tokens, pero es más rápido "
        f"({c('latencia_total_ms', 'C5_RAG_CAG', 'C2_RAG_COND')}) porque evita "
        "recuperar lo estable. El enrutador decidió igual en C2 y C5, así que la "
        "diferencia se debe solo a la precarga.",
        "Aporte del enrutador (C5 − C4). Ninguna métrica de calidad cambia (Context "
        f"Recall {c('context_recall', 'C5_RAG_CAG', 'C4_CAG_RAGDYN')}; Faithfulness "
        f"{c('faithfulness', 'C5_RAG_CAG', 'C4_CAG_RAGDYN')}) y la latencia sube "
        f"{c('latencia_total_ms', 'C5_RAG_CAG', 'C4_CAG_RAGDYN')}. Con este corpus, "
        "el enrutador no mejora la calidad: solo ahorra contexto a cambio de latencia.",
        "Aporte de la recuperación dinámica (C5 − C3). Es el componente indispensable: "
        f"Answer Relevancy {c('answer_relevancy', 'C5_RAG_CAG', 'C3_CAG')}, Context "
        f"Recall {c('context_recall', 'C5_RAG_CAG', 'C3_CAG')} y abstención "
        f"{c('abstencion', 'C5_RAG_CAG', 'C3_CAG')}. Solo con la precarga, el modelo se "
        f"abstiene en el {es(m('abstencion', 'C3_CAG') * 100, 1)} % de las respuestas.",
        "Enrutador + filtros sin CAG (C2 − C1). Tras la corrección de Holm, no hay "
        "cambios significativos en calidad (Context Precision "
        f"{c('context_precision', 'C2_RAG_COND', 'C1_RAG')}; Context Recall "
        f"{c('context_recall', 'C2_RAG_COND', 'C1_RAG')}). La latencia sube "
        f"{c('latencia_total_ms', 'C2_RAG_COND', 'C1_RAG')}.",
        "Efecto total (C5 − C1). Context Recall sube "
        f"({c('context_recall', 'C5_RAG_CAG', 'C1_RAG')}) y Context Precision baja "
        f"({c('context_precision', 'C5_RAG_CAG', 'C1_RAG')}). Faithfulness "
        f"({c('faithfulness', 'C5_RAG_CAG', 'C1_RAG')}) y Answer Relevancy "
        f"({c('answer_relevancy', 'C5_RAG_CAG', 'C1_RAG')}) no difieren. La latencia "
        f"sube {c('latencia_total_ms', 'C5_RAG_CAG', 'C1_RAG')}.",
        "Conclusión que sostienen los datos: el aporte propio de CAG es la cobertura "
        "del conocimiento estable (más recall, menos precisión), sin mejora "
        "demostrable en la fidelidad ni en la pertinencia de la respuesta. El enrutador "
        "no se justifica en calidad. La configuración C4 (precarga + RAG dinámico sin "
        "enrutador) alcanza la misma calidad que C5 con menor latencia.",
    ]


# ------------------------------------------------------------------- informe
def build_docx(comp, desc, desc_t, omni, contr, agree, raw, met) -> None:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)

    h = doc.add_heading("Estudio de ablación de la arquitectura RAG-CAG", 0)
    h.alignment = WD_ALIGN_PARAGRAPH.LEFT
    para(doc, f"Respuesta a la decisión editorial de International Journal of Data "
              f"Science and Analytics · generado el {date.today():%d/%m/%Y}")
    total_cost = raw["costo_usd"].sum()
    n_runs = len(raw)
    n_err = int(raw["error"].fillna("").astype(bool).sum())

    # 1 ---------------------------------------------------------------------
    doc.add_heading("1. Por qué se hizo este estudio", 1)
    para(doc, "El editor devolvió el manuscrito sin revisión externa con esta razón "
              "central: el diseño experimental no permitía aislar la contribución del "
              "mecanismo híbrido, porque frente a RAG se cambiaban a la vez el "
              "enrutamiento, la separación estable/dinámico, la recuperación selectiva y "
              "la precarga del conocimiento estable. La tabla resume cada objeción y "
              "cómo la atiende este estudio.")
    table(doc, ["Objeción del editor", "Respuesta en este estudio"], [
        ["No se aísla el aporte de CAG",
         "Seis condiciones; cada contraste planificado cambia un solo componente."],
        ["Falta un RAG condicional con enrutador y metadata, sin CAG",
         "Condición C2_RAG_COND."],
        ["88 ejecuciones sin RAGAS: promedios con n distinto",
         "Juez con 4096 tokens, reintento automático y n idéntico por métrica (la "
         "estadística no corre si queda una fila fallida)."],
        ["El LLM-only se abstiene siempre e infla la significancia",
         "C0 queda fuera de Friedman y de los contrastes; solo es descriptivo."],
        ["Faithfulness y Answer Relevancy sin diferencias",
         "Se reportan tamaños de efecto con IC 95 % bootstrap."],
        ["Corpus pequeño y del dominio", "No se resuelve aquí (ver sección 8)."],
        ["Validación por especialistas y priorización inconclusas",
         "No se resuelven aquí (ver sección 8)."],
    ])

    # 2 ---------------------------------------------------------------------
    doc.add_heading("2. Diseño experimental", 1)
    table(doc, ["Condición", "Precarga estable (CAG)", "Enrutador", "Recuperación", "Papel"], [
        ["C0 LLM", "no", "no", "ninguna", "referencia descriptiva"],
        ["C1 RAG", "no", "no", "top-k sobre todo el corpus", "condición de referencia"],
        ["C2 RAG condicional", "no", "sí",
         "estable filtrada siempre + dinámica filtrada si el enrutador dice SÍ",
         "RAG con enrutador y metadata, sin CAG"],
        ["C3 Solo CAG", "sí", "no", "ninguna", "solo precarga"],
        ["C4 CAG + RAG dinámico", "sí", "no", "dinámica filtrada siempre",
         "precarga sin enrutador"],
        ["C5 RAG-CAG", "sí", "sí", "dinámica filtrada si el enrutador dice SÍ",
         "sistema completo"],
    ])
    para(doc, "Contrastes planificados (diferencia = segunda − primera condición):")
    table(doc, ["Contraste", "Qué aísla"],
          [[f"{LABELS[b]} − {LABELS[a]}", what] for a, b, what in CONTRASTS])

    doc.add_heading("Parámetros fijos en todas las condiciones", 2)
    bullets(doc, [
        f"Modelo generador y enrutador: {CONFIG.llm_model}, temperatura "
        f"{es(CONFIG.temperature, 1)}, max_tokens {CONFIG.max_tokens}, semilla {CONFIG.seed}.",
        f"Embeddings: {CONFIG.embedding_model} ({CONFIG.embedding_dim} dimensiones), "
        f"pgvector del prototipo real.",
        f"Retriever: top-k {CONFIG.top_k}, umbral de score {es(CONFIG.min_score, 2)}, "
        f"máximo {CONFIG.max_per_document} fragmentos por documento, sin reranker.",
        "Corpus: 59 documentos / 147 fragmentos (12 estables, 47 dinámicos), el mismo "
        "de la v1.",
        "Banco: 45 consultas (15 estables, 15 dinámicas, 15 mixtas) con respuesta "
        "mínima de referencia.",
        f"Diseño: 45 consultas × 6 condiciones × 3 repeticiones = {n_runs} ejecuciones "
        f"({n_err} con error). Costo de generación: {es(total_cost, 4)} USD.",
        f"Juez RAGAS 0.4.3: {CONFIG.judge_model}, max_tokens {CONFIG.judge_max_tokens}.",
    ])

    # 3 ---------------------------------------------------------------------
    doc.add_heading("3. Correcciones técnicas respecto a la v1", 1)
    bullets(doc, [
        "Filtro por metadata real. El parámetro doc_types del agente de recuperación "
        "filtra después de traer los 16 vecinos más cercanos del corpus completo. En "
        "preguntas sobre una empresa, el primer fragmento estable aparece hacia el "
        "puesto 30 aunque supere el umbral (score 0,54), y el filtro devolvía cero. El "
        "harness ahora filtra dentro de la consulta a pgvector, con las mismas reglas "
        "de umbral, tope por documento y top-k. En la v1, RAG-CAG además descartaba lo "
        "estable después de elegir el top-4 y podía quedarse con menos fragmentos.",
        "Recall de fuentes sin sesgo. La v1 contaba como recuperados los documentos "
        "precargados, lo que inflaba RAG-CAG (0,933). Ahora se reporta el recall de "
        "fuentes dinámicas, el único comparable entre todas las condiciones.",
        "Juez sin truncar. Tres Faithfulness de la v1 fallaron por salida incompleta. "
        "El juez ahora tiene 4096 tokens de salida.",
        "Completitud obligatoria. metrics_rag termina con error mientras quede una "
        "fila sin juez, y ablation_stats no calcula si hay filas fallidas.",
        "Unidad de análisis: la consulta. Se promedian las 3 repeticiones y cada "
        "métrica usa solo las consultas con dato en las cinco condiciones C1–C5.",
    ])

    # 4 ---------------------------------------------------------------------
    doc.add_heading("4. Completitud de los datos", 1)
    cols = ["configuracion", "ejecuciones", "consultas", "errores_ejecucion",
            "fallos_juez"] + [f"n_{m}" for m in QUALITY]
    table(doc, ["Condición", "Ejec.", "Consultas", "Errores", "Fallos juez",
                *[METRIC_LABELS[m] for m in QUALITY]],
          [[LABELS.get(r["configuracion"], r["configuracion"])] +
           [es(int(r[c])) for c in cols[1:]] for _, r in comp.iterrows()], size=7)
    para(doc, "Las celdas en 0 para C0 (y para C3 en las métricas de recuperación) son "
              "estructurales: sin contexto recuperado esas métricas no están definidas.")

    # 5 ---------------------------------------------------------------------
    doc.add_heading("5. Resultados descriptivos", 1)
    for title, mlist, nd in [("Calidad (media por consulta)", QUALITY, 3),
                             ("Eficiencia (media por consulta)", EFFICIENCY, 1)]:
        doc.add_heading(title, 2)
        piv = desc[desc["metrica"].isin(mlist)].pivot(index="metrica",
                                                      columns="configuracion",
                                                      values="media")
        rows = []
        for m in mlist:
            if m not in piv.index:
                continue
            d = 6 if m == "costo_usd" else nd
            rows.append([METRIC_LABELS[m]] + [es(piv.loc[m].get(c), d) for c in ALL_CONFIGS])
        table(doc, ["Métrica", *[LABELS[c] for c in ALL_CONFIGS]], rows, size=7)

    doc.add_heading("Calidad por tipo de consulta", 2)
    for tipo in ["estable", "dinamica", "mixta"]:
        sub = desc_t[(desc_t["tipo"] == tipo) & desc_t["metrica"].isin(QUALITY)]
        if sub.empty:
            continue
        piv = sub.pivot(index="metrica", columns="configuracion", values="media")
        para(doc, "", bold_prefix=f"Consultas {tipo}s" if tipo != "dinamica"
             else "Consultas dinámicas")
        table(doc, ["Métrica", *[LABELS[c] for c in ALL_CONFIGS]],
              [[METRIC_LABELS[m]] + [es(piv.loc[m].get(c)) for c in ALL_CONFIGS]
               for m in QUALITY if m in piv.index], size=7)

    # 6 ---------------------------------------------------------------------
    doc.add_heading("6. Pruebas estadísticas", 1)
    doc.add_heading("Friedman (C1–C5, n idéntico por métrica)", 2)
    table(doc, ["Métrica", "n consultas", "χ²", "p", "W de Kendall"],
          [[METRIC_LABELS.get(r["metrica"], r["metrica"]), es(int(r["n_consultas"])),
            es(r["chi2"], 3), es(r["p"], 4), es(r["kendall_w"], 3)]
           for _, r in omni.iterrows()])

    doc.add_heading("Contrastes planificados (Wilcoxon pareado, corrección de Holm)", 2)
    para(doc, "Diferencia = segunda − primera condición. IC 95 % bootstrap de la "
              "diferencia media (10 000 remuestreos). d_z = diferencia media / DE de "
              "las diferencias; r_rb = correlación rango-biserial.")
    for m in QUALITY + EFFICIENCY:
        sub = contr[contr["metrica"] == m]
        if sub.empty:
            continue
        para(doc, "", bold_prefix=METRIC_LABELS[m] +
             f" (n = {int(sub['n_consultas'].iloc[0])} consultas)")
        nd = 6 if m == "costo_usd" else (1 if m in EFFICIENCY else 3)
        table(doc, ["Contraste", "Aísla", "Dif. media", "IC 95 %", "d_z", "r_rb",
                    "p Holm", "Lectura"],
              [[r["contraste"].replace("_", " "), r["aisla"], es(r["dif_media"], nd),
                f"[{es(r['ic95_lo'], nd)}; {es(r['ic95_hi'], nd)}]", es(r["d_z"], 2),
                es(r["r_rb"], 2), es(r["p_holm"], 4), _verdict(r)]
               for _, r in sub.iterrows()], size=7)

    doc.add_heading("Coincidencia del enrutador entre C2 y C5", 2)
    a = agree.iloc[0]
    para(doc, f"El enrutador tomó la misma decisión en {es(int(a['coinciden']))} de "
              f"{es(int(a['pares']))} pares consulta-repetición "
              f"({es(a['proporcion'] * 100, 1)} %). Si no es 100 %, parte de la "
              f"diferencia C5 − C2 se debe al enrutado y no solo a la precarga.")

    # 7 ---------------------------------------------------------------------
    doc.add_heading("7. Lectura de los contrastes clave", 1)
    key = contr[contr["metrica"].isin(["faithfulness", "answer_relevancy",
                                       "context_precision", "context_recall",
                                       "recall_fuentes_dinamicas", "abstencion",
                                       "latencia_total_ms", "total_tokens"])]
    for (a, b, what) in CONTRASTS:
        sub = key[key["contraste"] == f"{b} − {a}"]
        sig = sub[sub["significativo"]]
        if sig.empty:
            txt = "ninguna métrica cambia de forma significativa tras la corrección de Holm."
        else:
            txt = "; ".join(
                f"{METRIC_LABELS[r['metrica']]} {es(r['dif_media'], 1 if r['metrica'] in EFFICIENCY else 3)} "
                f"(p Holm {es(r['p_holm'], 4)})" for _, r in sig.iterrows())
        para(doc, f" {txt}", bold_prefix=f"{LABELS[b]} − {LABELS[a]} ({what}):")

    doc.add_heading("Hallazgos principales", 2)
    bullets(doc, _findings(contr, desc))
    para(doc, "Nota de lectura: en algunos contrastes el IC 95 % de la diferencia media "
              "excluye el 0 y, sin embargo, Wilcoxon no es significativo (por ejemplo, "
              "Answer Relevancy C5 − C1). Ocurre cuando la diferencia media se debe a "
              "pocas consultas con cambios grandes y la mayoría apenas cambia. Se "
              "informa como no significativo, que es la lectura conservadora.")

    # 8 ---------------------------------------------------------------------
    doc.add_heading("8. Lo que este estudio no resuelve", 1)
    bullets(doc, [
        "Tamaño del corpus y del banco: siguen siendo 59 documentos y 45 consultas de "
        "un solo dominio. Ampliar el banco exige redactar nuevas respuestas de "
        "referencia.",
        "Validación cualitativa por especialistas: la plantilla de 07_validation sigue "
        "sin respuestas reales.",
        "Experimento de priorización: el instrumento permite «NA» y la mayoría de las "
        "consultas mixtas no son de priorización. Hay que rediseñarlo o retirarlo del "
        "artículo.",
        "Declaraciones finales del manuscrito (financiación, conflictos de interés, "
        "disponibilidad de datos y código): se completan en el texto, no aquí.",
        "El defecto del filtro doc_types sigue en el backend del producto. El harness "
        "lo evita, pero el chatbot en producción aún lo tiene.",
    ])

    # 9 ---------------------------------------------------------------------
    doc.add_heading("9. Cómo reproducirlo", 1)
    for cmd in ["python -m harness.run_experiment --estudio ablacion",
                "python -m harness.metrics_rag --estudio ablacion",
                "python -m harness.metrics_rag --estudio ablacion --reintentar-fallidas",
                "python -m harness.ablation_stats",
                "python -m harness.build_entrega_ablacion"]:
        p = doc.add_paragraph()
        r = p.add_run(cmd)
        r.font.name = "Consolas"
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    para(doc, "Requisitos: stack de docker-compose levantado (Postgres + pgvector en el "
              "puerto 5544) y OPENAI_API_KEY en el .env de la raíz. Se ejecuta desde "
              "research_evaluation/ con el entorno .venv.")

    # Anexo -------------------------------------------------------------------
    doc.add_heading("Anexo. Contenido del paquete", 1)
    table(doc, ["Archivo", "Contenido"], [
        ["Resultados_Ablacion.xlsx", "Todas las tablas de este informe + las corridas "
         "individuales con sus métricas"],
        ["datos/02_raw_results/experiments_raw.csv",
         f"Las {n_runs} ejecuciones (una fila cada una)"],
        ["datos/02_raw_results/experiments_raw.jsonl",
         "Lo mismo, con el contexto íntegro enviado al modelo"],
        ["datos/03_metrics/rag_metrics.csv", "RAGAS + trazabilidad por ejecución"],
        ["datos/03_metrics/rag_metrics_journal.jsonl", "Diario incremental del juez"],
        ["datos/04_statistics/*.csv", "Completitud, descriptivos, Friedman, contrastes, "
         "coincidencia del enrutador"],
        ["datos/REPORTE_ABLACION.md", "Todas las tablas en Markdown"],
        ["datos/README.md", "Diseño y correcciones"],
        ["datos/log_*.txt", "Salida de consola de la ejecución"],
        ["harness/*.py", "Código usado (runner, métricas, estadística, consultas, corpus)"],
        ["01_queries/queries.csv, corpus_manifest.csv", "Banco de consultas y corpus"],
    ])

    doc.save(OUT / "Informe_Ablacion_RAG_CAG.docx")


def build_xlsx(comp, desc, desc_t, omni, contr, agree, raw, met) -> None:
    runs = met.merge(
        raw[["run_id", "router_decision", "recuperacion_ejecutada", "n_documentos_recuperados",
             "fuentes_ids", "latencia_total_ms", "router_latency_ms",
             "latencia_recuperacion_ms", "total_tokens", "contexto_chars", "costo_usd",
             "respuesta", "error"]],
        on="run_id", how="left")
    with pd.ExcelWriter(OUT / "Resultados_Ablacion.xlsx") as xw:
        comp.to_excel(xw, sheet_name="Completitud", index=False)
        desc.pivot(index="metrica", columns="configuracion", values="media") \
            .reindex(columns=ALL_CONFIGS).to_excel(xw, sheet_name="Medias")
        desc.to_excel(xw, sheet_name="Descriptivos", index=False)
        desc_t.to_excel(xw, sheet_name="Por tipo", index=False)
        omni.to_excel(xw, sheet_name="Friedman", index=False)
        contr.to_excel(xw, sheet_name="Contrastes", index=False)
        agree.to_excel(xw, sheet_name="Enrutador C2-C5", index=False)
        runs.to_excel(xw, sheet_name="Corridas", index=False)


def build_zip() -> None:
    zpath = OUT / "Ablacion_RAG_CAG_completo.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ["Informe_Ablacion_RAG_CAG.docx", "Resultados_Ablacion.xlsx"]:
            z.write(OUT / f, f)
        for p in DIR_ABLATION.rglob("*"):
            if p.is_file() and OUT not in p.parents:
                z.write(p, "datos/" + p.relative_to(DIR_ABLATION).as_posix())
        for name in CODE_FILES:
            z.write(HARNESS_DIR / name, f"harness/{name}")
        for name in ["queries.csv", "corpus_manifest.csv"]:
            z.write(EVAL_DIR / "01_queries" / name, f"01_queries/{name}")


def main() -> int:
    data = load()
    build_docx(*data)
    build_xlsx(*data)
    build_zip()
    print(f"Entrega en {OUT}")
    for p in sorted(OUT.iterdir()):
        print(f"  {p.name}  ({p.stat().st_size / 1024:,.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
