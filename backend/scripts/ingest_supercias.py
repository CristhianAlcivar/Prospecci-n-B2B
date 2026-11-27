# Ingesta del catálogo oficial de empresas de Ecuador (SuperCías datos
# abiertos, SIN captcha) hacia la tabla ec_companies. Es un refresh completo
# e idempotente: borra el catálogo y lo vuelve a cargar.
#
# Descarga bi_compania.csv (~52 MB), bi_ciiu.csv y bi_ranking.csv (~372 MB),
# se queda con el último año fiscal por empresa (ventas, utilidad, empleados)
# y une la descripción CIIU (industria).
#
# GUARDIA ANTI-DESTRUCCIÓN: si la tabla ya tiene filas con datos del
# directorio (teléfono, representante, situación legal, genesys_score…
# cargados por scripts/ingest_supercias_directorio.py), este refresh las
# BORRARÍA en silencio. Por eso el script ABORTA antes de tocar nada salvo
# que se pase --force (o SUPERCIAS_FORCE=1); tras una corrida forzada hay
# que re-correr el merge del directorio (el script lo recuerda al final).
#
# Ejecutar DENTRO del contenedor backend (usa su DATABASE_URL → Postgres):
#   Get-Content backend\scripts\ingest_supercias.py -Raw |
#     docker exec -i prospeccin-b2b-backend-1 python -
# O localmente desde backend/ apuntando al Postgres publicado:
#   $env:DATABASE_URL="postgresql+psycopg://prospeccion:prospeccion@localhost:5544/prospeccion"
#   .venv\Scripts\python.exe scripts\ingest_supercias.py
#
# Opciones:
#   --force           confirma el refresh aunque haya datos del directorio
#   SUPERCIAS_FORCE   =1 equivale a --force (útil vía docker exec -e)
#   SUPERCIAS_DIR     carpeta con los CSV ya descargados (omite la descarga)
#   SUPERCIAS_LIMIT   cargar solo N empresas (para pruebas rápidas)
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.database.models import EcCompanyModel
from app.infrastructure.external.supercias_ingest import (
    FILES,
    SUPERCIAS_BASE,
    iter_companies,
    load_ciiu,
    load_financials,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ingest_supercias")

BATCH = 5000
FORCE_FLAG = "--force"
FORCE_ENV = "SUPERCIAS_FORCE"

# Último mensaje de una corrida forzada: el refresh acaba de vaciar las
# columnas del directorio y sin este merge nadie se enteraría.
DIRECTORY_MERGE_REMINDER = """\
================================================================================
RECORDATORIO: este refresh borró las columnas del directorio (teléfono,
representante legal, situación legal, dirección, genesys_score…).
Re-corre AHORA el merge del directorio para restaurarlas:

  docker cp C:/Users/Usuario/supercias_data/directorio_companias.xlsx \\
    prospeccin-b2b-backend-1:/tmp/directorio.xlsx
  docker exec -e SUPERCIAS_DIRECTORIO=/tmp/directorio.xlsx \\
    prospeccin-b2b-backend-1 python scripts/ingest_supercias_directorio.py

o localmente desde backend/:

  $env:DATABASE_URL="postgresql+psycopg://prospeccion:prospeccion@localhost:5544/prospeccion"
  .venv\\Scripts\\python.exe scripts\\ingest_supercias_directorio.py
================================================================================"""


def count_directory_rows(session_factory: sessionmaker[Session]) -> int:
    """Filas que cargan datos del directorio (merge de ingest_supercias_directorio)."""
    with session_factory() as s:
        return int(
            s.scalar(
                select(func.count())
                .select_from(EcCompanyModel)
                .where(EcCompanyModel.directory_updated_at.isnot(None))
            )
            or 0
        )


def _wipe_warning(at_risk: int) -> str:
    return f"""\
================================================================================
  ¡ALTO! REFRESH DESTRUCTIVO BLOQUEADO — NO SE BORRÓ NADA
================================================================================
  ec_companies tiene {at_risk} filas con datos del directorio (teléfono,
  representante legal, situación legal, dirección, genesys_score…)
  cargados por scripts/ingest_supercias_directorio.py.

  Este script es un FULL REFRESH: borra TODA la tabla y la recarga solo con
  las columnas bi_* (nombre, financieros, CIIU). Esas {at_risk} filas
  perderían sus columnas del directorio EN SILENCIO.

  Si de verdad quieres continuar:
    1) re-ejecuta con --force (o con SUPERCIAS_FORCE=1), y
    2) al terminar, re-corre scripts/ingest_supercias_directorio.py para
       restaurar el directorio (comando completo en la cabecera de ese
       script; este script también lo recuerda al final).
================================================================================"""


def guard_directory_wipe(session_factory: sessionmaker[Session], *, force: bool) -> int:
    """Aborta ANTES de borrar si el refresh destruiría datos del directorio.

    Devuelve cuántas filas con datos del directorio hay (0 = nada que
    perder). Lanza SystemExit(2) si hay filas en riesgo y no se forzó.
    """
    at_risk = count_directory_rows(session_factory)
    if at_risk == 0:
        return 0
    if force:
        log.warning(
            "--force: el refresh destruirá los datos del directorio de %d filas; "
            "habrá que re-correr scripts/ingest_supercias_directorio.py",
            at_risk,
        )
        return at_risk
    print(_wipe_warning(at_risk))
    raise SystemExit(2)


def _download(name: str, dest: Path) -> Path:
    url = f"{SUPERCIAS_BASE}/{name}"
    log.info("descargando %s …", url)
    with httpx.stream("GET", url, timeout=180.0, follow_redirects=True) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    log.info("  %s → %.1f MB", name, dest.stat().st_size / 1e6)
    return dest


def _resolve_files(workdir: Path) -> dict[str, Path]:
    src = os.environ.get("SUPERCIAS_DIR")
    if src:
        base = Path(src)
        log.info("usando CSV locales de %s", base)
        return {k: base / v for k, v in FILES.items()}
    return {k: _download(v, workdir / v) for k, v in FILES.items()}


def _score_requested() -> bool:
    return "--score" in sys.argv[1:] or os.environ.get(
        "SCORE_AFTER_INGEST", ""
    ).strip().lower() in ("1", "true", "yes")


def main() -> None:
    # Container se importa dentro de main() para que los tests puedan
    # importar la guardia sin arrancar todo el wiring de la app.
    from app.container import Container

    force = FORCE_FLAG in sys.argv[1:] or os.environ.get(FORCE_ENV, "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    limit = int(os.environ.get("SUPERCIAS_LIMIT", "0")) or None
    started = time.time()

    c = Container()  # init_db crea la tabla ec_companies si falta
    # La guardia corre ANTES de descargar ~430 MB y ANTES de clear():
    # si va a destruir datos del directorio y no hay --force, aborta aquí.
    at_risk = guard_directory_wipe(c.session_factory, force=force)

    with tempfile.TemporaryDirectory(prefix="supercias_") as tmp:
        files = _resolve_files(Path(tmp))

        log.info("leyendo CIIU (industrias)…")
        ciiu = load_ciiu(files["ciiu"])
        log.info("  %d códigos CIIU", len(ciiu))

        log.info("leyendo financieros (último año por empresa)…")
        financials = load_financials(files["ranking"])
        log.info("  %d empresas con financieros", len(financials))

        removed = c.ec_companies_repo.clear()
        log.info("catálogo anterior borrado (%d filas)", removed)

        batch, total, with_fin = [], 0, 0
        for company in iter_companies(files["compania"], financials, ciiu, limit=limit):
            batch.append(company)
            if company.has_financials:
                with_fin += 1
            if len(batch) >= BATCH:
                c.ec_companies_repo.add_many(batch)
                total += len(batch)
                batch = []
                log.info("  cargadas %d empresas…", total)
        if batch:
            c.ec_companies_repo.add_many(batch)
            total += len(batch)

    log.info(
        "LISTO: %d empresas (%d con financieros) en %.0fs",
        total,
        with_fin,
        time.time() - started,
    )
    print(c.ec_companies_repo.stats())
    # Opcional (--score o SCORE_AFTER_INGEST=1): sin él, el comportamiento no cambia.
    if _score_requested():
        from app.infrastructure.scoring.runner import score_after_ingest

        log.info("calculando puntuaciones por producto…")
        print(score_after_ingest(c.session_factory).summary())
    if at_risk:
        print(DIRECTORY_MERGE_REMINDER)


if __name__ == "__main__":
    main()
