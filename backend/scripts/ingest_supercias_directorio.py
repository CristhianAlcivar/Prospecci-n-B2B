# Merge SuperCías' directory XLSX (directorio_companias.xlsx) into the
# ec_companies catalogue: phone, legal status, legal representative, address
# and the precomputed genesys_score.
#
# Unlike scripts/ingest_supercias.py (a full refresh), this is a MERGE:
# the bi_* ingest already loaded ~337k companies and the directory covers
# ~224k of them, so wiping the table would destroy the financials of the
# ~113k companies the directory does not know about. Rows are matched by
# RUC first and by EXPEDIENTE as fallback (4,675 directory rows carry no
# RUC); directory rows absent from the catalogue are INSERTED. Re-running
# updates in place — no duplicates.
#
# Run inside the backend container (uses its DATABASE_URL -> Postgres):
#   docker cp C:/Users/Usuario/supercias_data/directorio_companias.xlsx \
#     prospeccin-b2b-backend-1:/tmp/directorio.xlsx
#   docker exec -e SUPERCIAS_DIRECTORIO=/tmp/directorio.xlsx \
#     prospeccin-b2b-backend-1 python scripts/ingest_supercias_directorio.py
# Or locally from backend/ against the published Postgres:
#   $env:DATABASE_URL="postgresql+psycopg://prospeccion:prospeccion@localhost:5544/prospeccion"
#   .venv\Scripts\python.exe scripts\ingest_supercias_directorio.py [path.xlsx]
#
# Env options:
#   SUPERCIAS_DIRECTORIO  path to the XLSX (or pass it as argv[1])
#   SUPERCIAS_LIMIT       process only N rows (quick smoke runs)
from __future__ import annotations

import logging
import os
import sys
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.clock import utcnow
from app.domain.entities.ec_company import EcCompany
from app.domain.services.genesys_fit import score_genesys_fit
from app.infrastructure.database.models import EcCompanyModel
from app.infrastructure.external.supercias_directorio import (
    DirectoryRow,
    ciiu_code,
    ciiu_description,
    iter_directory_rows,
    read_directory_metadata,
)
from app.infrastructure.repositories.mappers import ec_company_to_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ingest_supercias_directorio")

BATCH = 5000
DEFAULT_XLSX = "C:/Users/Usuario/supercias_data/directorio_companias.xlsx"


@dataclass
class MergeStats:
    """Real counters printed at the end — no extrapolation."""

    read: int = 0
    matched_ruc: int = 0
    matched_expediente: int = 0
    inserted: int = 0
    skipped_no_key: int = 0  # no RUC, no catalogue match by expediente
    with_phone: int = 0  # any phone value (E.164 or kept-raw)
    with_phone_e164: int = 0  # successfully normalised to +593…
    with_person_rep: int = 0  # representative present AND not a company
    legal_status: Counter = field(default_factory=Counter)

    def summary(self) -> str:
        top_status = ", ".join(
            f"{status or '(vacío)'}: {n}" for status, n in self.legal_status.most_common(8)
        )
        return (
            f"filas leídas: {self.read}\n"
            f"casadas por RUC: {self.matched_ruc}\n"
            f"casadas por expediente: {self.matched_expediente}\n"
            f"insertadas: {self.inserted}\n"
            f"omitidas sin clave (sin RUC ni match): {self.skipped_no_key}\n"
            f"con teléfono: {self.with_phone} (E.164: {self.with_phone_e164})\n"
            f"con representante-persona: {self.with_person_rep}\n"
            f"situación legal (top): {top_status}"
        )


def _apply_directory_fields(
    model: EcCompanyModel, row: DirectoryRow, updated_at: datetime | None
) -> None:
    """Copy directory columns onto the model and recompute genesys_score.

    Directory fields are overwritten unconditionally (the file is the
    authority for them and re-runs must converge), but bi_* fields (name,
    financials, CIIU) are only FILLED when missing — the bi ingest is the
    authority there and the directory's CIIU cells may even be prose.
    """
    model.phone = row.phone
    model.legal_status = row.legal_status
    model.legal_rep_name = row.legal_rep_name
    model.legal_rep_title = row.legal_rep_title
    model.legal_rep_is_company = row.legal_rep_is_company
    model.city = row.city
    model.canton = row.canton
    model.address = row.address
    model.subscribed_capital = row.subscribed_capital
    model.incorporation_date = row.incorporation_date
    model.last_balance_year = row.last_balance_year
    model.directory_updated_at = updated_at

    if row.expediente and not model.expediente:
        # Fills the join key for future merges of RUC-matched rows.
        model.expediente = row.expediente
    if not model.province and row.province:
        model.province = row.province
    if not model.company_type and row.company_type:
        model.company_type = row.company_type
    # CIIU cells only when code-shaped and the slot is empty; prose in
    # those cells instead feeds `activity` so the fit heuristic has text.
    code6 = ciiu_code(row.ciiu_n6)
    if code6 and len(code6) > 1 and not model.ciiu_code:
        model.ciiu_code = code6
    code1 = ciiu_code(row.ciiu_n1)
    if code1 and len(code1) == 1 and not model.ciiu_section:
        model.ciiu_section = code1
    if not model.activity:
        model.activity = ciiu_description(row.ciiu_n6) or ciiu_description(row.ciiu_n1)

    # Recompute AFTER the merge so the score sees the union of directory
    # data and any financials the bi ingest already stored on this row.
    # The CIIU code is an exact sector signal (N8220 = call centers) that
    # works even when the activity text lacks every keyword.
    model.genesys_score = score_genesys_fit(
        activity=model.activity,
        employees=model.employees,
        revenue=model.revenue,
        ciiu=model.ciiu_code,
    ).score
    model.updated_at = utcnow()


