"""clientes actuales: target_companies.client_since

Revision ID: f6a1c4d8e9b2
Revises: e5f9b3c7d2a8
Create Date: 2026-12-01 22:00:00

Aditiva e idempotente: si init_db ya la aplicó, no hace nada.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f6a1c4d8e9b2"
down_revision: Union[str, None] = "e5f9b3c7d2a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "target_companies" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("target_companies")}
    if "client_since" not in cols:
        op.add_column(
            "target_companies",
            sa.Column("client_since", sa.DateTime(timezone=True), nullable=True),
        )
    indexes = {i["name"] for i in inspector.get_indexes("target_companies")}
    if "ix_target_companies_client_since" not in indexes:
        op.create_index("ix_target_companies_client_since", "target_companies", ["client_since"])


def downgrade() -> None:
    op.drop_index("ix_target_companies_client_since", table_name="target_companies")
    op.drop_column("target_companies", "client_since")
