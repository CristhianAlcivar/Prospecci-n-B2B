"""Deterministic mock enrichment provider (replaceable adapter)."""
from __future__ import annotations

import hashlib
import re

from ...application.dto.external import EnrichmentResult
from ...application.ports.enrichment import EnrichmentPort
from ...domain.services.text import slugify

_INDUSTRIES = ["SaaS", "Logística", "Marketing", "Fintech", "E-commerce", "Consultoría"]
_SIZES = ["1-10", "11-50", "51-200", "201-500", "500+"]
_COUNTRIES = ["España", "México", "Colombia", "Chile", "Argentina", "Perú"]
_SENIORITY = [
    ("ceo", "C-Level"), ("cmo", "C-Level"), ("cto", "C-Level"), ("chief", "C-Level"),
    ("founder", "Founder"), ("owner", "Owner"),
    ("vp", "VP"), ("vice president", "VP"),
    ("director", "Director"),
    ("head", "Head"),
    ("manager", "Manager"),
    ("lead", "Lead"),
]


class MockEnrichmentProvider(EnrichmentPort):
    def enrich(
        self,
        *,
        full_name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        headline: str | None = None,
    ) -> EnrichmentResult:
        seed = int(hashlib.md5(f"{full_name}{linkedin_url or ''}".encode("utf-8")).hexdigest(), 16)
        resolved_company = company or self._company_from_headline(headline) or "Empresa Demo"
        domain = slugify(resolved_company).replace("-", "") + ".com"

        parts = [p for p in full_name.split() if p]
        first = slugify(parts[0]) if parts else "lead"
        last = slugify(parts[-1]) if len(parts) > 1 else ""
        email = ".".join([p for p in (first, last) if p]) + "@" + domain

        return EnrichmentResult(
            email=email,
            phone=None,
            company=resolved_company,
            company_domain=domain,
            company_size=_SIZES[seed % len(_SIZES)],
            industry=_INDUSTRIES[(seed >> 4) % len(_INDUSTRIES)],
            seniority=self._seniority(headline),
            country=_COUNTRIES[(seed >> 8) % len(_COUNTRIES)],
            source="mock",
            confidence=0.6,
            raw={"mock": True},
        )

    @staticmethod
    def _company_from_headline(headline: str | None) -> str | None:
        if not headline:
            return None
        m = re.search(r"\b(?:en|at)\s+(.+)$", headline, re.IGNORECASE)
        return m.group(1).strip() if m else None

    @staticmethod
    def _seniority(headline: str | None) -> str:
        low = (headline or "").lower()
        for keyword, label in _SENIORITY:
            if keyword in low:
                return label
        return "Individual Contributor"
