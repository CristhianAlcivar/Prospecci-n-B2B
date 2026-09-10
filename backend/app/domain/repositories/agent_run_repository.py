from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.agent_run import AgentRun


class AgentRunRepository(ABC):
    @abstractmethod
    def add(self, run: AgentRun) -> AgentRun: ...

    @abstractmethod
    def get(self, run_id: str) -> AgentRun | None: ...

    @abstractmethod
    def list(self, workspace_id: str, limit: int = 50) -> list[AgentRun]: ...

    @abstractmethod
    def update(self, run: AgentRun) -> AgentRun: ...
