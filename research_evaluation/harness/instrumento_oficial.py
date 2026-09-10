"""Instrumento de validación en el FORMATO OFICIAL de la Universidad Israel.

Reproduce el anexo que la universidad entregó ("MAESTRÍA EN INTELIGENCIA
ARTIFICIAL APLICADA — INSTRUMENTO PARA VALIDACIÓN DE LA PROPUESTA"), respetando
su estructura, sus siete indicadores, los descriptores de los cinco niveles y la
declaración de tratamiento de datos personales.

Diferencias con el instrumento que se había improvisado antes, y que este
sustituye: la rúbrica no es una columna de puntaje sino una **matriz de 7×5**
donde el especialista marca la celda del nivel que elige; las observaciones y
recomendaciones son globales, no por criterio; y el pie lleva la declaración
institucional y la firma.

    from .instrumento_oficial import construir_instrumento
"""
from __future__ import annotations

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ENCABEZADO = "MAESTRÍA EN INTELIGENCIA ARTIFICIAL APLICADA"
SUBTITULO = "INSTRUMENTO PARA VALIDACIÓN DE LA PROPUESTA"
TITULO_TRABAJO = (
    "Arquitectura híbrida RAG-CAG para chatbots de prospección comercial B2B."
)

SALUDO = (
    "Se solicita su colaboración para valorar la propuesta desarrollada en este "
    "trabajo de titulación. La evaluación se concentra en la arquitectura "
    "híbrida RAG-CAG, su utilidad para la prospección comercial B2B, la "
    "trazabilidad de las recomendaciones y la viabilidad de la solución."
)

CAMPOS_DATOS = [
    ("Nombre del especialista", "nombre"),
    ("Título académico relacionado con la validación", "titulo_academico"),
    ("E-mail", "correo"),
    ("Lugar de trabajo", "organizacion"),
    ("Cargo", "cargo"),
    ("Años de experiencia en el área", "anios_experiencia"),
    ("Área de experiencia", "area"),
]

INSTRUCTIVO = [
    "Revise la descripción de la arquitectura, el flujo del prototipo y los "
    "resultados experimentales presentados.",
    "Valore cada criterio con una escala de 1 a 5, donde 1 corresponde a muy "
    "bajo y 5 a muy alto.",
    "Marque una sola opción por criterio. Cuando la calificación sea 3 o menor, "
    "registre una observación o recomendación.",
]

TEMA = ("3. Tema de validación: arquitectura híbrida RAG-CAG aplicada a la "
        "prospección comercial B2B.")
LEYENDA_TABLA = ("Tabla A1. Rúbrica de validación por especialistas con "
                 "condiciones de puntuación.")

# (id, nombre, enunciado, [descriptor nivel 1 … nivel 5]) — verbatim del anexo.
INDICADORES = [
    ("C1", "Pertinencia",
     "La propuesta responde al problema de fragmentación de información y "
     "priorización de prospectos.",
     ["No responde al problema ni a las necesidades de prospección.",
      "La relación con el problema es débil y cubre pocos elementos.",
      "Responde a los aspectos principales, aunque mantiene vacíos relevantes.",
      "Responde de forma clara al problema, con ajustes menores pendientes.",
      "Responde plenamente al problema y mantiene coherencia directa con los "
      "objetivos."]),
    ("C2", "Claridad",
     "El flujo RAG-CAG y la separación entre conocimiento estable y dinámico se "
     "comprenden con facilidad.",
     ["El flujo y los componentes no se comprenden.",
      "La explicación presenta ambigüedades que dificultan seguir el proceso.",
      "El flujo general se entiende, pero algunos componentes requieren "
      "aclaración.",
      "La arquitectura se comprende con facilidad y solo requiere precisiones "
      "menores.",
      "El flujo, los componentes y la separación RAG-CAG se comprenden sin "
      "ambigüedad."]),
    ("C3", "Utilidad operativa",
     "La solución puede apoyar la investigación, calificación y priorización de "
     "cuentas B2B.",
     ["No aporta apoyo observable al proceso comercial.",
      "Su aplicación práctica es limitada para investigación o priorización.",
      "Puede apoyar parte del proceso, aunque requiere ajustes para uso "
      "operativo.",
      "Apoya de forma clara la investigación y priorización con ajustes menores.",
      "Es directamente útil para investigar, calificar y priorizar prospectos "
      "B2B."]),
    ("C4", "Trazabilidad",
     "Las recomendaciones pueden relacionarse con fuentes y evidencia "
     "identificable.",
     ["No permite identificar la evidencia de las recomendaciones.",
      "La relación entre respuesta y fuente es incompleta o difícil de "
      "verificar.",
      "Permite verificar parte de la evidencia, con algunas limitaciones.",
      "Relaciona de forma consistente recomendaciones y fuentes, con fallos "
      "menores.",
      "Permite verificar claramente fuentes, evidencia y justificación de cada "
      "recomendación."]),
    ("C5", "Viabilidad técnica",
     "Los componentes propuestos pueden implementarse, integrarse y mantenerse "
     "con los recursos descritos.",
     ["La propuesta no es implementable con la arquitectura descrita.",
      "Requiere cambios mayores o recursos no contemplados.",
      "Es implementable, aunque necesita ajustes técnicos relevantes.",
      "Es viable con los componentes descritos y ajustes menores.",
      "Es técnicamente viable, integrable y mantenible con los recursos "
      "planteados."]),
    ("C6", "Escalabilidad",
     "La arquitectura puede ampliar corpus, consultas, agentes y volumen de uso "
     "sin alterar su lógica principal.",
     ["No permite ampliar datos, consultas o agentes sin rediseño completo.",
      "La ampliación produciría cambios estructurales importantes.",
      "Puede crecer de forma limitada con ajustes relevantes.",
      "Puede ampliar corpus, consultas y agentes con ajustes controlados.",
      "Permite crecer en datos, agentes y volumen sin alterar la lógica "
      "principal."]),
    ("C7", "Tratamiento ético",
     "El uso de datos, control de acceso y supervisión humana son adecuados "
     "para el escenario planteado.",
     ["No contempla controles adecuados para datos ni supervisión humana.",
      "Los controles de privacidad, acceso o supervisión son insuficientes.",
      "Incluye controles básicos, pero requiere completar medidas de protección.",
      "Incluye controles adecuados con mejoras menores pendientes.",
      "Integra de forma clara minimización de datos, control de acceso, "
      "trazabilidad y supervisión humana."]),
]

