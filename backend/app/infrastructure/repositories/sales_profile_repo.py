from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.sales_profile import SalesProfile
from ...domain.repositories.sales_profile_repository import SalesProfileRepository
from ..database.models import SalesProfileModel
from .mappers import profile_to_entity, profile_to_model


class SqlSalesProfileRepository(SalesProfileRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, profile: SalesProfile) -> SalesProfile:
        with self._sf() as s:
            s.add(profile_to_model(profile))
            s.commit()
        return profile

    def get(self, profile_id: str) -> SalesProfile | None:
        with self._sf() as s:
            row = s.get(SalesProfileModel, profile_id)
            return profile_to_entity(row) if row else None

    def get_by_url(self, workspace_id: str, normalized_url: str) -> SalesProfile | None:
        with self._sf() as s:
            stmt = select(SalesProfileModel).where(
                SalesProfileModel.workspace_id == workspace_id,
                SalesProfileModel.profile_url == normalized_url,
            )
            row = s.scalars(stmt).first()
            return profile_to_entity(row) if row else None

    def list(self, workspace_id: str, active_only: bool = False) -> list[SalesProfile]:
        with self._sf() as s:
            stmt = select(SalesProfileModel).where(SalesProfileModel.workspace_id == workspace_id)
            if active_only:
                stmt = stmt.where(SalesProfileModel.active.is_(True))
            stmt = stmt.order_by(SalesProfileModel.created_at.desc())
            return [profile_to_entity(r) for r in s.scalars(stmt).all()]

    def update(self, profile: SalesProfile) -> SalesProfile:
        with self._sf() as s:
            row = s.get(SalesProfileModel, profile.id)
            if row is None:
                s.add(profile_to_model(profile))
            else:
                row.name = profile.name
                row.topic = profile.topic
                row.active = profile.active
                row.notes = profile.notes
                row.updated_at = profile.updated_at
                row.last_run_at = profile.last_run_at
            s.commit()
        return profile
