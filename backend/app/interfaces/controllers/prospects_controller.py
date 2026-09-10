from __future__ import annotations

from ...application.dto.external import ProspectFilters
from ...container import Container
from ..schemas.prospects import (
    CompanyDiscoverRequest,
    CompanyDiscoverResultOut,
    ProspectSearchRequest,
    ProspectSearchResultOut,
)


class ProspectsController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def discover_company(self, body: CompanyDiscoverRequest) -> CompanyDiscoverResultOut:
        result = self._c.discover_company_uc.execute(
            workspace_id=self._ws,
            domain=body.domain,
            titles=body.titles,
            seniorities=body.seniorities,
            limit=body.limit,
        )
        return CompanyDiscoverResultOut.from_dto(result)

    def search(self, body: ProspectSearchRequest) -> ProspectSearchResultOut:
        filters = ProspectFilters(
            titles=body.titles,
            seniorities=body.seniorities,
            person_locations=body.person_locations,
            org_locations=body.org_locations,
            org_domains=body.org_domains,
            employee_ranges=body.employee_ranges,
            technologies=body.technologies,
            keywords=body.keywords,
            page=body.page,
            per_page=body.per_page,
        )
        return ProspectSearchResultOut.from_dto(self._c.search_prospects_uc.execute(filters))
