from __future__ import annotations

from sqlalchemy.orm import Session

from ..database.models import EcCompanyScoreModel

_UPDATE_COLS = (
    "affinity", "economic_capacity", "contactability", "data_quality", "priority",
    "tier", "confidence", "model_version", "computed_at",
)


def upsert_scores(session: Session, rows: list[dict]) -> int:
    """INSERT … ON CONFLICT DO UPDATE sobre (country, ruc, product_key).

    Funciona en PostgreSQL y SQLite (ambos soportan ON CONFLICT). No hace
    commit: lo decide quien llama.
    """
    if not rows:
        return 0
    name = session.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    stmt = insert(EcCompanyScoreModel)
    stmt = stmt.on_conflict_do_update(
        index_elements=["country", "ruc", "product_key"],
        set_={c: getattr(stmt.excluded, c) for c in _UPDATE_COLS},
    )
    session.execute(stmt, rows)
    return len(rows)
