from __future__ import annotations

from ...domain.entities.agent_run import AgentRun
from ..dto.commands import RunProspectingCommand
from ..workflows.prospecting import ProspectingWorkflow


class RunProspectingWorkflow:
    """Objective — orchestrate the end-to-end prospecting pipeline.

    Thin entry point delegating to the workflow engine (LangGraph), kept
    behind a port so the engine can be swapped.
    """

    def __init__(self, workflow: ProspectingWorkflow) -> None:
        self._workflow = workflow

    def execute(self, cmd: RunProspectingCommand) -> AgentRun:
        return self._workflow.run(cmd)
