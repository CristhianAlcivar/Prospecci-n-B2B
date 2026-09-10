from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import AgentRunStatus
from ..value_objects.identifiers import new_id


@dataclass
class NodeState:
    """Execution state of a single workflow node (for observability)."""

    name: str
    status: AgentRunStatus = AgentRunStatus.PENDING
    message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass
class AgentRun:
    """A single execution of an agent workflow (e.g. ProspectingGraph)."""

    workspace_id: str
    workflow: str = "ProspectingGraph"
    trigger: str = "manual"
    status: AgentRunStatus = AgentRunStatus.PENDING
    params: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    nodes: list[NodeState] = field(default_factory=list)
    error: str | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def start(self) -> None:
        self.status = AgentRunStatus.RUNNING
        self.started_at = utcnow()

    def begin_node(self, name: str) -> NodeState:
        node = NodeState(name=name, status=AgentRunStatus.RUNNING, started_at=utcnow())
        self.nodes.append(node)
        return node

    def finish_node(self, node: NodeState, message: str = "") -> None:
        node.status = AgentRunStatus.COMPLETED
        node.finished_at = utcnow()
        node.message = message

    def complete(self, stats: dict | None = None) -> None:
        if stats:
            self.stats.update(stats)
        self.status = AgentRunStatus.COMPLETED
        self.finished_at = utcnow()

    def fail(self, error: str) -> None:
        self.status = AgentRunStatus.FAILED
        self.error = error
        self.finished_at = utcnow()

    @property
    def duration_seconds(self) -> float | None:
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None
