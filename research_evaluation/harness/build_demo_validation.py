"""Juegos de datos de DEMOSTRACIÓN para la etapa de validación con especialistas.

Genera cinco escenarios distintos, cada uno con sus instrumentos completos y su
V de Aiken, para poder mostrar la etapa de principio a fin sin esperar a que
respondan personas reales:

  favorable   panel que respalda la propuesta con holgura
  moderado    aceptación clara pero sin entusiasmo, poca dispersión
  critico     panel severo; varios criterios por debajo del umbral habitual
  dividido    polarizado: dos evaluadores muy positivos y dos muy negativos
  minimo      solo cinco evaluadores, el mínimo que exige el protocolo

Todo lo que produce este módulo va marcado como demostración: en la portada de
cada documento, en el nombre de cada archivo, en una columna de cada CSV y en el
nombre de la carpeta. Esa marca es lo que distingue un ejercicio de simulación
de un dato inventado presentado como real, y por eso no se puede desactivar.

Los resultados reales, cuando existan, viven aparte en
`07_validation/specialist_validation_results.csv`, que este módulo no toca.

    python -m harness.build_demo_validation
    python -m harness.build_demo_validation --escenario critico
    python -m harness.build_demo_validation --solo-metricas
"""
from __future__ import annotations

import argparse
import csv
import sys

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .build_specialist_docx import construir
from .config import DIR_VAL_DEMO
from .specialist_validation import CRITERIOS, aiken_v

SALIDA = DIR_VAL_DEMO
MARCA = "DATOS DE DEMOSTRACIÓN — VALORACIONES SINTÉTICAS, NO PROVIENEN DE PERSONAS REALES"

# Identidades reutilizadas por todos los escenarios. Los perfiles cubren el
# rango que exige el protocolo (posgrado en IA/datos/arquitectura, o jefatura
# con tres años o más).
PERFILES = [
    {
        "nombre": "Especialista de demostración 1",
        "titulo_academico": "Magíster en Ciencia de Datos",
        "organizacion": "Organización de demostración A",
        "cargo": "Arquitecto de soluciones de inteligencia artificial",
        "anios_experiencia": "8",
        "area": "Arquitectura de IA y analítica de datos",
    },
    {
        "nombre": "Especialista de demostración 2",
        "titulo_academico": "Doctor en Ciencias de la Computación",
        "organizacion": "Organización de demostración B",
        "cargo": "Investigador principal en sistemas de información",
        "anios_experiencia": "12",
        "area": "Recuperación de información y evaluación de sistemas",
    },
    {
        "nombre": "Especialista de demostración 3",
        "titulo_academico": "Magíster en Inteligencia Artificial Aplicada",
        "organizacion": "Organización de demostración C",
        "cargo": "Gerente de transformación digital",
        "anios_experiencia": "10",
        "area": "Transformación digital y experiencia del cliente",
    },
    {
        "nombre": "Especialista de demostración 4",
        "titulo_academico": "Magíster en Big Data y Analítica",
        "organizacion": "Organización de demostración D",
        "cargo": "Jefe de arquitectura de datos",
        "anios_experiencia": "9",
        "area": "Arquitectura de datos y plataformas analíticas",
    },
    {
        "nombre": "Especialista de demostración 5",
        "titulo_academico": "Magíster en Ingeniería de Software",
        "organizacion": "Organización de demostración E",
        "cargo": "Líder técnico de plataformas conversacionales",
        "anios_experiencia": "7",
        "area": "Arquitectura de software y sistemas conversacionales",
    },
    {
        "nombre": "Especialista de demostración 6",
        "titulo_academico": "Magíster en Ciencia de Datos",
        "organizacion": "Organización de demostración F",
        "cargo": "Gerente de operaciones de contacto",
        "anios_experiencia": "14",
        "area": "Operaciones de contact center y servicio al cliente",
    },
    {
        "nombre": "Especialista de demostración 7",
        "titulo_academico": "Doctor en Inteligencia Artificial",
        "organizacion": "Organización de demostración G",
        "cargo": "Director de investigación aplicada",
        "anios_experiencia": "15",
        "area": "Modelos de lenguaje y evaluación de sistemas de recuperación",
    },
]

