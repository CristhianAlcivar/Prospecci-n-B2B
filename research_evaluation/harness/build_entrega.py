"""Arma el paquete de ENTREGA: una copia autoguiada, navegable sin conocer el proyecto.

Las carpetas de trabajo (`01_queries`, `02_raw_results`...) están nombradas para
quien ejecuta el experimento y no se tocan: los scripts dependen de esas rutas.
Este módulo COPIA lo entregable a `ENTREGA/`, con carpetas de nombre descriptivo
y un LEEME dentro de cada una, más una portada que guía la lectura.

Ninguna carpeta lleva nombre de persona: el panel de demostración es anónimo por
diseño y las identidades reales, cuando existan, se reportan anonimizadas.

    python -m harness.build_entrega
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from .config import (
    DIR_FIGURES,
    DIR_METRICS,
    DIR_QUERIES,
    DIR_RAW,
    DIR_STATS,
    DIR_TABLES,
    DIR_VAL_DEMO,
    DIR_VAL_ENVIAR,
    EVAL_DIR,
)

ENTREGA = EVAL_DIR / "ENTREGA"

# carpeta destino -> (título, para qué sirve, [(origen, patrón)])
PLAN = {
    "1_Resumen_y_hallazgos": (
        "Resumen y hallazgos",
        "El informe completo del estudio y qué se concluyó. Si solo vas a leer "
        "una cosa, que sea el informe.",
        [(EVAL_DIR, "report_results.md")],
    ),
    "2_Preguntas_y_conocimiento": (
        "Preguntas y base de conocimiento",
        "Las 45 consultas con las que se probó el sistema y los 59 documentos "
        "que formaron su base de conocimiento.",
        [(DIR_QUERIES, "queries.csv"), (DIR_QUERIES, "queries.json"),
         (DIR_QUERIES, "corpus_manifest.csv")],
    ),
    "3_Respuestas_del_sistema": (
        "Respuestas del sistema",
        "Lo que respondió el sistema en cada una de las 405 ejecuciones, sin "
        "filtrar ni agregar. Incluye ejemplos comparados lado a lado.",
        [(DIR_RAW, "experiments_raw.csv")],
    ),
    "4_Metricas_y_estadistica": (
        "Métricas y estadística",
        "Calidad de las respuestas, errores, rendimiento, priorización y las "
        "pruebas de hipótesis que dicen si las diferencias son significativas.",
        [(DIR_METRICS, "metrics_summary.csv"),
         (DIR_METRICS, "performance_metrics.csv"),
         (DIR_METRICS, "error_analysis.csv"),
         (DIR_METRICS, "prioritization_metrics.csv"),
         (DIR_METRICS, "prioritization_scores.csv"),
         (DIR_STATS, "descriptive_statistics.csv"),
         (DIR_STATS, "statistical_tests.csv")],
    ),
    "5_Graficos": (
        "Gráficos",
        "Las diez figuras a 300 dpi, listas para un documento o una "
        "presentación.",
        [(DIR_FIGURES, "*.png")],
    ),
    "6_Tablas_para_el_articulo": (
        "Tablas para el artículo",
        "Las seis tablas del manuscrito, en CSV y en Markdown para pegar.",
        [(DIR_TABLES, "*.csv"), (DIR_TABLES, "tablas_articulo.md")],
    ),
    "7_Validacion_de_especialistas": (
        "Validación de especialistas",
        "El instrumento en blanco que se envía, su guía, y un panel de "
        "demostración de cinco evaluadores con el instrumento de cada uno "
        "ya completado.",
        [],  # se copia con estructura propia, más abajo
    ),
    "8_Como_reproducirlo": (
        "Cómo reproducirlo",
        "Los comandos exactos y las versiones de librerías necesarias para "
        "repetir el experimento de cero.",
        [(EVAL_DIR, "README.md"), (EVAL_DIR, "requirements.txt"),
         (EVAL_DIR, "INDICE.md")],
    ),
}


def _copiar(origen: Path, patron: str, destino: Path) -> int:
    n = 0
    for f in sorted(origen.glob(patron)) if "*" in patron else [origen / patron]:
        if f.exists() and f.is_file():
            shutil.copy2(f, destino / f.name)
            n += 1
    return n


def _ejemplos_comparados(destino: Path) -> None:
    """Tres preguntas respondidas por las tres configuraciones, lado a lado.

    Es lo que mejor explica el estudio a quien no lo conoce: se ve de un
    vistazo qué cambia entre no recuperar, recuperar todo y separar el
    conocimiento estable del dinámico.
    """
    jsonl = DIR_RAW / "experiments_raw.jsonl"
    if not jsonl.exists():
        return
    runs = [json.loads(l) for l in jsonl.open(encoding="utf-8")]
    elegidas = [
        ("E09", "Conocimiento estable — una regla de negocio"),
        ("D01", "Conocimiento dinámico — un dato de empresa"),
        ("M04", "Mixta — exige combinar la regla con el dato"),
    ]
    lineas = [
        "# Ejemplos comparados: la misma pregunta, las tres configuraciones",
        "",
        "Cada bloque muestra qué respondió el sistema a una misma pregunta según",
        "cómo accede al conocimiento. Todo lo demás (modelo, temperatura, prompt)",
        "es idéntico entre las tres.",
        "",
        "- **LLM** — sin acceso a ningún documento.",
        "- **RAG** — busca en toda la base de conocimiento, siempre.",
        "- **RAG-CAG** — lleva el conocimiento estable ya cargado y solo busca",
        "  cuando hace falta un dato de empresa.",
        "",
    ]
    for qid, titulo in elegidas:
        muestras = [r for r in runs if r["query_id"] == qid and r["repeticion"] == 1]
        if not muestras:
            continue
        lineas += ["---", "", f"## {titulo}", "",
                   f"**Pregunta ({qid}):** {_pregunta_de(qid)}", ""]
        for cfg in ("LLM", "RAG", "RAG-CAG"):
            r = next((x for x in muestras if x["configuracion"] == cfg), None)
            if not r:
                continue
            respuesta = (r["respuesta"] or "").strip()
            fuentes = r.get("fuentes_ids") or "ninguna"
            router = r.get("router_decision", "NA")
            lineas += [f"### {cfg}", ""]
            if cfg == "RAG-CAG":
                lineas.append(f"*¿Necesitó buscar? **{router}***  ")
            lineas += [f"*Documentos usados: {fuentes}*", "",
                       "```", respuesta, "```", ""]
    lineas += [
        "---", "",
        "## Qué mirar en el tercer ejemplo",
        "",
        "En la pregunta mixta (M04) se pregunta si una empresa agrícola de 36.935",
        "empleados es un prospecto válido. **RAG respondió que sí**: recuperó el",
        "documento de descalificadores pero no el del perfil de cliente ideal, así",
        "que no tuvo delante la lista de industrias objetivo. **RAG-CAG respondió",
        "que no**, correctamente, porque llevaba todo el conocimiento estable",
        "cargado. Es el caso que ilustra para qué sirve separar los dos tipos de",
        "conocimiento.",
    ]
    (destino / "Ejemplos_comparados.md").write_text(
        "\n".join(lineas), encoding="utf-8")


def _pregunta_de(qid: str) -> str:
    import csv as _csv

    with (DIR_QUERIES / "queries.csv").open(encoding="utf-8") as fh:
        for fila in _csv.DictReader(fh):
            if fila["query_id"] == qid:
                return fila["pregunta"]
    return ""


def _validacion(destino: Path) -> None:
    """Lo mínimo para entender la etapa: qué se envía y cómo queda al volver.

    No se copian los escenarios alternativos ni un documento por evaluador de
    cada uno: eran decenas de archivos que repetían lo mismo con otras notas.
    Quien los necesite los tiene en `07_validation/D_demostracion/`.
    """
    inst = DIR_VAL_ENVIAR / "instrumentos" / "Instrumento_Validacion_RAG_CAG_E1.docx"
    if inst.exists():
        shutil.copy2(inst, destino / "Instrumento_en_blanco.docx")
    for nombre in ("Guia_para_el_especialista.docx", "Carta_de_invitacion.docx"):
        f = DIR_VAL_ENVIAR / nombre
        if f.exists():
            shutil.copy2(f, destino / nombre)

    demo = destino / "Panel_de_demostracion"
    demo.mkdir(parents=True, exist_ok=True)
    for f in sorted(DIR_VAL_DEMO.glob("DEMO_*")):
        if f.is_file():
            shutil.copy2(f, demo / f.name)


def _leeme(destino: Path, titulo: str, proposito: str, extra: str = "") -> None:
    archivos = sorted(p.name for p in destino.iterdir() if p.is_file()
                      and p.name != "LEEME.md")
    carpetas = sorted(p.name for p in destino.iterdir() if p.is_dir())
    lineas = [f"# {titulo}", "", proposito, ""]
    if extra:
        lineas += [extra, ""]
    if carpetas:
        lineas += ["## Carpetas", ""] + [f"- `{c}/`" for c in carpetas] + [""]
    if archivos:
        lineas += ["## Archivos", ""] + [f"- `{a}`" for a in archivos] + [""]
    (destino / "LEEME.md").write_text("\n".join(lineas), encoding="utf-8")


PORTADA = """# Empieza aquí

