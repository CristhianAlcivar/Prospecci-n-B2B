"""Genera los instrumentos en el formato oficial: en blanco y de demostración.

Sustituye a `build_specialist_docx` y `build_demo_validation`, que producían un
formato propio. La universidad entregó su anexo y es ese el que se usa.

  --blanco       instrumentos vacíos para enviar (por defecto 5)
  --demo         panel de demostración con las valoraciones ya marcadas
  (sin opción)   ambos

Las puntuaciones del panel de demostración son SINTÉTICAS y cada documento lo
declara en su portada. El propio anexo lo advierte en su nota de cierre: los
datos, las puntuaciones, la fecha y la firma se completan solo cuando el
especialista realiza la validación.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from .config import DIR_VAL_DEMO, DIR_VAL_ENVIAR
from .instrumento_oficial import INDICADORES, construir_instrumento
from .specialist_validation import aiken_v

MARCA_DEMO = ("DOCUMENTO DE DEMOSTRACIÓN — VALORACIONES SINTÉTICAS, "
              "NO PROVIENEN DE UNA PERSONA REAL")

# Panel sintético de cinco evaluadores, el mínimo que exige el protocolo.
# Notas en el orden C1..C7.
PANEL_DEMO = [
    {
        "nombre": "Especialista de demostración 1",
        "titulo_academico": "Magíster en Ciencia de Datos",
        "correo": "especialista1@demostracion.invalid",
        "organizacion": "Organización de demostración A",
        "cargo": "Arquitecto de soluciones de inteligencia artificial",
        "anios_experiencia": "8",
        "area": "Arquitectura de IA y analítica de datos",
        "puntajes": [5, 4, 4, 5, 4, 3, 5],
        "observaciones":
            "La separación entre conocimiento estable y dinámico es coherente "
            "con el problema planteado. El control de evidencia, que conserva "
            "el documento que respalda cada afirmación, es el aporte más "
            "sólido de la propuesta.",
        "recomendaciones":
            "Fijar una política de versión y caducidad del conocimiento "
            "precargado, para que una respuesta pasada pueda reproducirse.",
    },
    {
        "nombre": "Especialista de demostración 2",
        "titulo_academico": "Doctor en Ciencias de la Computación",
        "correo": "especialista2@demostracion.invalid",
        "organizacion": "Organización de demostración B",
        "cargo": "Investigador principal en sistemas de información",
        "anios_experiencia": "12",
        "area": "Recuperación de información y evaluación de sistemas",
        "puntajes": [4, 3, 4, 5, 4, 3, 4],
        "observaciones":
            "El diseño experimental es correcto y reporta los resultados que no "
            "favorecen a la propuesta, lo que refuerza su credibilidad. En "
            "Claridad asigno 3 porque el papel del enrutador que decide cuándo "
            "recuperar necesita un diagrama que lo explique. En Escalabilidad "
            "asigno 3 porque un corpus de 59 documentos no permite anticipar el "
            "comportamiento con volúmenes mayores.",
        "recomendaciones":
            "Incorporar un diagrama del enrutador y repetir la evaluación con "
            "un corpus dinámico de otro orden de magnitud.",
    },
    {
        "nombre": "Especialista de demostración 3",
        "titulo_academico": "Magíster en Inteligencia Artificial Aplicada",
        "correo": "especialista3@demostracion.invalid",
        "organizacion": "Organización de demostración C",
        "cargo": "Gerente de transformación digital",
        "anios_experiencia": "10",
        "area": "Transformación digital y experiencia del cliente",
        "puntajes": [5, 4, 5, 4, 4, 4, 5],
        "observaciones":
            "Resuelve un problema que el equipo comercial enfrenta a diario: "
            "preparar una cuenta exige hoy reunir información dispersa sin un "
            "criterio común entre vendedores.",
        "recomendaciones":
            "Mantener la revisión humana como paso obligatorio antes de "
            "cualquier contacto con el prospecto.",
    },
    {
        "nombre": "Especialista de demostración 4",
        "titulo_academico": "Magíster en Big Data y Analítica",
        "correo": "especialista4@demostracion.invalid",
        "organizacion": "Organización de demostración D",
        "cargo": "Jefe de arquitectura de datos",
        "anios_experiencia": "9",
        "area": "Arquitectura de datos y plataformas analíticas",
        "puntajes": [4, 4, 4, 5, 5, 3, 4],
        "observaciones":
            "El compromiso entre precisión y cobertura del contexto está bien "
            "caracterizado y se sostiene con las cifras reportadas. En "
            "Escalabilidad asigno 3: precargar todo el conocimiento estable "
            "limita el crecimiento de esa mitad del corpus.",
        "recomendaciones":
            "Medir a partir de qué tamaño el bloque precargado deja de ser "
            "rentable frente a recuperarlo bajo demanda.",
    },
    {
        "nombre": "Especialista de demostración 5",
        "titulo_academico": "Magíster en Ingeniería de Software",
        "correo": "especialista5@demostracion.invalid",
        "organizacion": "Organización de demostración E",
        "cargo": "Líder técnico de plataformas conversacionales",
        "anios_experiencia": "7",
        "area": "Arquitectura de software y sistemas conversacionales",
        "puntajes": [5, 4, 4, 4, 4, 4, 5],
        "observaciones":
            "La trazabilidad hasta el documento de origen es lo que hace "
            "auditable la recomendación, y es coherente con el resultado de que "
            "ninguna configuración produjo citas inexistentes.",
        "recomendaciones":
            "Documentar el procedimiento de reindexado cuando cambie el modelo "
            "de embeddings, porque invalida los vectores almacenados.",
    },
]

LUGAR_FECHA_DEMO = "Ciudad de demostración, fecha de demostración"


def _leer_datos(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        filas = [{k: (v or "").strip() for k, v in f.items()}
                 for f in csv.DictReader(fh)]
    return [f for f in filas if f.get("nombre")]


def generar_blanco(n: int, datos: list[dict], lugar_fecha: str) -> list[Path]:
    destino = DIR_VAL_ENVIAR / "instrumentos"
    destino.mkdir(parents=True, exist_ok=True)
    rutas = []
    for i in range(1, max(n, len(datos)) + 1):
        d = datos[i - 1] if i <= len(datos) else {}
        doc = construir_instrumento(datos=d, lugar_fecha=lugar_fecha)
        nombre = d.get("nombre", "")
        sufijo = "_" + nombre.replace(" ", "_") if nombre else ""
        ruta = destino / f"Instrumento_Validacion_E{i}{sufijo}.docx"
        try:
            doc.save(ruta)
        except PermissionError:
            print(f"    {ruta.name}  NO SE PUDO ESCRIBIR (abierto en Word)")
            continue
        rutas.append(ruta)
        print(f"  {ruta.name}" + (f"  ({nombre})" if nombre else "  (en blanco)"))
    return rutas


def generar_demo() -> list[Path]:
    destino = DIR_VAL_DEMO
    destino.mkdir(parents=True, exist_ok=True)
    ids = [c for c, _n, _e, _d in INDICADORES]
    rutas = []
    for i, persona in enumerate(PANEL_DEMO, start=1):
        puntajes = dict(zip(ids, persona["puntajes"]))
        doc = construir_instrumento(
            datos=persona, puntajes=puntajes,
            observaciones=persona["observaciones"],
            recomendaciones=persona["recomendaciones"],
            lugar_fecha=LUGAR_FECHA_DEMO,
            firmante=persona["nombre"],
            marca_demo=MARCA_DEMO,
        )
        ruta = destino / f"DEMO_Instrumento_E{i}.docx"
        try:
            doc.save(ruta)
        except PermissionError:
            print(f"    {ruta.name}  NO SE PUDO ESCRIBIR (abierto en Word)")
            continue
        rutas.append(ruta)
        print(f"  {ruta.name}")

    # --- notas y V de Aiken -----------------------------------------
    with (destino / "DEMO_panel_notas.csv").open(
            "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ORIGEN", "id", "nombre", "titulo_academico", "cargo",
                    "anios_experiencia", *ids])
        for i, p in enumerate(PANEL_DEMO, start=1):
            w.writerow(["DEMOSTRACION", f"E{i}", p["nombre"],
                        p["titulo_academico"], p["cargo"],
                        p["anios_experiencia"], *p["puntajes"]])

    filas = []
    for j, (cid, nombre, _e, _d) in enumerate(INDICADORES):
        vals = [p["puntajes"][j] for p in PANEL_DEMO]
        n = len(vals)
        media = sum(vals) / n
        serie = sorted(vals)
        mediana = serie[n // 2] if n % 2 else (serie[n // 2 - 1] + serie[n // 2]) / 2
        desv = (sum((v - media) ** 2 for v in vals) / (n - 1)) ** 0.5
        V, lo, hi = aiken_v(vals)
        filas.append({"ORIGEN": "DEMOSTRACION", "indicador_id": cid,
                      "indicador": nombre, "n": n, "media": round(media, 4),
                      "mediana": mediana, "desv_estandar": round(desv, 4),
                      "minimo": min(vals), "maximo": max(vals),
                      "V_Aiken": V, "IC95_inferior": lo, "IC95_superior": hi})
    todas = [v for p in PANEL_DEMO for v in p["puntajes"]]
    n = len(todas)
    media = sum(todas) / n
    serie = sorted(todas)
    V, lo, hi = aiken_v(todas)
    filas.append({"ORIGEN": "DEMOSTRACION", "indicador_id": "GLOBAL",
                  "indicador": "Todos los indicadores", "n": len(PANEL_DEMO),
                  "media": round(media, 4),
                  "mediana": serie[n // 2] if n % 2 else
                  (serie[n // 2 - 1] + serie[n // 2]) / 2,
                  "desv_estandar": round(
                      (sum((v - media) ** 2 for v in todas) / (n - 1)) ** 0.5, 4),
                  "minimo": min(todas), "maximo": max(todas),
                  "V_Aiken": V, "IC95_inferior": lo, "IC95_superior": hi})

    ruta_v = destino / "DEMO_resultados_v_aiken.csv"
    try:
        with ruta_v.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
            w.writeheader()
            w.writerows(filas)
        rutas.append(ruta_v)
        print(f"  DEMO_panel_notas.csv\n  {ruta_v.name}")
    except PermissionError:
        # Excel bloquea el archivo mientras lo tiene abierto. Se avisa y se
        # sigue: las cifras se imprimen igualmente más abajo.
        print(f"    {ruta_v.name}  NO SE PUDO ESCRIBIR (abierto en Excel)")
    print("\n  V de Aiken del panel de demostración:")
    for f in filas:
        print(f"    {f['indicador'][:30]:32s} n={f['n']} media={f['media']:.2f} "
              f"V={f['V_Aiken']} IC95=[{f['IC95_inferior']}, {f['IC95_superior']}]")
    return rutas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--blanco", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--datos", default=str(DIR_VAL_ENVIAR / "especialistas.csv"))
    ap.add_argument("--lugar-fecha", default="", dest="lugar_fecha")
    args = ap.parse_args()

    ambos = not (args.blanco or args.demo)
    if args.blanco or ambos:
        print("Instrumentos EN BLANCO (formato oficial):")
        generar_blanco(args.n, _leer_datos(Path(args.datos)), args.lugar_fecha)
        print()
    if args.demo or ambos:
        print("Panel de DEMOSTRACIÓN:")
        generar_demo()
    print("\nFormato: anexo oficial de la Universidad Tecnológica Israel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
