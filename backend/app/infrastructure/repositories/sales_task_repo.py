from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.sales_task import SalesTask
from ...domain.repositories.sales_task_repository import (
    SalesTaskFilter,
    SalesTaskRepository,
)
from ..database.models import SalesTaskModel
from .mappers import sales_task_to_entity, sales_task_to_model


class SqlSalesTaskRepository(SalesTaskRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, task: SalesTask) -> SalesTask:
        with self._sf() as s:
            s.add(sales_task_to_model(task))
            s.commit()
        return task

    def get(self, task_id: str) -> SalesTask | None:
        with self._sf() as s:
            row = s.get(SalesTaskModel, task_id)
            return sales_task_to_entity(row) if row else None

    def update(self, task: SalesTask) -> SalesTask:
        with self._sf() as s:
            row = s.get(SalesTaskModel, task.id)
            if row is None:
                s.add(sales_task_to_model(task))
            else:
                fresh = sales_task_to_model(task)
                row.project_id = fresh.project_id
                row.title = fresh.title
                row.due_at = fresh.due_at
                row.status = fresh.status
                row.done_at = fresh.done_at
                row.assigned_to = fresh.assigned_to
                row.updated_at = fresh.updated_at
            s.commit()
        return task

    def delete(self, task_id: str) -> None:
        with self._sf() as s:
            row = s.get(SalesTaskModel, task_id)
            if row is not None:
                s.delete(row)
                s.commit()

    def list(self, flt: SalesTaskFilter) -> list[SalesTask]:
        with self._sf() as s:
            stmt = select(SalesTaskModel).where(
                SalesTaskModel.workspace_id == flt.workspace_id
            )
            if flt.status:
                stmt = stmt.where(SalesTaskModel.status == flt.status)
            if flt.company_id:
                stmt = stmt.where(SalesTaskModel.company_id == flt.company_id)
            stmt = stmt.order_by(
                SalesTaskModel.due_at.asc().nullslast(),
                SalesTaskModel.created_at.asc(),
            ).limit(flt.limit)
            return [sales_task_to_entity(r) for r in s.scalars(stmt).all()]

    def detach_project(self, project_id: str) -> None:
        with self._sf() as s:
            s.execute(
                update(SalesTaskModel)
                .where(SalesTaskModel.project_id == project_id)
                .values(project_id=None)
            )
            s.commit()
