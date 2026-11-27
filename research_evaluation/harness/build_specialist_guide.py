"""Genera los dos documentos que acompañan al instrumento en blanco.

  * `Guia_para_el_especialista.docx` — cómo completar y firmar el instrumento.
    Va SEPARADA del instrumento a propósito: si las instrucciones viajaran
    dentro, sus frases de ejemplo quedarían en el documento devuelto y el
    verificador lo rechazaría como borrador.
  * `Carta_de_invitacion.docx` — texto para solicitar la participación, con los
    huecos de identidad marcados entre corchetes para que los complete el autor.
"""
from __future__ import annotations

import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from .build_specialist_docx import _parrafo, _titulo
from .config import DIR_VAL_ENVIAR
from .specialist_validation import CRITERIOS

PERFIL_REQUERIDO = [
    "Maestría o doctorado vinculado con inteligencia artificial, ciencia de "
    "datos, big data, arquitectura de software o áreas afines.",
    "También se admite responsable de jefatura o gerencia relacionada con esas "
    "áreas, siempre que acredite al menos tres años de experiencia profesional.",
]

PASOS = [
    ("Complete la sección 1 con sus datos.",
     "Use su correo institucional o corporativo. El campo de perfil verificable "
     "debe permitir comprobar su grado académico y su cargo."),
    ("Puntúe los siete criterios de la sección 2.",
     "Escala de 1 a 5. Escriba una observación siempre que la calificación sea "
     "3 o menor; esa observación es la que permite interpretar la puntuación."),
    ("Escriba sus observaciones y recomendaciones en las secciones 3 y 4.",
     "Son opcionales pero muy valiosas: se citan de forma anonimizada."),
    ("Anote en la sección 5 el nombre de los archivos que adjunta.",
     "Se requieren dos: una evidencia de perfil profesional y una constancia de "
     "que aceptó participar. Envíelos como archivos aparte, junto al instrumento."),
    ("Firme en la sección 7.",
     "Puede insertar una imagen de su firma en la celda, aplicar la firma "
     "digital de Word, o imprimir, firmar a mano y devolver el documento "
     "escaneado. En los tres casos escriba también su nombre en el campo "
     "'Nombre de quien firma': es lo que acredita la autoría del instrumento."),
    ("Devuelva el archivo con el mismo nombre que recibió.",
     "Así se mantiene la correspondencia con el código de instrumento."),
]


