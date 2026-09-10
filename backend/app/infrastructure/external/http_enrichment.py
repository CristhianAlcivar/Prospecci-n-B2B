"""HTTP enrichment adapter skeleton (optional). Wire your provider here."""
from __future__ import annotations

import httpx

from ...application.dto.external import EnrichmentResult
from ...application.ports.enrichment import EnrichmentPort


class HttpEnrichmentProvider(EnrichmentPort):
    def __init__(self, api_url: str, api_key: str | None = None, timeout: float = 10.0) -> None:
        self._api_url = api_url
        self._api_key = api_key
        self._timeout = timeout

    def enrich(
        self,
        *,
        full_name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        headline: str | None = None,
    ) -> EnrichmentResult:  # pragma: no cover - depends on external API
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        params = {"name": full_name, "linkedin_url": linkedin_url, "company": company}
        try:
            resp = httpx.get(self._api_url, params=params, headers=headers, timeout=self._timeout)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return EnrichmentResult(company=company, source="http", confidence=0.0)
        return EnrichmentResult(
            email=data.get("email"),
            phone=data.get("phone"),
            company=data.get("company", company),
            company_domain=data.get("company_domain"),
            company_size=data.get("company_size"),
            industry=data.get("industry"),
            seniority=data.get("seniority"),
            country=data.get("country"),
            source="http",
            confidence=float(data.get("confidence", 0.5)),
            raw=data,
        )
