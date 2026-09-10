from __future__ import annotations

from fastapi import APIRouter, Depends

from ..controllers.tech_controller import TechController
from ..schemas.tech import AnalyzeRequest, TechDetectionOut
from .deps import get_tech_controller

router = APIRouter(tags=["tech"])


@router.post("/tech/analyze", response_model=list[TechDetectionOut])
def analyze_companies(
    body: AnalyzeRequest,
    ctrl: TechController = Depends(get_tech_controller),
):
    return ctrl.analyze(body.domains)