def _new_model(row: DirectoryRow) -> EcCompanyModel:
    # Through the entity + mapper (not a bare model) so id generation and
    # defaults stay in one place.
    return ec_company_to_model(
        EcCompany(
            ruc=row.ruc or "",
            name=row.name,
            expediente=row.expediente,
            company_type=row.company_type,
            province=row.province,
        )
    )


def _merge_batch(
    session: Session,
    batch: list[DirectoryRow],
    updated_at: datetime | None,
    stats: MergeStats,
) -> None:
    # Two bulk lookups per batch instead of one query per row: at 224k rows
    # the per-row round-trips would dominate the runtime.
    rucs = [r.ruc for r in batch if r.ruc]
    exps = [r.expediente for r in batch if r.expediente]
    by_ruc: dict[str, EcCompanyModel] = {}
    if rucs:
        for m in session.scalars(select(EcCompanyModel).where(EcCompanyModel.ruc.in_(rucs))):
            by_ruc[m.ruc] = m
    by_exp: dict[str, EcCompanyModel] = {}
    if exps:
        for m in session.scalars(
            select(EcCompanyModel).where(EcCompanyModel.expediente.in_(exps))
        ):
            if m.expediente:
                by_exp[m.expediente] = m

    for row in batch:
        model = by_ruc.get(row.ruc) if row.ruc else None
        if model is not None:
            stats.matched_ruc += 1
        else:
            model = by_exp.get(row.expediente) if row.expediente else None
            if model is not None:
                stats.matched_expediente += 1
        if model is None:
            if not row.ruc:
                # ruc is NOT NULL + unique; inventing a synthetic key would
                # poison future RUC lookups, so unmatched RUC-less rows are
                # counted and skipped instead.
                stats.skipped_no_key += 1
                continue
            model = _new_model(row)
            session.add(model)
            stats.inserted += 1
            # Register in the lookup maps so a duplicate key later in this
            # same batch UPDATES this pending row instead of violating the
            # unique index with a second INSERT.
            by_ruc[row.ruc] = model
            if row.expediente:
                by_exp.setdefault(row.expediente, model)

        _apply_directory_fields(model, row, updated_at)

        if row.phone:
            stats.with_phone += 1
            if row.phone.startswith("+"):
                stats.with_phone_e164 += 1
        if row.legal_rep_name and not row.legal_rep_is_company:
            stats.with_person_rep += 1
        stats.legal_status[row.legal_status or "(vacío)"] += 1

    session.commit()


def merge_directory_rows(
    session_factory: sessionmaker[Session],
    rows: Iterable[DirectoryRow],
    *,
    updated_at: datetime | None,
    batch_size: int = BATCH,
) -> MergeStats:
    """Merge directory rows into ec_companies in committed batches.

    Commit-per-batch keeps memory flat on 224k rows and means a crash
    mid-run loses at most one batch; re-running afterwards converges
    because every row is matched by key, never blindly inserted.
    """
    stats = MergeStats()
    batch: list[DirectoryRow] = []
    for row in rows:
        stats.read += 1
        batch.append(row)
        if len(batch) >= batch_size:
            with session_factory() as s:
                _merge_batch(s, batch, updated_at, stats)
            batch = []
            log.info(
                "  %d filas procesadas (RUC %d / exp %d / nuevas %d)…",
                stats.read,
                stats.matched_ruc,
                stats.matched_expediente,
                stats.inserted,
            )
    if batch:
        with session_factory() as s:
            _merge_batch(s, batch, updated_at, stats)
    return stats


def main() -> None:
    # Container import stays inside main() so tests can import the merge
    # logic without booting the whole app wiring (LLM, crawlers, …).
    from app.container import Container

    positional = [a for a in sys.argv[1:] if not a.startswith("--")]
    path = Path(
        positional[0] if positional else os.environ.get("SUPERCIAS_DIRECTORIO", DEFAULT_XLSX)
    )
    if not path.exists():
        raise SystemExit(f"no existe el XLSX del directorio: {path}")
    limit = int(os.environ.get("SUPERCIAS_LIMIT", "0")) or None
    started = time.time()

    meta = read_directory_metadata(path)
    log.info(
        "directorio %s — actualizado %s, %s filas declaradas (cabecera en fila %d)",
        path,
        meta.updated_at.date() if meta.updated_at else "¿?",
        meta.declared_rows if meta.declared_rows is not None else "¿?",
        meta.header_row,
    )

    c = Container()  # init_db ensures the table + directory columns exist
    stats = merge_directory_rows(
        c.session_factory,
        iter_directory_rows(path, limit=limit),
        updated_at=meta.updated_at,
    )

    log.info("LISTO en %.0fs\n%s", time.time() - started, stats.summary())
    print(stats.summary())
    print(c.ec_companies_repo.stats())
    # Opcional (--score o SCORE_AFTER_INGEST=1): sin él, el comportamiento no cambia.
    if "--score" in sys.argv[1:] or os.environ.get(
        "SCORE_AFTER_INGEST", ""
    ).strip().lower() in ("1", "true", "yes"):
        from app.infrastructure.scoring.runner import score_after_ingest

        log.info("calculando puntuaciones por producto…")
        print(score_after_ingest(c.session_factory).summary())


if __name__ == "__main__":
    main()
