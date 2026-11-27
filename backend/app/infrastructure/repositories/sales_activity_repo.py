from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.sales_activity import SalesActivity
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ..database.models import SalesActivityModel
from .mappers import sales_activity_to_entity, sales_activity_to_model


class SqlSalesActivityRepository(SalesActivityRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, activity: SalesActivity) -> SalesActivity:
        with self._sf() as s:
            s.add(sales_activity_to_model(activity))
            s.commit()
        return activity

    def get(self, activity_id: str) -> SalesActivity | None:
        with self._sf() as s:
            row = s.get(SalesActivityModel, activity_id)
            return sales_activity_to_entity(row) if row else None

    def delete(self, activity_id: str) -> None:
        with self._sf() as s:
            row = s.get(SalesActivityModel, activity_id)
            if row is not None:
                s.delete(row)
                s.commit()

    def list_by_company(self, company_id: str) -> list[SalesActivity]:
        with self._sf() as s:
            stmt = (
                select(SalesActivityModel)
                .where(SalesActivityModel.company_id == company_id)
                .order_by(
                    SalesActivityModel.occurred_at.desc(),
                    SalesActivityModel.created_at.desc(),
                )
            )
            return [sales_activity_to_entity(r) for r in s.scalars(stmt).all()]

    def list_recent(self, workspace_id: str, limit: int = 50) -> list[SalesActivity]:
        with self._sf() as s:
            stmt = (
                select(SalesActivityModel)
                .where(SalesActivityModel.workspace_id == workspace_id)
                .order_by(
                    SalesActivityModel.occurred_at.desc(),
                    SalesActivityModel.created_at.desc(),
                )
                .limit(limit)
            )
            return [sales_activity_to_entity(r) for r in s.scalars(stmt).all()]

    def latest_by_company(self, workspace_id: str) -> dict[str, SalesActivity]:
        with self._sf() as s:
            latest = (
                select(
                    SalesActivityModel.company_id.label("company_id"),
                    func.max(SalesActivityModel.occurred_at).label("occurred_at"),
                )
                .where(SalesActivityModel.workspace_id == workspace_id)
                .group_by(SalesActivityModel.company_id)
                .subquery()
            )
            stmt = (
                select(SalesActivityModel)
                .join(
                    latest,
                    (SalesActivityModel.company_id == latest.c.company_id)
                    & (SalesActivityModel.occurred_at == latest.c.occurred_at),
                )
                .order_by(SalesActivityModel.created_at.desc())
            )
            out: dict[str, SalesActivity] = {}
            for row in s.scalars(stmt).all():
                # Two activities at the very same instant: keep the newest record.
                out.setdefault(row.company_id, sales_activity_to_entity(row))
            return out

    def count_since(self, workspace_id: str, since: datetime) -> int:
        with self._sf() as s:
            return (
                s.scalar(
                    select(func.count())
                    .select_from(SalesActivityModel)
                    .where(
                        SalesActivityModel.workspace_id == workspace_id,
                        SalesActivityModel.occurred_at >= since,
                    )
                )
                or 0
            )

    def detach_project(self, project_id: str) -> None:
        with self._sf() as s:
            s.execute(
                update(SalesActivityModel)
                .where(SalesActivityModel.project_id == project_id)
                .values(project_id=None)
            )
            s.commit()
