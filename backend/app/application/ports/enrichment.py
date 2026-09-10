from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import EnrichmentResult


class EnrichmentPort(ABC):
    """Resolve public/provider data for a lead. Replaceable adapter."""

    @abstractmethod
    def enrich(
        self,
        *,
        full_name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        headline: str | None = None,
    ) -> EnrichmentResult: ...
