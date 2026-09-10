"""ConsolidateCompany — one action that leaves a company 'ready to converse':
it runs the deep web investigation (research + buy signals + people + evidence)
AND the consultative brief (probable pain / value hypothesis / discovery
questions + A+/A/B/C band) in a single pass, persisting everything.

The expensive web scraping only runs the FIRST time (no evidence yet) or when
``deep=True`` is requested to refresh it. Afterwards the stored intel is reused
and only the brief is recomputed, so re-consolidating is cheap and never repeats
a deep web search unless the user explicitly asks for one.
"""
from __future__ import annotations

from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ..errors import NotFoundError
from .account_brief import GenerateAccountBrief
from .investigate_company import InvestigateCompany


class ConsolidateCompany:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        investigate: InvestigateCompany,
        brief: GenerateAccountBrief,
    ) -> None:
        self._companies = companies
        self._investigate = investigate
        self._brief = brief

    def execute(
        self, workspace_id: str, company_id: str, *, deep: bool = False
    ) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        # Deep web search only the first time, or when explicitly refreshing —
        # this is the slow/costly part (scraping + web searches). Its writes
        # (research, signals, evidence, people) are persisted by the use case.
        if deep or company.evidence_collected_at is None:
            self._investigate.execute(workspace_id, company_id)

        # Always (re)build the consultative brief from the freshest stored intel.
        # Cheap LLM pass — no web scraping — so consolidating again just refreshes
        # the hypothesis without burning another deep search.
        return self._brief.execute(workspace_id, company_id)
