from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.interest_filter import InterestFilter
from ...domain.repositories.interest_filter_repository import InterestFilterRepository
from ..database.models import InterestFilterModel
from .mappers import interest_filter_to_entity, interest_filter_to_model


class SqlInterestFilterRepository(InterestFilterRepository):
    """One InterestFilter row per workspace (upsert keyed by workspace_id)."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get_for_workspace(self, workspace_id: str) -> InterestFilter | None:
        with self._sf() as s:
            row = self._row_for(s, workspace_id)
            return interest_filter_to_entity(row) if row else None

    def upsert(self, flt: InterestFilter) -> InterestFilter:
        with self._sf() as s:
            row = self._row_for(s, flt.workspace_id)
            fresh = interest_filter_to_model(flt)
            if row is None:
                s.add(fresh)
            else:
                row.name = fresh.name
                row.titles = fresh.titles
                row.seniorities = fresh.seniorities
                row.industries = fresh.industries
                row.org_locations = fresh.org_locations
                row.employee_ranges = fresh.employee_ranges
                row.keywords = fresh.keywords
                row.enabled = fresh.enabled
                row.updated_at = fresh.updated_at
                flt.id = row.id
            s.commit()
        return flt

    def list_enabled(self) -> list[InterestFilter]:
        with self._sf() as s:
            stmt = select(InterestFilterModel).where(InterestFilterModel.enabled.is_(True))
            return [interest_filter_to_entity(r) for r in s.scalars(stmt).all()]

    @staticmethod
    def _row_for(s: Session, workspace_id: str) -> InterestFilterModel | None:
        stmt = (
            select(InterestFilterModel)
            .where(InterestFilterModel.workspace_id == workspace_id)
            .order_by(InterestFilterModel.created_at.asc())
        )
        return s.scalars(stmt).first()
