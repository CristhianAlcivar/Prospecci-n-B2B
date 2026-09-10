"""Apollo.io People Match enrichment adapter.

Apollo's *search* endpoint returns prospects with their email locked; the
*match* endpoint (`/people/match`) resolves a single person and can reveal
the verified email. Use this to enrich a lead once you know who they are.

NOTE: requires a PAID Apollo plan with API access. `reveal_personal_emails`
consumes credits. The request/response shape follows Apollo's public docs —
verify against your plan when you plug in a real key.
"""
from __future__ import annotations

import logging

import httpx

from ...application.dto.external import EnrichmentResult
from ...application.ports.enrichment import EnrichmentPort

logger = logging.getLogger("prospeccion.apollo")


class ApolloEnrichmentProvider(EnrichmentPort):
    def __init__(self, api_key: str, base_url: str = "https://api.apollo.io/api/v1") -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")

    def enrich(
        self,
        *,
        full_name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        headline: str | None = None,
    ) -> EnrichmentResult:
        body: dict = {"reveal_personal_emails": True}
        if full_name:
            body["name"] = full_name
        if linkedin_url:
            body["linkedin_url"] = linkedin_url
        if company:
            body["organization_name"] = company

        try:
            resp = httpx.post(
                f"{self._base}/people/match",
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
            logger.warning("Apollo enrichment failed for %s: %s", full_name, exc)
            return EnrichmentResult(company=company, source="apollo", confidence=0.0)

        person = data.get("person") or {}
        if not person:
            return EnrichmentResult(company=company, source="apollo", confidence=0.0)
        return self._to_result(person, fallback_company=company)

    @staticmethod
    def _to_result(person: dict, *, fallback_company: str | None) -> EnrichmentResult:
        org = person.get("organization") or {}
        email = person.get("email")
        phones = person.get("phone_numbers") or []
        phone = None
        if phones:
            first = phones[0]
            phone = first.get("sanitized_number") or first.get("raw_number") if isinstance(first, dict) else first

        size = org.get("estimated_num_employees")
        return EnrichmentResult(
            email=email,
            phone=phone,
            company=org.get("name") or fallback_company,
            company_domain=org.get("primary_domain") or org.get("website_url"),
            company_size=str(size) if size is not None else None,
            industry=org.get("industry"),
            seniority=person.get("seniority"),
            country=person.get("country"),
            source="apollo",
            # Higher confidence when we actually resolved a verified email.
            confidence=0.8 if email else 0.4,
            raw={"id": person.get("id")},
        )
