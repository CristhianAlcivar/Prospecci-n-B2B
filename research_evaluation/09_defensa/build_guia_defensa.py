"""Genera la guía de defensa (Word) con cifras reales del experimento del 11-ago-2026."""
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "05_figures"
OUT = Path(__file__).resolve().parent / "Guia_defensa_RAG_CAG.docx"
DASH = "https://claude.ai/artifact/CPXgdyBV3Go3NcVxUEYR6y"

INK = RGBColor(0x11, 0x1A, 0x24)
ACCENT = RGBColor(0x1F, 0x5F, 0xAD)
MUTED = RGBColor(0x55, 0x60, 0x6C)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Cm(2.2))
sec.top_margin, sec.bottom_margin = Cm(2), Cm(2)

st = doc.styles
st["Normal"].font.name = "Calibri"
st["Normal"].font.size = Pt(11)
st["Normal"].element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st["Normal"].paragraph_format.space_after = Pt(6)
st["Normal"].paragraph_format.line_spacing = 1.15
for name, size, color in (("Heading 1", 17, ACCENT), ("Heading 2", 13.5, INK), ("Heading 3", 11.5, INK)):
    s = st[name]
    s.font.name = "Calibri"
    s.font.size = Pt(size)
    s.font.bold = True
    s.font.color.rgb = color
    s.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    s.paragraph_format.space_before = Pt(14 if name == "Heading 1" else 10)
    s.paragraph_format.space_after = Pt(6)
    s.paragraph_format.keep_with_next = True


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def runs(p, text):
    """Texto con **negritas** simples."""
    parts = text.split("**")
    for i, part in enumerate(parts):
        if part:
            r = p.add_run(part)
            r.bold = i % 2 == 1
    return p


def para(text, *, italic=False, color=None, size=None, align=None, after=None):
    p = runs(doc.add_paragraph(), text)
    for r in p.runs:
        r.italic = italic or r.italic
        if color:
            r.font.color.rgb = color
        if size:
            r.font.size = Pt(size)
    if align:
        p.alignment = align
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    return p


def bullets(items, style="List Bullet"):
    for it in items:
        p = runs(doc.add_paragraph(style=style), it)
        p.paragraph_format.space_after = Pt(3)


def table(header, rows, widths, *, first_bold=True, size=9.5):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shade(c, "1F5FAD")
    for k, row in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            p = runs(cells[i].paragraphs[0], str(v))
            for r in p.runs:
                r.font.size = Pt(size)
                if i == 0 and first_bold:
                    r.bold = True
            if k % 2 == 1:
                shade(cells[i], "EEF3F9")
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def callout(title, text, fill="FFF6DD"):
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    c = t.rows[0].cells[0]
    c.width = Cm(16.6)
    shade(c, fill)
    c.text = ""
    p = c.paragraphs[0]
    r = p.add_run(title)
    r.bold = True
    for line in text if isinstance(text, list) else [text]:
        runs(c.add_paragraph(), line).paragraph_format.space_after = Pt(3)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def figure(file, caption, width=16.0):
    path = FIG / file
    if not path.exists():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Cm(width))
    para(caption, italic=True, color=MUTED, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, after=10)


def qa(q, a):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    r = p.add_run("P. " + q)
    r.bold = True
    r.font.color.rgb = ACCENT
    for line in a if isinstance(a, list) else [a]:
        runs(doc.add_paragraph(), line).paragraph_format.left_indent = Cm(0.5)


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ---------------------------------------------------------------- portada
para("GUÍA DE DEFENSA", color=ACCENT, size=12, after=2)
t = doc.add_paragraph()
r = t.add_run("Arquitectura híbrida RAG-CAG para chatbots de prospección comercial B2B")
r.bold = True
r.font.size = Pt(22)
r.font.color.rgb = INK
para("Maestría en Inteligencia Artificial Aplicada · Universidad Tecnológica Israel", color=MUTED)
para("Cristhian Eugenio Alcívar Álvarez · Edison Wladimir Morocho Guayanlema", color=MUTED)
para("Tutor técnico: MSc. Pablo Recalde · Tutor metodológico: PhD. Paúl Baldeón", color=MUTED, after=14)
para("Documento de preparación para los autores. Reúne qué se hizo, cómo se probó, las cifras que hay que "
     "dominar, cómo explicar cada resultado, las preguntas probables del tribunal y los puntos del manuscrito "
     "que conviene corregir antes de la defensa. Todas las cifras salen de las 405 ejecuciones registradas el "
     "11 de agosto de 2026 (carpeta research_evaluation/).")
callout("Contenido", [
    "1. El mensaje en 60 segundos",
    "2. Guion sugerido de la exposición",
    "3. Qué se construyó (explicado simple)",
    "4. Cómo se realizaron las pruebas",
    "5. Resultados que hay que dominar (tablas y figuras)",
    "6. Cómo explicar cada hallazgo",
    "7. Dos puntos delicados que el tribunal puede detectar",
    "8. Preguntas probables del tribunal y respuestas",
    "9. Limitaciones: cómo reconocerlas sin debilitar el trabajo",
    "10. Correcciones al manuscrito antes de la defensa",
    "11. Plan de demostración con el visor de ejecuciones",
    "12. Glosario rápido",
    "13. Hoja de cifras para memorizar",
], fill="EEF3F9")

