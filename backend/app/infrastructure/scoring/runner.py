"""Cálculo por lotes de las puntuaciones de todo el catálogo (idempotente).

Reutiliza el motor puro (``domain.services.product_scoring``): este módulo
solo lee empresas por lotes, puntúa y hace upsert en ``ec_company_scores``.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.clock import utcnow
from ...domain.services.company_facts import facts_from_company
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_scoring import score_product
from ..database.models import EcCompanyModel, EcCompanyScoreModel
from ..repositories.ec_company_score_repo import upsert_scores
from ..repositories.mappers import ec_company_to_entity

DEFAULT_BATCH = 5000


@dataclass
class ScoreRunStats:
    companies: int = 0
    scores_written: int = 0
    skipped_current: int = 0
    seconds: float = 0.0
    products: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"{self.companies} empresas, {self.scores_written} puntuaciones escritas, "
            f"{self.skipped_current} omitidas (vigentes), {self.seconds:.0f}s"
        )


def _naive(dt):
    return dt.replace(tzinfo=None) if dt is not None and dt.tzinfo else dt


def score_catalog(
    session_factory: sessionmaker[Session],
    catalog: ProductCatalog,
    *,
    product_keys: list[str] | None = None,
    country: str | None = None,
    limit: int | None = None,
    batch_size: int = DEFAULT_BATCH,
    skip_current: bool = False,
    reference_year: int | None = None,
    on_progress: Callable[[ScoreRunStats], None] | None = None,
) -> ScoreRunStats:
    """Puntúa el catálogo. Siempre upsert, así que repetirlo no duplica.

    Por defecto recalcula todo (un cambio de ``model_version`` o de reglas
    queda aplicado). ``skip_current=True`` omite las filas ya calculadas con la
    versión vigente del modelo y posteriores a la última actualización de la
    empresa.
    """
    keys = product_keys or list(catalog.products)
    unknown = [k for k in keys if k not in catalog.products]
    if unknown:
        raise ValueError(f"Producto(s) desconocido(s): {unknown}")
    year = reference_year or utcnow().year
    stats = ScoreRunStats(products=list(keys))
    started = time.time()
    last_id = ""
    while True:
        with session_factory() as s:
            stmt = select(EcCompanyModel).where(EcCompanyModel.id > last_id)
            if country:
                stmt = stmt.where(EcCompanyModel.country == country.upper())
            size = batch_size
            if limit is not None:
                size = min(size, limit - stats.companies)
                if size <= 0:
                    break
            rows = s.scalars(stmt.order_by(EcCompanyModel.id).limit(size)).all()
            if not rows:
                break
            last_id = rows[-1].id
            companies = [ec_company_to_entity(r) for r in rows]
            current: set[tuple[str, str, str]] = set()
            if skip_current:
                current = _current_scores(s, companies, keys, catalog)
            now = utcnow()
            out: list[dict] = []
            for c in companies:
                facts = facts_from_company(c)
                for k in keys:
                    if (c.country, c.ruc, k) in current:
                        stats.skipped_current += 1
                        continue
                    sc = score_product(facts, k, catalog, reference_year=year)
                    out.append(
                        dict(
                            country=c.country, ruc=c.ruc, product_key=k,
                            affinity=sc.affinity, economic_capacity=sc.economic_capacity,
                            contactability=sc.contactability, data_quality=sc.data_quality,
                            priority=sc.priority, tier=sc.tier, confidence=sc.confidence,
                            model_version=sc.model_version, computed_at=now,
                        )
                    )
            upsert_scores(s, out)
            s.commit()
        stats.companies += len(companies)
        stats.scores_written += len(out)
        stats.seconds = time.time() - started
        if on_progress:
            on_progress(stats)
    stats.seconds = time.time() - started
    return stats


def _current_scores(s: Session, companies, keys, catalog) -> set[tuple[str, str, str]]:
    rucs = [c.ruc for c in companies]
    updated = {(c.country, c.ruc): _naive(c.updated_at) for c in companies}
    rows = s.execute(
        select(
            EcCompanyScoreModel.country, EcCompanyScoreModel.ruc, EcCompanyScoreModel.product_key,
            EcCompanyScoreModel.model_version, EcCompanyScoreModel.computed_at,
        ).where(EcCompanyScoreModel.ruc.in_(rucs), EcCompanyScoreModel.product_key.in_(keys))
    ).all()
    ok: set[tuple[str, str, str]] = set()
    for country, ruc, key, version, computed in rows:
        if version != catalog.scoring_for(key).model_version:
            continue
        upd = updated.get((country, ruc))
        if upd is not None and _naive(computed) is not None and _naive(computed) < upd:
            continue
        ok.add((country, ruc, key))
    return ok


def console_progress(stats: ScoreRunStats) -> None:
    print(
        f"  {stats.companies} empresas, {stats.scores_written} puntuaciones "
        f"({stats.seconds:.0f}s)",
        flush=True,
    )


def score_after_ingest(session_factory, settings=None, *, country: str | None = None) -> ScoreRunStats:
    """Gancho para los scripts de ingesta (flag ``--score``): recalcula todo
    el catálogo con la versión vigente del modelo."""
    from ...config.settings import get_settings
    from ..context.product_catalog import YamlProductCatalog

    settings = settings or get_settings()
    catalog = YamlProductCatalog(settings.products_config_path).get()
    return score_catalog(
        session_factory, catalog, country=country, on_progress=console_progress
    )
