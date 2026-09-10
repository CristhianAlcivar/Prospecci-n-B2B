"""Prepare a workspace's accounts so they arrive 'ready to converse' without
manual clicks: generate the consultative brief for the top accounts that lack
one, snapshot each A+/A/B/C band, and flag the ones that moved UP a band since
the last preparation (the weekly 'novedades'/alerts).

Run on demand (POST /companies/prepare) and weekly from the scheduler.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.clock import utcnow
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.services.account_scoring import AccountScoringPolicy
from .account_brief import GenerateAccountBrief

logger = logging.getLogger("prospeccion.prepare")

_BAND_RANK = {"C": 0, "B": 1, "A": 2, "A+": 3}


@dataclass
class BandUpgrade:
    company_id: str
    name: str
    from_band: str
    to_band: str


@dataclass
class PrepareSummary:
    considered: int = 0
    briefs_generated: int = 0
    upgrades: list[BandUpgrade] = field(default_factory=list)


def _rank(band: str | None) -> int:
    return _BAND_RANK.get(band or "", -1)


class PrepareAccounts:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        scoring: AccountScoringPolicy,
        brief: GenerateAccountBrief,
        *,
        default_limit: int = 15,
    ) -> None:
        self._companies = companies
        self._scoring = scoring
        self._brief = brief
        self._default_limit = default_limit

    def execute(self, workspace_id: str, *, limit: int | None = None) -> PrepareSummary:
        limit = limit or self._default_limit
        # Already-contacted accounts are out of the rotation: preparing them
        # would burn LLM credits on a conversation that already happened.
        accounts = self._companies.list(
            TargetCompanyFilter(workspace_id=workspace_id, contacted=False, limit=500)
        )
        scored = [(c, self._band(c)) for c in accounts]
        scored.sort(key=lambda t: _rank(t[1]), reverse=True)

        summary = PrepareSummary(considered=min(len(scored), limit))
        for company, band in scored[:limit]:
            # Detect a band upgrade vs the last snapshot BEFORE refreshing it.
            if company.last_band and _rank(band) > _rank(company.last_band):
                summary.upgrades.append(
                    BandUpgrade(
                        company_id=company.id,
                        name=company.name,
                        from_band=company.last_band,
                        to_band=band,
                    )
                )
            # Fill the consultative brief if it's missing.
            if not company.brief_generated_at:
                try:
                    self._brief.execute(workspace_id, company.id)
                    summary.briefs_generated += 1
                except Exception:  # pragma: no cover - best-effort per account
                    logger.exception("brief generation failed for %s", company.domain)
            # Snapshot the band on the freshest copy.
            current = self._companies.get(company.id) or company
            current.last_band = band
            current.prepared_at = utcnow()
            self._companies.update(current)
        return summary

    def _band(self, company) -> str:
        return self._scoring.compute(
            industry=company.industry,
            employees=company.employee_count,
            tech_category=company.tech_category,
            fit_score=company.fit_score,
            signal_points=(
                company.signal_score if company.signals_checked_at else None
            ),
        ).band
