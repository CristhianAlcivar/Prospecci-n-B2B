"""forecast y metas: sales_projects.probability y tabla sales_targets

Revision ID: e5f9b3c7d2a8
Revises: d4e8a2b6c1f7
Create Date: 2026-12-01 20:00:00

Aditiva e idempotente: si init_db/create_all ya la aplicó, no hace nada.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5f9b3c7d2a8"
down_revision: Union[str, None] = "d4e8a2b6c1f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = inspector.get_table_names()
    if "sales_projects" in tables:
        cols = {c["name"] for c in inspector.get_columns("sales_projects")}
        if "probability" not in cols:
            op.add_column("sales_projects", sa.Column("probability", sa.Integer(), nullable=True))
    if "sales_targets" not in tables:
        op.create_table(
            "sales_targets",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("workspace_id", sa.String(32), nullable=False, index=True),
            sa.Column("owner", sa.String(200), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False, index=True),
            sa.Column("month", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
            sa.Column("updated_by", sa.String(200), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("workspace_id", "owner", "year", "month", name="uq_sales_target"),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = inspector.get_table_names()
    if "sales_targets" in tables:
        op.drop_table("sales_targets")
    if "sales_projects" in tables:
        cols = {c["name"] for c in inspector.get_columns("sales_projects")}
        if "probability" in cols:
            op.drop_column("sales_projects", "probability")