# Observación que acompaña a una calificación baja, por criterio. El instrumento
# pide justificar toda nota de 3 o menor, así que un panel sintético sin estas
# observaciones se vería incompleto.
_REPARO = {
    "C1": "El problema es real, pero la propuesta abarca más de lo que resuelve.",
    "C2": "El papel del enrutador necesita un diagrama que lo explique.",
    "C3": "Sin integración con el CRM, el ejecutivo de cuentas no lo usaría a diario.",
    "C4": "La trazabilidad se pierde cuando el enrutador decide no recuperar.",
    "C5": "La viabilidad depende de contar con un equipo con experiencia en "
          "almacenes vectoriales.",
    "C6": "La escalabilidad no se demuestra con un corpus de 59 documentos.",
    "C7": "Falta una política explícita de caducidad y borrado de los datos de empresa.",
}

_OBSERVACION = {
    "alta": "La separación entre conocimiento estable y dinámico es coherente con "
            "el problema planteado, y el control de evidencia es su aporte más sólido.",
    "media": "La propuesta está bien construida; su valor dependerá de la calidad "
             "del conocimiento que se cargue.",
    "baja": "La arquitectura es razonable, pero la evidencia aportada no alcanza "
            "para sostener sus ventajas frente a una recuperación simple.",
}
_RECOMENDACION = {
    "alta": "Fijar una política de versión y caducidad del conocimiento precargado.",
    "media": "Definir con el área comercial los pesos de la priorización.",
    "baja": "Repetir la evaluación con un corpus dinámico de mayor tamaño antes de "
            "afirmar ventajas de la arquitectura híbrida.",
}

# Matriz de puntajes por escenario: una fila por evaluador, en el orden
# C1..C7. Se escriben a mano para que cada escenario tenga una forma
# reconocible en vez de ruido aleatorio.
ESCENARIOS = {
    "principal": {
        "titulo": "Panel de demostración",
        "descripcion": "Cinco evaluadores, el mínimo que exige el protocolo. "
                       "Aceptación clara con reparos concretos en escalabilidad.",
        "tono": "media",
        "n": 5,
        "puntajes": [
            [5, 4, 4, 5, 4, 3, 5],
            [4, 3, 4, 5, 4, 3, 4],
            [5, 4, 5, 4, 4, 4, 5],
            [4, 4, 4, 5, 5, 3, 4],
            [5, 4, 4, 4, 4, 4, 5],
        ],
    },
    "favorable": {
        "titulo": "Panel favorable",
        "descripcion": "Respaldo amplio; el reparo se concentra en escalabilidad.",
        "tono": "alta",
        "puntajes": [
            [5, 4, 5, 5, 4, 4, 5],
            [5, 4, 5, 5, 5, 4, 5],
            [5, 5, 5, 4, 5, 4, 4],
            [4, 4, 5, 5, 4, 3, 5],
            [5, 5, 4, 5, 5, 4, 5],
            [5, 4, 5, 5, 4, 4, 5],
            [5, 4, 4, 5, 4, 3, 5],
        ],
    },
    "moderado": {
        "titulo": "Panel moderado",
        "descripcion": "Aceptación clara pero contenida; casi todo en 4, poca dispersión.",
        "tono": "media",
        "puntajes": [
            [4, 4, 4, 5, 4, 4, 4],
            [4, 4, 4, 4, 4, 3, 5],
            [5, 4, 4, 4, 4, 4, 4],
            [4, 3, 4, 5, 4, 4, 4],
            [4, 4, 5, 4, 5, 4, 4],
            [5, 4, 4, 4, 4, 3, 5],
            [4, 4, 4, 5, 4, 4, 4],
        ],
    },
    "critico": {
        "titulo": "Panel crítico",
        "descripcion": "Panel severo; utilidad operativa y escalabilidad quedan bajas.",
        "tono": "baja",
        "puntajes": [
            [4, 3, 3, 4, 3, 2, 4],
            [4, 2, 3, 4, 3, 2, 4],
            [3, 3, 2, 3, 3, 3, 4],
            [4, 3, 3, 4, 2, 2, 3],
            [4, 3, 3, 4, 3, 3, 4],
            [3, 2, 3, 3, 3, 2, 4],
            [4, 3, 2, 4, 3, 2, 3],
        ],
    },
    "dividido": {
        "titulo": "Panel dividido",
        "descripcion": "Polarizado: dos evaluadores muy positivos y dos muy negativos. "
                       "La media engaña; hay que mirar la desviación.",
        "tono": "media",
        "puntajes": [
            [5, 5, 5, 5, 5, 5, 5],
            [5, 5, 5, 5, 4, 4, 5],
            [2, 2, 2, 3, 2, 2, 3],
            [2, 3, 2, 2, 2, 2, 3],
            [4, 4, 4, 4, 4, 3, 4],
            [5, 4, 5, 5, 5, 4, 5],
            [3, 2, 3, 3, 3, 2, 4],
        ],
    },
    "minimo": {
        "titulo": "Panel mínimo protocolar",
        "descripcion": "Solo cinco evaluadores, el mínimo que exige el protocolo. "
                       "Sirve para mostrar el efecto del tamaño en el intervalo.",
        "tono": "media",
        "n": 5,
        "puntajes": [
            [5, 4, 4, 5, 4, 3, 5],
            [4, 3, 4, 5, 4, 3, 4],
            [5, 4, 5, 4, 4, 4, 5],
            [4, 4, 4, 5, 5, 3, 4],
            [5, 4, 4, 4, 4, 4, 5],
        ],
    },
}

