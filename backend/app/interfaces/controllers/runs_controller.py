from __future__ import annotations

from ...application.dto.commands import RunProspectingCommand
from ...container import Container
from ..schemas.runs import AgentRunOut, RunProspectingRequest


class RunsController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def run_prospecting(self, body: RunProspectingRequest) -> AgentRunOut:
        cmd = RunProspectingCommand(
            workspace_id=self._ws,
            sales_profile_ids=body.sales_profile_ids,
            posts_per_profile=body.posts_per_profile,
            engagers_per_post=body.engagers_per_post,
            trigger="manual",
        )
        return AgentRunOut.from_entity(self._c.run_prospecting_uc.execute(cmd))

    def list(self, limit: int = 50) -> list[AgentRunOut]:
        return [AgentRunOut.from_entity(r) for r in self._c.list_runs_uc.execute(self._ws, limit)]

    def get(self, run_id: str) -> AgentRunOut:
        return AgentRunOut.from_entity(self._c.get_run_uc.execute(run_id, self._ws))
