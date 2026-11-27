"""Multi-source prospect search: query several providers and merge results.

The single-provider factory in ``container.py`` used to pick exactly ONE
``ProspectSearchPort`` by priority (Apollo first, then web scraping), so with
an Apollo key configured the scraping fallback never ran and every result came
only from Apollo. This adapter removes that either/or: it fans out to every
provider it is given, then merges and de-duplicates their hits into one result.

Design notes:

* **Order = priority for dedup.** Providers are queried in the order given.
  When two providers return the same person/company, the FIRST provider's hit
  wins and later duplicates are dropped — so pass the richest source (Apollo)
  first, the best-effort ones (scraping) after.
* **A provider error is not fatal.** One source failing (no API key, network,
  quota) must not sink the others. Errors are collected and only surfaced when
  EVERY provider failed and no hits were produced at all.
* **`provider` reflects what actually contributed.** The merged result is
  tagged with the providers that returned at least one hit (e.g. ``apollo+
  scraping``), so callers/tags stay honest about where the data came from.
"""
from __future__ import annotations

import logging

from ...application.dto.external import (
    ProspectFilters,
    ProspectHit,
    ProspectSearchResult,
)
from ...application.ports.prospect_search import ProspectSearchPort

logger = logging.getLogger("prospeccion.search")


class CompositeProspectSearch(ProspectSearchPort):
    """Aggregate several ``ProspectSearchPort`` providers into one result."""

    def __init__(self, providers: list[ProspectSearchPort]) -> None:
        # Keep only real providers; a None slot (e.g. a disabled source) would
        # crash the fan-out for no benefit.
        self._providers = [p for p in providers if p is not None]

    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        if not self._providers:
            return ProspectSearchResult(
                provider="none",
                error="No hay proveedores de búsqueda configurados.",
            )
        if len(self._providers) == 1:
            # Nothing to merge — return the sole provider's result verbatim so
            # its own error/paging semantics are preserved unchanged.
            return self._providers[0].search(filters)

        merged: list[ProspectHit] = []
        seen: set[str] = set()
        contributing: list[str] = []
        errors: list[str] = []
        total = 0

        for provider in self._providers:
            try:
                result = provider.search(filters)
            except Exception as exc:  # a provider must never sink the others
                logger.warning("prospect provider crashed: %s", exc)
                errors.append(str(exc))
                continue

            if result.error:
                # Collect it, but keep going — the next provider may deliver.
                errors.append(result.error)
            if not result.hits:
                continue

            name = result.provider or "?"
            added = 0
            for hit in result.hits:
                key = self._dedup_key(hit)
                if key in seen:
                    continue
                seen.add(key)
                merged.append(hit)
                added += 1
            if added:
                contributing.append(name)
                # Providers report their own page's total; summing them is the
                # closest honest estimate of the combined result size.
                total += result.total or added

        if not merged:
            # Every source came back empty. Surface why, joining each source's
            # reason so the operator sees the full picture (e.g. Apollo quota +
            # scraping blocked), not just the first failure.
            reason = " | ".join(dict.fromkeys(errors)) or (
                "Ninguna fuente devolvió resultados."
            )
            return ProspectSearchResult(provider="none", error=reason)

        return ProspectSearchResult(
            hits=merged,
            total=max(total, len(merged)),
            page=filters.page,
            provider="+".join(dict.fromkeys(contributing)) or "composite",
        )

    @staticmethod
    def _dedup_key(hit: ProspectHit) -> str:
        """Identity of a hit for de-duplication across providers.

        Prefer the strongest identifiers (email, LinkedIn URL) so the same
        person from two sources collapses to one. Fall back to name+company so
        near-duplicates without contact data still merge.
        """
        if hit.email:
            return f"email:{hit.email.strip().lower()}"
        if hit.linkedin_url:
            return f"li:{hit.linkedin_url.strip().lower().rstrip('/')}"
        name = (hit.name or "").strip().lower()
        company = (hit.company or hit.company_domain or "").strip().lower()
        return f"nc:{name}|{company}"
