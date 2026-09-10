from __future__ import annotations

from fastapi import APIRouter, Depends

from ...container import Container
from ..controllers.dashboard_controller import DashboardController
from ..schemas.common import DashboardStatsOut, HealthOut, WhatsAppStatusOut
from .deps import get_container, get_dashboard_controller

router = APIRouter(tags=["dashboard"])


@router.get("/health", response_model=HealthOut)
def health(c: Container = Depends(get_container)):
    s = c.settings
    return HealthOut(
        status="ok",
        app=s.app_name,
        environment=s.environment,
        llm_provider=c.llm.name,
        vector_store=s.resolved_vector_store,
        crawler_provider=s.crawler_provider,
    )


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
def dashboard_stats(ctrl: DashboardController = Depends(get_dashboard_controller)):
    return ctrl.stats()


@router.get("/whatsapp/status", response_model=WhatsAppStatusOut)
def whatsapp_status(ctrl: DashboardController = Depends(get_dashboard_controller)):
    return ctrl.whatsapp_status()


@router.post("/whatsapp/pair", response_model=WhatsAppStatusOut)
def whatsapp_pair(ctrl: DashboardController = Depends(get_dashboard_controller)):
    return ctrl.whatsapp_pair()
