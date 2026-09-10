from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ...domain.entities.sales_profile import SalesProfile


class SalesProfileCreate(BaseModel):
    profile_url: str = Field(..., examples=["https://www.linkedin.com/in/some-profile"])
    name: str = Field(..., examples=["Nombre Apellido"])
    topic: str = Field(..., examples=["prospección con IA"])
    notes: str | None = None


class SalesProfileOut(BaseModel):
    id: str
    profile_url: str
    name: str
    topic: str
    active: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime
    last_run_at: datetime | None

    @classmethod
    def from_entity(cls, p: SalesProfile) -> "SalesProfileOut":
        return cls(
            id=p.id,
            profile_url=p.profile_url,
            name=p.name,
            topic=p.topic,
            active=p.active,
            notes=p.notes,
            created_at=p.created_at,
            updated_at=p.updated_at,
            last_run_at=p.last_run_at,
        )


class ProfileImportRow(BaseModel):
    profile_url: str
    name: str | None = None
    topic: str | None = None
    notes: str | None = None


class ProfileImportRequest(BaseModel):
    profiles: list[ProfileImportRow]


class ProfileImportResult(BaseModel):
    created_count: int
    skipped_count: int
    errors: list[dict]
    created: list[SalesProfileOut]
