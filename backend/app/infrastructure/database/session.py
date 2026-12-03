from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ...config.settings import Settings
from .base import Base


def _ensure_sqlite_dir(url: str) -> None:
    prefix = "sqlite:///"
    if url.startswith(prefix):
        raw = url[len(prefix):]
        if raw and raw != ":memory:":
            Path(raw).expanduser().parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(settings: Settings) -> Engine:
    url = settings.database_url
    connect_args: dict = {}
    if url.startswith("sqlite"):
        _ensure_sqlite_dir(url)
        connect_args = {"check_same_thread": False}

    engine = create_engine(
        url,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _enable_fk(dbapi_conn, _record):  # pragma: no cover - driver hook
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        future=True,
    )


def init_db(engine: Engine) -> None:
    """Create all tables, then apply lightweight idempotent migrations."""
    from . import models  # noqa: F401  (side-effect: register tables)

    Base.metadata.create_all(engine)
    _migrate_auth_columns(engine)
    _migrate_company_research_columns(engine)
    _migrate_company_profile_columns(engine)
    _migrate_account_brief_columns(engine)
    _migrate_company_people_columns(engine)
    _migrate_company_evidence_columns(engine)
    _migrate_company_contact_columns(engine)
    _migrate_company_sales_stage_columns(engine)
    _migrate_company_client_column(engine)
    _migrate_sales_project_probability(engine)
    _migrate_ec_company_directory_columns(engine)
    _migrate_ec_company_multicountry(engine)


