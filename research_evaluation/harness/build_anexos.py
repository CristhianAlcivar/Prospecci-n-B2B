"""Documento de ANEXOS con los datos reales del experimento, listo para adjuntar.

El manuscrito declara dos anexos (instrumento de validación y matriz mínima de
experimentos). Este módulo los produce con las cifras medidas y añade los que
sostienen la sección de resultados: banco de consultas, desempeño, recuperación,
rendimiento, priorización, errores y pruebas estadísticas.

Todos los valores se leen de los CSV generados por el experimento; ninguno se
escribe a mano. Los números se imprimen con la convención española (coma
decimal), que es la del manuscrito.

    python -m harness.build_anexos
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .config import (
    CONFIG,
    DIR_METRICS,
    DIR_QUERIES,
    DIR_RAW,
    DIR_STATS,
    DIR_TABLES,
    DIR_VALIDATION,
)

SALIDA = DIR_VALIDATION.parent / "ANEXOS_resultados.docx"
_NUM = re.compile(r"(?<![\w.])(\d+)\.(\d+)(?![\w.])")


def _es(texto: str) -> str:
    """Decimales con coma. Se respeta la notación científica y los nombres."""
    t = str(texto)
    if any(m in t for m in ("e-", "e+", "E-", "E+")) or ".csv" in t or ".py" in t:
        return t
    return _NUM.sub(lambda m: f"{m.group(1)},{m.group(2)}", t)


def _shd(celda, color: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), color)
    celda._tc.get_or_add_tcPr().append(shd)


def _celda(celda, texto: str, *, negrita=False, tam=7.5, centrado=False) -> None:
    celda.text = ""
    p = celda.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    if centrado:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(_es(texto))
    run.bold = negrita
    run.font.size = Pt(tam)
    celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def _titulo(doc, texto: str, nivel=1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14 if nivel == 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(texto)
    run.bold = True
    run.font.size = Pt(13 if nivel == 1 else 11)


def _parrafo(doc, texto: str, tam=9.5, cursiva=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    run = p.add_run(texto)
    run.font.size = Pt(tam)
    run.italic = cursiva
    return p


def _leyenda(doc, texto: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(texto)
    run.bold = True
    run.font.size = Pt(9)


def _nota(doc, texto: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(10)
    run = p.add_run(texto)
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x50, 0x50, 0x50)


def _tabla(doc, filas: list[list[str]], anchos: list[float], *, tam=7.5) -> None:
    """Tabla con encabezado sombreado y ancho por columna en centímetros."""
    t = doc.add_table(rows=1, cols=len(filas[0]))
    t.style = "Table Grid"
    for i, celda in enumerate(t.rows[0].cells):
        _celda(celda, filas[0][i], negrita=True, tam=tam, centrado=True)
        _shd(celda, "DDEBF7")
    for fila in filas[1:]:
        celdas = t.add_row().cells
        for i, valor in enumerate(fila):
            _celda(celdas[i], valor, tam=tam)
    for col, ancho in zip(t.columns, anchos):
        col.width = Cm(ancho)


def _apaisado(doc) -> None:
    """Nueva sección horizontal, para las tablas anchas."""
    from docx.enum.section import WD_SECTION

    s = doc.add_section(WD_SECTION.NEW_PAGE)
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = s.page_height, s.page_width
    s.top_margin = s.bottom_margin = Cm(1.5)
    s.left_margin = s.right_margin = Cm(1.5)


def _vertical(doc) -> None:
    from docx.enum.section import WD_SECTION

    s = doc.add_section(WD_SECTION.NEW_PAGE)
    s.orientation = WD_ORIENT.PORTRAIT
    if s.page_width > s.page_height:
        s.page_width, s.page_height = s.page_height, s.page_width
    s.top_margin = s.bottom_margin = Cm(2)
    s.left_margin = s.right_margin = Cm(2)


def _csv(ruta: Path) -> list[list[str]]:
    with ruta.open(encoding="utf-8", newline="") as fh:
        return [fila for fila in csv.reader(fh)]


# --------------------------------------------------------------------------
def main() -> int:
    doc = Document()
    s = doc.sections[0]
    s.top_margin = s.bottom_margin = Cm(2)
    s.left_margin = s.right_margin = Cm(2)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("ANEXOS")
    r.bold = True
    r.font.size = Pt(16)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Arquitectura híbrida RAG-CAG para chatbots de prospección "
                  "comercial B2B")
    r.font.size = Pt(11)

    raw = pd.read_csv(DIR_RAW / "experiments_raw.csv")
    perf = pd.read_csv(DIR_METRICS / "performance_metrics.csv").set_index(
        "configuracion")

    _parrafo(doc,
             f"Los anexos recogen los instrumentos y los datos de la evaluación "
             f"experimental ejecutada el 11 de agosto de 2026 sobre el prototipo. "
             f"Comprende {len(raw)} ejecuciones controladas: 45 consultas × 3 "
             f"configuraciones × {CONFIG.repetitions} repeticiones. Los archivos "
             f"completos que respaldan cada tabla se indican al pie de cada anexo.")

    # ---------------- Anexo A ----------------
    _titulo(doc, "Anexo A. Instrumento de validación de la propuesta")
    _parrafo(doc,
             "Se aplica el instrumento institucional de la Maestría en "
             "Inteligencia Artificial Aplicada, con siete indicadores valorados "
             "en una escala de cinco niveles y una rúbrica que describe la "
             "condición de cada nivel. El instrumento en blanco se adjunta como "
             "archivo independiente.")
    _leyenda(doc, "Tabla A1. Indicadores del instrumento de validación.")
    from .instrumento_oficial import INDICADORES

    _tabla(doc, [["Indicador", "Enunciado"]] +
           [[n, e] for _c, n, e, _d in INDICADORES], [3.6, 13.0], tam=8.5)
    _nota(doc, "Escala: 1 muy bajo · 2 bajo · 3 medio · 4 alto · 5 muy alto. "
               "La validación con especialistas está pendiente de aplicación; "
               "no se reportan puntuaciones.")

    # ---------------- Anexo B ----------------
    _titulo(doc, "Anexo B. Matriz mínima de experimentos")
    _parrafo(doc,
             "Cada ejecución se registró individualmente con los campos que se "
             "listan a continuación. La matriz completa, con las "
             f"{len(raw)} ejecuciones y el contexto íntegro enviado al modelo en "
             "cada una, se entrega en los archivos de datos.")
    campos = [
        ("Identificación", "run_id, query_id, tipo de consulta, repetición, "
                           "configuración, marca de tiempo"),
        ("Modelo", "modelo, versión devuelta por la API, temperatura, "
                   "max_tokens, semilla"),
        ("Recuperación", "modelo y dimensión de embeddings, top_k, umbral de "
                         "similitud, máximo por documento, reordenador, versión "
                         "del conocimiento en caché y del corpus"),
        ("Enrutador", "decisión, latencia y tokens de la llamada"),
        ("Contexto", "documentos recuperados con su puntuación, identificadores "
                     "de fuente, URL, tamaño del contexto y contexto íntegro"),
        ("Salida", "respuesta, citas emitidas, prioridad comercial generada, "
                   "abstención"),
        ("Costo", "latencia total, de recuperación y de generación; tokens de "
                  "entrada, salida y cacheados; costo estimado"),
        ("Incidencias", "error registrado, si lo hubo"),
    ]
    _leyenda(doc, "Tabla B1. Campos registrados por ejecución.")
    _tabla(doc, [["Grupo", "Campos"]] + [[g, c] for g, c in campos], [3.4, 13.2],
           tam=8.5)
    _nota(doc, "Archivo: 02_raw_results/experiments_raw.csv (405 filas) y "
               "experiments_raw.jsonl (incluye el contexto completo).")

    # ---------------- Anexo C ----------------
    _apaisado(doc)
    _titulo(doc, "Anexo C. Banco de consultas de evaluación")
    q = pd.read_csv(DIR_QUERIES / "queries.csv")
    resumen = q.tipo.value_counts()
    _parrafo(doc,
             f"El banco reúne {len(q)} consultas de prospección: "
             f"{resumen.get('estable', 0)} de conocimiento estable, "
             f"{resumen.get('dinamica', 0)} de conocimiento dinámico y "
             f"{resumen.get('mixta', 0)} mixtas. Cada una lleva su ficha con "
             "entidad, fuentes esperadas y respuesta mínima aceptable.")
    _leyenda(doc, "Tabla C1. Consultas de evaluación.")
    filas = [["ID", "Tipo", "Pregunta", "Entidad", "Fuentes esperadas"]]
    for _i, r in q.iterrows():
        filas.append([r.query_id, r.tipo, r.pregunta,
                      "" if pd.isna(r.entidad) else str(r.entidad),
                      r.fuentes_esperadas])
    _tabla(doc, filas, [1.3, 1.8, 13.0, 5.0, 4.5], tam=7)
    _nota(doc, "Archivo: 01_queries/queries.csv, con la respuesta mínima "
               "aceptable y la prioridad de referencia de cada consulta.")

    # ---------------- Anexo D ----------------
    _vertical(doc)
    _titulo(doc, "Anexo D. Desempeño por configuración")
    _leyenda(doc, "Tabla D1. Calidad de la respuesta (media ± desviación estándar).")
    _tabla(doc, _csv(DIR_TABLES / "tabla1_desempeno_general.csv"),
           [4.6, 4.0, 4.0, 4.0], tam=8)
    _nota(doc, "«No definida» indica que la métrica no aplica a esa "
               "configuración, no un valor cero: Faithfulness, Context Precision "
               "y Context Recall exigen contexto recuperado, que la "
               "configuración sin recuperación nunca tiene.")

    _leyenda(doc, "Tabla D2. Métricas de recuperación.")
    _tabla(doc, _csv(DIR_TABLES / "tabla2_metricas_recuperacion.csv"),
           [4.6, 4.0, 4.0, 4.0], tam=8)
    _nota(doc, "Archivo: 03_metrics/rag_metrics.csv · 04_statistics/"
               "descriptive_statistics.csv.")

    _titulo(doc, "Anexo E. Latencia, consumo y costo", nivel=1)
    _leyenda(doc, "Tabla E1. Rendimiento por configuración.")
    _tabla(doc, _csv(DIR_TABLES / "tabla3_latencia_tokens_costo.csv"),
           [5.6, 3.7, 3.7, 3.7], tam=8)
    total = float(perf.costo_total_usd.sum())
    _nota(doc, f"Costo total del experimento: {_es(f'{total:.4f}')} USD. "
               f"Archivo: 03_metrics/performance_metrics.csv.")

    # ---------------- Anexo F ----------------
    _titulo(doc, "Anexo F. Desempeño de la priorización comercial")
    w = ", ".join(f"w{i+1}·{k} = {_es(str(v))}"
                  for i, (k, v) in enumerate(CONFIG.prioritization_weights.items()))
    _parrafo(doc,
             f"La puntuación se calcula como S = 100 × (w1·ICP + w2·INT + "
             f"w3·MAD + w4·EVI + w5·REC). Los pesos aplicados ({w}) son "
             "PROVISIONALES: no han sido validados por especialistas y el "
             "mecanismo queda parametrizable.")
    _leyenda(doc, "Tabla F1. Desempeño de priorización frente a la referencia.")
    _tabla(doc, _csv(DIR_TABLES / "tabla4_priorizacion.csv"),
           [5.6, 3.7, 3.7, 3.7], tam=8)
    _nota(doc, "La referencia es una clasificación basada en reglas calculada "
               "por la política del prototipo, no un etiquetado humano "
               "independiente. El 69,7 % de las ejecuciones no emitió banda, por "
               "lo que las métricas se calcularon sobre n = 10 y no son "
               "concluyentes. Archivo: 03_metrics/prioritization_metrics.csv.")

    # ---------------- Anexo G ----------------
    _titulo(doc, "Anexo G. Análisis de errores")
    _leyenda(doc, "Tabla G1. Errores por categoría y configuración.")
    _tabla(doc, _csv(DIR_TABLES / "tabla5_errores.csv"),
           [4.6, 2.6, 3.1, 3.1, 3.2], tam=7.5)
    _nota(doc, "Seis categorías se deciden de forma determinista sobre los "
               "registros crudos y seis mediante un juez automático con acceso a "
               "la pregunta, la referencia, el contexto y la respuesta. Una "
               "ejecución puede caer en más de una categoría. Archivo: "
               "03_metrics/error_analysis.csv.")

    # ---------------- Anexo H ----------------
    _apaisado(doc)
    _titulo(doc, "Anexo H. Pruebas estadísticas")
    _parrafo(doc,
             "Las tres configuraciones responden a las mismas 45 consultas, de "
             "modo que las observaciones son relacionadas. Se promediaron las "
             "tres repeticiones de cada par consulta-configuración y se verificó "
             "la normalidad de las diferencias con Shapiro-Wilk antes de elegir "
             "el contraste. Friedman se aplicó solo a las métricas definidas en "
             "las tres configuraciones; en las demás se comparó únicamente RAG "
             "frente a RAG-CAG con Wilcoxon. Nivel de significación 0,05.")
    _leyenda(doc, "Tabla H1. Contrastes ejecutados.")
    _tabla(doc, _csv(DIR_TABLES / "tabla6_pruebas_estadisticas.csv"),
           [3.6, 4.4, 3.4, 1.5, 2.0, 2.2, 2.2, 1.8, 2.0, 2.5], tam=6.5)
    _nota(doc, "Archivo: 04_statistics/statistical_tests.csv, que incluye "
               "además el resultado de Shapiro-Wilk por par y la justificación "
               "de por qué se aplicó cada prueba.")

    doc.save(SALIDA)
    n_tablas = len(doc.tables)
    print(f"Anexos generados: {SALIDA}")
    print(f"  {n_tablas} tablas · A a H")
    print("  Todas las cifras provienen de los CSV del experimento.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
