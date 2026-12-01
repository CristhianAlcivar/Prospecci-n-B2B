from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.sales_target import SalesTarget
from ...domain.repositories.sales_target_repository import SalesTargetRepository
from ...domain.services.sales_process import as_utc
from ..database.models import SalesTargetModel


def _to_entity(row: SalesTargetModel) -> SalesTarget:
    return SalesTarget(
        id=row.id,
        workspace_id=row.workspace_id,
        owner=row.owner,
        year=row.year,
        month=row.month,
        amount=float(row.amount or 0.0),
        currency=row.currency or "USD",
        updated_by=row.updated_by or "",
        updated_at=as_utc(row.updated_at),
    )


class SqlSalesTargetRepository(SalesTargetRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    @staticmethod
    def _key(stmt, workspace_id: str, owner: str, year: int, month: int):
        return stmt.where(
            SalesTargetModel.workspace_id == workspace_id,
            SalesTargetModel.owner == owner,
            SalesTargetModel.year == year,
            SalesTargetModel.month == month,
        )

    def list(self, workspace_id: str, *, year: int | None = None) -> list[SalesTarget]:
        with self._sf() as s:
            stmt = select(SalesTargetModel).where(SalesTargetModel.workspace_id == workspace_id)
            if year is not None:
                stmt = stmt.where(SalesTargetModel.year == year)
            stmt = stmt.order_by(
                SalesTargetModel.year, SalesTargetModel.month, SalesTargetModel.owner
            )
            return [_to_entity(r) for r in s.scalars(stmt).all()]

    def get(self, workspace_id: str, owner: str, year: int, month: int) -> SalesTarget | None:
        with self._sf() as s:
            row = s.scalars(
                self._key(select(SalesTargetModel), workspace_id, owner, year, month)
            ).first()
            return _to_entity(row) if row else None

    def upsert(self, target: SalesTarget) -> SalesTarget:
        with self._sf() as s:
            row = s.scalars(
                self._key(
                    select(SalesTargetModel),
                    target.workspace_id,
                    target.owner,
                    target.year,
                    target.month,
                )
            ).first()
            if row is None:
                s.add(
                    SalesTargetModel(
                        id=target.id,
                        workspace_id=target.workspace_id,
                        owner=target.owner,
                        year=target.year,
                        month=target.month,
                        amount=target.amount,
                        currency=target.currency,
                        updated_by=target.updated_by or None,
                        updated_at=target.updated_at,
                    )
                )
            else:
                target.id = row.id
                row.amount = target.amount
                row.currency = target.currency
                row.updated_by = target.updated_by or None
                row.updated_at = target.updated_at
            s.commit()
        return target

    def delete(self, workspace_id: str, owner: str, year: int, month: int) -> None:
        with self._sf() as s:
            row = s.scalars(
                self._key(select(SalesTargetModel), workspace_id, owner, year, month)
            ).first()
            if row is not None:
                s.delete(row)
                s.commit()