def guia() -> Document:
    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Cm(2)
        s.left_margin = s.right_margin = Cm(2.2)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("GUÍA PARA COMPLETAR EL INSTRUMENTO DE VALIDACIÓN")
    r.bold = True
    r.font.size = Pt(14)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Arquitectura híbrida RAG-CAG para prospección comercial B2B")
    r.font.size = Pt(11)

    _titulo(doc, "Qué se le pide")
    _parrafo(doc,
             "Se solicita su juicio profesional sobre una arquitectura de "
             "software y su utilidad, no sobre resultados estadísticos. El "
             "instrumento incluye una síntesis de la propuesta y de lo que se "
             "midió; con esa base debe puntuar siete criterios en una escala de "
             "uno a cinco y añadir las observaciones que considere.")

    _titulo(doc, "Perfil requerido")
    for texto in PERFIL_REQUERIDO:
        doc.add_paragraph(texto, style="List Bullet")

    _titulo(doc, "Los siete criterios")
    tabla = doc.add_table(rows=1, cols=2)
    tabla.style = "Table Grid"
    enc = tabla.rows[0].cells
    for i, t in enumerate(("Criterio", "Qué se valora")):
        enc[i].text = ""
        run = enc[i].paragraphs[0].add_run(t)
        run.bold = True
        run.font.size = Pt(9.5)
    for _cid, criterio, definicion in CRITERIOS:
        fila = tabla.add_row().cells
        fila[0].text = ""
        run = fila[0].paragraphs[0].add_run(criterio)
        run.bold = True
        run.font.size = Pt(9.5)
        fila[1].text = ""
        fila[1].paragraphs[0].add_run(definicion).font.size = Pt(9)
    tabla.columns[0].width = Cm(4.6)
    tabla.columns[1].width = Cm(11.8)

    _titulo(doc, "Escala")
    _parrafo(doc, "1 = muy bajo · 2 = bajo · 3 = medio · 4 = alto · 5 = muy alto")

    _titulo(doc, "Pasos")
    for n, (titulo, detalle) in enumerate(PASOS, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(f"{n}. {titulo}")
        r.bold = True
        r.font.size = Pt(10)
        _parrafo(doc, detalle, tam=9.5)

    _titulo(doc, "Tratamiento de sus datos")
    _parrafo(doc,
             "Sus valoraciones se consolidan mediante estadística descriptiva y "
             "el coeficiente V de Aiken. Las observaciones se reportan sin "
             "identificar a la persona, salvo autorización expresa. Los datos de "
             "perfil se usan únicamente para acreditar que el panel cumple el "
             "perfil requerido por el protocolo.")

    _titulo(doc, "Cómo devolverlo")
    _parrafo(doc,
             "Responda al correo desde el que recibió esta invitación adjuntando "
             "tres archivos: el instrumento firmado, la evidencia de perfil "
             "profesional y la constancia de aceptación.")
    return doc


def carta() -> Document:
    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Cm(2.5)
        s.left_margin = s.right_margin = Cm(2.5)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    _parrafo(doc, "[Ciudad], [fecha]", tam=11)
    doc.add_paragraph()
    _parrafo(doc, "Señor/a", tam=11)
    _parrafo(doc, "[Título y nombre completo del especialista]", tam=11)
    _parrafo(doc, "[Cargo] — [Organización]", tam=11)
    doc.add_paragraph()
    _parrafo(doc, "Asunto: invitación a participar como especialista validador",
             tam=11)
    doc.add_paragraph()

    for texto in [
        "Reciba un cordial saludo. Me dirijo a usted en el marco del trabajo de "
        "titulación de maestría titulado «Arquitectura híbrida RAG-CAG para "
        "chatbots de prospección comercial B2B», para invitarle a participar "
        "como especialista en la validación de la propuesta.",
        "La investigación diseña y evalúa una arquitectura que separa el "
        "conocimiento comercial estable del conocimiento dinámico de cada "
        "empresa, con control de la evidencia que respalda cada recomendación. "
        "El prototipo está implementado y se sometió a una evaluación "
        "experimental de 405 ejecuciones controladas.",
        "Su participación consiste en revisar una síntesis de la propuesta y "
        "valorar siete criterios en una escala de uno a cinco, añadiendo las "
        "observaciones que estime pertinentes. La dedicación estimada es de "
        "veinte a treinta minutos.",
        "Se adjuntan el instrumento de valoración y la guía para completarlo. "
        "En caso de aceptar, le agradeceré devolver el instrumento firmado junto "
        "con una evidencia de su perfil profesional. Sus valoraciones se "
        "reportarán de forma anonimizada.",
        "Agradezco de antemano su tiempo y su criterio profesional.",
    ]:
        _parrafo(doc, texto, tam=11)
        doc.add_paragraph()

    _parrafo(doc, "Atentamente,", tam=11)
    doc.add_paragraph()
    doc.add_paragraph()
    _parrafo(doc, "[Nombre del autor]", tam=11)
    _parrafo(doc, "[Programa de maestría] — [Universidad]", tam=11)
    _parrafo(doc, "[Correo de contacto]", tam=11)
    return doc


def main() -> int:
    # La guía y la carta acompañan al envío, no son instrumentos: van a la
    # raíz de A_para_enviar y no dentro de instrumentos/.
    salida = DIR_VAL_ENVIAR
    salida.mkdir(parents=True, exist_ok=True)
    g = salida / "Guia_para_el_especialista.docx"
    c = salida / "Carta_de_invitacion.docx"
    guia().save(g)
    carta().save(c)
    print(f"  {g.name}")
    print(f"  {c.name}")
    print(f"\nEn {salida}")
    print("La carta lleva los datos de identidad entre corchetes: complételos")
    print("antes de enviarla.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
