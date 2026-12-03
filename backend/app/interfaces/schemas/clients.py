from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ...application.client_exclusion import account_ruc
from ...application.use_cases.clients import ClientView, ImportSummary
from ...domain.entities.target_company import TargetCompany


class ClientOut(BaseModel):
    company_id: str
    name: str
    domain: str | None
    ruc: str | None
    industry: str | None
    sales_stage: str
    client_since: datetime | None
    projects: int = 0
    won_projects: int = 0
    won_amount: float = 0.0

    @classmethod
    def from_company(cls, c: TargetCompany, view: ClientView | None = None) -> "ClientOut":
        return cls(
            company_id=c.id,
            name=c.name,
            domain=c.domain or None,
            ruc=account_ruc(c),
            industry=c.industry,
            sales_stage=c.stage,
            client_since=c.client_since,
            projects=view.projects if view else 0,
            won_projects=view.won_projects if view else 0,
            won_amount=view.won_amount if view else 0.0,
        )

    @classmethod
    def from_view(cls, v: ClientView) -> "ClientOut":
        return cls.from_company(v.company, v)


class ClientCreateRequest(BaseModel):
    name: str = Field("", max_length=300)
    ruc: str | None = Field(None, max_length=20)
    domain: str | None = Field(None, max_length=255)


class ClientAddOut(BaseModel):
    client: ClientOut
    # created = new account | marked = existing account flagged | already
    status: str


class ClientImportTextRequest(BaseModel):
    text: str = Field(..., max_length=500_000)


class ClientImportOut(BaseModel):
    received: int
    marked: int
    created: int
    already: int
    errors: list[str]
    names: list[str]
    message: str

    @classmethod
    def from_summary(cls, s: ImportSummary) -> "ClientImportOut":
        return cls(
            received=s.received, marked=s.marked, created=s.created, already=s.already,
            errors=s.errors[:50], names=s.names[:50], message=s.message,
        )