NIVELES = ["Nivel 1\nMuy bajo", "Nivel 2\nBajo", "Nivel 3\nMedio",
           "Nivel 4\nAlto", "Nivel 5\nMuy alto"]

CRITERIO_ANALISIS = (
    "Criterio de análisis: las respuestas se codificarán de 1 a 5 y se calculará "
    "V de Aiken para cada indicador con los instrumentos completos. Las "
    "observaciones cualitativas se revisarán junto con el coeficiente para "
    "identificar ajustes antes del cierre del estudio."
)

DECLARACION = (
    "Declaro que he sido informado/a de que los datos personales proporcionados "
    "en el presente trabajo de titulación, así como aquellos que pudieran "
    "constar en sus anexos, serán tratados por la Universidad Tecnológica "
    "Israel en calidad de responsable del tratamiento, con la finalidad de "
    "gestionar, registrar, difundir y preservar el trabajo académico en "
    "repositorios institucionales y sistemas de información, de conformidad con "
    "la Ley Orgánica de Protección de Datos Personales y normativa asociada "
    "vigente. En este sentido, otorgo mi consentimiento libre, específico, "
    "informado e inequívoco para dicho tratamiento, reconociendo los derechos "
    "previstos en la ley."
)

NOTA_PIE = (
    "Nota: los datos personales, las puntuaciones, las observaciones, la fecha y "
    "la firma se completan únicamente cuando cada especialista realice la "
    "validación. No corresponde precargarlos en el manuscrito."
)

MARCA_SELECCION = "X"


def _shd(celda, color: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), color)
    celda._tc.get_or_add_tcPr().append(shd)


