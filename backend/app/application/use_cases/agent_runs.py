from __future__ import annotations

from ...domain.entities.agent_run import AgentRun
from ...domain.repositories.agent_run_repository import AgentRunRepository
from ..errors import NotFoundError


class ListAgentRuns:
    def __init__(self, runs: AgentRunRepository) -> None:
        self._runs = runs

    def execute(self, workspace_id: str, limit: int = 50) -> list[AgentRun]:
        return self._runs.list(workspace_id, limit=limit)


class GetAgentRun:
    def __init__(self, runs: AgentRunRepository) -> None:
        self._runs = runs

    def execute(self, run_id: str, workspace_id: str) -> AgentRun:
        run = self._runs.get(run_id)
        if not run or run.workspace_id != workspace_id:
            raise NotFoundError(f"Agent run {run_id} not found")
        return run
