"""Apollo.io prospect search adapter (people search by filters).

Calls Apollo's People Search endpoint. NOTE: requires a PAID Apollo plan
with API access and a master API key; the search endpoint does NOT return
emails (a separate enrichment call is needed for those). The endpoint and
auth follow Apollo's public docs — verify against your plan when you plug
in a real key.
"""
from __future__ import annotations

import logging

import httpx

from ...application.dto.external import (
    ProspectFilters,
    ProspectHit,
    ProspectSearchResult,
)
from ...application.ports.prospect_search import ProspectSearchPort

logger = logging.getLogger("prospeccion.apollo")


class ApolloProspectSearch(ProspectSearchPort):
    def __init__(self, api_key: str, base_url: str = "https://api.apollo.io/api/v1") -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")

    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        body: dict = {
            "page": max(filters.page, 1),
            "per_page": min(max(filters.per_page, 1), 100),
        }
        if filters.titles:
            body["person_titles"] = filters.titles
        if filters.seniorities:
            body["person_seniorities"] = filters.seniorities
        if filters.person_locations:
            body["person_locations"] = filters.person_locations
        if filters.org_locations:
            body["organization_locations"] = filters.org_locations
        if filters.org_domains:
            body["q_organization_domains_list"] = filters.org_domains
        if filters.employee_ranges:
            body["organization_num_employees_ranges"] = filters.employee_ranges
        # Apollo's technology filter needs internal UIDs, not names; until we
        # map them, fold technologies into the keyword query as a best effort.
        keywords = list(filters.technologies)
        if filters.keywords:
            keywords.append(filters.keywords)
        if keywords:
            body["q_keywords"] = " ".join(keywords)

        try:
            resp = httpx.post(
                f"{self._base}/mixed_people/api_search",
                headers={
                    "X-Api-Key": self._key,
                    "Content-Type": "application/json",
                    "Cache-Control": "no-cache",
                },
                json=body,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # network / auth / quota
            logger.warning("Apollo search failed: %s", exc)
            return ProspectSearchResult(provider="apollo", error=str(exc))

        people = data.get("people") or []
        hits = [self._to_hit(p) for p in people]
        total = int((data.get("pagination") or {}).get("total_entries", len(hits)) or 0)
        return ProspectSearchResult(hits=hits, total=total, page=filters.page, provider="apollo")

    @staticmethod
    def _to_hit(p: dict) -> ProspectHit:
        org = p.get("organization") or {}
        location = ", ".join(x for x in (p.get("city"), p.get("state"), p.get("country")) if x)
        domain = org.get("primary_domain") or org.get("website_url")
        return ProspectHit(
            name=p.get("name") or "(sin nombre)",
            title=p.get("title"),
            company=org.get("name"),
            company_domain=_clean_domain(domain),
            location=location or None,
            linkedin_url=p.get("linkedin_url"),
            email=p.get("email"),  # usually locked on search; needs enrichment
            seniority=p.get("seniority"),
            raw={"id": p.get("id")},
        )


def _clean_domain(value: str | None) -> str | None:
    """Strip scheme/path/www so the homepage tech-detector gets a bare domain."""
    if not value:
        return None
    d = value.strip().lower()
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix):]
    if d.startswith("www."):
        d = d[4:]
    return d.split("/")[0] or None


class DisabledProspectSearch(ProspectSearchPort):
    """Active when no Apollo key is configured — explains how to enable it."""

    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        return ProspectSearchResult(
            provider="none",
            error=(
                "Búsqueda por filtros no configurada. Define APOLLO_API_KEY "
                "(requiere plan de pago de Apollo con acceso API) para activarla."
            ),
        )
