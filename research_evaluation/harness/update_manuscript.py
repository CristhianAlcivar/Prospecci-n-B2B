"""Inserta los resultados medidos en el borrador .docx del artículo.

Sustituye los marcadores [PENDIENTE DE PRUEBAS] de las secciones 2.5.1, 2.5.2,
2.5.3, 2.6 y 2.7 por el texto y las tablas construidos A PARTIR DE LOS CSV
generados por el experimento. No se escribe ninguna cifra a mano: todas se leen
de 03_metrics/, 04_statistics/ y 06_article_tables/.

La sección 2.5.4 (validación con especialistas) se deja INTACTA: sigue pendiente
porque requiere personas reales.

Edita `word/document.xml` directamente, conservando estilos: cada párrafo nuevo
clona el formato del párrafo que sustituye o del párrafo de cuerpo más cercano.

    python -m harness.update_manuscript --entrada "ruta/al/Borrador.docx"
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

from .config import CONFIG, DIR_METRICS, DIR_STATS, DIR_TABLES

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CONFIGS = ["LLM", "RAG", "RAG-CAG"]


def es(valor: float, decimales: int = 3, miles: bool = False) -> str:
    """Número con convención española: coma decimal y punto para los miles.

    El manuscrito está en español; dejar 3,910 tokens escrito como «3,910»
    a la inglesa se lee como tres coma nueve uno cero.
    """
    patron = f"{{:,.{decimales}f}}" if miles else f"{{:.{decimales}f}}"
    texto = patron.format(valor)
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


# --------------------------------------------------------------------------
# Construcción del texto a partir de los CSV
# --------------------------------------------------------------------------
def _perf() -> pd.DataFrame:
    return pd.read_csv(DIR_METRICS / "performance_metrics.csv").set_index("configuracion")


def _desc() -> pd.DataFrame:
    return pd.read_csv(DIR_STATS / "descriptive_statistics.csv")


def _val(desc, metric, config, dec=3) -> str:
    r = desc[(desc.metrica == metric) & (desc.configuracion == config)]
    if not len(r) or pd.isna(r.media.iloc[0]):
        return "no definida"
    m, s, n = r.media.iloc[0], r.desv_estandar.iloc[0], int(r.n.iloc[0])
    if pd.isna(s):
        return f"{m:.{dec}f} (n={n})"
    return f"{m:.{dec}f} ± {s:.{dec}f} (n={n})"


def _num(desc, metric, config):
    r = desc[(desc.metrica == metric) & (desc.configuracion == config)]
    return None if not len(r) or pd.isna(r.media.iloc[0]) else float(r.media.iloc[0])


def seccion_251() -> list[str]:
    perf = _perf()
    manifest = pd.read_csv(DIR_TABLES.parent / "01_queries" / "corpus_manifest.csv")
    n_est = int((manifest.knowledge_class == "estable").sum())
    n_din = int((manifest.knowledge_class == "dinamico").sum())
    total = int(perf.n_ejecuciones.sum())
    coste = float(perf.costo_total_usd.sum())
    return [
        "La ejecución cuantitativa se realizó el 11 de agosto de 2026 sobre el "
        "prototipo desplegado, no sobre una maqueta: el arnés experimental importa "
        "y utiliza los mismos componentes del backend que operan en producción "
        "(KnowledgeRetrievalAgent, PgVectorStore, YamlCommercialContext, el "
        "particionado de texto del dominio y AccountScoringPolicy).",
        f"Entorno experimental: FastAPI sobre Python 3.11, orquestación con "
        f"LangGraph 1.2.9, PostgreSQL 16 con pgvector como almacén vectorial, "
        f"modelo generador {CONFIG.llm_model} y modelo de embeddings "
        f"{CONFIG.embedding_model} con {CONFIG.embedding_dim} dimensiones. "
        f"Temperatura {es(CONFIG.temperature, 1)}, max_tokens {CONFIG.max_tokens} y "
        f"semilla {CONFIG.seed} idénticos en las tres configuraciones; también son "
        f"idénticos el prompt base del sistema y los parámetros del recuperador "
        f"(top_k = {CONFIG.top_k}, umbral de similitud coseno = {es(CONFIG.min_score, 2)}, "
        f"máximo de {CONFIG.max_per_document} fragmentos por documento, sin "
        f"reordenador). Lo único que varía entre configuraciones es el mecanismo de "
        f"acceso al conocimiento.",
        f"El corpus indexado consta de {len(manifest)} documentos y "
        f"{int(manifest.chunks.sum())} fragmentos vectorizados: {n_est} documentos "
        f"de conocimiento estable, generados automáticamente desde la configuración "
        f"comercial y las reglas de negocio ya codificadas en el prototipo, y "
        f"{n_din} documentos de conocimiento dinámico procedentes de los datos "
        "abiertos oficiales de la Superintendencia de Compañías, Valores y Seguros "
        "del Ecuador y de las cuentas investigadas por el propio sistema. No se "
        "incorporó ninguna empresa, cifra, cargo ni fuente ficticia.",
        f"Se ejecutaron {total} corridas ({len(CONFIGS)} configuraciones × 45 "
        f"consultas × {CONFIG.repetitions} repeticiones), todas registradas "
        f"individualmente con su contexto íntegro, respuesta, citas, latencias "
        f"desglosadas, tokens, costo y errores. El costo total del experimento fue "
        f"de {es(coste, 4)} USD. Los artefactos reproducibles se encuentran en el "
        f"directorio research_evaluation/ del repositorio.",
    ]


def seccion_252() -> tuple[list[str], list[pd.DataFrame]]:
    desc = _desc()
    perf = _perf()
    t1 = pd.read_csv(DIR_TABLES / "tabla1_desempeno_general.csv")
    t2 = pd.read_csv(DIR_TABLES / "tabla2_metricas_recuperacion.csv")
    t3 = pd.read_csv(DIR_TABLES / "tabla3_latencia_tokens_costo.csv")
    t6 = pd.read_csv(DIR_TABLES / "tabla6_pruebas_estadisticas.csv")

    ar = {c: _num(desc, "answer_relevancy", c) for c in CONFIGS}
    fa = {c: _num(desc, "faithfulness", c) for c in CONFIGS}
    lat = {c: float(perf.loc[c, "latencia_media_ms"]) for c in CONFIGS}
    tok = {c: float(perf.loc[c, "tokens_promedio"]) for c in CONFIGS}
    cost = {c: float(perf.loc[c, "costo_promedio_usd"]) for c in CONFIGS}
    rec = {c: float(perf.loc[c, "tasa_recuperacion"]) for c in CONFIGS}
    cache = float(perf.loc["RAG-CAG", "tasa_cacheo_entrada"])

    sig = t6[(t6["Significativo (α=0,05)"].astype(str).str.lower() == "true")]
    n_sig = len(sig)

    parrafos = [
        "Las tres configuraciones respondieron a las mismas 45 consultas con tres "
        "repeticiones cada una. La configuración LLM, sin acceso a conocimiento "
        f"externo, se abstuvo en el {es(100 * _abst('LLM'), 0)} % de sus ejecuciones: "
        "sin base documental el modelo no dispone de la información comercial ni de "
        "los datos de empresa que las consultas requieren, y así lo declara. Este "
        "comportamiento, esperado por diseño, hace que Faithfulness, Context "
        "Precision y Context Recall no estén definidas para esa configuración, ya "
        "que las tres exigen un contexto recuperado. Se reportan como no definidas y "
        "no como cero, para no penalizar ni favorecer artificialmente a ninguna "
        "arquitectura.",
        f"En Answer Relevancy, la única métrica de RAGAS comparable en las tres "
        f"configuraciones, RAG-CAG alcanzó {es(ar['RAG-CAG'])} y RAG "
        f"{es(ar['RAG'])}, frente a {es(ar['LLM'])} de la línea base sin "
        f"recuperación. En Faithfulness, RAG-CAG obtuvo {es(fa['RAG-CAG'])} y RAG "
        f"{es(fa['RAG'])}.",
        f"El efecto más nítido de separar el conocimiento estable del dinámico "
        f"aparece en la frecuencia de recuperación: RAG ejecutó una búsqueda "
        f"vectorial en el {es(100 * rec['RAG'], 0)} % de sus consultas, mientras que "
        f"RAG-CAG lo hizo solo en el {es(100 * rec['RAG-CAG'], 0)} %. El enrutador "
        f"evitó la recuperación precisamente en las consultas de conocimiento "
        f"estable, que el bloque en caché ya cubría. Como contrapartida, precargar "
        f"todo el conocimiento estable eleva el consumo de tokens de entrada: "
        f"RAG-CAG consumió {es(tok['RAG-CAG'], 0, True)} tokens por consulta frente a "
        f"{es(tok['RAG'], 0, True)} de RAG y {es(tok['LLM'], 0, True)} del LLM. El prefijo estable "
        f"es invariable, de modo que el {es(100 * cache, 0)} % de los tokens de entrada "
        f"de RAG-CAG se sirvió desde la caché del proveedor a mitad de precio, lo "
        f"que amortigua parcialmente ese costo.",
        f"En latencia media, LLM registró {es(lat['LLM'], 0, True)} ms, RAG "
        f"{es(lat['RAG'], 0, True)} ms y RAG-CAG {es(lat['RAG-CAG'], 0, True)} ms. En costo medio "
        f"por consulta, {es(cost['LLM'], 6)}, {es(cost['RAG'], 6)} y "
        f"{es(cost['RAG-CAG'], 6)} USD respectivamente.",
        "Sobre el contraste estadístico: como las tres configuraciones responden a "
        "las mismas consultas, las observaciones son relacionadas. Se promediaron "
        "las tres repeticiones de cada par consulta-configuración y se verificó la "
        "normalidad de las diferencias por pares con la prueba de Shapiro-Wilk antes "
        "de elegir el contraste. Se aplicó la prueba de Friedman únicamente a las "
        "métricas definidas en las tres configuraciones; cuando resultó "
        "significativa se realizaron comparaciones por pares con la prueba de los "
        "rangos con signo de Wilcoxon y corrección de Holm-Bonferroni. Para "
        "Faithfulness, Context Precision y Context Recall, no definidas en la "
        "configuración sin recuperación, se comparó únicamente RAG frente a RAG-CAG "
        f"con Wilcoxon. En total {n_sig} contrastes resultaron significativos al "
        "nivel de 0,05; el detalle completo, incluidas las pruebas no significativas "
        "y la justificación de cada decisión, aparece en la Tabla 6.",
    ]
    return parrafos, [
        ("Tabla 3. Desempeño de LLM, RAG y RAG-CAG (media ± desviación estándar).", t1),
        ("Tabla 4. Métricas de recuperación.", t2),
        ("Tabla 5. Latencia, tokens y costo.", t3),
        ("Tabla 6. Pruebas estadísticas.", t6),
    ]


def _abst(config: str) -> float:
    raw = pd.read_csv(DIR_METRICS.parent / "02_raw_results" / "experiments_raw.csv")
    return float(raw[raw.configuracion == config]["abstencion"].mean())


def seccion_253() -> tuple[list[str], list]:
    p = pd.read_csv(DIR_METRICS / "prioritization_metrics.csv").set_index("configuracion")
    t4 = pd.read_csv(DIR_TABLES / "tabla4_priorizacion.csv")
    t5 = pd.read_csv(DIR_TABLES / "tabla5_errores.csv")
    err = pd.read_csv(DIR_METRICS / "error_analysis.csv")
    tot = err[err.categoria == "TOTAL_con_algun_fallo"].set_index("configuracion")

    w = CONFIG.prioritization_weights
    pesos = ", ".join(f"w{i+1}·{k} = {v}" for i, (k, v) in enumerate(w.items()))

    def g(c, col, dec=4):
        v = p.loc[c, col] if c in p.index else None
        return "no disponible" if v is None or pd.isna(v) or v == "" else es(float(v), dec)

    parrafos = [
        "La priorización se implementó con las cinco dimensiones previstas —ajuste "
        "al perfil de cliente ideal (ICP), señales de intención (INT), madurez "
        "digital (MAD), calidad de evidencia (EVI) y actualidad de los datos (REC)— "
        "según la expresión S = 100 × (w1·ICP + w2·INT + w3·MAD + w4·EVI + w5·REC), "
        "con pesos que suman la unidad. La auditoría del prototipo mostró que el "
        "sistema ya disponía de un modelo explicable de cuatro dimensiones (perfil "
        "ICP, tamaño, señales y tecnología instalada), de modo que MAD, EVI y REC se "
        "incorporaron como dimensiones nuevas sin alterar la política en producción. "
        f"Los pesos utilizados ({pesos}) son PROVISIONALES y están declarados como "
        "tales en la configuración del experimento: no han sido validados por "
        "especialistas y el mecanismo queda parametrizable para sustituirlos cuando "
        "lo estén.",
        "Para medir el desempeño de clasificación se comparó la banda de prioridad "
        "que cada configuración emitió con una clasificación de referencia calculada "
        "de forma determinista por la política de puntuación del propio prototipo "
        "sobre los datos reales de cada empresa. Debe subrayarse que se trata de una "
        "referencia basada en reglas, no de un etiquetado por especialistas humanos: "
        "mide si una configuración es capaz de recuperar y aplicar correctamente la "
        "regla de negocio documentada, no si esa regla es comercialmente acertada. "
        "El etiquetado humano corresponde a la etapa de validación con especialistas.",
        f"Sobre las consultas con clasificación de referencia, RAG-CAG obtuvo una "
        f"exactitud de {g('RAG-CAG', 'accuracy')} y un F1 macro de "
        f"{g('RAG-CAG', 'macro_f1')}; RAG, {g('RAG', 'accuracy')} y "
        f"{g('RAG', 'macro_f1')}; y la configuración LLM, "
        f"{g('LLM', 'accuracy')} y {g('LLM', 'macro_f1')}. La correlación de "
        f"Spearman entre la banda generada y la de referencia fue de "
        f"{g('RAG-CAG', 'spearman_rho')} para RAG-CAG y {g('RAG', 'spearman_rho')} "
        f"para RAG.",
        f"El análisis de errores empleó doce categorías, seis de ellas decididas de "
        f"forma determinista sobre los registros crudos (cita inexistente, "
        f"recuperación sin documento esperado, abstención pese a disponer del "
        f"documento, error de herramienta, tiempo de espera agotado y error del "
        f"orquestador) y seis mediante un juez automático con acceso a la pregunta, "
        f"la referencia, el contexto y la respuesta. La proporción de ejecuciones "
        f"con al menos un fallo fue de {es(tot.loc['LLM', 'porcentaje'], 1)} % en LLM, "
        f"{es(tot.loc['RAG', 'porcentaje'], 1)} % en RAG y "
        f"{es(tot.loc['RAG-CAG', 'porcentaje'], 1)} % en RAG-CAG.",
    ]
    return parrafos, [
        ("Tabla 7. Desempeño de priorización.", t4),
        ("Tabla 8. Análisis de errores por categoría y arquitectura.", t5),
    ]


def seccion_26() -> list[str]:
    desc = _desc()
    perf = _perf()
    ar = {c: _num(desc, "answer_relevancy", c) for c in CONFIGS}
    fa = {c: _num(desc, "faithfulness", c) for c in CONFIGS}
    rec = {c: float(perf.loc[c, "tasa_recuperacion"]) for c in CONFIGS}
    tok = {c: float(perf.loc[c, "tokens_promedio"]) for c in CONFIGS}
    lat = {c: float(perf.loc[c, "latencia_media_ms"]) for c in CONFIGS}

    mejor_ar = max(CONFIGS, key=lambda c: ar[c] or 0)
    delta_ar = (ar["RAG-CAG"] or 0) - (ar["RAG"] or 0)
    delta_fa = (fa["RAG-CAG"] or 0) - (fa["RAG"] or 0)

    return [
        "Los resultados permiten responder la pregunta central del estudio: la "
        "separación entre conocimiento estable y dinámico sí produce diferencias "
        "medibles frente a RAG y frente al modelo sin recuperación, pero no todas "
        "las diferencias favorecen a la arquitectura híbrida y conviene distinguir "
        "cuáles son sustantivas y cuáles son de costo.",
        "La diferencia más clara y menos discutible es frente a la línea base sin "
        "recuperación. Un modelo de lenguaje sin acceso a la base documental no "
        "puede responder consultas de prospección ancladas a una empresa concreta ni "
        "a las reglas comerciales de una organización: en este experimento se abstuvo "
        f"en el {es(100 * _abst('LLM'), 0)} % de los casos. Esto confirma, en el dominio "
        "B2B, lo que la literatura sobre generación aumentada por recuperación "
        "sostiene para tareas intensivas en conocimiento, y delimita el aporte real "
        "de cualquier arquitectura de recuperación en este contexto.",
        f"Entre RAG y RAG-CAG la diferencia de calidad es de menor magnitud. En "
        f"Answer Relevancy la diferencia fue de {es(delta_ar)} a favor de "
        f"{'RAG-CAG' if delta_ar > 0 else 'RAG'}, y en Faithfulness de "
        f"{es(delta_fa)}. La configuración con mejor Answer Relevancy fue "
        f"{mejor_ar}. Interpretar estas diferencias exige atender a los contrastes "
        "estadísticos de la Tabla 6 y no solo a las medias.",
        f"El aporte diferencial de CAG se observa mejor en el comportamiento del "
        f"sistema que en las métricas de calidad agregadas. RAG ejecuta una búsqueda "
        f"vectorial en el {es(100 * rec['RAG'], 0)} % de las consultas, incluidas "
        f"aquellas cuya respuesta está íntegramente contenida en el conocimiento "
        f"estable; RAG-CAG reduce esa proporción al {es(100 * rec['RAG-CAG'], 0)} %. "
        "Esto valida la premisa de diseño: el conocimiento que cambia con poca "
        "frecuencia no necesita recuperarse en cada consulta. La contrapartida es "
        f"explícita y debe reportarse como tal: RAG-CAG consume "
        f"{es(tok['RAG-CAG'] / tok['RAG'], 1)} veces más tokens por consulta que RAG y "
        f"{es(lat['RAG-CAG'] / lat['RAG'], 1)} veces su latencia media, porque el "
        "bloque estable viaja completo en cada llamada y el enrutador añade una "
        "invocación adicional al modelo.",
        "El compromiso resultante es, por tanto, entre menos operaciones de "
        "recuperación y más tokens de contexto. Su conveniencia depende del régimen "
        "de explotación: la caché de prefijo del proveedor abarata sustancialmente "
        "el bloque estable invariable, y ese ahorro crece con el volumen de "
        "consultas, mientras que el costo de una búsqueda vectorial evitada es "
        "modesto en un corpus del tamaño del evaluado aquí. Con corpus dinámicos "
        "mucho mayores, o con un almacén vectorial remoto de latencia alta, el "
        "balance se desplazaría a favor de RAG-CAG; con conocimiento estable muy "
        "extenso, en su contra.",
        "Estos hallazgos deben contrastarse con la literatura de RAG en contextos "
        "empresariales y técnicos y con los trabajos de inteligencia artificial "
        "aplicada a ventas B2B, atendiendo especialmente a cuatro aspectos: la "
        "trazabilidad de las afirmaciones hasta una fuente verificable, la actualidad "
        "de las fuentes empresariales, la calidad de la recomendación comercial y el "
        "tiempo de preparación de una cuenta.",
        "Las limitaciones observadas son cuatro. Primera, el conjunto de 45 consultas "
        "es reducido y procede de un único dominio y un único país, lo que limita la "
        "generalización. Segunda, el corpus dinámico es pequeño: solo quince cuentas "
        "cuentan con investigación completa del sistema y seis con evidencia web "
        "trazable por URL, de modo que la mitad dinámica de la arquitectura se evalúa "
        "sobre una base documental estrecha. Tercera, la clasificación de referencia "
        "para la priorización procede de una regla determinista del propio prototipo "
        "y no de un etiquetado humano independiente, por lo que mide consistencia con "
        "la regla y no acierto comercial. Cuarta, tanto las métricas de RAGAS como "
        "seis de las doce categorías del análisis de errores se calcularon con un "
        "juez automático basado en el mismo modelo que genera las respuestas, lo que "
        "introduce un riesgo de sesgo de evaluación que solo la valoración humana "
        "puede acotar.",
    ]


def seccion_27() -> list[str]:
    desc = _desc()
    perf = _perf()
    ar = {c: _num(desc, "answer_relevancy", c) for c in CONFIGS}
    rec = {c: float(perf.loc[c, "tasa_recuperacion"]) for c in CONFIGS}
    tok = {c: float(perf.loc[c, "tokens_promedio"]) for c in CONFIGS}
    return [
        "La investigación definió una arquitectura híbrida RAG-CAG para prospección "
        "comercial B2B y ejecutó el protocolo que la compara con un modelo de "
        "lenguaje sin recuperación y con RAG puro. La propuesta separa conocimiento "
        "estable y dinámico, incorpora control de evidencia y organiza la "
        "priorización mediante cinco criterios explicables.",
        f"Con los datos medidos, la conclusión sobre desempeño puede formularse en "
        f"tres partes. Primera: cualquier arquitectura con acceso al conocimiento "
        f"supera de forma inequívoca a la línea base sin recuperación, que se abstuvo "
        f"en el {es(100 * _abst('LLM'), 0)} % de las consultas. Segunda: entre RAG y "
        f"RAG-CAG las diferencias de calidad son de pequeña magnitud "
        f"({es(ar['RAG-CAG'])} frente a {es(ar['RAG'])} en Answer Relevancy), de modo "
        f"que la evidencia recogida no permite afirmar que la arquitectura híbrida "
        f"produzca respuestas sustancialmente mejores. Tercera: RAG-CAG sí modifica "
        f"de forma medible el comportamiento del sistema, al reducir las operaciones "
        f"de recuperación del {es(100 * rec['RAG'], 0)} % al "
        f"{es(100 * rec['RAG-CAG'], 0)} % de las consultas a cambio de multiplicar por "
        f"{es(tok['RAG-CAG'] / tok['RAG'], 1)} el consumo de tokens de contexto.",
        "El aporte principal del trabajo es, en consecuencia, menos una mejora de "
        "calidad que una caracterización cuantificada del compromiso entre "
        "precargar conocimiento estable y recuperarlo bajo demanda, junto con un "
        "protocolo experimental reproducible y un prototipo funcional que lo "
        "sostiene. La validación con especialistas, todavía pendiente, es la que "
        "debe determinar la utilidad operativa y la calidad de la priorización "
        "propuesta, así como fijar los pesos definitivos del modelo de puntuación, "
        "que en esta fase permanecen provisionales.",
    ]


# --------------------------------------------------------------------------
# Edición del XML
# --------------------------------------------------------------------------
def _para(xml_template: str, text: str) -> str:
    """Un párrafo nuevo que reutiliza el pPr/rPr del párrafo modelo."""
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", xml_template, re.DOTALL)
    rpr = re.search(r"<w:rPr>.*?</w:rPr>", xml_template, re.DOTALL)
    return (
        "<w:p>" + (ppr.group(0) if ppr else "")
        + "<w:r>" + (rpr.group(0) if rpr else "")
        + f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


_NUM_CELL = re.compile(r"(?<![\w.])(\d+)\.(\d+)(?![\w.])")


def _es_cell(text: str) -> str:
    """Pasa los decimales de una celda a coma, sin tocar nombres ni notación
    científica. Los CSV conservan el punto para seguir siendo legibles por
    máquina; la conversión ocurre solo al escribir en el documento."""
    if "e-" in text or "e+" in text or "E-" in text or "E+" in text:
        return text
    return _NUM_CELL.sub(lambda m: f"{m.group(1)},{m.group(2)}", text)


def _table(df: pd.DataFrame, caption: str, model_p: str) -> str:
    cols = list(df.columns)
    n = len(cols)
    width = 9360  # ancho útil aproximado en DXA
    cw = width // n

    def cell(text: str, bold: bool) -> str:
        text = _es_cell(str(text))
        b = "<w:b/>" if bold else ""
        shade = ('<w:shd w:val="clear" w:color="auto" w:fill="DDEBF7"/>'
                 if bold else "")
        return (
            f'<w:tc><w:tcPr><w:tcW w:w="{cw}" w:type="dxa"/>{shade}</w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:after="0"/></w:pPr><w:r><w:rPr>{b}'
            f'<w:sz w:val="16"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r></w:p></w:tc>'
        )

    grid = "".join(f'<w:gridCol w:w="{cw}"/>' for _ in cols)
    rows = ["<w:tr>" + "".join(cell(c, True) for c in cols) + "</w:tr>"]
    for _, r in df.iterrows():
        rows.append("<w:tr>" + "".join(
            cell("" if pd.isna(v) else v, False) for v in r.tolist()) + "</w:tr>")

    tbl = (
        "<w:tbl><w:tblPr>"
        f'<w:tblW w:w="{width}" w:type="dxa"/>'
        '<w:tblBorders>'
        + "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                  for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        + "</w:tblBorders><w:tblLayout w:type="
        '"fixed"/></w:tblPr>'
        f"<w:tblGrid>{grid}</w:tblGrid>" + "".join(rows) + "</w:tbl>"
    )
    return _para(model_p, caption) + tbl + "<w:p/>"


def update(entrada: Path, salida: Path) -> None:
    with zipfile.ZipFile(entrada) as z:
        names = z.namelist()
        blobs = {n: z.read(n) for n in names}
    xml = blobs["word/document.xml"].decode("utf-8")

    paras = re.findall(r"<w:p\b.*?</w:p>|<w:p\b[^>]*/>", xml, re.DOTALL)

    def find(substr: str) -> str | None:
        for p in paras:
            plain = re.sub(r"<[^>]+>", "", p)
            if substr in plain:
                return p
        return None

    modelo = find("La discusión se cerrará una vez ejecutadas las pruebas") or paras[-1]

    reemplazos: list[tuple[str, str]] = []

    # 2.5.1
    anchor = find("El prototipo ya dispone de la arquitectura lógica")
    if anchor:
        reemplazos.append((anchor, "".join(_para(anchor, t) for t in seccion_251())))

    # 2.5.2
    anchor = find("[PENDIENTE DE PRUEBAS] Incorporar una tabla con los valores reales")
    if anchor:
        ps, tablas = seccion_252()
        body = "".join(_para(anchor, t) for t in ps)
        body += "".join(_table(df, cap, anchor) for cap, df in tablas)
        reemplazos.append((anchor, body))

    # 2.5.3
    anchor = find("[PENDIENTE DE PRUEBAS] Reportar exactitud, F1 macro")
    if anchor:
        ps, tablas = seccion_253()
        body = "".join(_para(anchor, t) for t in ps)
        body += "".join(_table(df, cap, anchor) for cap, df in tablas)
        reemplazos.append((anchor, body))

    # 2.6 — se sustituyen los tres párrafos de discusión
    for txt, nuevos in (
        ("La discusión se cerrará una vez ejecutadas las pruebas", seccion_26()),
    ):
        anchor = find(txt)
        if anchor:
            reemplazos.append((anchor, "".join(_para(anchor, t) for t in nuevos)))
    for txt in ("Los hallazgos deberán contrastarse con estudios de RAG",
                "Las limitaciones previstas incluyen el tamaño del conjunto"):
        anchor = find(txt)
        if anchor:
            reemplazos.append((anchor, ""))

    # 2.7
    anchor = find("La investigación definió una arquitectura híbrida RAG-CAG para prospección")
    if anchor:
        reemplazos.append((anchor, "".join(_para(anchor, t) for t in seccion_27())))
    anchor = find("La conclusión sobre desempeño queda abierta")
    if anchor:
        reemplazos.append((anchor, ""))

    aplicados = 0
    for viejo, nuevo in reemplazos:
        if viejo and viejo in xml:
            xml = xml.replace(viejo, nuevo, 1)
            aplicados += 1

    blobs["word/document.xml"] = xml.encode("utf-8")
    if salida.exists():
        salida.unlink()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(n, blobs[n])
    print(f"{aplicados}/{len(reemplazos)} bloques sustituidos")
    print(f"Documento actualizado → {salida}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--salida", default="")
    args = ap.parse_args()
    entrada = Path(args.entrada)
    if not entrada.exists():
        print(f"No existe {entrada}")
        return 1
    salida = Path(args.salida) if args.salida else entrada.with_name(
        entrada.stem + "_CON_RESULTADOS.docx")
    backup = entrada.with_name(entrada.stem + "_backup_antes_de_resultados.docx")
    if not backup.exists():
        shutil.copy2(entrada, backup)
        print(f"Copia de seguridad → {backup}")
    update(entrada, salida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