# ---------------------------------------------------------------- 1
page_break()
doc.add_heading("1. El mensaje en 60 segundos", level=1)
para("Si solo pudieran decir una cosa, que sea esta:")
callout("Mensaje central", [
    "En prospección B2B conviven dos tipos de conocimiento: el **estable** (perfil de cliente ideal, productos, "
    "reglas de calificación) y el **dinámico** (datos de cada empresa, señales recientes). Proponemos tratarlos "
    "distinto: el estable se **precarga** (CAG) y el dinámico se **busca solo cuando hace falta** (RAG), con un "
    "**enrutador** que decide.",
    "Lo comparamos contra un LLM sin conocimiento y contra un RAG clásico, con el mismo modelo, prompt y "
    "parámetros, en 45 consultas × 3 configuraciones × 3 repeticiones = **405 ejecuciones**.",
    "**Resultado:** RAG-CAG cumplió los dos criterios de la pregunta de investigación (recall de fuentes 0,933 ≥ 0,85 "
    "y 37,8 % menos recuperaciones ≥ 30 %), sin diferencias significativas en Faithfulness ni Answer Relevancy. "
    "A cambio, tuvo menor Context Precision (0,418 frente a 0,782), más tokens, más costo y más latencia total.",
    "**Conclusión honesta:** no es mejor en todo; es un **compromiso medible** entre cobertura y precisión/costo, "
    "y el experimento dice exactamente dónde está cada uno.",
], fill="E7F1FB")
para("Respuesta directa a la pregunta de investigación:", after=2)
table(["Criterio de la pregunta", "Umbral", "Resultado RAG-CAG", "¿Se cumple?"], [
    ["Recall de fuentes esperadas", "≥ 0,85", "0,933 (RAG: 0,793; p = 1,35·10⁻³)", "Sí"],
    ["Reducción de recuperaciones frente a RAG", "≥ 30 %", "37,8 % (84 de 135 frente a 135 de 135)", "Sí"],
    ["Faithfulness comparable", "sin pérdida", "0,819 frente a 0,851 (p = 0,511, n.s.)", "Sin diferencia significativa"],
    ["Answer Relevancy comparable", "sin pérdida", "0,532 frente a 0,508 (p = 0,765, n.s.)", "Sin diferencia significativa"],
], [5.2, 2.2, 6.2, 3.0])

# ---------------------------------------------------------------- 2
doc.add_heading("2. Guion sugerido de la exposición", level=1)
para("Pensado para 15 a 20 minutos. Ajusten los tiempos al reglamento del tribunal.")
table(["Bloque", "Min.", "Qué decir", "Apoyo visual"], [
    ["Problema", "2", "Ecuador: 1.073.524 empresas activas (REEM 2024). Los vendedores dedican ~28 % de su semana a vender; "
     "la investigación previa consume tiempo y no deja rastro de por qué se priorizó una cuenta.", "Cifras INEC y Salesforce"],
    ["Pregunta y objetivo", "1", "Leer la pregunta con sus dos umbrales (0,85 y 30 %).", "Diapositiva con la pregunta"],
    ["Método", "3", "Mixto, aplicado, comparativo. SALSA para la revisión; DSRM para el artefacto. "
     "Tres configuraciones, mismo modelo y parámetros; solo cambia el acceso al conocimiento.", "Tabla III; flujo del visor"],
    ["Arquitectura", "2", "Estable precargado (CAG) + enrutador SÍ/NO + búsqueda solo en el corpus dinámico.", "Tabla I"],
    ["Cómo se probó", "2", "Corpus de 59 documentos / 147 fragmentos; 405 ejecuciones el 11-ago-2026 en ~13 min; "
     "28 campos de telemetría por ejecución; RAGAS + juez de errores.", "Línea de tiempo del visor"],
    ["Resultados", "4", "Calidad (Tabla IV), recuperaciones (Tabla VI), rendimiento (Tabla V y Figura 9), errores (Tabla IX).", "Figuras 1, 2, 9 y 8"],
    ["Discusión", "2", "El compromiso cobertura frente a precisión/costo. Por qué la latencia sube aunque se busque menos.", "Figura 9"],
    ["Limitaciones y trabajo futuro", "1", "Corpus pequeño, juez de la misma familia, 88 métricas sin puntuar, priorización pendiente, validación con especialistas en curso.", "Lista breve"],
    ["Conclusión", "1", "Se cumplen los dos umbrales; no hay superioridad general; hoja de ruta concreta.", "Mensaje central"],
], [3.0, 1.0, 8.6, 4.0])
callout("Consejo", "Muestren una ejecución real en vivo (el caso M01 en el inspector del visor). Ver la pregunta, los "
        "documentos recuperados, la respuesta con citas y la evaluación RAGAS convence más que cualquier tabla.")

# ---------------------------------------------------------------- 3
page_break()
doc.add_heading("3. Qué se construyó (explicado simple)", level=1)
doc.add_heading("RAG, CAG y el enrutador", level=2)
bullets([
    "**RAG (Retrieval-Augmented Generation):** antes de responder, el sistema busca en una base vectorial los "
    "fragmentos más parecidos a la pregunta y se los pasa al modelo. Sirve para información que cambia o que el "
    "modelo no conoce.",
    "**CAG (Cache-Augmented Generation):** el conocimiento estable y pequeño se carga completo en el contexto de "
    "todas las consultas, sin buscar. El proveedor lo reutiliza desde su caché (en el experimento, el 88,2 % de la "
    "entrada de RAG-CAG llegó desde caché).",
    "**Enrutador:** una llamada corta al mismo modelo (temperatura 0, máximo 8 tokens) que responde SÍ o NO a "
    "«¿hacen falta datos dinámicos de una empresa concreta?». Si dice SÍ, se busca solo en el corpus dinámico.",
    "**Analogía útil:** el vendedor tiene el manual de la empresa abierto en el escritorio (CAG) y solo va al "
    "archivo a buscar la ficha de un cliente cuando la pregunta lo requiere (RAG).",
])
doc.add_heading("Las tres configuraciones comparadas", level=2)
table(["Configuración", "Qué recibe el modelo", "Para qué sirve en el experimento"], [
    ["A. LLM", "Solo la pregunta y el prompt", "Línea base sin evidencia externa"],
    ["B. RAG", "Pregunta + top-4 fragmentos del corpus completo (59 docs), siempre", "Referencia clásica: cobertura y costo de buscar siempre"],
    ["C. RAG-CAG", "12 documentos estables precargados + top-4 del corpus dinámico (47 docs) solo si el enrutador dice SÍ",
     "La propuesta: trazabilidad, cobertura y recuperación selectiva"],
], [3.0, 7.4, 6.2])
doc.add_heading("Stack técnico (verificado en el repositorio)", level=2)
bullets([
    "Backend Python + FastAPI con arquitectura hexagonal; orquestación con LangGraph.",
    "Generador: gpt-4o-mini-2024-07-18; temperatura 0; max_tokens 700; semilla 20260811.",
    "Embeddings: text-embedding-3-small reducidos a 384 dimensiones; PostgreSQL 16 + pgvector con distancia coseno.",
    "Recuperador: top_k = 4, umbral de similitud 0,30, máximo 2 fragmentos por documento, sin reranker.",
    "El arnés de evaluación (research_evaluation/harness) **importa los componentes reales del prototipo** "
    "(KnowledgeRetrievalAgent, PgVectorStore, YamlCommercialContext, AccountScoringPolicy). No es una maqueta aparte.",
])