def _txt(celda, texto: str, *, negrita=False, tam=8, centrado=False,
         color=None) -> None:
    celda.text = ""
    p = celda.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    if centrado:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for i, linea in enumerate(texto.split("\n")):
        if i:
            p.add_run().add_break()
        run = p.add_run(linea)
        run.bold = negrita
        run.font.size = Pt(tam)
        if color:
            run.font.color.rgb = color
    celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def _p(doc, texto: str, *, tam=10, negrita=False, centrado=False,
       justificado=True, espacio=4, color=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(espacio)
    if centrado:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif justificado:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    run = p.add_run(texto)
    run.bold = negrita
    run.font.size = Pt(tam)
    if color:
        run.font.color.rgb = color
    return p


def construir_instrumento(
    datos: dict | None = None,
    puntajes: dict | None = None,
    observaciones: str = "",
    recomendaciones: str = "",
    lugar_fecha: str = "",
    firmante: str = "",
    marca_demo: str = "",
) -> Document:
    """Genera el instrumento en el formato oficial.

    Con `puntajes` a None queda EN BLANCO, listo para enviar. Con un dict
    {"C1": 4, ...} marca la celda del nivel elegido en cada fila, que es lo que
    haría el especialista al completarlo.

    `marca_demo`, cuando se indica, estampa un aviso visible de que las
    valoraciones son sintéticas.
    """
    datos = datos or {}
    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Cm(1.8)
        s.left_margin = s.right_margin = Cm(1.8)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10)

    if marca_demo:
        _p(doc, marca_demo, tam=9, negrita=True, centrado=True,
           color=RGBColor(0xC0, 0x00, 0x00))

    _p(doc, ENCABEZADO, tam=12, negrita=True, centrado=True, espacio=2)
    _p(doc, SUBTITULO, tam=11, negrita=True, centrado=True, espacio=8)
    _p(doc, f"Título del trabajo: {TITULO_TRABAJO}", tam=10, negrita=True)
    _p(doc, "Estimado/a colega:", tam=10, justificado=False)
    _p(doc, SALUDO, tam=10, espacio=8)

    # --- 1. Datos informativos --------------------------------------
    _p(doc, "1. Datos informativos", tam=11, negrita=True, justificado=False)
    t = doc.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    _txt(t.rows[0].cells[0], "Dato", negrita=True, tam=9.5)
    _txt(t.rows[0].cells[1], "Información", negrita=True, tam=9.5)
    _shd(t.rows[0].cells[0], "DDEBF7")
    _shd(t.rows[0].cells[1], "DDEBF7")
    for etiqueta, clave in CAMPOS_DATOS:
        fila = t.add_row().cells
        _txt(fila[0], etiqueta, tam=9.5)
        _txt(fila[1], str(datos.get(clave, "")), tam=9.5)
    t.columns[0].width = Cm(7.0)
    t.columns[1].width = Cm(10.4)

    # --- 2. Instructivo ---------------------------------------------
    _p(doc, "2. Instructivo", tam=11, negrita=True, justificado=False)
    for linea in INSTRUCTIVO:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(2)
        p.add_run(linea).font.size = Pt(9.5)
    if puntajes is None:
        _p(doc, f"Para marcar, escriba una {MARCA_SELECCION} en la celda del "
                f"nivel elegido.", tam=9, espacio=8)

    # --- 3. Rúbrica --------------------------------------------------
    _p(doc, TEMA, tam=11, negrita=True, justificado=False)
    _p(doc, LEYENDA_TABLA, tam=9.5, espacio=4)

    t = doc.add_table(rows=1, cols=6)
    t.style = "Table Grid"
    enc = t.rows[0].cells
    _txt(enc[0], "Indicadores", negrita=True, tam=8.5, centrado=True)
    _shd(enc[0], "DDEBF7")
    for i, nivel in enumerate(NIVELES, start=1):
        _txt(enc[i], nivel, negrita=True, tam=8, centrado=True)
        _shd(enc[i], "DDEBF7")

    for cid, nombre, enunciado, descriptores in INDICADORES:
        fila = t.add_row().cells
        celda = fila[0]
        celda.text = ""
        p = celda.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(f"{nombre}: ")
        r.bold = True
        r.font.size = Pt(8.5)
        r2 = p.add_run(enunciado)
        r2.font.size = Pt(8.5)
        celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

        elegido = (puntajes or {}).get(cid)
        for n, descriptor in enumerate(descriptores, start=1):
            destino = fila[n]
            if elegido == n:
                destino.text = ""
                par = destino.paragraphs[0]
                par.paragraph_format.space_after = Pt(0)
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                marca = par.add_run(f"[{MARCA_SELECCION}] ")
                marca.bold = True
                marca.font.size = Pt(9)
                marca.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
                par2 = destino.add_paragraph()
                par2.paragraph_format.space_after = Pt(0)
                run = par2.add_run(descriptor)
                run.font.size = Pt(8)
                run.bold = True
                _shd(destino, "FFF2CC")
                destino.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            else:
                _txt(destino, descriptor, tam=8)
        t.columns[0].width = Cm(4.2)
        for c in range(1, 6):
            t.columns[c].width = Cm(2.64)

    _p(doc, CRITERIO_ANALISIS, tam=9, espacio=8)

    # --- 4 y 5. texto libre -----------------------------------------
    for numero, titulo, contenido in (
        (4, "Observaciones o valoraciones:", observaciones),
        (5, "Recomendaciones:", recomendaciones),
    ):
        _p(doc, f"{numero}. {titulo}", tam=11, negrita=True, justificado=False,
           espacio=2)
        if contenido:
            _p(doc, contenido, tam=10, espacio=8)
        else:
            for _ in range(2):
                _p(doc, "_" * 92, tam=10, espacio=2, justificado=False)

    # --- 6. lugar y fecha -------------------------------------------
    relleno = lugar_fecha if lugar_fecha else "_" * 60
    _p(doc, f"6. Lugar y fecha de validación: {relleno}", tam=10,
       justificado=False, espacio=8)

    # --- 7. declaración ---------------------------------------------
    _p(doc, "7. Declaración:", tam=11, negrita=True, justificado=False, espacio=2)
    _p(doc, DECLARACION, tam=9.5, espacio=10)

    _p(doc, "_" * 34, tam=10, justificado=False, espacio=0)
    _p(doc, "Firma del especialista", tam=10, justificado=False, espacio=2)
    if firmante:
        _p(doc, firmante, tam=10, negrita=True, justificado=False, espacio=8)

    _p(doc, NOTA_PIE, tam=8.5, espacio=4, color=RGBColor(0x60, 0x60, 0x60))
    return doc
