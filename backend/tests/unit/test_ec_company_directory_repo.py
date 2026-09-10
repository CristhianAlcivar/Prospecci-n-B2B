"""SuperCías directory columns on ``ec_companies``: filters, ordering and
the lightweight migration.

These run against the REAL SQL repository (throwaway in-memory DB) because
the behaviours under test are SQL-level: exact vs. substring matching for
SITUACIÓN LEGAL, the exclude_defunct default (NULL status must PASS — only
known-dead rows are dropped), dialable-E.164-only phone handling, ORDER BY
the precomputed ``genesys_score`` (the whole point of the column is ranking
BEFORE the LIMIT cut), and an idempotent ALTER TABLE migration for
pre-existing tables.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text

from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import (
    _migrate_ec_company_directory_columns,
    create_session_factory,
)
from app.infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository


@pytest.fixture()
def repo() -> SqlEcCompanyRepository:
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    return SqlEcCompanyRepository(create_session_factory(engine))


def _seed(repo: SqlEcCompanyRepository) -> None:
    repo.add_many(
        [
            EcCompany(
                ruc="1790000000001",
                name="ACTIVA CON TELEFONO SA",
                city="QUITO",
                phone="+593987654321",
                legal_status="ACTIVA",
                legal_rep_name="MARIA PEREZ",
                legal_rep_title="GERENTE GENERAL",
                legal_rep_is_company=False,
                canton="QUITO",
                address="AV. AMAZONAS N26-146 Y LA NIÑA",
                subscribed_capital=5_000.0,
                incorporation_date=date(1998, 3, 12),
                last_balance_year=2024,
                directory_updated_at=datetime(2026, 7, 16, tzinfo=timezone.utc),
                revenue=500_000.0,
                genesys_score=80,
            ),
            EcCompany(
                ruc="0990000000001",
                name="RICA PERO POCO FIT SA",
                city="GUAYAQUIL",
                phone="+593422222222",
                legal_status="ACTIVA",
                revenue=9_000_000.0,
                genesys_score=20,
            ),
            EcCompany(
                ruc="1390000000001",
                name="DISUELTA SIN FONO SA",
                city="PORTOVIEJO",
                phone=None,
                legal_status="DISOLUC. LIQUIDAC. OFICIO INSCRITA EN RM",
                genesys_score=None,  # not yet precomputed
            ),
            EcCompany(
                ruc="1190000000001",
                name="INACTIVA FONO VACIO SA",
                city="LOJA",
                phone="",  # the directory sometimes carries empty strings
                legal_status="INACTIVA",
                genesys_score=55,
            ),
        ]
    )


# --- new filters --------------------------------------------------------
def test_legal_status_exact_case_insensitive(repo):
    _seed(repo)
    rows = repo.list(EcCompanyFilter(legal_status="activa"))
    # Exact match: "activa" must NOT also catch "INACTIVA" (substring) nor
    # the dissolution status — only the two truly ACTIVA companies.
    assert {c.ruc for c in rows} == {"1790000000001", "0990000000001"}
    assert repo.count(EcCompanyFilter(legal_status="ACTIVA")) == 2
    assert repo.count(EcCompanyFilter(legal_status="inactiva")) == 1


def test_has_phone_treats_empty_string_as_missing(repo):
    _seed(repo)
    with_phone = repo.list(EcCompanyFilter(has_phone=True))
    assert {c.ruc for c in with_phone} == {"1790000000001", "0990000000001"}
    without = repo.list(EcCompanyFilter(has_phone=False))
    # Both the NULL and the empty-string phone count as "no phone".
    assert {c.ruc for c in without} == {"1390000000001", "1190000000001"}
    assert repo.count(EcCompanyFilter(has_phone=True)) == 2
    assert repo.count(EcCompanyFilter(has_phone=False)) == 2


def test_has_phone_requires_dialable_e164(repo):
    _seed(repo)
    # Legacy directory rows sometimes carry a raw 6-7 digit local number
    # without an area code ("452482" is shared by 163 companies): it cannot
    # be dialed, so the "con teléfono" filter must only promise E.164
    # numbers ("+593…").
    repo.add_many(
        [
            EcCompany(
                ruc="0790000000001",
                name="FONO CRUDO LEGACY SA",
                phone="452482",
                legal_status="ACTIVA",
            )
        ]
    )
    with_phone = {c.ruc for c in repo.list(EcCompanyFilter(has_phone=True))}
    assert with_phone == {"1790000000001", "0990000000001"}  # E.164 only
    # The complement counts the raw value as "no usable phone", together
    # with the NULL and the empty string.
    without = {c.ruc for c in repo.list(EcCompanyFilter(has_phone=False))}
    assert without == {"1390000000001", "1190000000001", "0790000000001"}
    assert repo.count(EcCompanyFilter(has_phone=True)) == 2
    assert repo.count(EcCompanyFilter(has_phone=False)) == 3


def test_exclude_defunct_keeps_unknown_status_and_activa(repo):
    _seed(repo)
    # Catalogue rows the directory join does not cover carry a NULL
    # legal_status: their situation is UNKNOWN, not dead. exclude_defunct
    # must keep them alongside the ACTIVA rows and drop only the KNOWN-dead
    # statuses — the old legal_status="ACTIVA" default (exact equality)
    # silently erased every NULL row from sector searches.
    repo.add_many(
        [
            EcCompany(
                ruc="0190000000001",
                name="CATALOGO SIN DIRECTORIO SA",
                legal_status=None,
            ),
            EcCompany(
                ruc="0290000000001",
                name="EN LIQUIDACION SA",
                legal_status="EN LIQUIDACION",
            ),
        ]
    )
    rows = repo.list(EcCompanyFilter(exclude_defunct=True))
    assert {c.ruc for c in rows} == {
        "1790000000001",  # ACTIVA
        "0990000000001",  # ACTIVA
        "0190000000001",  # unknown situation → must stay visible
    }
    assert repo.count(EcCompanyFilter(exclude_defunct=True)) == 3
    # The exact filter stays exact: legal_status="ACTIVA" must NOT also
    # return the NULL row, and a concrete dead status is still reachable.
    assert repo.count(EcCompanyFilter(legal_status="ACTIVA")) == 2
    assert repo.count(EcCompanyFilter(legal_status="en liquidacion")) == 1


def test_city_partial_case_insensitive(repo):
    _seed(repo)
    rows = repo.list(EcCompanyFilter(city="guaya"))
    assert [c.ruc for c in rows] == ["0990000000001"]
    assert repo.count(EcCompanyFilter(city="QUITO")) == 1
    assert repo.count(EcCompanyFilter(city="no-such-city")) == 0


def test_filters_combine(repo):
    _seed(repo)
    flt = EcCompanyFilter(legal_status="ACTIVA", has_phone=True, city="quito")
    assert [c.ruc for c in repo.list(flt)] == ["1790000000001"]
    assert repo.count(flt) == 1


# --- genesys_score ordering --------------------------------------------
def test_order_by_genesys_score_ranks_fit_over_revenue(repo):
    _seed(repo)
    # The motivating bug: ordering by revenue put the rich low-fit company
    # first and could push a high-fit one past the LIMIT cut entirely.
    rows = repo.list(EcCompanyFilter(order_by="genesys_score", descending=True))
    scores = [c.genesys_score for c in rows]
    assert scores[:3] == [80, 55, 20]  # fit first, regardless of revenue
    assert scores[-1] is None  # unscored rows sink to the bottom
    top = repo.list(EcCompanyFilter(order_by="genesys_score", limit=1))
    assert top[0].ruc == "1790000000001"  # high fit, modest revenue


def test_genesys_score_is_orderable_in_filter():
    # safe_order_by must accept the new key instead of silently falling
    # back to revenue (which would resurrect the old ranking bug).
    assert EcCompanyFilter(order_by="genesys_score").safe_order_by == "genesys_score"
    assert EcCompanyFilter(order_by="drop table").safe_order_by == "revenue"


# --- persistence round-trip --------------------------------------------
def test_directory_fields_roundtrip(repo):
    _seed(repo)
    c = repo.get_by_ruc("1790000000001")
    assert c is not None
    assert c.phone == "+593987654321"
    assert c.legal_status == "ACTIVA"
    assert c.legal_rep_name == "MARIA PEREZ"
    assert c.legal_rep_title == "GERENTE GENERAL"
    assert c.legal_rep_is_company is False
    assert c.city == "QUITO"
    assert c.canton == "QUITO"
    assert c.address == "AV. AMAZONAS N26-146 Y LA NIÑA"
    assert c.subscribed_capital == 5_000.0
    assert c.incorporation_date == date(1998, 3, 12)
    assert c.last_balance_year == 2024
    assert c.directory_updated_at is not None
    assert c.genesys_score == 80
    # Rows ingested before the directory join keep every new field as None.
    old = repo.get_by_ruc("1390000000001")
    assert old is not None and old.genesys_score is None and old.phone is None


# --- lightweight migration ---------------------------------------------
_OLD_SCHEMA = """
CREATE TABLE ec_companies (
    id VARCHAR(32) PRIMARY KEY,
    ruc VARCHAR(20),
    name VARCHAR(500),
    expediente VARCHAR(30),
    company_type VARCHAR(80),
    province VARCHAR(120),
    province_code VARCHAR(10),
    ciiu_code VARCHAR(20),
    ciiu_section VARCHAR(10),
    activity TEXT,
    fiscal_year INTEGER,
    revenue FLOAT,
    total_income FLOAT,
    assets FLOAT,
    equity FLOAT,
    net_profit FLOAT,
    employees INTEGER,
    updated_at TIMESTAMP
)
"""

_NEW_COLUMNS = {
    "phone",
    "legal_status",
    "legal_rep_name",
    "legal_rep_title",
    "legal_rep_is_company",
    "city",
    "canton",
    "address",
    "subscribed_capital",
    "incorporation_date",
    "last_balance_year",
    "directory_updated_at",
    "genesys_score",
}


def test_migration_upgrades_old_table_and_is_idempotent():
    # Simulate the persistent Postgres volume: the table pre-exists WITHOUT
    # the directory columns, so create_all() would never touch it.
    engine = create_engine("sqlite://", future=True)
    with engine.begin() as conn:
        conn.execute(text(_OLD_SCHEMA))

    _migrate_ec_company_directory_columns(engine)
    _migrate_ec_company_directory_columns(engine)  # second run must not fail

    cols = {c["name"] for c in inspect(engine).get_columns("ec_companies")}
    assert _NEW_COLUMNS <= cols
    index_names = {ix["name"] for ix in inspect(engine).get_indexes("ec_companies")}
    assert "ix_ec_companies_genesys_score" in index_names
    assert "ix_ec_companies_legal_status" in index_names


def test_migration_noop_on_fresh_schema():
    # On a fresh DB create_all builds the complete table; running the
    # migration afterwards (as init_db does on every startup) must be a
    # silent no-op, twice in a row.
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    _migrate_ec_company_directory_columns(engine)
    _migrate_ec_company_directory_columns(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("ec_companies")}
    assert _NEW_COLUMNS <= cols


# --- insight: agregados de TODO el conjunto filtrado ---------------------
def _seed_sector(repo: SqlEcCompanyRepository) -> None:
    """Un sector repartido en dos provincias, con y sin teléfono/balances."""
    repo.add_many(
        [
            EcCompany(
                ruc="0990000001001",
                name="CALL UNO SA",
                activity="CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES",
                province="GUAYAS",
                phone="+593999000001",
                revenue=2_000_000.0,
                employees=300,
                genesys_score=80,
            ),
            EcCompany(
                ruc="0990000002001",
                name="CALL DOS SA",
                activity="CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES",
                province="GUAYAS",
                phone="452482",  # legacy, no marcable
                revenue=1_000_000.0,
                employees=100,
                genesys_score=70,
            ),
            EcCompany(
                ruc="0990000003001",
                name="CALL TRES SA",
                activity="CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES",
                province="GUAYAS",
                phone=None,
                revenue=None,  # sin balances presentados
                employees=None,
                genesys_score=30,
            ),
            EcCompany(
                ruc="1790000004001",
                name="CALL CUATRO SA",
                activity="CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES",
                province="PICHINCHA",
                phone="+593999000004",
                revenue=500_000.0,
                employees=50,
                genesys_score=65,
            ),
            EcCompany(
                ruc="1790000005001",
                name="FERRETERIA AJENA SA",
                activity="VENTA AL POR MENOR DE ARTICULOS DE FERRETERIA",
                province="PICHINCHA",
                phone="+593999000005",
                revenue=9_000_000.0,
                employees=10,
                genesys_score=15,
            ),
        ]
    )


def test_insight_aggregates_all_matches_not_just_the_page(repo):
    _seed_sector(repo)
    # limit=2 pagina las FILAS; los agregados deben cubrir las 4 del sector.
    ins = repo.insight(EcCompanyFilter(q="llamadas", limit=2))

    assert ins.total == 4
    assert len(repo.list(EcCompanyFilter(q="llamadas", limit=2))) == 2
    # Solo E.164 cuenta como teléfono marcable (igual que has_phone=True).
    assert ins.with_phone == 2
    assert ins.with_financials == 3
    # genesys_score >= 65 (banda "alto"): 80, 70 y 65.
    assert ins.high_fit == 3
    assert ins.revenue_total == pytest.approx(3_500_000.0)
    assert ins.employees_total == 450
    assert ins.with_employees == 3
    assert ins.by_province == [("GUAYAS", 3), ("PICHINCHA", 1)]
    assert ins.by_activity[0][1] == 4  # la actividad CIIU del sector


def test_insight_respects_every_filter(repo):
    _seed_sector(repo)
    ins = repo.insight(EcCompanyFilter(q="llamadas", province="Pichincha"))

    assert ins.total == 1
    assert ins.by_province == [("PICHINCHA", 1)]
    assert ins.revenue_total == pytest.approx(500_000.0)


def test_insight_of_an_empty_set_is_all_zeros(repo):
    _seed_sector(repo)
    ins = repo.insight(EcCompanyFilter(q="astronautica"))

    assert ins.total == 0
    assert ins.with_phone == 0
    assert ins.revenue_total is None
    assert ins.by_province == []
