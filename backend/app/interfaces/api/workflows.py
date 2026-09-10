from __future__ import annotations

from fastapi import APIRouter, Depends

from ..controllers.runs_controller import RunsController
from ..schemas.runs import AgentRunOut, RunProspectingRequest
from .deps import get_runs_controller

router = APIRouter(tags=["workflows"])


@router.post("/workflows/prospecting/run", response_model=AgentRunOut)
def run_prospecting(
    body: RunProspectingRequest,
    ctrl: RunsController = Depends(get_runs_controller),
):
    return ctrl.run_prospecting(body)


@router.get("/agent-runs", response_model=list[AgentRunOut])
def list_agent_runs(limit: int = 50, ctrl: RunsController = Depends(get_runs_controller)):
    return ctrl.list(limit)


@router.get("/agent-runs/{run_id}", response_model=AgentRunOut)
def get_agent_run(run_id: str, ctrl: RunsController = Depends(get_runs_controller)):
    return ctrl.get(run_id)