Este paquete contiene la evaluación completa de una arquitectura de chatbot para
prospección comercial B2B. Está pensado para leerse sin conocer el proyecto.

## En una frase

Se comparó un modelo de lenguaje **sin acceso a documentos**, uno que **busca en
una base de conocimiento** (RAG), y uno que **lleva el conocimiento estable ya
cargado y solo busca lo que cambia** (RAG-CAG), sobre las mismas 45 preguntas de
prospección, con 405 ejecuciones controladas.

## Qué se encontró

| | Resultado |
|---|---|
| Sin acceso a documentos | Se abstuvo en el **100 %** de las preguntas: no puede responder |
| RAG frente a RAG-CAG | RAG-CAG buscó un **37,8 % menos de veces**, con mejor cobertura del contexto y **menos alucinaciones** (1,5 % frente a 5,9 %) |
| El coste de eso | RAG-CAG consume **3,6 veces más tokens** y tiene menor precisión del contexto |
| Fiabilidad de las citas | Ninguna de las dos inventó una cita: **1,000** de citas válidas |

La conclusión honesta: recuperar conocimiento es imprescindible, y separar lo
estable de lo dinámico cambia el **comportamiento** del sistema de forma medible,
pero no mejora por sí solo la calidad de la respuesta.

## Recorrido sugerido

