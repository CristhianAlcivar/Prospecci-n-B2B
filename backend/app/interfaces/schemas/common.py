from __future__ import annotations

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str
    app: str
    environment: str
    llm_provider: str
    vector_store: str
    crawler_provider: str


class ErrorOut(BaseModel):
    detail: str


class DashboardStatsOut(BaseModel):
    total_leads: int
    relevant_leads: int
    avg_score: float
    hot_leads: int
    by_band: dict[str, int]
    by_status: dict[str, int]
    by_stage: dict[str, int]
    monitored_profiles: int
    active_profiles: int
    total_runs: int
    pending_drafts: int


class WhatsAppStatusOut(BaseModel):
    enabled: bool
    connected: bool
    provider: str
    detail: str
    qr: str | None = None
