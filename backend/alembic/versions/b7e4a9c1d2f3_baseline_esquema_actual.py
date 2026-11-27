"""baseline: esquema actual construido por create_all

Revision ID: b7e4a9c1d2f3
Revises: be63b12d8cb3
Create Date: 2026-11-27 10:00:00

El esquema real de producción NO sale de Alembic: se construye con
``Base.metadata.create_all`` + los ALTER TABLE idempotentes de
``infrastructure/database/session.py``. La revisión inicial
(be63b12d8cb3) solo conoce 13 tablas antiguas.

Esta revisión representa "el esquema actual":

* BD nueva (``alembic upgrade head`` desde cero): tras la revisión inicial,
  crea con ``create_all(checkfirst=True)`` las tablas que faltan.
* BD existente creada con create_all (sin tabla ``alembic_version``): NO se
  ejecuta; se marca con ``alembic stamp b7e4a9c1d2f3`` y luego se aplica
  ``alembic upgrade head`` (ver docs/descubrimiento/migracion-multipais.md).

Nunca borra nada (downgrade sin efecto).
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "b7e4a9c1d2f3"
down_revision: Union[str, None] = "be63b12d8cb3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    from app.infrastructure.database import models  # noqa: F401
    from app.infrastructure.database.base import Base

    # checkfirst (por defecto): solo crea lo que no existe, jamás altera.
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    # Deliberadamente vacío: el baseline no es destructivo.
    pass
