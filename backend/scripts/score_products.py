# Calcula (o recalcula) las puntuaciones por producto de TODO el catálogo
# ec_companies y las guarda en ec_company_scores, en lotes y con upsert:
# se puede repetir sin duplicar. Usa el mismo motor puro que la API
# (app/domain/services/product_scoring.py) y las reglas de app/config/products.yaml.
#
# Desde backend/:
#   python scripts/score_products.py                     # todos los productos y países
#   python scripts/score_products.py --product agentes_ia --country EC --limit 10000
#   python scripts/score_products.py --skip-current      # omite filas ya al día
#
# Si cambia scoring.model_version (o cualquier regla) basta volver a ejecutarlo
# sin --skip-current; con --skip-current solo se recalculan las filas con otra versión.
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.settings import get_settings  # noqa: E402
from app.infrastructure.context.product_catalog import YamlProductCatalog  # noqa: E402
from app.infrastructure.database.session import (  # noqa: E402
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.infrastructure.scoring.runner import (  # noqa: E402
    DEFAULT_BATCH,
    console_progress,
    score_catalog,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Puntuación por producto del catálogo")
    ap.add_argument("--product", action="append", help="clave de producto (repetible); por defecto todos")
    ap.add_argument("--country", help="EC o PE; por defecto todos")
    ap.add_argument("--limit", type=int, help="máximo de empresas a procesar")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH)
    ap.add_argument("--skip-current", action="store_true",
                    help="omitir puntuaciones ya calculadas con la versión vigente")
    args = ap.parse_args(argv)

    settings = get_settings()
    catalog = YamlProductCatalog(settings.products_config_path).get()
    engine = create_db_engine(settings)
    init_db(engine)
    sf = create_session_factory(engine)
    print(f"modelo {catalog.scoring.model_version}; productos: {args.product or 'todos'}", flush=True)
    stats = score_catalog(
        sf, catalog,
        product_keys=args.product, country=args.country, limit=args.limit,
        batch_size=args.batch_size, skip_current=args.skip_current,
        on_progress=console_progress,
    )
    print("LISTO:", stats.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
