"""Port for enriching one company Apollo-style: its firmographic profile
(industry, size, revenue, funding) and its employee roster.

Adapters: Apollo's organization-enrich + people-search endpoints when an
API key exists, or the AI/web + deterministic-mock fallback otherwise.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import EmployeeDirectory, EmployeeRecord, OrganizationProfile


class CompanyEnrichmentPort(ABC):
    @abstractmethod
    def enrich_organization(
        self, *, domain: str, name: str
    ) -> OrganizationProfile | None:
        """Firmographic profile for the company, or None when the provider
        has nothing (never raises)."""
        ...

    @abstractmethod
    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        """The company's employees (capped at ``limit``). Errors are reported
        on the result, never raised."""
        ...

    @abstractmethod
    def match_person(
        self,
        *,
        name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        person_id: str | None = None,
    ) -> EmployeeRecord | None:
        """Deep per-person profile (job history, headline, socials, verified
        email/phone). None when not found. The roster's bulk search omits
        these; this resolves ONE person (costs a provider credit)."""
        ...

    def find_people(
        self,
        *,
        domain: str,
        name: str,
        titles: list[str],
        limit: int = 10,
        linkedin_url: str | None = None,
    ) -> EmployeeDirectory:
        """People at the company whose title matches ``titles`` (a targeted
        search to fill holes in the buying committee). Reveals no contact
        data. ``linkedin_url`` is the company's LinkedIn page, for providers
        that search LinkedIn (Apify). Default: unsupported — only a real
        provider can answer it, and inventing people for a named role would
        be a lie."""
        return EmployeeDirectory(
            provider="none",
            error=(
                "La búsqueda dirigida por cargo necesita Apollo (APOLLO_API_KEY) "
                "o Apify (APIFY_API_TOKEN)."
            ),
        )