# ---------------------------------------------------------------- 4
doc.add_heading("4. Cómo se realizaron las pruebas", level=1)
doc.add_heading("Corpus", level=2)
table(["Bloque", "Documentos", "Fragmentos", "Caracteres", "Contenido"], [
    ["Estable (CAG)", "12", "24", "11.187", "ICP, oferta, políticas, reglas de calificación y puntuación, guiones; generados desde la configuración real del prototipo"],
    ["Dinámico (RAG)", "47", "123", "62.152", "15 cuentas investigadas, 6 evidencias web con URL, 26 fichas del registro de la Superintendencia de Compañías"],
    ["Total", "59", "147", "73.339", "Sin empresas ni cifras ficticias"],
], [3.0, 2.2, 2.2, 2.2, 7.0])
doc.add_heading("Banco de consultas", level=2)
para("45 consultas elegidas para cubrir las tres rutas: 15 estables (se responden con reglas), 15 dinámicas (datos de "
     "una empresa) y 15 mixtas (cruzan reglas con datos de una empresa). Cada consulta tiene identificador, entidad, "
     "fuentes esperadas y una respuesta mínima aceptable que sirve de referencia para RAGAS.")
doc.add_heading("Procedimiento (10 etapas DSRM)", level=2)
bullets([
    "Auditoría del prototipo (la base vectorial estaba vacía) y definición del corpus.",
    "Construcción de los documentos desde el código, la base de datos y fuentes autorizadas.",
    "Indexación de los 59 documentos por la ruta de ingesta real.",
    "Fijación de parámetros comunes: modelo, temperatura, embeddings, recuperador.",
    "Arnés de comparación LLM / RAG / RAG-CAG sin modificar el backend.",
    "Telemetría por ejecución (28 campos) y modelo de priorización de cinco dimensiones.",
    "Redacción de las 45 consultas con su referencia.",
    "Ejecución de las 405 corridas el 11-ago-2026, de 22:22 a 22:35 (hora de Ecuador), con un costo de USD 0,0877.",
    "Métricas RAGAS 0.4.3, pruebas estadísticas y análisis de errores con juez automático.",
    "Preparación del instrumento de validación con especialistas (en curso).",
], style="List Number")
doc.add_heading("Qué se midió y con qué", level=2)
table(["Dimensión", "Métricas", "Cómo se obtuvo"], [
    ["Calidad de respuesta", "Faithfulness, Answer Relevancy", "RAGAS 0.4.3 con gpt-4o-mini como juez"],
    ["Calidad del contexto", "Context Precision, Context Recall", "RAGAS, contra la respuesta mínima de referencia"],
    ["Trazabilidad", "Recall de fuentes esperadas, cobertura y validez de citas", "Determinístico: comparar IDs recuperados y citados con los esperados"],
    ["Eficiencia", "Latencia por etapa, tokens (incl. caché), costo", "Telemetría del arnés; precios de gpt-4o-mini"],
    ["Fallos", "12 categorías (abstención incorrecta, alucinación, etc.)", "Reglas determinísticas + juez automático"],
    ["Estadística", "Shapiro-Wilk, Friedman + Kendall W, Wilcoxon + Holm, d de Cohen", "Pares por consulta (media de las 3 repeticiones), n = 45"],
], [3.4, 5.6, 7.6])
callout("Por qué es una comparación justa",
        "Modelo, versión, temperatura, max_tokens, semilla, prompt de sistema, embeddings y parámetros del "
        "recuperador son idénticos en las tres configuraciones. Lo único que cambia es el acceso al conocimiento. "
        "Cada ejecución guarda el contexto íntegro enviado al modelo, así que cualquier resultado se puede auditar.")

# ---------------------------------------------------------------- 5
page_break()
doc.add_heading("5. Resultados que hay que dominar", level=1)
doc.add_heading("Calidad y trazabilidad (Tabla IV)", level=2)
table(["Métrica", "LLM", "RAG", "RAG-CAG", "Lectura"], [
    ["Faithfulness", "no definida", "0,851 (n=99)", "0,819 (n=89)", "Sin diferencia (p = 0,511)"],
    ["Answer Relevancy", "0,000 (n=135)", "0,508 (n=102)", "0,532 (n=90)", "Sin diferencia (p = 0,765)"],
    ["Context Precision", "no definida", "0,782 (n=92)", "0,418 (n=90)", "Gana RAG (p = 2,36·10⁻⁶; d = 1,00)"],
    ["Context Recall", "no definida", "0,755 (n=92)", "0,860 (n=90)", "Gana RAG-CAG (p = 0,0247)"],
    ["Recall de fuentes esperadas", "0,000", "0,793", "0,933", "Gana RAG-CAG (p = 1,35·10⁻³)"],
    ["Citas válidas", "—", "1,000", "1,000", "Nunca se citó un fragmento inexistente"],
    ["Respuesta útil", "0,000", "0,526", "0,630", ""],
], [3.6, 2.4, 2.6, 2.6, 5.4])
figure("fig1_faithfulness_relevancy.png", "Figura 1 del artículo. Faithfulness y Answer Relevancy por configuración.", 14.5)
figure("fig2_context_precision_recall.png", "Figura 2 del artículo. Context Precision y Context Recall de RAG y RAG-CAG.", 14.5)
doc.add_heading("Por tipo de consulta (Answer Relevancy)", level=2)
table(["Tipo", "RAG", "RAG-CAG", "Recuperación RAG-CAG", "Lectura"], [
    ["Estable", "0,787", "0,765", "3/45 (6,7 %)", "Casi igual, sin buscar en 42 de 45"],
    ["Dinámica", "0,494", "0,546", "45/45 (100 %)", "Ligera ventaja híbrida"],
    ["Mixta", "0,132", "0,284", "36/45 (80 %)", "Mayor ventaja, pero valores absolutos bajos"],
], [2.4, 1.8, 2.0, 3.6, 6.8])
figure("fig7_relevancia_por_tipo.png", "Figura 3 del artículo. Answer Relevancy por tipo de consulta y configuración.", 13.5)

