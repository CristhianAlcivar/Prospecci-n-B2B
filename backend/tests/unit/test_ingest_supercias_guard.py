"""Guard in scripts/ingest_supercias.py against wiping directory data.

The bi_* ingest is a full refresh (clear + reload). If the directory merge
(scripts/ingest_supercias_directorio.py) already enriched rows with phone,
legal representative, legal status, genesys_score…, re-running the refresh
would silently destroy those columns on every enriched row. The guard must
count rows with ``directory_updated_at IS NOT NULL`` and abort (SystemExit,
nothing deleted) unless the run is forced.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from app.domain.entities.ec_company import EcCompany
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository
from scripts.ingest_supercias import (
    count_directory_rows,
    guard_directory_wipe,
)

_UPDATED = datetime(2026, 7, 16, tzinfo=timezone.utc)


@pytest.fixture()
def repo_and_factory():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    sf = create_session_factory(engine)
    return SqlEcCompanyRepository(sf), sf


def _seed(repo: SqlEcCompanyRepository, *, enriched: int, plain: int) -> None:
    companies = []
    for i in range(enriched):
        companies.append(
            EcCompany(
                ruc=f"179000000{i:04d}1",
                name=f"ENRIQUECIDA {i} S.A.",
                phone="+5932276242" + str(i % 10),
                legal_status="ACTIVA",
                directory_updated_at=_UPDATED,
            )
        )
    for i in range(plain):
        companies.append(
            EcCompany(ruc=f"099000000{i:04d}1", name=f"SOLO BI {i} S.A.")
        )
    repo.add_many(companies)


def test_count_directory_rows_counts_only_enriched(repo_and_factory):
    repo, sf = repo_and_factory
    _seed(repo, enriched=3, plain=2)
    assert count_directory_rows(sf) == 3


def test_guard_passes_when_no_directory_data(repo_and_factory):
    repo, sf = repo_and_factory
    _seed(repo, enriched=0, plain=5)
    # Nothing to lose: no force needed, refresh may proceed.
    assert guard_directory_wipe(sf, force=False) == 0


def test_guard_aborts_without_force_and_deletes_nothing(repo_and_factory, capsys):
    repo, sf = repo_and_factory
    _seed(repo, enriched=4, plain=1)

    with pytest.raises(SystemExit) as excinfo:
        guard_directory_wipe(sf, force=False)

    assert excinfo.value.code == 2
    out = capsys.readouterr().out
    # The warning must state the real damage and how to override it.
    assert "4 filas" in out
    assert "--force" in out
    assert "ingest_supercias_directorio" in out
    # Aborting must not have touched the table.
    assert repo.stats()["total"] == 5
    assert count_directory_rows(sf) == 4


def test_guard_returns_at_risk_count_when_forced(repo_and_factory):
    repo, sf = repo_and_factory
    _seed(repo, enriched=2, plain=1)
    # Forced: returns how many rows will lose directory data (>0 triggers
    # the merge reminder at the end of the run) without raising.
    assert guard_directory_wipe(sf, force=True) == 2
    assert repo.stats()["total"] == 3
