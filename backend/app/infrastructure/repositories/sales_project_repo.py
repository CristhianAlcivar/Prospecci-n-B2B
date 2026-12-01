from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.sales_project import SalesProject
from ...domain.repositories.sales_project_repository import (
    SalesProjectFilter,
    SalesProjectRepository,
)
from ..database.models import SalesProjectModel, TargetCompanyModel
from .mappers import sales_project_to_entity, sales_project_to_model


class SqlSalesProjectRepository(SalesProjectRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, project: SalesProject) -> SalesProject:
        with self._sf() as s:
            s.add(sales_project_to_model(project))
            s.commit()
        return project

    def get(self, project_id: str) -> SalesProject | None:
        with self._sf() as s:
            row = s.get(SalesProjectModel, project_id)
            return sales_project_to_entity(row) if row else None

    def update(self, project: SalesProject) -> SalesProject:
        with self._sf() as s:
            row = s.get(SalesProjectModel, project.id)
            if row is None:
                s.add(sales_project_to_model(project))
            else:
                fresh = sales_project_to_model(project)
                row.name = fresh.name
                row.description = fresh.description
                row.status = fresh.status
                row.amount = fresh.amount
                row.currency = fresh.currency
                row.expected_close_date = fresh.expected_close_date
                row.start_date = fresh.start_date
                row.end_date = fresh.end_date
                row.owner = fresh.owner
                row.probability = fresh.probability
                row.updated_at = fresh.updated_at
                row.closed_at = fresh.closed_at
            s.commit()
        return project

    def delete(self, project_id: str) -> None:
        with self._sf() as s:
            row = s.get(SalesProjectModel, project_id)
            if row is not None:
                s.delete(row)
                s.commit()

    def list(self, flt: SalesProjectFilter) -> list[SalesProject]:
        with self._sf() as s:
            stmt = select(SalesProjectModel).where(
                SalesProjectModel.workspace_id == flt.workspace_id
            )
            if flt.status:
                stmt = stmt.where(SalesProjectModel.status == flt.status)
            if flt.company_id:
                stmt = stmt.where(SalesProjectModel.company_id == flt.company_id)
            if flt.search:
                like = f"%{flt.search.lower()}%"
                stmt = stmt.join(
                    TargetCompanyModel, TargetCompanyModel.id == SalesProjectModel.company_id
                ).where(
                    func.lower(SalesProjectModel.name).like(like)
                    | func.lower(func.coalesce(SalesProjectModel.description, "")).like(like)
                    | func.lower(TargetCompanyModel.name).like(like)
                )
            stmt = stmt.order_by(SalesProjectModel.updated_at.desc()).limit(flt.limit)
            return [sales_project_to_entity(r) for r in s.scalars(stmt).all()]