doc.add_heading("Rendimiento operativo (Tabla V)", level=2)
table(["Indicador", "LLM", "RAG", "RAG-CAG"], [
    ["Latencia media (ms)", "1.166,43", "2.097,10", "2.464,81"],
    ["Latencia mediana (ms)", "1.078,40", "1.908,21", "2.130,70"],
    ["P95 (ms)", "1.696,46", "3.358,30", "4.010,22"],
    ["Latencia del enrutador (ms)", "0", "0", "525,90 (no figura en el artículo)"],
    ["Latencia de recuperación (ms)", "0,00", "443,65", "256,63"],
    ["Latencia de generación (ms)", "1.166,33", "1.653,11", "1.675,81"],
    ["Recuperaciones ejecutadas", "0 %", "100 %", "62,2 %"],
    ["Tokens promedio por consulta", "294,97", "1.085,70", "3.910,18"],
    ["Entrada servida desde caché", "0 %", "18,0 %", "88,2 %"],
    ["Costo promedio (USD)", "0,000072", "0,000194", "0,000383"],
    ["Costo total (USD)", "0,009684", "0,026257", "0,051742"],
], [6.0, 3.0, 3.0, 4.6])
figure("fig9_latencia_enrutador.png", "Figura propuesta (fig9). La llamada del enrutador (+526 ms) supera el ahorro en "
       "recuperación (−187 ms); por eso RAG-CAG tarda 368 ms más en promedio que RAG.", 16.5)

doc.add_heading("Enrutador (Tabla VI)", level=2)
table(["Tipo de consulta", "Recuperó", "No recuperó", "Decisión correcta"], [
    ["Estable (lo correcto es NO)", "3/45", "42/45", "93,3 %"],
    ["Dinámica (lo correcto es SÍ)", "45/45", "0/45", "100 %"],
    ["Mixta (lo correcto es SÍ)", "36/45", "9/45", "80 %"],
    ["Total", "84/135 (62,2 %)", "51/135", "Reducción del 37,8 % frente a RAG"],
], [5.4, 3.4, 3.2, 4.6])
para("Dato extra útil: el enrutador tomó **la misma decisión en las 3 repeticiones para las 45 consultas**. Es "
     "determinista; sus errores son sistemáticos, no aleatorios.")

doc.add_heading("Errores (Tabla IX)", level=2)
table(["Categoría", "RAG", "RAG-CAG"], [
    ["Ejecuciones con algún fallo", "47,41 %", "37,04 %"],
    ["Abstención incorrecta", "30,37 %", "29,63 %"],
    ["Contexto insuficiente", "21,48 %", "11,85 %"],
    ["Recomendación sin evidencia", "12,59 %", "5,93 %"],
    ["Alucinación", "5,93 %", "1,48 %"],
    ["Recuperación incorrecta", "4,44 %", "0,00 %"],
    ["Información desactualizada", "0,00 %", "2,96 %"],
], [7.6, 4.5, 4.5])
figure("fig6_errores.png", "Figura 8 del artículo. Porcentaje de errores por categoría y arquitectura.", 14.5)

doc.add_heading("Contrastes estadísticos (Tabla VIII)", level=2)
table(["Métrica", "Prueba", "p", "Resultado"], [
    ["Answer Relevancy (3 configs.)", "Friedman (χ² = 40,063; W = 0,445)", "< 10⁻⁸", "Hay diferencias, debidas al LLM sin contexto"],
    ["Answer Relevancy RAG vs RAG-CAG", "Wilcoxon + Holm", "0,765", "No significativa"],
    ["Faithfulness", "Wilcoxon", "0,511", "No significativa"],
    ["Context Precision", "Wilcoxon", "2,36·10⁻⁶", "A favor de RAG"],
    ["Context Recall", "Wilcoxon", "0,0247", "A favor de RAG-CAG"],
    ["Recall de fuentes", "Wilcoxon", "1,35·10⁻³", "A favor de RAG-CAG"],
    ["Latencia total", "Wilcoxon", "1,32·10⁻⁴", "Mayor en RAG-CAG"],
    ["Latencia de recuperación", "Wilcoxon", "3,21·10⁻⁵", "Menor en RAG-CAG"],
    ["Tokens totales", "Wilcoxon", "< 10⁻⁸", "Mayor en RAG-CAG"],
], [5.0, 5.2, 2.2, 4.2])