_IDS = [c for c, _n, _d in CRITERIOS]


def panel_de(clave: str) -> list[dict]:
    """Combina identidades y puntajes en el panel completo del escenario."""
    esc = ESCENARIOS[clave]
    n = esc.get("n", len(esc["puntajes"]))
    panel = []
    for i in range(n):
        perfil = dict(PERFILES[i])
        notas = esc["puntajes"][i]
        puntajes = dict(zip(_IDS, notas))
        perfil.update({
            "institucion_titulo": "Universidad de demostración",
            "correo": f"especialista{i + 1}@demostracion.invalid",
            "perfil_verificable": "no aplica en datos de demostración",
            "puntajes": puntajes,
            "comentarios": {c: _REPARO[c] for c, v in puntajes.items() if v <= 3},
            "observaciones": _OBSERVACION[esc["tono"]],
            "recomendaciones": _RECOMENDACION[esc["tono"]],
        })
        panel.append(perfil)
    return panel


def _marcar(doc, escenario: str) -> None:
    """Sella el documento como demostración, arriba del todo."""
    cuerpo = doc.element.body
    for texto, tam in ((MARCA, 10), (f"Escenario de demostración: {escenario}", 9)):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(texto)
        run.bold = True
        run.font.size = Pt(tam)
        run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
        cuerpo.insert(0, p._p)


def _fijar_texto(celda, texto: str) -> None:
    """Escribe `texto` en la celda aunque su párrafo viva dentro de un `w:sdt`.

    `cell.paragraphs` solo ve los párrafos que cuelgan directamente de la
    celda, y el puntaje vive dentro del control desplegable. Hay que bajar al
    XML: se sustituye el primer `w:t` y se vacían los demás, conservando el
    control con su valor ya elegido.
    """
    nodos = celda._tc.findall(f".//{qn('w:t')}")
    if not nodos:
        celda.paragraphs[0].add_run(texto)
        return
    nodos[0].text = texto
    for extra in nodos[1:]:
        extra.text = ""
    for color in celda._tc.findall(f".//{qn('w:color')}"):
        color.set(qn("w:val"), "000000")


def _rellenar(doc, persona: dict) -> None:
    from .ingest_specialist_docx import _ETIQUETA_A_ID, _sin_tildes

    for tabla in doc.tables:
        for fila in tabla.rows:
            celdas = fila.cells
            etiqueta = _sin_tildes(celdas[0].text) if celdas else ""
            cid = _ETIQUETA_A_ID.get(etiqueta)
            if cid and len(celdas) >= 4:
                _fijar_texto(celdas[2], str(persona["puntajes"][cid]))
                nota = persona["comentarios"].get(cid, "")
                if nota:
                    celdas[3].paragraphs[0].add_run(nota).font.size = Pt(9)
            # `construir()` ya escribió el nombre del firmante desde los datos,
            # así que aquí no se vuelve a añadir para no duplicarlo.
            if etiqueta == "firma" and len(celdas) > 1:
                run = celdas[1].paragraphs[0].add_run(
                    "(firma no aplicable: demostración)")
                run.italic = True
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
            if "perfil profesional" in etiqueta or "constancia" in etiqueta:
                celdas[-1].paragraphs[0].add_run(
                    "no aplica (demostración)").font.size = Pt(9)

    # Observaciones y recomendaciones: son las dos tablas de una sola celda.
    libres = [t for t in doc.tables if len(t.columns) == 1 and len(t.rows) == 1]
    for tabla, texto in zip(libres, (persona["observaciones"],
                                     persona["recomendaciones"])):
        tabla.rows[0].cells[0].paragraphs[0].add_run(texto).font.size = Pt(9.5)


