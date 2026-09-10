"""Workflow port: the application depends on this abstraction, the
ProspectingGraph (LangGraph) in infrastructure implements it."""
from __future__ import annotations

from abc import ABC, abstractmethod

from ...domain.entities.agent_run import AgentRun
from ..dto.commands import RunProspectingCommand


class ProspectingWorkflow(ABC):
    @abstractmethod
    def run(self, cmd: RunProspectingCommand) -> AgentRun: ...
