from __future__ import annotations

from pydantic import BaseModel, Field

from ...application.dto.external import (
    CompanyDiscoveryResult,
    ProspectHit,
    ProspectSearchResult,
)


class ProspectSearchRequest(BaseModel):
    titles: list[str] = Field(default_factory=list)
    seniorities: list[str] = Field(default_factory=list)
    person_locations: list[str] = Field(default_factory=list)
    org_locations: list[str] = Field(default_factory=list)
    org_domains: list[str] = Field(default_factory=list)
    employee_ranges: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    keywords: str | None = None
    page: int = 1
    per_page: int = 25


class ProspectHitOut(BaseModel):
    name: str
    title: str | None
    company: str | None
    location: str | None
    linkedin_url: str | None
    email: str | None
    seniority: str | None

    @classmethod
    def from_dto(cls, h: ProspectHit) -> "ProspectHitOut":
        return cls(
            name=h.name,
            title=h.title,
            company=h.company,
            location=h.location,
            linkedin_url=h.linkedin_url,
            email=h.email,
            seniority=h.seniority,
        )


class ProspectSearchResultOut(BaseModel):
    hits: list[ProspectHitOut]
    total: int
    page: int
    provider: str
    error: str | None

    @classmethod
    def from_dto(cls, r: ProspectSearchResult) -> "ProspectSearchResultOut":
        return cls(
            hits=[ProspectHitOut.from_dto(h) for h in r.hits],
            total=r.total,
            page=r.page,
            provider=r.provider,
            error=r.error,
        )


class CompanyDiscoverRequest(BaseModel):
    domain: str
    titles: list[str] = Field(default_factory=list)
    seniorities: list[str] = Field(default_factory=list)
    limit: int = 25


class CompanyDiscoverResultOut(BaseModel):
    domain: str
    provider: str
    found: int
    created: int
    skipped: int
    error: str | None
    employees: list[ProspectHitOut]

    @classmethod
    def from_dto(cls, r: CompanyDiscoveryResult) -> "CompanyDiscoverResultOut":
        return cls(
            domain=r.domain,
            provider=r.provider,
            found=r.found,
            created=r.created,
            skipped=r.skipped,
            error=r.error,
            employees=[ProspectHitOut.from_dto(h) for h in r.employees],
        )