1. **`1_Resumen_y_hallazgos/`** — el informe completo. Empieza por aquí.
2. **`3_Respuestas_del_sistema/Ejemplos_comparados.md`** — la misma pregunta
   respondida por las tres configuraciones. Es la forma más rápida de entender
   qué cambia entre ellas.
3. **`5_Graficos/`** — las figuras.
4. **`6_Tablas_para_el_articulo/`** — los números listos para citar.
5. El resto, si necesitas el detalle.

## Las carpetas

| Carpeta | Qué contiene |
|---|---|
| `1_Resumen_y_hallazgos` | El informe completo del estudio |
| `2_Preguntas_y_conocimiento` | Las 45 consultas y los 59 documentos de la base |
| `3_Respuestas_del_sistema` | Las 405 respuestas + ejemplos comparados |
| `4_Metricas_y_estadistica` | Calidad, errores, rendimiento y pruebas de hipótesis |
| `5_Graficos` | Diez figuras a 300 dpi |
| `6_Tablas_para_el_articulo` | Las seis tablas del manuscrito |
| `7_Validacion_de_especialistas` | Instrumento para enviar + escenarios de demostración |
| `8_Como_reproducirlo` | Comandos y versiones para repetir el experimento |

Cada carpeta tiene su propio `LEEME.md`.

## Una advertencia sobre la carpeta 7

Los cinco escenarios de `Escenarios_de_demostracion/` llevan **valoraciones
sintéticas**, generadas para mostrar cómo funciona la etapa. Están marcados como
tales en cada documento y en cada archivo de datos. **No son opiniones de
personas reales** y no deben citarse como validación. La validación con
especialistas reales está pendiente.
"""


def main() -> int:
    if ENTREGA.exists():
        shutil.rmtree(ENTREGA)
    ENTREGA.mkdir(parents=True)
    print(f"Armando el paquete en {ENTREGA}\n")

    for carpeta, (titulo, proposito, fuentes) in PLAN.items():
        destino = ENTREGA / carpeta
        destino.mkdir(parents=True, exist_ok=True)
        n = sum(_copiar(o, p, destino) for o, p in fuentes)

        extra = ""
        if carpeta == "3_Respuestas_del_sistema":
            _ejemplos_comparados(destino)
            extra = ("**Empieza por `Ejemplos_comparados.md`**: muestra la misma "
                     "pregunta respondida por las tres configuraciones.")
            n += 1
        if carpeta == "7_Validacion_de_especialistas":
            _validacion(destino)
            extra = ("El panel de `Panel_de_demostracion/` lleva valoraciones "
                     "**sintéticas**, marcadas como tales en cada documento. No son "
                     "opiniones de personas reales.")
            n = sum(1 for _ in destino.rglob("*") if _.is_file())

        _leeme(destino, titulo, proposito, extra)
        print(f"  {carpeta:32s} {n:3d} archivos")

    (ENTREGA / "EMPIEZA_AQUI.md").write_text(PORTADA, encoding="utf-8")

    total = sum(1 for p in ENTREGA.rglob("*") if p.is_file())
    print(f"\n{total} archivos en {len(PLAN)} carpetas.")
    print(f"Portada: {ENTREGA / 'EMPIEZA_AQUI.md'}")
    print("\nLas carpetas de trabajo no se han tocado: esto es una copia.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
