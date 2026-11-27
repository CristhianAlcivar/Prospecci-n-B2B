"""Genera los instrumentos .docx EN BLANCO para los especialistas.

Produce un archivo por especialista, listo para enviar, completar y firmar. Los
campos de identidad y las puntuaciones se dejan VACÍOS: los rellena la persona
que valida, no este programa.

El texto del instrumento evita deliberadamente las frases que
`ingest_specialist_docx` usa para detectar borradores y ejemplos ("pegar aquí",
"en la versión real", "ejemplo ficticio"...), de modo que un instrumento
legítimamente completado pase la verificación sin que nadie tenga que borrar
nada. Las instrucciones viven en un documento aparte, la guía.

    python -m harness.build_specialist_docx
    python -m harness.build_specialist_docx --n 7
    python -m harness.build_specialist_docx --nombres "Ana Pérez,Luis Gómez"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .config import DIR_VAL_ENVIAR
from .specialist_validation import CRITERIOS

SALIDA = DIR_VAL_ENVIAR / "instrumentos"

TITULO = "INSTRUMENTO DE VALIDACIÓN POR ESPECIALISTA"
SUBTITULO = "Arquitectura híbrida RAG-CAG para chatbots de prospección comercial B2B"

# Síntesis factual de lo que se somete a juicio. Sin ella el especialista no
# puede puntuar utilidad operativa ni viabilidad técnica con fundamento.
SINTESIS = [
    ("Problema",
     "La preparación de una cuenta B2B exige contrastar información dispersa en "
     "registros oficiales, sitios corporativos, noticias y documentos internos. "
     "Esa dispersión retrasa la preparación y dificulta justificar por qué un "
     "prospecto debe recibir prioridad."),
    ("Propuesta",
     "Una arquitectura híbrida que separa el conocimiento por su frecuencia de "
     "cambio. El conocimiento estable (perfil de cliente ideal, oferta, "
     "políticas, reglas de calificación y guiones) se precarga completo en el "
     "contexto del modelo mediante CAG. El conocimiento dinámico (fichas de "
     "empresa, cifras del registro mercantil, evidencia web) se recupera por "
     "similitud mediante RAG, y solo cuando un enrutador determina que hace "
     "falta. Cada afirmación conserva el documento que la respalda."),
    ("Prototipo",
     "Implementado y en funcionamiento: Python 3.11 con FastAPI, orquestación "
     "con LangGraph, almacenamiento vectorial en PostgreSQL con pgvector, "
     "modelo generador gpt-4o-mini y embeddings text-embedding-3-small."),
    ("Evaluación realizada",
     "405 ejecuciones controladas (45 consultas de prospección × 3 "
     "configuraciones × 3 repeticiones), comparando el modelo sin recuperación, "
     "RAG puro y la arquitectura híbrida RAG-CAG, con modelo, temperatura, "
     "prompt y parámetros de recuperación idénticos entre configuraciones."),
    ("Resultados medidos",
     "El modelo sin recuperación se abstuvo en el 100 % de las consultas. Frente "
     "a RAG puro, la arquitectura híbrida ejecutó un 37,8 % menos búsquedas "
     "vectoriales, obtuvo mayor cobertura del contexto (Context Recall 0,860 "
     "frente a 0,755) y menos alucinaciones (1,5 % frente a 5,9 %), pero menor "
     "precisión del contexto (0,418 frente a 0,782) y un consumo 3,6 veces "
     "mayor de tokens. Ninguna de las dos produjo citas inexistentes."),
    ("Priorización",
     "La recomendación se ordena con cinco dimensiones explicables: ajuste al "
     "perfil de cliente ideal, señales de intención, madurez digital, calidad de "
     "la evidencia y actualidad de los datos. Los pesos actuales son "
     "provisionales y están pendientes de definición por criterio experto."),
]

CAMPOS_PERFIL = [
    "Nombre completo",
    "Título académico",
    "Institución que otorgó el título",
    "Correo electrónico institucional",
    "Organización donde trabaja",
    "Cargo actual",
    "Años de experiencia profesional",
    "Área de experiencia",
    "Perfil verificable (ORCID, LinkedIn o página institucional)",
]

# Etiqueta impresa -> columna del CSV `especialistas.csv`. Permite prellenar los
# datos administrativos que el autor ya conoce, de modo que al especialista solo
# le queden las puntuaciones, las observaciones y la firma.
_CLAVE_CAMPO = {
    "Nombre completo": "nombre",
    "Título académico": "titulo_academico",
    "Institución que otorgó el título": "institucion_titulo",
    "Correo electrónico institucional": "correo",
    "Organización donde trabaja": "organizacion",
    "Cargo actual": "cargo",
    "Años de experiencia profesional": "anios_experiencia",
    "Área de experiencia": "area",
    "Perfil verificable (ORCID, LinkedIn o página institucional)": "perfil_verificable",
}

EVIDENCIAS = [
    ("Perfil profesional verificable",
     "Hoja de vida, certificado laboral, ORCID o perfil institucional"),
    ("Constancia de aceptación de participación",
     "Correo o comunicación en la que acepta participar"),
]


def _sombrear(celda, color: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), color)
    celda._tc.get_or_add_tcPr().append(shd)


def _celda(celda, texto: str, *, negrita=False, tam=10, color=None) -> None:
    celda.text = ""
    p = celda.paragraphs[0]
    run = p.add_run(texto)
    run.bold = negrita
    run.font.size = Pt(tam)
    if color:
        run.font.color.rgb = color
    celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


_ID_SDT = [90000]


def _desplegable_puntaje(celda) -> None:
    """Convierte la celda en una lista desplegable de 1 a 5.

    Un control de contenido de Word deja elegir el valor con un clic, en vez de
    escribirlo. El texto elegido queda como texto normal de la celda, así que
    `ingest_specialist_docx` lo lee igual que si se hubiera tecleado.
    """
    celda.text = ""
    parrafo = celda.paragraphs[0]
    p_el = parrafo._p
    padre = p_el.getparent()
    indice = list(padre).index(p_el)

    sdt = OxmlElement("w:sdt")
    pr = OxmlElement("w:sdtPr")
    alias = OxmlElement("w:alias")
    alias.set(qn("w:val"), "Puntaje")
    pr.append(alias)
    _ID_SDT[0] += 1
    ident = OxmlElement("w:id")
    ident.set(qn("w:val"), str(_ID_SDT[0]))
    pr.append(ident)
    lista = OxmlElement("w:dropDownList")
    vacio = OxmlElement("w:listItem")
    vacio.set(qn("w:displayText"), "Elegir")
    vacio.set(qn("w:value"), " ")
    lista.append(vacio)
    for n in range(1, 6):
        item = OxmlElement("w:listItem")
        item.set(qn("w:displayText"), str(n))
        item.set(qn("w:value"), str(n))
        lista.append(item)
    pr.append(lista)
    sdt.append(pr)

    contenido = OxmlElement("w:sdtContent")
    padre.remove(p_el)
    contenido.append(p_el)
    run = parrafo.add_run("Elegir")
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
    parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sdt.append(contenido)
    padre.insert(indice, sdt)


def _titulo(doc, texto: str, tam=12, espacio_antes=10) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(espacio_antes)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(texto)
    run.bold = True
    run.font.size = Pt(tam)


def _parrafo(doc, texto: str, tam=9.5, cursiva=False) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    run = p.add_run(texto)
    run.font.size = Pt(tam)
    run.italic = cursiva


def construir(codigo: str, datos: dict | None = None, lugar: str = "",
              fecha: str = "") -> Document:
    datos = datos or {}
    doc = Document()
    for seccion in doc.sections:
        seccion.top_margin = Cm(2)
        seccion.bottom_margin = Cm(2)
        seccion.left_margin = Cm(2.2)
        seccion.right_margin = Cm(2.2)
    estilo = doc.styles["Normal"]
    estilo.font.name = "Calibri"
    estilo.font.size = Pt(10)

    # --- portada ---------------------------------------------------
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(TITULO)
    r.bold = True
    r.font.size = Pt(14)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(SUBTITULO)
    r.font.size = Pt(11)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"Código de instrumento: {codigo}")
    r.font.size = Pt(9)
    r.font.color.rgb = RGBColor(0x60, 0x60, 0x60)

    # --- síntesis --------------------------------------------------
    _titulo(doc, "Síntesis de la propuesta sometida a valoración")
    tabla = doc.add_table(rows=0, cols=2)
    tabla.style = "Table Grid"
    for etiqueta, texto in SINTESIS:
        fila = tabla.add_row().cells
        _celda(fila[0], etiqueta, negrita=True, tam=9)
        _sombrear(fila[0], "F2F2F2")
        _celda(fila[1], texto, tam=9)
    tabla.columns[0].width = Cm(3.4)
    tabla.columns[1].width = Cm(13.0)

    # --- 1. datos del especialista ---------------------------------
    _titulo(doc, "1. Datos del especialista")
    _parrafo(doc, "Complete cada campo. Estos datos permiten acreditar el perfil "
                  "requerido por el protocolo de validación.", cursiva=True)
    tabla = doc.add_table(rows=0, cols=2)
    tabla.style = "Table Grid"
    for campo in CAMPOS_PERFIL:
        fila = tabla.add_row().cells
        _celda(fila[0], campo, negrita=True, tam=9.5)
        _sombrear(fila[0], "F2F2F2")
        _celda(fila[1], datos.get(_CLAVE_CAMPO[campo], ""))
    tabla.columns[0].width = Cm(6.2)
    tabla.columns[1].width = Cm(10.2)

    # --- 2. rúbrica ------------------------------------------------
    _titulo(doc, "2. Valoración de la propuesta")
    _parrafo(doc, "Escala: 1 = muy bajo · 2 = bajo · 3 = medio · 4 = alto · "
                  "5 = muy alto. Escriba una observación cuando la calificación "
                  "sea 3 o menor.", cursiva=True)
    tabla = doc.add_table(rows=1, cols=4)
    tabla.style = "Table Grid"
    cab = tabla.rows[0].cells
    for i, texto in enumerate(("Criterio", "Definición", "Puntaje", "Observación")):
        _celda(cab[i], texto, negrita=True, tam=9.5)
        _sombrear(cab[i], "DDEBF7")
    for _cid, criterio, definicion in CRITERIOS:
        fila = tabla.add_row().cells
        _celda(fila[0], criterio, negrita=True, tam=9.5)
        _celda(fila[1], definicion, tam=8.5)
        _desplegable_puntaje(fila[2])
        _celda(fila[3], "")
    for col, ancho in zip(tabla.columns, (Cm(3.4), Cm(6.4), Cm(1.8), Cm(4.8))):
        col.width = ancho

    # --- 3 y 4. texto libre ----------------------------------------
    for n, titulo, alto in ((3, "Observaciones generales", 2.2),
                            (4, "Recomendaciones", 2.2)):
        _titulo(doc, f"{n}. {titulo}")
        tabla = doc.add_table(rows=1, cols=1)
        tabla.style = "Table Grid"
        celda = tabla.rows[0].cells[0]
        _celda(celda, "")
        celda.height = Cm(alto)

    # --- 5. evidencias ---------------------------------------------
    _titulo(doc, "5. Evidencias que acompañan a este instrumento")
    _parrafo(doc, "Adjunte los archivos correspondientes junto a este documento "
                  "y escriba el nombre de cada archivo adjuntado.", cursiva=True)
    tabla = doc.add_table(rows=1, cols=3)
    tabla.style = "Table Grid"
    cab = tabla.rows[0].cells
    for i, texto in enumerate(("Evidencia", "Descripción", "Archivo adjuntado")):
        _celda(cab[i], texto, negrita=True, tam=9.5)
        _sombrear(cab[i], "DDEBF7")
    for etiqueta, descripcion in EVIDENCIAS:
        fila = tabla.add_row().cells
        _celda(fila[0], etiqueta, negrita=True, tam=9.5)
        _celda(fila[1], descripcion, tam=8.5)
        _celda(fila[2], "")
    for col, ancho in zip(tabla.columns, (Cm(5.0), Cm(7.4), Cm(4.0))):
        col.width = ancho

    # --- 6. declaración --------------------------------------------
    _titulo(doc, "6. Declaración")
    _parrafo(doc,
             "Declaro que las valoraciones registradas en este instrumento "
             "corresponden a mi criterio profesional, que los datos de perfil "
             "consignados son veraces y que acepto que mis observaciones se "
             "utilicen de forma anonimizada en el informe de la investigación.")

    # --- 7. firma ---------------------------------------------------
    _titulo(doc, "7. Lugar, fecha y firma")
    tabla = doc.add_table(rows=0, cols=2)
    tabla.style = "Table Grid"
    for campo, valor in (("Lugar", lugar), ("Fecha", fecha)):
        fila = tabla.add_row().cells
        _celda(fila[0], campo, negrita=True, tam=9.5)
        _sombrear(fila[0], "F2F2F2")
        _celda(fila[1], valor)
    fila = tabla.add_row().cells
    _celda(fila[0], "Firma", negrita=True, tam=9.5)
    _sombrear(fila[0], "F2F2F2")
    _celda(fila[1], "")
    fila.__getitem__(1).height = Cm(2.4)
    for campo, valor in (("Nombre de quien firma", datos.get("nombre", "")),
                         ("Documento de identificación", "")):
        fila = tabla.add_row().cells
        _celda(fila[0], campo, negrita=True, tam=9.5)
        _sombrear(fila[0], "F2F2F2")
        _celda(fila[1], valor)
    tabla.columns[0].width = Cm(5.2)
    tabla.columns[1].width = Cm(11.2)

    _parrafo(doc,
             "La firma puede insertarse como imagen en la celda correspondiente, "
             "aplicarse como firma digital de Word, o estamparse a mano sobre el "
             "documento impreso y devolverse escaneado. En cualquiera de los tres "
             "casos escriba también su nombre en el campo indicado.", cursiva=True)
    return doc


def _cargar_datos(ruta: Path) -> list[dict]:
    """Filas no vacías de `especialistas.csv`, en orden."""
    import csv

    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        filas = [
            {k: (v or "").strip() for k, v in fila.items()}
            for fila in csv.DictReader(fh)
        ]
    return [f for f in filas if f.get("nombre")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=7,
                    help="cuántos instrumentos generar (por defecto 7)")
    ap.add_argument("--nombres", default="",
                    help="nombres separados por coma; alternativa rápida a --datos")
    ap.add_argument("--datos", default=str(DIR_VAL_ENVIAR / "especialistas.csv"),
                    help="CSV con los datos administrativos de cada especialista")
    ap.add_argument("--lugar", default="", help="p. ej. 'Quito, Ecuador'")
    ap.add_argument("--fecha", default="", help="fecha a imprimir en el instrumento")
    ap.add_argument("--salida", default=str(SALIDA))
    args = ap.parse_args()

    destino = Path(args.salida)
    destino.mkdir(parents=True, exist_ok=True)

    registros = _cargar_datos(Path(args.datos))
    if not registros and args.nombres:
        registros = [{"nombre": n.strip()}
                     for n in args.nombres.split(",") if n.strip()]
    total = max(args.n, len(registros))

    generados = []
    bloqueados: list[str] = []
    for i in range(1, total + 1):
        codigo = f"E{i}"
        datos = registros[i - 1] if i <= len(registros) else {}
        doc = construir(codigo, datos, args.lugar, args.fecha)
        nombre = datos.get("nombre", "")
        sufijo = "_" + nombre.replace(" ", "_") if nombre else ""
        ruta = destino / f"Instrumento_Validacion_RAG_CAG_{codigo}{sufijo}.docx"
        try:
            doc.save(ruta)
        except PermissionError:
            # El archivo está abierto en Word: se avisa y se sigue con el resto,
            # en vez de abortar y dejar la carpeta a medias.
            bloqueados.append(ruta.name)
            print(f"  {ruta.name}  NO SE PUDO ESCRIBIR (abierto en Word)")
            continue
        generados.append(ruta)
        print(f"  {ruta.name}" + (f"  ({nombre})" if nombre else "  (sin datos)"))

    print(f"\n{len(generados)} instrumentos en {destino}")
    if registros:
        print(f"Datos administrativos prellenados desde {args.datos}.")
    else:
        print(f"Sin datos prellenados: complete {args.datos} y vuelva a ejecutar.")
    print("Las PUNTUACIONES quedan vacías (desplegable de 1 a 5) y la firma también:")
    print("las aporta el especialista. Este programa no inventa valoraciones.")
    if bloqueados:
        print("\nCierre en Word y vuelva a ejecutar: " + ", ".join(bloqueados))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
