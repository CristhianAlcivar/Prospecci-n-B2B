"""Repositorio con puntuaciones por producto (SQLite) y runner por lotes."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, func, select

from app.config.settings import get_settings
from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter
from app.infrastructure.context.product_catalog import YamlProductCatalog
from app.infrastructure.database import models  # noqa: F401
from app.infrastructure.database.base import Base
from app.infrastructure.database.models import EcCompanyScoreModel
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository
from app.infrastructure.scoring.runner import score_catalog

CATALOG = YamlProductCatalog(get_settings().products_config_path).get()


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    sf = create_session_factory(engine)
    repo = SqlEcCompanyRepository(sf)
    repo.add_many(
        [
            EcCompany(ruc="0990000000001", name="CALL CENTER GYE", ciiu_code="N8220.01",
                      employees=500, revenue=8_000_000.0, phone="+59342000000",
                      last_balance_year=2025, fiscal_year=2025),
            EcCompany(ruc="1790000000001", name="BANCO ANDINO", ciiu_code="K6419.01",
                      employees=900, revenue=50_000_000.0, phone="+59322000000",
                      last_balance_year=2025, fiscal_year=2025),
            EcCompany(ruc="1390000000001", name="TALLER SIN DATOS", ciiu_code="C2511"),
            EcCompany(ruc="20123456789", name="EMPRESA PERU SAC", country="PE", currency="PEN",
                      ciiu_code="K6419", revenue=1_000_000.0),
        ]
    )
    return sf, repo


def _run(sf, **kw):
    return score_catalog(sf, CATALOG, reference_year=2026, **kw)


def test_runner_writes_all_products_and_is_idempotent(env):
    sf, _ = env
    stats = _run(sf, batch_size=2)  # varios lotes
    assert stats.companies == 4 and stats.scores_written == 4 * 8
    _run(sf)  # segunda vez: upsert, sin duplicar
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(EcCompanyScoreModel)) == 32


def test_runner_options_product_country_limit(env):
    sf, _ = env
    stats = _run(sf, product_keys=["agentes_ia"], country="EC", limit=2)
    assert stats.companies == 2 and stats.scores_written == 2
    with sf() as s:
        assert {r for r in s.scalars(select(EcCompanyScoreModel.product_key))} == {"agentes_ia"}
    with pytest.raises(ValueError):
        _run(sf, product_keys=["inexistente"])


def test_runner_recomputes_when_model_version_changes(env):
    sf, _ = env
    _run(sf)
    with sf() as s:
        s.query(EcCompanyScoreModel).update({"model_version": "viejo"})
        s.commit()
    skipped = _run(sf, skip_current=True)
    assert skipped.skipped_current == 0 and skipped.scores_written == 32  # versión distinta: recalcula
    again = _run(sf, skip_current=True)
    assert again.scores_written == 0 and again.skipped_current == 32
    with sf() as s:
        assert {v for v in s.scalars(select(EcCompanyScoreModel.model_version))} == {
            CATALOG.scoring.model_version
        }


def test_order_by_priority_nulls_last_and_filters(env):
    sf, repo = env
    _run(sf, product_keys=["genesys_cloud_cx"], country="EC")
    # La taller queda sin puntuar. Se borra a mano: con ``limit`` el runner
    # elige por id (aleatorio), así que no se puede fijar cuál queda fuera.
    with sf() as s:
        s.query(EcCompanyScoreModel).filter(EcCompanyScoreModel.ruc == "1390000000001").delete()
        s.commit()
    flt = EcCompanyFilter(countries=("EC",), product_key="genesys_cloud_cx", order_by="priority")
    rows = repo.list(flt)
    assert [c.name for c in rows][-1] == "TALLER SIN DATOS"  # nulos al final
    assert {c.name for c in rows[:2]} == {"CALL CENTER GYE", "BANCO ANDINO"}
    assert repo.count(flt) == 3  # LEFT JOIN: la empresa sin puntuar sigue contando
    assert repo.count(EcCompanyFilter(countries=("PE",))) == 1
    assert repo.count(EcCompanyFilter(countries=("EC", "PE"))) == 4


def test_min_tier_filters_on_the_active_product(env):
    sf, repo = env
    _run(sf)
    alta = repo.list(EcCompanyFilter(product_key="genesys_cloud_cx", min_tier="alta"))
    with sf() as s:
        expected = s.scalar(
            select(func.count()).select_from(EcCompanyScoreModel).where(
                EcCompanyScoreModel.product_key == "genesys_cloud_cx",
                EcCompanyScoreModel.tier == "alta",
            )
        )
    assert len(alta) == expected >= 1
    media = repo.count(EcCompanyFilter(product_key="genesys_cloud_cx", min_tier="media"))
    assert media >= len(alta)
    assert all(c.name != "TALLER SIN DATOS" for c in alta)


def test_insight_by_country_and_high_affinity(env):
    sf, repo = env
    _run(sf)
    ins = repo.insight(EcCompanyFilter(countries=("EC", "PE")))
    assert dict(ins.by_country) == {"EC": 3, "PE": 1}
    assert ins.total == 4
    gen_alta = repo.count(EcCompanyFilter(product_key="genesys_cloud_cx", min_tier="alta"))
    assert ins.high_affinity == gen_alta  # sin producto activo se usa Genesys
    ia = repo.insight(EcCompanyFilter(product_key="agentes_ia"))
    assert ia.high_affinity == repo.count(EcCompanyFilter(product_key="agentes_ia", min_tier="alta"))


def test_insight_high_affinity_is_zero_before_scoring(env):
    _, repo = env
    assert repo.insight(EcCompanyFilter()).high_affinity == 0


def test_scores_for_and_clear_removes_scores(env):
    sf, repo = env
    _run(sf)
    got = repo.scores_for([("EC", "1790000000001")])
    assert len(got[("EC", "1790000000001")]) == 8
    assert repo.get_by_ruc("20123456789", country="PE").currency == "PEN"
    assert repo.get_by_ruc("20123456789", country="EC") is None
    repo.clear()
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(EcCompanyScoreModel)) == 0


def test_stored_scores_match_live_engine(env):
    from app.domain.services.company_facts import facts_from_company
    from app.domain.services.product_scoring import score_product

    sf, repo = env
    _run(sf)
    c = repo.get_by_ruc("1790000000001")
    stored = {s.product_key: s for s in repo.scores_for([(c.country, c.ruc)])[(c.country, c.ruc)]}
    for key in CATALOG.products:
        live = score_product(facts_from_company(c), key, CATALOG, reference_year=2026)
        assert (stored[key].priority, stored[key].tier, stored[key].affinity) == (
            live.priority, live.tier, live.affinity,
        )
