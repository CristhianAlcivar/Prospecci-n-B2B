"""Search prospects by filters via the configured provider (e.g. Apollo)."""
from __future__ import annotations

from ..dto.external import (
    CompanyDiscoveryResult,
    LeadImport,
    ProspectFilters,
    ProspectSearchResult,
)
from ..errors import ValidationError
from ..ports.prospect_search import ProspectSearchPort
from .leads import ImportLeads


class SearchProspects:
    def __init__(self, search: ProspectSearchPort) -> None:
        self._search = search

    def execute(self, filters: ProspectFilters) -> ProspectSearchResult:
        return self._search.search(filters)


class DiscoverCompanyEmployees:
    """One-shot 'company -> its employees -> saved as leads'.

    Looks up people at a company domain through the search provider (Apollo)
    and imports them as leads (deduplicated) in the caller's workspace. The
    actual employee data is only as real as the provider: with no
    ``APOLLO_API_KEY`` the provider is disabled and this returns its error.
    """

    def __init__(self, search: ProspectSearchPort, importer: ImportLeads) -> None:
        self._search = search
        self._importer = importer

    def execute(
        self,
        *,
        workspace_id: str,
        domain: str,
        titles: list[str] | None = None,
        seniorities: list[str] | None = None,
        limit: int = 25,
    ) -> CompanyDiscoveryResult:
        domain = (domain or "").strip().lower()
        if not domain:
            raise ValidationError("Indica el dominio de la empresa (p.ej. acme.com)")

        filters = ProspectFilters(
            org_domains=[domain],
            titles=[t for t in (titles or []) if t.strip()],
            seniorities=[s for s in (seniorities or []) if s.strip()],
            per_page=max(1, min(limit, 100)),
        )
        result = self._search.search(filters)
        if result.error:
            return CompanyDiscoveryResult(
                domain=domain, provider=result.provider, error=result.error
            )

        items = [
            LeadImport(
                full_name=h.name,
                headline=h.title,
                company=h.company or domain,
                linkedin_url=h.linkedin_url,
                email=h.email,
                location=h.location,
                tags=[result.provider or "search", domain],
                seniority=h.seniority,
            )
            for h in result.hits
            # Never save bare company placeholders as fake "people" leads.
            if h.title or h.email or h.linkedin_url
        ]
        summary = self._importer.execute(workspace_id, items)
        return CompanyDiscoveryResult(
            domain=domain,
            provider=result.provider,
            found=len(result.hits),
            created=summary.created,
            skipped=summary.skipped,
            employees=result.hits,
        )
