"""Weekly discovery from the SuperCías registry: surface a fresh batch of
ICP-matching Ecuadorian companies that AREN'T prospected yet, so every week
the salesperson gets DIFFERENT accounts (deduped, biggest-by-revenue first).

Lightweight on purpose: it only carries the registry data (name, industry,
employees, revenue) — no domain lookup or Apollo calls. The website + people
are resolved on demand when the user enriches the ones they like.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.clock import utcnow
from ..client_exclusion import ExclusionProvider
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.ec_company_repository import (
    EcCompanyFilter,
    EcCompanyRepository,
)
from ...domain.repositories.interest_filter_repository import InterestFilterRepository
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)

logger = logging.getLogger("prospeccion.discover_registry")


@dataclass
class DiscoverSummary:
    discovered: int = 0
    names: list[str] = field(default_factory=list)
    message: str = ""


def _min_employees(interest_filter) -> int:
    """ICP threshold from the interest filter's employee ranges (default 50)."""
    for rng in interest_filter.employee_ranges or []:
        digits = "".join(ch for ch in str(rng).split(",")[0] if ch.isdigit())
        if digits:
            return int(digits)
    return 50


class DiscoverFromRegistry:
    def __init__(
        self,
        ec_companies: EcCompanyRepository,
        target_companies: TargetCompanyRepository,
        interest_filters: InterestFilterRepository,
        exclusion: ExclusionProvider | None = None,
    ) -> None:
        self._ec = ec_companies
        # Current clients never enter the weekly batch of new accounts.
        self._exclusion = exclusion
        self._targets = target_companies
        self._filters = interest_filters

    def execute(self, workspace_id: str, *, limit: int = 10) -> DiscoverSummary:
        flt = self._filters.get_for_workspace(workspace_id)
        min_emp = _min_employees(flt) if flt else 50

        # Already-prospected → don't surface again (this is what makes the
        # weekly batch DIFFERENT each time).
        existing = self._targets.list(
            TargetCompanyFilter(workspace_id=workspace_id, limit=2000)
        )
        seen_rucs = {
            (c.firmographics or {}).get("supercias", {}).get("ruc")
            for c in existing
        }
        seen_names = {c.name.strip().lower() for c in existing}

        query = EcCompanyFilter(
            min_employees=min_emp,
            has_financials=True,
            order_by="revenue",
            descending=True,
            limit=max(limit * 20, 200),
        )
        if self._exclusion is not None:
            query = self._exclusion(workspace_id).apply(query)
        candidates = self._ec.list(query)

        discovered: list[TargetCompany] = []
        for ec in candidates:
            if len(discovered) >= limit:
                break
            if ec.ruc in seen_rucs or ec.name.strip().lower() in seen_names:
                continue
            seen_rucs.add(ec.ruc)
            seen_names.add(ec.name.strip().lower())
            discovered.append(self._to_target(workspace_id, ec))

        for company in discovered:
            self._targets.add(company)

        names = [c.name for c in discovered]
        msg = (
            f"{len(discovered)} empresas nuevas del registro (≥{min_emp} empleados)."
            if discovered
            else "No hay más empresas nuevas que cumplan el ICP por ahora."
        )
        return DiscoverSummary(discovered=len(discovered), names=names, message=msg)

    @staticmethod
    def _to_target(workspace_id: str, ec) -> TargetCompany:
        return TargetCompany(
            workspace_id=workspace_id,
            domain="",  # resolved on demand when the user enriches it
            name=ec.name,
            industry=ec.activity[:120] if ec.activity else None,
            employee_count=ec.employees,
            size=str(ec.employees) if ec.employees else None,
            annual_revenue=f"US$ {ec.revenue:,.0f}" if ec.revenue else None,
            source_filter="SuperCías (semanal)",
            firmographics={
                "supercias": {
                    "ruc": ec.ruc,
                    "province": ec.province,
                    "employees": ec.employees,
                    "fiscal_year": ec.fiscal_year,
                    "revenue": ec.revenue,
                    "net_profit": ec.net_profit,
                    "ciiu": ec.ciiu_code,
                }
            },
            discovered_at=utcnow(),
        )