def _estadisticos(vals: list[int]) -> dict:
    n = len(vals)
    serie = sorted(vals)
    media = sum(vals) / n
    mediana = serie[n // 2] if n % 2 else (serie[n // 2 - 1] + serie[n // 2]) / 2
    desv = (sum((v - media) ** 2 for v in vals) / (n - 1)) ** 0.5 if n > 1 else 0.0
    V, lo, hi = aiken_v(vals)
    return {"n": n, "media": round(media, 4), "mediana": round(mediana, 4),
            "desv_estandar": round(desv, 4), "minimo": min(vals), "maximo": max(vals),
            "V_Aiken": V, "IC95_inferior": lo, "IC95_superior": hi}


def generar(clave: str, con_documentos: bool = True) -> list[dict]:
    esc = ESCENARIOS[clave]
    panel = panel_de(clave)
    destino = SALIDA if clave == "principal" else SALIDA / clave
    destino.mkdir(parents=True, exist_ok=True)

    if con_documentos:
        for i, persona in enumerate(panel, start=1):
            doc = construir(f"E{i}", persona, "Ciudad de demostración",
                            "Fecha de demostración")
            _rellenar(doc, persona)
            _marcar(doc, esc["titulo"])
            prefijo = "DEMO" if clave == "principal" else f"DEMO_{clave}"
            ruta = destino / f"{prefijo}_Instrumento_E{i}.docx"
            try:
                doc.save(ruta)
            except PermissionError:
                print(f"    {ruta.name}  NO SE PUDO ESCRIBIR (abierto en Word)")

    filas = []
    for cid, nombre, _d in CRITERIOS:
        vals = [p["puntajes"][cid] for p in panel]
        filas.append({"ORIGEN": "DEMOSTRACION", "escenario": clave,
                      "criterio_id": cid, "criterio": nombre,
                      **_estadisticos(vals)})
    todas = [v for p in panel for v in p["puntajes"].values()]
    filas.append({"ORIGEN": "DEMOSTRACION", "escenario": clave,
                  "criterio_id": "GLOBAL", "criterio": "Todos los criterios",
                  **_estadisticos(todas)})

    nombre_v = "DEMO_resultados_v_aiken.csv" if clave == "principal" else f"DEMO_{clave}_v_aiken.csv"
    with (destino / nombre_v).open(
            "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    campos = ["nombre", "titulo_academico", "organizacion", "cargo",
              "anios_experiencia", "area"]
    nombre_p = "DEMO_panel_notas.csv" if clave == "principal" else f"DEMO_{clave}_panel.csv"
    with (destino / nombre_p).open(
            "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["ORIGEN", "escenario", *campos, *_IDS])
        w.writeheader()
        for p in panel:
            w.writerow({"ORIGEN": "DEMOSTRACION", "escenario": clave,
                        **{c: p[c] for c in campos}, **p["puntajes"]})
    return filas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--escenario", default="principal",
                    choices=["todos", *ESCENARIOS],
                    help="por defecto solo el panel de 5; 'todos' añade los "
                         "cuatro escenarios alternativos")
    ap.add_argument("--solo-metricas", action="store_true", dest="solo_metricas",
                    help="no genera los .docx, solo los CSV")
    args = ap.parse_args()

    claves = list(ESCENARIOS) if args.escenario == "todos" else [args.escenario]
    resumen = []
    for clave in claves:
        esc = ESCENARIOS[clave]
        n = esc.get("n", len(esc["puntajes"]))
        print(f"\n[{clave}] {esc['titulo']} — {n} evaluadores")
        print(f"    {esc['descripcion']}")
        filas = generar(clave, con_documentos=not args.solo_metricas)
        resumen.extend(filas)
        g = filas[-1]
        print(f"    V de Aiken global = {g['V_Aiken']}  "
              f"IC95=[{g['IC95_inferior']}, {g['IC95_superior']}]  "
              f"media={g['media']}  DE={g['desv_estandar']}")

    if len(claves) > 1:
        comparativa = SALIDA / "DEMO_comparativa_escenarios.csv"
        with comparativa.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(resumen[0].keys()))
            w.writeheader()
            w.writerows(resumen)
        print(f"\nComparativa de los {len(claves)} escenarios: {comparativa.name}")
        print("\n  escenario     n   media    DE     V Aiken   IC95")
        for clave in claves:
            g = next(f for f in resumen
                     if f["escenario"] == clave and f["criterio_id"] == "GLOBAL")
            print(f"  {clave:12s} {g['n']:3d}  {g['media']:.2f}  {g['desv_estandar']:.3f}  "
                  f"{g['V_Aiken']:.4f}   [{g['IC95_inferior']}, {g['IC95_superior']}]")

    print("\n" + "=" * 74)
    print("Valores SINTÉTICOS, marcados en cada documento y en cada CSV.")
    print("Los resultados reales van a 07_validation/specialist_validation_results.csv,")
    print("que este módulo no toca.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