# ---------------------------------------------------------------- 6
page_break()
doc.add_heading("6. Cómo explicar cada hallazgo", level=1)
items = [
    ("¿Por qué el LLM sale con 0?",
     "Porque el prompt obliga a responder solo con evidencia y a abstenerse con NO_TENGO_INFORMACION_SUFICIENTE "
     "si no la tiene. Sin acceso al corpus, se abstuvo en 135 de 135 ejecuciones, que es el comportamiento "
     "correcto. El 0 no mide «lo malo que es el modelo», mide que sin conocimiento externo no hay respuesta "
     "verificable. Por eso Faithfulness y las métricas de contexto quedan «no definidas» y no se ponen en cero."),
    ("¿Por qué RAG-CAG tiene peor Context Precision?",
     "Porque siempre envía los 12 documentos estables, aunque la pregunta solo use uno o dos. RAGAS cuenta esos "
     "fragmentos no pertinentes como ruido. No es que la búsqueda vectorial sea peor; es el costo de precargar "
     "todo el bloque. La mejora natural es un CAG selectivo (cargar solo el subconjunto relevante)."),
    ("¿Por qué gana en Context Recall y recall de fuentes?",
     "Porque el conocimiento estable está siempre presente: nunca se «olvida» una regla o el ICP. Más cobertura "
     "es justamente lo que promete CAG. Ver el punto delicado de la sección 7."),
    ("Si busca menos, ¿por qué tarda más?",
     "Por el enrutador. Cada consulta de RAG-CAG hace una llamada extra al modelo para decidir si busca, con una "
     "media de 525,90 ms. Eso supera los 187 ms que ahorra en recuperación. Resultado: +368 ms frente a RAG "
     "(Figura 9). La generación casi no cambia (+23 ms) gracias a la caché."),
    ("¿Por qué cuesta el doble?",
     "Porque procesa 3,6 veces más tokens (3.910 frente a 1.086). La caché abarata la mayoría (88,2 % de la entrada "
     "a mitad de precio), por eso el costo solo se duplica. En absoluto es poco: 10.000 consultas costarían "
     "unos USD 3,83 con RAG-CAG frente a USD 1,94 con RAG."),
    ("¿Por qué Faithfulness y Answer Relevancy no cambian?",
     "Más contexto no empeoró la generación: el modelo sigue apoyándose en la evidencia en la misma medida. Esto "
     "sostiene que la pérdida de precisión de contexto no se tradujo en peores respuestas."),
    ("¿Por qué las mixtas tienen relevancia tan baja (0,284 y 0,132)?",
     "Son las más difíciles: necesitan cruzar una regla con datos de una empresa. El fallo dominante es la "
     "abstención incorrecta (el modelo dice que no tiene información cuando sí la tenía). Además, en 9 de 45 el "
     "enrutador decidió no buscar y dejó la pregunta sin los datos de la empresa."),
    ("¿Qué significa el 2,96 % de información desactualizada?",
     "Es el riesgo propio de CAG: el contenido precargado puede quedar viejo. Justifica una política de "
     "expiración y versionado visible para el enrutador (el diseño ya tiene metadatos de fecha y versión)."),
    ("¿Por qué la priorización no es concluyente?",
     "El prompt permitía responder «NA» si la pregunta no pedía priorizar, y el 69,7 % lo hizo. Quedaron n = 10 "
     "casos por arquitectura, insuficientes. Es una falla del instrumento, no del sistema. Ya está reformulado el "
     "banco (Tabla B5) con puntaje y banda obligatorios para una segunda ronda."),
]
for q, a in items:
    qa(q, a)

# ---------------------------------------------------------------- 7
doc.add_heading("7. Dos puntos delicados que el tribunal puede detectar", level=1)
callout("7.1  El recall de fuentes de 0,933 está favorecido por diseño", [
    "En el cálculo, para RAG-CAG los 12 documentos estables cuentan siempre como disponibles, porque están "
    "precargados (harness/metrics_rag.py). Separando por tipo de fuente (conteo sobre todas las fuentes esperadas "
    "de las 135 ejecuciones):",
    "• Fuentes **estables**: RAG 0,537 · RAG-CAG 1,000 (por construcción).",
    "• Fuentes **dinámicas**: RAG 0,829 · RAG-CAG **0,771** (RAG-CAG pierde, por los 9 «NO» del enrutador en mixtas; "
    "en dinámicas puras ambas dan 0,889).",
    "**Cómo responder:** «Es correcto: la ventaja en recall de fuentes proviene de tener siempre disponible el "
    "conocimiento estable, que es precisamente la hipótesis de CAG; RAG, con top-4, deja fuera fuentes estables en "
    "casi la mitad de los casos. En fuentes dinámicas RAG-CAG queda algo por debajo por los falsos NO del "
    "enrutador en consultas mixtas, que identificamos como el error más costoso y como prioridad de mejora.»",
    "Mejor que lo digan ustedes antes de que se lo pregunten: muestra dominio y honestidad.",
], fill="FDECEC")
callout("7.2  «Niveles comparables» no es lo mismo que «equivalentes»", [
    "La pregunta pide mantener niveles comparables de Faithfulness y Answer Relevancy. Lo que se mostró es que "
    "**no hay diferencia significativa** (p = 0,511 y p = 0,765). No se hizo una prueba de equivalencia (por "
    "ejemplo, TOST con un margen predefinido), y con 45 pares la potencia es limitada.",
    "**Cómo responder:** «No encontramos evidencia de pérdida, y las medias son cercanas (0,819 frente a 0,851; "
    "0,532 frente a 0,508). Formalmente, demostrar equivalencia requeriría una prueba con margen predefinido y una "
    "muestra mayor; lo dejamos como trabajo futuro.»",
], fill="FDECEC")

# ---------------------------------------------------------------- 8
page_break()
doc.add_heading("8. Preguntas probables del tribunal y respuestas", level=1)
para("Respuestas cortas, para decir en voz alta. Primero la idea, luego el dato.", italic=True, color=MUTED)
doc.add_heading("Sobre el diseño", level=2)
qa("¿Qué aporta su trabajo frente a lo que ya existe?",
   "La literatura trata por separado la recuperación adaptativa (Self-RAG), el contexto precargado (CAG), la "
   "evaluación (RAGAS, ARES) y la puntuación de oportunidades. Nuestro aporte es integrarlos en un flujo de "
   "prospección B2B con trazabilidad de fuentes, y compararlos contra RAG y un LLM base bajo las mismas consultas "
   "y el mismo modelo, midiendo calidad, costo y errores a la vez.")
