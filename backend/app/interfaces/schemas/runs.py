from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from ...domain.entities.agent_run import AgentRun, NodeState


class RunProspectingRequest(BaseModel):
    sales_profile_ids: list[str] | None = None
    posts_per_profile: int = 5
    engagers_per_post: int = 20


class NodeStateOut(BaseModel):
    name: str
    status: str
    message: str
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_entity(cls, n: NodeState) -> "NodeStateOut":
        return cls(
            name=n.name,
            status=n.status.value,
            message=n.message,
            started_at=n.started_at,
            finished_at=n.finished_at,
        )


class AgentRunOut(BaseModel):
    id: str
    workflow: str
    trigger: str
    status: str
    params: dict
    stats: dict
    nodes: list[NodeStateOut]
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_seconds: float | None

    @classmethod
    def from_entity(cls, r: AgentRun) -> "AgentRunOut":
        return cls(
            id=r.id,
            workflow=r.workflow,
            trigger=r.trigger,
            status=r.status.value,
            params=r.params,
            stats=r.stats,
            nodes=[NodeStateOut.from_entity(n) for n in r.nodes],
            error=r.error,
            created_at=r.created_at,
            started_at=r.started_at,
            finished_at=r.finished_at,
            duration_seconds=r.duration_seconds,
        )
