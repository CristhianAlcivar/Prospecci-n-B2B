from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.engagement import Engagement
from ...domain.repositories.engagement_repository import EngagementRepository
from ..database.models import EngagementModel
from .mappers import engagement_to_entity, engagement_to_model


class SqlEngagementRepository(EngagementRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add_many(self, engagements: list[Engagement]) -> list[Engagement]:
        if not engagements:
            return engagements
        with self._sf() as s:
            s.add_all([engagement_to_model(e) for e in engagements])
            s.commit()
        return engagements

    def list_by_post(self, post_id: str) -> list[Engagement]:
        with self._sf() as s:
            stmt = select(EngagementModel).where(EngagementModel.post_id == post_id)
            return [engagement_to_entity(r) for r in s.scalars(stmt).all()]