qa("¿Por qué no usar solo RAG, o solo CAG?",
   ["Solo RAG busca incluso cuando la respuesta es una regla fija (busca en el 100 % de los casos) y con top-4 "
    "puede dejar fuera reglas necesarias. Solo CAG no escala para datos de miles de empresas que cambian: no caben "
    "ni se mantienen frescos en un contexto precargado.",
    "El híbrido usa cada mecanismo donde tiene sentido; el experimento cuantifica cuánto se gana y cuánto se paga."])
qa("¿Cómo decide el enrutador?",
   "Es una llamada al mismo gpt-4o-mini con un prompt que pregunta si hacen falta datos dinámicos de una empresa "
   "concreta; responde SÍ o NO, con temperatura 0 y máximo 8 tokens. Acertó en el 93,3 % de las estables, el "
   "100 % de las dinámicas y el 80 % de las mixtas.")
qa("¿No se podría hacer el enrutador más barato?",
   "Sí, y es la mejora más directa: un clasificador por reglas o por embeddings evitaría la llamada de ~526 ms. "
   "Con ese cambio la latencia de RAG-CAG quedaría por debajo de la de RAG, pero no lo medimos, así que lo "
   "presentamos como hipótesis de trabajo futuro, no como resultado.")
qa("¿Por qué gpt-4o-mini?",
   "Por costo, disponibilidad de caché de prompt y estabilidad de versión (fijamos gpt-4o-mini-2024-07-18). "
   "Usar un solo modelo es una limitación reconocida: el comportamiento podría variar con otros.")
qa("¿Por qué top_k = 4 y umbral 0,30?",
   "Son los parámetros del prototipo en producción, y los mantuvimos idénticos en ambas configuraciones con "
   "recuperación. No hicimos un análisis de sensibilidad; es una línea de mejora.")
qa("¿Por qué embeddings de 384 dimensiones?",
   "text-embedding-3-small permite reducir la dimensión; 384 es la que usa el esquema pgvector del prototipo. "
   "Reduce almacenamiento y tiempo de búsqueda con una pérdida pequeña de calidad.")
doc.add_heading("Sobre el método y la estadística", level=2)
qa("Si la temperatura es 0, ¿para qué tres repeticiones?",
   "Porque la API no es completamente determinista aun con temperatura 0 y semilla fija. En los datos, solo 11 "
   "(LLM), 18 (RAG) y 13 (RAG-CAG) de las 45 consultas dieron exactamente la misma respuesta en las tres "
   "repeticiones. Además, la latencia varía entre corridas. Repetir permite medir esa variabilidad.")
qa("¿Cómo emparejaron los datos para las pruebas?",
   "Por consulta: se promediaron las tres repeticiones de cada consulta en cada configuración, dando 45 pares. "
   "Así no se tratan como independientes ejecuciones que no lo son.")
qa("¿Por qué pruebas no paramétricas?",
   "Shapiro-Wilk sobre las diferencias pareadas no garantizó normalidad y son medidas repetidas. Por eso Friedman "
   "para tres configuraciones, Wilcoxon para pares y corrección de Holm-Bonferroni en las comparaciones múltiples.")
qa("¿Por qué Faithfulness solo se compara entre RAG y RAG-CAG?",
   "Porque no está definida para el LLM sin contexto: no hay contexto contra el cual medir fidelidad. Lo mismo "
   "para Context Precision y Recall.")
qa("Hay 88 ejecuciones sin métricas RAGAS. ¿No sesga eso?",
   ["Se agotó la cuota de la API durante la evaluación. No imputamos valores para no inventar puntuaciones; por eso "
    "los n van de 89 a 102. Las métricas determinísticas (fuentes, citas, latencia, tokens, costo, errores) están "
    "completas para las 405.",
    "El faltante afecta a las tres configuraciones y se debe a la cuota, no al contenido de la respuesta. Se puede "
    "completar sin repetir lo ya pagado: el arnés guarda un diario incremental y tiene la opción --reintentar-fallidas."])
qa("El juez es de la misma familia que el generador. ¿No hay sesgo?",
   "Es posible y lo reconocemos en el artículo. La forma de controlarlo es replicar con un juez de otro proveedor "
   "y revisar manualmente una muestra; está planteado como trabajo futuro.")
qa("¿Por qué la correlación de Spearman de RAG-CAG es 1,000 si su accuracy es 0?",
   "Con n = 10 y pocas bandas, RAG-CAG asignó todas las bandas una posición desplazada (error ordinal medio 1,00), "
   "pero en el mismo orden que la referencia. Por eso el orden coincide y la banda exacta no. No lo interpretamos "
   "como desempeño perfecto; la muestra es insuficiente y por eso se reformuló el banco.")
doc.add_heading("Sobre datos, ética y alcance", level=2)
qa("¿Los datos son reales?",
   "Sí. Las fichas mercantiles vienen de datos abiertos de la Superintendencia de Compañías, Valores y Seguros. "
   "Los resúmenes de las 15 cuentas los generó previamente el sistema a partir de páginas web reales; no se "
   "verificaron como fuente primaria independiente y lo declaramos como limitación.")
qa("¿Se contactó a alguna empresa o se enviaron mensajes?",
   "No. No hubo contacto con prospectos ni envío de mensajes durante las pruebas.")
qa("¿Qué pasa con los datos personales?",
   "Se usó información pública o autorizada; el sistema no decide contactar a nadie, solo recomienda con "
   "evidencia y la decisión queda en el vendedor. La validación con especialistas se hace con consentimiento según "
   "la LOPDP.")
qa("¿Se puede generalizar?",
   "No todavía. El corpus es pequeño (59 documentos), de un solo país y un solo dominio. Está pensado para "
   "observar el comportamiento del enrutador en condiciones controladas. Si el bloque estable crece mucho, el "
   "costo de precargarlo podría hacer inconveniente la estrategia; eso hay que medirlo.")
