"""Lee los instrumentos .docx de los especialistas y los vuelca a la plantilla.

La validación se recoge como un .docx por especialista
(`Especialista_N_Validacion_RAG_CAG.docx`). Este módulo los lee, extrae el
perfil y las siete puntuaciones, y escribe el CSV que consume
`specialist_validation.py --calcular`.

Antes de aceptar un instrumento comprueba que sea REAL y no un borrador. Uno que
no pase estas comprobaciones no entra en el cálculo, porque una V de Aiken
calculada sobre puntuaciones de ejemplo sería un dato inventado:

  * conserva el aviso de "BORRADOR PARA REVISIÓN";
  * el correo usa un dominio reservado para ejemplos (example.com y similares);
  * quedan marcadores "PEGAR AQUÍ ..." donde deben ir las evidencias;
  * la línea de firma está vacía.

    python -m harness.ingest_specialist_docx ruta/Especialista_*.docx
    python -m harness.ingest_specialist_docx --forzar-solo-diagnostico archivo.docx
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .config import DIR_VAL_REALES
from .specialist_validation import CRITERIOS, TEMPLATE_CSV

# Etiqueta tal como aparece en el documento -> id del criterio de la rúbrica.
_ETIQUETA_A_ID = {
    "pertinencia": "C1",
    "claridad": "C2",
    "utilidad operativa": "C3",
    "trazabilidad": "C4",
    "viabilidad tecnica": "C5",
    "escalabilidad": "C6",
    "tratamiento etico de los datos": "C7",
}
# clave canónica -> subcadena que debe contener la etiqueta de la fila. Se usa
# `contiene` y no igualdad porque las etiquetas varían entre versiones del
# instrumento ("Correo", "Correo electrónico institucional", ...).
_CAMPOS_PERFIL = (
    ("nombre", "nombre completo"),
    ("titulo_academico", "titulo academico"),
    ("institucion_titulo", "institucion que otorgo"),
    ("correo", "correo"),
    ("organizacion", "organizacion"),
    ("organizacion", "lugar de trabajo"),
    ("cargo", "cargo"),
    ("anios_experiencia", "anos de experiencia"),
    ("anios_experiencia", "experiencia relevante"),
    ("area", "area de experiencia"),
    ("perfil_verificable", "perfil verificable"),
    ("lugar", "lugar"),
    ("fecha", "fecha"),
    ("firmante", "nombre de quien firma"),
    ("identificacion", "documento de identificacion"),
)
_DOMINIOS_EJEMPLO = ("example.com", "example.org", "example.net", "ejemplo.com",
                     "example.edu", "test.com")
_CORREO_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Frases con las que un documento se declara a sí mismo no definitivo. Se buscan
# en TODO el texto, no solo en la portada: un instrumento puede pasar las demás
# comprobaciones y seguir siendo una guía de ejemplo.
_MARCAS_NO_DEFINITIVO = (
    ("borrador para revision", "se declara borrador pendiente de revisión"),
    ("ejemplo ficticio", "se declara EJEMPLO FICTICIO"),
    ("empresa ficticia", "nombra una empresa declarada ficticia"),
    ("solo guia de evidencia", "es una guía de cómo deben verse las evidencias"),
    ("evidencias incluidas son simuladas", "declara que sus evidencias son simuladas"),
    ("no acreditan a una persona real", "declara que no acredita a una persona real"),
    ("en la version real", "contiene instrucciones de qué poner en la versión real"),
    ("que debe reemplazar este ejemplo", "contiene instrucciones de reemplazo"),
    ("pegar aqui", "conserva marcadores 'PEGAR AQUÍ' donde van las evidencias"),
    ("datos de referencia del especialista (ejemplo)", "sus datos son de referencia"),
)


def _definicion_de(cid: str) -> str:
    for c, _n, d in CRITERIOS:
        if c == cid:
            return d
    return ""


def _sin_tildes(texto: str) -> str:
    d = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in d if not unicodedata.combining(c)).lower().strip()


def _limpiar(xml: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", xml)).strip()


def _filas_tabla(xml: str) -> list[list[str]]:
    """Una fila por `<w:tr>`, una celda por `<w:tc>`.

    Word pone cada celda en su propio párrafo, así que trocear el documento por
    `</w:p>` parte las filas y deja la etiqueta separada de su valor. Hay que
    respetar la estructura de la tabla.
    """
    filas = []
    for tr in re.findall(r"<w:tr[ >].*?</w:tr>", xml, re.DOTALL):
        celdas = [
            re.sub(r"\s+", " ", _limpiar(tc))
            for tc in re.findall(r"<w:tc[ >].*?</w:tc>", tr, re.DOTALL)
        ]
        if any(celdas):
            filas.append(celdas)
    return filas


def _xml_docx(path: Path) -> str:
    return zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")


def _texto_docx(path: Path) -> str:
    xml = _xml_docx(path)
    xml = re.sub(r"</w:tc>", "\t", xml)
    xml = re.sub(r"</w:p>|</w:tr>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


@dataclass
class Instrumento:
    archivo: str
    id_especialista: str
    perfil: dict = field(default_factory=dict)
    puntuaciones: dict = field(default_factory=dict)
    comentarios: dict = field(default_factory=dict)
    observaciones: str = ""
    recomendaciones: str = ""
    evidencias: list = field(default_factory=list)
    tiene_imagenes: bool = False
    problemas: list = field(default_factory=list)

    @property
    def valido(self) -> bool:
        return not self.problemas and len(self.puntuaciones) == len(CRITERIOS)


def leer(path: Path, id_especialista: str) -> Instrumento:
    xml = _xml_docx(path)
    texto = _texto_docx(path)
    plano = _sin_tildes(texto)
    inst = Instrumento(archivo=path.name, id_especialista=id_especialista)

    # Perfil y puntuaciones viven en las tablas. El número de columnas cambia
    # entre versiones del instrumento (etiqueta|valor frente a
    # criterio|definicion|puntaje|observacion), así que no se asume posición:
    # se busca la primera celda que sea un entero de 1 a 5.
    adjuntos: list[str] = []
    for fila in _filas_tabla(xml):
        if not fila or not fila[0]:
            continue
        etiqueta = _sin_tildes(fila[0])
        resto = [c for c in fila[1:] if c]

        for clave, patron in _CAMPOS_PERFIL:
            if patron in etiqueta and resto and clave not in inst.perfil:
                inst.perfil[clave] = resto[0]

        cid = _ETIQUETA_A_ID.get(etiqueta)
        if cid:
            puntajes = [c for c in resto if re.fullmatch(r"[1-5]", c.strip())]
            if puntajes:
                inst.puntuaciones[cid] = int(puntajes[0].strip())
                notas = [c for c in resto
                         if not re.fullmatch(r"[1-5]", c.strip())
                         and _sin_tildes(c) != _sin_tildes(_definicion_de(cid))]
                inst.comentarios[cid] = notas[-1] if notas else ""

        # Fila de la tabla de evidencias: la última columna nombra el adjunto.
        if any(p in etiqueta for p in ("perfil profesional", "constancia de aceptacion",
                                       "aceptacion de participacion")):
            adjuntos.append(resto[-1] if resto else "")
    inst.evidencias = adjuntos

    for clave, attr in (("3. observaciones generales", "observaciones"),
                        ("4. recomendaciones", "recomendaciones")):
        i = plano.find(clave)
        if i != -1:
            resto = texto[i + len(clave):].strip().split("\n")
            setattr(inst, attr, next((s.strip() for s in resto if s.strip()), ""))

    # --- comprobaciones de validez ------------------------------------
    for marca, explicacion in _MARCAS_NO_DEFINITIVO:
        if marca in plano:
            inst.problemas.append(f"El documento {explicacion}.")

    # El correo se busca en TODO el texto, no solo en el campo del perfil: los
    # documentos de ejemplo etiquetan ese campo de formas distintas ("Correo",
    # "De:", "Para:") y basta con que aparezca un dominio reservado.
    correos = {c.lower() for c in _CORREO_RE.findall(texto)}
    ficticios = sorted(c for c in correos
                       if any(d in c for d in _DOMINIOS_EJEMPLO))
    if ficticios:
        inst.problemas.append(
            f"Usa correos de dominio reservado para ejemplos (RFC 2606): "
            f"{', '.join(ficticios)}. No identifican a personas reales.")
    # La firma se acredita con el nombre escrito de quien firma: una rúbrica
    # insertada como imagen no deja texto en la celda, así que exigir solo texto
    # en "Firma" rechazaría instrumentos correctamente firmados. Se informa
    # aparte si el documento trae imágenes (rúbrica escaneada o digital).
    rubrica = inst.perfil.get("firmante", "")
    if not rubrica:
        for fila in _filas_tabla(xml):
            if fila and _sin_tildes(fila[0]) == "firma" and len(fila) > 1:
                crudo = fila[1].replace("Firma del especialista", "")
                rubrica = re.sub(r"[_\s]", "", crudo)
    inst.tiene_imagenes = any(
        n.startswith("word/media/") for n in zipfile.ZipFile(path).namelist())
    if not rubrica:
        inst.problemas.append(
            "Sin firma: el campo 'Nombre de quien firma' esta vacio.")
    if inst.evidencias and not any(e.strip() for e in inst.evidencias):
        inst.problemas.append(
            "No declara ningun archivo de evidencia (perfil profesional y "
            "aceptacion de participacion).")
    faltan = [c for c, _n, _d in CRITERIOS if c not in inst.puntuaciones]
    if faltan:
        inst.problemas.append(f"Sin puntuacion en los criterios: {', '.join(faltan)}.")
    return inst


def volcar(validos: list[Instrumento]) -> Path:
    filas = []
    for inst in validos:
        for cid, nombre, definicion in CRITERIOS:
            filas.append({
                "id_especialista": inst.id_especialista,
                "criterio_id": cid, "criterio": nombre, "definicion": definicion,
                "valoracion_1_a_5": inst.puntuaciones.get(cid, ""),
                "observacion_si_menor_o_igual_a_3": inst.comentarios.get(cid, ""),
            })
    pd.DataFrame(filas).to_csv(TEMPLATE_CSV, index=False, encoding="utf-8")
    pd.DataFrame([
        {"id_especialista": i.id_especialista, "archivo": i.archivo, **i.perfil,
         "observaciones": i.observaciones, "recomendaciones": i.recomendaciones}
        for i in validos
    ]).to_csv(DIR_VAL_REALES / "specialist_profiles.csv", index=False, encoding="utf-8")
    return TEMPLATE_CSV


def _diagnostico(instrumentos: list[Instrumento]) -> None:
    from .specialist_validation import aiken_v

    print("\n--- DIAGNOSTICO DEL MECANISMO (datos NO validos, NO reportables) ---")
    print("Solo comprueba que el calculo funciona. Estas cifras no pueden citarse.")
    for cid, nombre, _d in CRITERIOS:
        vals = [i.puntuaciones[cid] for i in instrumentos if cid in i.puntuaciones]
        if vals:
            V, lo, hi = aiken_v(vals)
            print(f"  {nombre:32s} n={len(vals)} media={sum(vals) / len(vals):.2f} "
                  f"V={V} IC95=[{lo}, {hi}]")
    todas = [v for i in instrumentos for v in i.puntuaciones.values()]
    if todas:
        V, lo, hi = aiken_v(todas)
        print(f"  {'GLOBAL':32s} n={len(todas)} media={sum(todas) / len(todas):.2f} "
              f"V={V} IC95=[{lo}, {hi}]")
    print("--- FIN DEL DIAGNOSTICO ---")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("archivos", nargs="+")
    ap.add_argument("--forzar-solo-diagnostico", action="store_true",
                    dest="diagnostico",
                    help="muestra las cifras que saldrian, marcadas como no reportables")
    args = ap.parse_args()

    rutas: list[Path] = []
    for patron in args.archivos:
        # expanduser: PowerShell no expande `~` ni los comodines al invocar un
        # ejecutable nativo, así que ambas cosas se resuelven aquí.
        p = Path(patron).expanduser()
        rutas.extend(sorted(p.parent.glob(p.name)) if "*" in p.name else [p])

    instrumentos: list[Instrumento] = []
    for n, ruta in enumerate(rutas, start=1):
        if not ruta.exists():
            print(f"  No existe: {ruta}")
            continue
        inst = leer(ruta, f"E{n}")
        instrumentos.append(inst)
        estado = "VALIDO" if inst.valido else "NO UTILIZABLE"
        print(f"\n[{inst.id_especialista}] {ruta.name} -> {estado}")
        if inst.perfil.get("nombre"):
            print(f"    {inst.perfil['nombre']} · {inst.perfil.get('cargo', '')}")
        if inst.puntuaciones:
            print("    puntuaciones: " + ", ".join(
                f"{c}={v}" for c, v in sorted(inst.puntuaciones.items())))
        for problema in inst.problemas:
            print(f"    [X] {problema}")

    validos = [i for i in instrumentos if i.valido]
    print("\n" + "=" * 74)
    print(f"Instrumentos leidos: {len(instrumentos)} · validos: {len(validos)}")

    if not validos:
        print("\nNinguno es utilizable como dato. NO se escribe la plantilla ni se")
        print("calcula la V de Aiken: hacerlo produciria un resultado inventado.")
        if args.diagnostico and instrumentos:
            _diagnostico(instrumentos)
        return 2

    if len(validos) < 5:
        print("\nATENCION: el protocolo exige un minimo de 5 instrumentos completos")
        print(f"(7 contemplados). Hay {len(validos)}. Se vuelca la plantilla, pero los")
        print("resultados NO son reportables todavia.")
    volcar(validos)
    print(f"Plantilla escrita: {TEMPLATE_CSV}")
    print("Siguiente paso:  python -m harness.specialist_validation --calcular")
    return 0


if __name__ == "__main__":
    sys.exit(main())
