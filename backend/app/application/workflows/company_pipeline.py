from __future__ import annotations

from abc import ABC, abstractmethod

from ...domain.entities.agent_run import AgentRun
from ..dto.commands import RunCompanyPipelineCommand


class CompanyPipelineWorkflow(ABC):
    """Port for the single integrated company-qualification pipeline."""

    @abstractmethod
    def run(self, cmd: RunCompanyPipelineCommand) -> AgentRun: ...