qa("¿Dónde está la validación con especialistas?",
   ["Está en curso. El instrumento (Anexo A) evalúa 7 criterios con escala de 1 a 5 y se resumirá con V de Aiken. "
    "Todavía no hay instrumentos recibidos y no reportamos valores.",
    "Importante: la carpeta 07_validation/D_demostracion contiene datos **sintéticos** de ejemplo. Nunca los "
    "presenten como resultados."])
qa("¿Qué harían primero si continuaran?",
   "1) Ejecutar la segunda ronda de priorización con el banco reformulado. 2) Completar la validación con "
   "especialistas. 3) Probar un enrutador más barato y un CAG selectivo. 4) Evaluar un reranker con pruebas de "
   "ablación. 5) Replicar con otro juez.")

# ---------------------------------------------------------------- 9
doc.add_heading("9. Limitaciones: cómo reconocerlas sin debilitar el trabajo", level=1)
para("Formula cada una en tres tiempos: la limitación, por qué no invalida lo encontrado y qué se hará.")
table(["Limitación", "Por qué no invalida el resultado", "Qué sigue"], [
    ["Corpus pequeño (59 docs)", "Es un estudio de caso controlado; el objetivo era observar el comportamiento del enrutador", "Variar el tamaño del corpus y los sectores"],
    ["Un solo modelo y un solo juez de la misma familia", "La comparación es interna: las tres configuraciones comparten modelo y juez", "Replicar con otro juez y una muestra manual"],
    ["88 ejecuciones sin RAGAS", "Sin imputación; métricas determinísticas completas", "Completar con --reintentar-fallidas"],
    ["Priorización con n = 10", "Se reporta como no concluyente, sin forzar conclusiones", "Segunda ronda con banco reformulado"],
    ["Pesos de puntuación provisionales", "Se usan solo para comparar arquitecturas", "Validación con especialistas"],
    ["Recall de fuentes favorecido por la precarga", "Refleja la hipótesis de CAG; se reporta desglosado", "Reportar recall dinámico por separado"],
    ["Sin prueba de equivalencia", "No hay evidencia de pérdida de calidad", "TOST con margen predefinido"],
    ["Cuentas investigadas no verificadas como fuente primaria", "Se declaró; las fichas mercantiles sí son oficiales", "Verificación manual"],
], [4.8, 6.4, 5.4])

# ---------------------------------------------------------------- 10
page_break()
doc.add_heading("10. Correcciones al manuscrito antes de la defensa", level=1)
para("Detalles que un lector atento puede señalar. Conviene corregirlos o, al menos, tener la explicación lista.")
table(["Sección", "Qué dice", "Sugerencia"], [
    ["2.4 F Implementación", "«Python 3.11, TensorFlow 2.15 y LangGraph 1.2.9»",
     "TensorFlow no aparece en backend/requirements.txt; verificar y quitarlo si no se usa. El entorno de evaluación tiene LangGraph 1.2.11: confirmar la versión del backend."],
    ["2.1 Resumen", "«CAG se utiliza para detectar y recuperar información estable»",
     "CAG no recupera: precarga. Sugerido: «CAG mantiene precargado el conocimiento estable…»."],
    ["2.5 B, primer párrafo", "«RAG alcanzó 0.508 ± 0.410 (n = 102)…» sin nombrar la métrica",
     "Añadir «En Answer Relevancy, RAG alcanzó…»."],
    ["2.6 Discusión", "El párrafo «En términos absolutos, el costo por consulta es pequeño…» aparece dos veces", "Eliminar el duplicado."],
    ["2.6 Discusión, penúltimo párrafo", "«…solo muestran que las mejoras propuestas se mantienen en cobertura…»",
     "Dice lo contrario de lo que se quiere. Sugerido: «…deben mostrar si las mejoras mantienen la cobertura sin aumentar el costo…»."],
    ["1.3 Vinculación", "«No conocemos la fecha de ejecución.»", "Reformular: «La fecha de ejecución se acordará con la empresa colaboradora.»"],
    ["2.3 A", "Línea suelta que empieza con «. La recomendación se mantiene…»", "Unirla al párrafo anterior."],
    ["Pregunta de investigación", "«manteniendo niveles comparables»", "Coherente con la sección 7.2: hablar de «sin diferencias significativas»."],
    ["Terminología", "Mezcla «Recuerdo/Recall de Contexto», «Fidelidad/Faithfulness»", "Unificar: usar los nombres RAGAS en inglés en todo el texto."],
    ["Recall de fuentes", "Se reporta 0,933 sin desglose", "Añadir una frase con el desglose estable/dinámico (sección 7.1)."],
    ["Rendimiento", "La Tabla V no muestra la latencia del enrutador", "Añadir la fila (525,90 ms) y la Figura 9 propuesta."],
    ["Corpus y marca", "Los documentos del corpus mencionan «SETEINFO»; el artículo nombra a TIDSEC",
     "Si muestran contextos en la demo, tener clara la explicación o usar capturas sin el nombre."],
    ["Fechas en los datos", "Los CSV registran 2026-08-12 03:22 UTC", "Es el 11 de agosto a las 22:22 en Ecuador (UTC−5). Tenerlo claro si alguien abre los datos."],
], [3.4, 5.6, 7.6], size=9)

# ---------------------------------------------------------------- 11
doc.add_heading("11. Plan de demostración con el visor de ejecuciones", level=1)
para(f"Visor en línea: {DASH}")
para("Copia local sin conexión: research_evaluation/08_dashboard/visor_ejecuciones.html (se abre con doble clic en "
     "cualquier navegador). Llévenla en un USB por si falla internet.")
