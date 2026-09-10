from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.agent_run import AgentRun
from ...domain.repositories.agent_run_repository import AgentRunRepository
from ..database.models import AgentRunModel
from .mappers import agent_run_to_entity, agent_run_to_model


class SqlAgentRunRepository(AgentRunRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, run: AgentRun) -> AgentRun:
        with self._sf() as s:
            s.add(agent_run_to_model(run))
            s.commit()
        return run

    def get(self, run_id: str) -> AgentRun | None:
        with self._sf() as s:
            row = s.get(AgentRunModel, run_id)
            return agent_run_to_entity(row) if row else None

    def list(self, workspace_id: str, limit: int = 50) -> list[AgentRun]:
        with self._sf() as s:
            stmt = (
                select(AgentRunModel)
                .where(AgentRunModel.workspace_id == workspace_id)
                .order_by(AgentRunModel.created_at.desc())
                .limit(limit)
            )
            return [agent_run_to_entity(r) for r in s.scalars(stmt).all()]

    def update(self, run: AgentRun) -> AgentRun:
        with self._sf() as s:
            row = s.get(AgentRunModel, run.id)
            if row is None:
                s.add(agent_run_to_model(run))
            else:
                row.status = run.status.value
                row.stats = run.stats
                row.nodes = [n for n in agent_run_to_model(run).nodes]
                row.error = run.error
                row.started_at = run.started_at
                row.finished_at = run.finished_at
            s.commit()
        return run
