from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ...application.dto.external import TechDetection


class AnalyzeRequest(BaseModel):
    domains: list[str] = Field(default_factory=list)


class TechDetectionOut(BaseModel):
    domain: str
    detected_at: datetime
    technologies: list[str]
    category: str
    verdict: str
    title: str | None
    description: str | None
    stack: list[str]
    emails: list[str]
    linkedin_url: str | None
    error: str | None

    @classmethod
    def from_dto(cls, d: TechDetection) -> "TechDetectionOut":
        return cls(
            domain=d.domain,
            detected_at=d.detected_at,
            technologies=d.technologies,
            category=d.category,
            verdict=d.verdict,
            title=d.title,
            description=d.description,
            stack=d.stack,
            emails=d.emails,
            linkedin_url=d.linkedin_url,
            error=d.error,
        )