def _migrate_auth_columns(engine: Engine) -> None:
    """Add auth columns to a pre-existing ``users`` table.

    ``create_all`` only creates missing tables; it never alters an existing
    one. On a persistent Postgres volume the ``users`` table predates auth,
    so we add the columns by hand. Idempotent and safe on Postgres + SQLite.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return  # fresh DB: create_all already built the full table
    existing = {col["name"] for col in inspector.get_columns("users")}
    true_literal = "true" if engine.dialect.name == "postgresql" else "1"
    statements: list[str] = []
    if "password_hash" not in existing:
        statements.append("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)")
    if "is_active" not in existing:
        statements.append(
            f"ALTER TABLE users ADD COLUMN is_active BOOLEAN DEFAULT {true_literal}"
        )
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_research_columns(engine: Engine) -> None:
    """Add the AI-research columns to a pre-existing ``target_companies``
    table (same rationale as the auth migration: ``create_all`` never
    alters tables that already live on the persistent Postgres volume)."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return  # fresh DB: create_all already built the full table
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    ts_type = (
        "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "TIMESTAMP"
    )
    wanted = {
        "research_summary": "TEXT",
        "fit_reason": "TEXT",
        "suggested_approach": "TEXT",
        "fit_score": "INTEGER",
        "researched_at": ts_type,
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_profile_columns(engine: Engine) -> None:
    """Add the firmographics/enrichment columns to a pre-existing
    ``target_companies`` table (the ``company_people`` table itself is new,
    so ``create_all`` handles it)."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return  # fresh DB: create_all already built the full table
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    json_type = "JSON" if is_pg else "TEXT"
    wanted = {
        "employee_count": "INTEGER",
        "annual_revenue": "VARCHAR(120)",
        "founded_year": "INTEGER",
        "firmographics": json_type,
        "enriched_at": ts_type,
        "enrichment_source": "VARCHAR(30)",
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_people_columns(engine: Engine) -> None:
    """Add the deeper-person columns to a pre-existing ``company_people``
    table (headline + a JSON details blob for job history, socials…)."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "company_people" not in inspector.get_table_names():
        return  # fresh DB: create_all already built the full table
    existing = {col["name"] for col in inspector.get_columns("company_people")}
    is_pg = engine.dialect.name == "postgresql"
    json_type = "JSON" if is_pg else "TEXT"
    wanted = {"headline": "VARCHAR(400)", "details": json_type}
    statements = [
        f"ALTER TABLE company_people ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_account_brief_columns(engine: Engine) -> None:
    """Add the consultative-brief columns to a pre-existing
    ``target_companies`` table (same rationale as the migrations above)."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    json_type = "JSON" if is_pg else "TEXT"
    wanted = {
        "pain_hypothesis": "TEXT",
        "value_hypothesis": "TEXT",
        "discovery_questions": json_type,
        "brief_generated_at": ts_type,
        "outreach": json_type,
        "outreach_generated_at": ts_type,
        "buy_signals": json_type,
        "signal_score": "INTEGER",
        "signals_summary": "TEXT",
        "signals_checked_at": ts_type,
        "last_band": "VARCHAR(4)",
        "prepared_at": ts_type,
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_contact_columns(engine: Engine) -> None:
    """Add the 'already contacted' columns to a pre-existing
    ``target_companies`` table (same rationale as the migrations above).

    The index mirrors SQLAlchemy's default name (``ix_<table>_<column>``) so a
    fresh ``create_all`` DB and a migrated one end up identical.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    wanted = {
        "contacted_at": ts_type,
        "contact_channel": "VARCHAR(30)",
        "contact_note": "TEXT",
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    statements.append(
        "CREATE INDEX IF NOT EXISTS ix_target_companies_contacted_at"
        " ON target_companies (contacted_at)"
    )
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_sales_stage_columns(engine: Engine) -> None:
    """Add the commercial-process columns to a pre-existing
    ``target_companies`` table (same rationale as the migrations above).

    Existing rows keep ``sales_stage = NULL`` on purpose: the stage is then
    derived on read (contacted → contacto, qualified → calificacion, else
    descubrimiento), so no backfill is needed. The new tables
    (``sales_activities``/``sales_tasks``/``sales_projects``) come from
    ``create_all``.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    wanted = {
        "sales_stage": "VARCHAR(30)",
        "stage_changed_at": ts_type,
        "lost_reason": "TEXT",
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    statements.append(
        "CREATE INDEX IF NOT EXISTS ix_target_companies_sales_stage"
        " ON target_companies (sales_stage)"
    )
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_client_column(engine: Engine) -> None:
    """Add ``target_companies.client_since`` (cliente actual) to a
    pre-existing table. NULL = prospect, so no backfill."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    ts_type = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "TIMESTAMP"
    with engine.begin() as conn:
        if "client_since" not in existing:
            conn.execute(text(f"ALTER TABLE target_companies ADD COLUMN client_since {ts_type}"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_target_companies_client_since"
                " ON target_companies (client_since)"
            )
        )


def _migrate_sales_project_probability(engine: Engine) -> None:
    """Add ``sales_projects.probability`` (manual win probability) to a
    pre-existing table. NULL = the status default, so no backfill. The
    ``sales_targets`` table comes from ``create_all``."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "sales_projects" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("sales_projects")}
    if "probability" in existing:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE sales_projects ADD COLUMN probability INTEGER"))


def _migrate_ec_company_directory_columns(engine: Engine) -> None:
    """Add the SuperCías-directory columns to a pre-existing ``ec_companies``
    table (phone, legal status, representative, address, genesys_score…).

    Same rationale as the migrations above: ``create_all`` never alters a
    table that already lives on the persistent Postgres volume. Indexes are
    created with ``IF NOT EXISTS`` (supported by Postgres and SQLite) so the
    whole function is idempotent and safe to run on every startup.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "ec_companies" not in inspector.get_table_names():
        return  # fresh DB: create_all already built the full table + indexes
    existing = {col["name"] for col in inspector.get_columns("ec_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    wanted = {
        "phone": "VARCHAR(40)",
        "legal_status": "VARCHAR(120)",
        "legal_rep_name": "VARCHAR(300)",
        "legal_rep_title": "VARCHAR(150)",
        "legal_rep_is_company": "BOOLEAN",
        "city": "VARCHAR(120)",
        "canton": "VARCHAR(120)",
        "address": "TEXT",
        "subscribed_capital": "FLOAT",
        "incorporation_date": "DATE",
        "last_balance_year": "INTEGER",
        "directory_updated_at": ts_type,
        "genesys_score": "INTEGER",
    }
    statements = [
        f"ALTER TABLE ec_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    # Index names follow SQLAlchemy's default (ix_<table>_<column>) so a
    # fresh create_all() DB and a migrated one end up identical. genesys_score
    # backs ORDER BY fit; legal_status backs the "only ACTIVA" filter.
    statements += [
        "CREATE INDEX IF NOT EXISTS ix_ec_companies_genesys_score"
        " ON ec_companies (genesys_score)",
        "CREATE INDEX IF NOT EXISTS ix_ec_companies_legal_status"
        " ON ec_companies (legal_status)",
    ]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_ec_company_multicountry(engine: Engine) -> None:
    """Esquema multipaís de ``ec_companies`` (aditivo y no destructivo).

    Añade country/currency/tax_status/website/data_sources y los índices
    (country; único country+ruc). El único actual sobre ``ruc`` se conserva.
    La tabla ``ec_company_scores`` la crea ``create_all``. Idempotente. La
    revisión Alembic ``c3a1f0d2e4b5`` hace lo mismo con el inspector.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "ec_companies" not in inspector.get_table_names():
        return  # BD nueva: create_all ya construyó todo
    existing = {col["name"] for col in inspector.get_columns("ec_companies")}
    json_type = "JSON" if engine.dialect.name == "postgresql" else "TEXT"
    wanted = {
        "country": "VARCHAR(2) NOT NULL DEFAULT 'EC'",
        "currency": "VARCHAR(3) DEFAULT 'USD'",
        "tax_status": "VARCHAR(80)",
        "website": "VARCHAR(300)",
        "data_sources": json_type,
    }
    statements = [
        f"ALTER TABLE ec_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    statements += [
        "CREATE INDEX IF NOT EXISTS ix_ec_companies_country ON ec_companies (country)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_ec_companies_country_ruc"
        " ON ec_companies (country, ruc)",
    ]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _migrate_company_evidence_columns(engine: Engine) -> None:
    """Add the scraping-evidence columns to a pre-existing
    ``target_companies`` table (same rationale as the migrations above)."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "target_companies" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("target_companies")}
    is_pg = engine.dialect.name == "postgresql"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "TIMESTAMP"
    json_type = "JSON" if is_pg else "TEXT"
    wanted = {
        "research_evidence": json_type,
        "evidence_collected_at": ts_type,
    }
    statements = [
        f"ALTER TABLE target_companies ADD COLUMN {name} {ddl}"
        for name, ddl in wanted.items()
        if name not in existing
    ]
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))