callout("Antes de la defensa", [
    "El enlace es privado: compártanlo desde el menú Share si el tribunal va a abrirlo.",
    "Abran la copia local una vez en el equipo de la sala para comprobar que carga.",
    "Tengan las figuras PNG (carpeta 05_figures) como respaldo.",
], fill="EEF3F9")
para("Recorrido sugerido (3 minutos):", after=2)
bullets([
    "**Paso 1.** **Línea de tiempo:** «Estas son las 405 ejecuciones reales, en el orden en que se lanzaron; tres repeticiones en unos 13 minutos.»",
    "**Paso 2.** **Tiempos, tokens y costo:** señalar la latencia por etapa y el tramo del enrutador.",
    "**Paso 3.** **Inspector con M01:** RAG se abstiene; RAG-CAG responde con citas. Mostrar los documentos recuperados con su similitud, la respuesta y las métricas.",
    "**Paso 4.** **Inspector con E03:** el enrutador dice NO, no se busca nada y la respuesta es igual de buena y más rápida (1.728 frente a 4.458 ms).",
    "**Paso 5.** **Inspector con M05:** honestidad: aquí el enrutador se equivoca, no busca y la respuesta falla. Es el caso que motiva las mejoras.",
    "**Paso 6.** Los botones «i» explican cada gráfico si el tribunal pregunta qué está viendo.",
])

# ---------------------------------------------------------------- 12
doc.add_heading("12. Glosario rápido", level=1)
table(["Término", "Definición en una línea"], [
    ["Faithfulness", "Proporción de afirmaciones de la respuesta que están respaldadas por el contexto entregado."],
    ["Answer Relevancy", "Qué tan directamente la respuesta atiende la pregunta (0 si se abstiene)."],
    ["Context Precision", "Qué parte del contexto entregado era pertinente, ponderando el orden."],
    ["Context Recall", "Qué parte de la respuesta de referencia se puede sostener con el contexto."],
    ["Recall de fuentes esperadas", "Fracción de las fuentes que debían usarse que efectivamente estuvieron disponibles."],
    ["P95", "Latencia por debajo de la cual quedó el 95 % de las ejecuciones."],
    ["Shapiro-Wilk", "Prueba de normalidad; decidió usar pruebas no paramétricas."],
    ["Friedman / Kendall W", "Comparación de tres condiciones pareadas / tamaño del efecto (0 a 1)."],
    ["Wilcoxon signed-rank", "Comparación de dos condiciones pareadas sin suponer normalidad."],
    ["Holm-Bonferroni", "Corrección de p para comparaciones múltiples."],
    ["d de Cohen", "Tamaño del efecto; d = 1,00 en Context Precision es un efecto grande."],
    ["V de Aiken", "Coeficiente de validez de contenido a partir del juicio de especialistas."],
    ["DSRM", "Design Science Research Methodology (Peffers et al.): ciclo para construir y evaluar un artefacto."],
    ["SALSA", "Búsqueda, evaluación, síntesis y análisis: marco para la revisión de literatura."],
    ["ICP / INT / MAD / EVI / REC", "Dimensiones de priorización: encaje con perfil ideal, intención, madurez digital, calidad de evidencia y actualidad."],
], [4.6, 12.0])

# ---------------------------------------------------------------- 13
page_break()
doc.add_heading("13. Hoja de cifras para memorizar", level=1)
table(["Dato", "Valor"], [
    ["Ejecuciones", "405 = 45 consultas × 3 configuraciones × 3 repeticiones"],
    ["Fecha y duración", "11-ago-2026, 22:22–22:35 (Ecuador) · costo total USD 0,0877"],
    ["Corpus", "59 documentos / 147 fragmentos (12 estables + 47 dinámicos)"],
    ["Modelo", "gpt-4o-mini-2024-07-18 · T = 0 · 700 tokens · semilla 20260811"],
    ["Recuperador", "text-embedding-3-small 384 d · pgvector coseno · top_k 4 · umbral 0,30"],
    ["Recall de fuentes", "RAG-CAG 0,933 frente a RAG 0,793 (umbral 0,85 ✔)"],
    ["Reducción de recuperaciones", "37,8 % (84/135 frente a 135/135) (umbral 30 % ✔)"],
    ["Faithfulness", "0,819 frente a 0,851 · p = 0,511 (n.s.)"],
    ["Answer Relevancy", "0,532 frente a 0,508 · p = 0,765 (n.s.)"],
    ["Context Precision", "0,418 frente a 0,782 · p = 2,36·10⁻⁶ · d = 1,00 (pierde RAG-CAG)"],
    ["Context Recall", "0,860 frente a 0,755 · p = 0,0247 (gana RAG-CAG)"],
    ["Latencia media", "LLM 1.166 · RAG 2.097 · RAG-CAG 2.465 ms"],
    ["Enrutador", "526 ms de media; aciertos 93,3 % estables · 100 % dinámicas · 80 % mixtas"],
    ["Recuperación", "RAG 444 ms · RAG-CAG 257 ms (media sobre las 135)"],
    ["Tokens por consulta", "RAG 1.086 · RAG-CAG 3.910 (88,2 % desde caché)"],
    ["Costo por consulta", "RAG USD 0,000194 · RAG-CAG USD 0,000383"],
    ["Ejecuciones con fallos", "RAG 47,41 % · RAG-CAG 37,04 %"],
    ["Alucinación", "RAG 5,93 % · RAG-CAG 1,48 %"],
    ["Desactualizada", "RAG 0 % · RAG-CAG 2,96 %"],
    ["Priorización", "69,7 % sin banda · n efectivo = 10 · segunda ronda pendiente"],
    ["Recall dinámico (desglose)", "RAG 0,829 · RAG-CAG 0,771"],
], [5.0, 11.6], size=10)
para("Frase de cierre sugerida: «RAG-CAG cumple los dos umbrales que nos propusimos y no pierde calidad de forma "
     "significativa; paga esa cobertura con precisión de contexto, tokens y latencia. El valor del trabajo es haber "
     "medido ese compromiso con datos reales y trazables, y dejar claro qué mejorar.»", italic=True)

# pie de página con número
for s in doc.sections:
    fp = s.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run()
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), tag)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        r._r.append(el)
    r.font.size = Pt(9)
    r.font.color.rgb = MUTED

doc.save(OUT)
print(OUT)
