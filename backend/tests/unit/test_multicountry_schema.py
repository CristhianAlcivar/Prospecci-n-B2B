"""Esquema multipaís: helper idempotente de session.py y migración Alembic
(sobre BD nueva y sobre BD existente creada con create_all)."""
from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.infrastructure.database import models  # noqa: F401
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import (
    _migrate_ec_company_multicountry,
    init_db,
)

BACKEND = Path(__file__).resolve().parents[2]
NEW_COLS = {"country", "currency", "tax_status", "website", "data_sources"}

OLD_EC_COMPANIES = """
CREATE TABLE ec_companies (
    id VARCHAR(32) PRIMARY KEY, ruc VARCHAR(20) NOT NULL, name VARCHAR(500) NOT NULL,
    expediente VARCHAR(30), company_type VARCHAR(80), province VARCHAR(120),
    province_code VARCHAR(10), ciiu_code VARCHAR(20), ciiu_section VARCHAR(10),
    activity TEXT, fiscal_year INTEGER, revenue FLOAT, total_income FLOAT, assets FLOAT,
    equity FLOAT, net_profit FLOAT, employees INTEGER, phone VARCHAR(40),
    legal_status VARCHAR(120), legal_rep_name VARCHAR(300), legal_rep_title VARCHAR(150),
    legal_rep_is_company BOOLEAN, city VARCHAR(120), canton VARCHAR(120), address TEXT,
    subscribed_capital FLOAT, incorporation_date DATE, last_balance_year INTEGER,
    directory_updated_at TIMESTAMP, genesys_score INTEGER, updated_at TIMESTAMP NOT NULL
)
"""


def _cols(engine, table="ec_companies") -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


def _index_names(engine, table) -> set[str]:
    return {i["name"] for i in inspect(engine).get_indexes(table)}


def _alembic(conn) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["connection"] = conn
    # env.py llamaría a fileConfig(), que desactiva los loggers existentes y
    # rompe pruebas posteriores que usan caplog.
    cfg.config_file_name = None
    return cfg


def _old_style_db(tmp_path):
    """BD como la de producción: create_all de ANTES + una fila existente."""
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}", future=True)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE ec_company_scores"))
        conn.execute(text("DROP TABLE ec_companies"))
        conn.execute(text(OLD_EC_COMPANIES))
        conn.execute(
            text(
                "INSERT INTO ec_companies (id, ruc, name, updated_at)"
                " VALUES ('a', '1790012345001', 'VIEJA SA', '2026-01-01')"
            )
        )
    assert not (NEW_COLS & _cols(engine))
    return engine


def _assert_multicountry(engine):
    assert NEW_COLS <= _cols(engine)
    idx = _index_names(engine, "ec_companies")
    assert {"ix_ec_companies_country", "uq_ec_companies_country_ruc"} <= idx
    assert "ec_company_scores" in inspect(engine).get_table_names()
    sidx = _index_names(engine, "ec_company_scores")
    assert {"ix_ec_company_scores_product_priority", "ix_ec_company_scores_product_tier"} <= sidx


def test_init_db_helper_upgrades_old_table_and_is_idempotent(tmp_path):
    engine = _old_style_db(tmp_path)
    init_db(engine)
    init_db(engine)  # segunda vez: sin error
    _assert_multicountry(engine)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT country, currency, ruc FROM ec_companies")).one()
    assert tuple(row) == ("EC", "USD", "1790012345001")  # fila previa intacta y con país


def test_helper_is_noop_on_fresh_db():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    _migrate_ec_company_multicountry(engine)
    _assert_multicountry(engine)
    # el único actual sobre ruc se conserva junto al nuevo (country, ruc)
    uniques = [i for i in inspect(engine).get_indexes("ec_companies") if i["unique"]]
    assert any(i["column_names"] == ["ruc"] for i in uniques)


def test_country_ruc_unique_index_enforced():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    ins = text(
        "INSERT INTO ec_companies (id, ruc, country, name, updated_at)"
        " VALUES (:i, :r, :c, 'X', '2026-01-01')"
    )
    with engine.begin() as conn:
        conn.execute(ins, {"i": "1", "r": "20123456789", "c": "PE"})
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(ins, {"i": "2", "r": "20123456789", "c": "PE"})


def test_alembic_fresh_db_upgrade_head(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}", future=True)
    with engine.begin() as conn:
        command.upgrade(_alembic(conn), "head")
    _assert_multicountry(engine)
    assert "alembic_version" in inspect(engine).get_table_names()


def test_alembic_stamp_then_upgrade_on_existing_db(tmp_path):
    engine = _old_style_db(tmp_path)
    with engine.begin() as conn:
        cfg = _alembic(conn)
        command.stamp(cfg, "b7e4a9c1d2f3")
        command.upgrade(cfg, "head")
    _assert_multicountry(engine)
    with engine.begin() as conn:  # re-ejecutar es inocuo
        command.upgrade(_alembic(conn), "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT country FROM ec_companies")).scalar() == "EC"


def test_alembic_upgrade_is_noop_when_helper_already_ran(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'both.db'}", future=True)
    init_db(engine)
    with engine.begin() as conn:
        cfg = _alembic(conn)
        command.stamp(cfg, "b7e4a9c1d2f3")
        command.upgrade(cfg, "head")
    _assert_multicountry(engine)
