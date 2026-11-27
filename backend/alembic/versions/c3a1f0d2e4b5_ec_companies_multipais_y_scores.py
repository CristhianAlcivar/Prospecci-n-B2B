"""ec_companies multipaís + tabla ec_company_scores

Revision ID: c3a1f0d2e4b5
Revises: b7e4a9c1d2f3
Create Date: 2026-11-27 10:05:00

Aditiva y no destructiva. Idempotente: comprueba con el inspector qué existe,
así que funciona igual sobre una BD creada con create_all (que ya pudo
recibir estos cambios por el helper de session.py) y sobre una BD nueva.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3a1f0d2e4b5"
down_revision: Union[str, None] = "b7e4a9c1d2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_COLUMNS = (
    ("country", lambda: sa.Column("country", sa.String(2), nullable=False, server_default="EC")),
    ("currency", lambda: sa.Column("currency", sa.String(3), nullable=True, server_default="USD")),
    ("tax_status", lambda: sa.Column("tax_status", sa.String(80), nullable=True)),
    ("website", lambda: sa.Column("website", sa.String(300), nullable=True)),
    ("data_sources", lambda: sa.Column("data_sources", sa.JSON(), nullable=True)),
)


def _index_names(insp: sa.Inspector, table: str) -> set[str]:
    return {i["name"] for i in insp.get_indexes(table)}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "ec_companies" in tables:
        existing = {c["name"] for c in insp.get_columns("ec_companies")}
        for name, make in _NEW_COLUMNS:
            if name not in existing:
                op.add_column("ec_companies", make())
        idx = _index_names(insp, "ec_companies")
        if "ix_ec_companies_country" not in idx:
            op.create_index("ix_ec_companies_country", "ec_companies", ["country"])
        if "uq_ec_companies_country_ruc" not in idx:
            op.create_index(
                "uq_ec_companies_country_ruc", "ec_companies", ["country", "ruc"], unique=True
            )

    if "ec_company_scores" not in tables:
        op.create_table(
            "ec_company_scores",
            sa.Column("country", sa.String(2), primary_key=True),
            sa.Column("ruc", sa.String(20), primary_key=True),
            sa.Column("product_key", sa.String(40), primary_key=True),
            sa.Column("affinity", sa.Integer(), nullable=False),
            sa.Column("economic_capacity", sa.Integer(), nullable=True),
            sa.Column("contactability", sa.Integer(), nullable=False),
            sa.Column("data_quality", sa.Integer(), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False),
            sa.Column("tier", sa.String(5), nullable=False),
            sa.Column("confidence", sa.String(5), nullable=False),
            sa.Column("model_version", sa.String(60), nullable=False),
            sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        )
    idx = _index_names(sa.inspect(bind), "ec_company_scores")
    if "ix_ec_company_scores_product_priority" not in idx:
        op.create_index(
            "ix_ec_company_scores_product_priority", "ec_company_scores", ["product_key", "priority"]
        )
    if "ix_ec_company_scores_product_tier" not in idx:
        op.create_index(
            "ix_ec_company_scores_product_tier", "ec_company_scores", ["product_key", "tier"]
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "ec_company_scores" in tables:
        op.drop_table("ec_company_scores")
    if "ec_companies" in tables:
        idx = _index_names(insp, "ec_companies")
        existing = {c["name"] for c in insp.get_columns("ec_companies")}
        with op.batch_alter_table("ec_companies") as batch:
            for name in ("uq_ec_companies_country_ruc", "ix_ec_companies_country"):
                if name in idx:
                    batch.drop_index(name)
            for name, _ in _NEW_COLUMNS:
                if name in existing:
                    batch.drop_column(name)
