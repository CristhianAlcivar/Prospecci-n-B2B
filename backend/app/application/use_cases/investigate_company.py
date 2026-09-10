"""InvestigateCompany — one click that runs the scraping-backed agents over an
existing company and persists everything they found, including the *evidence*
(which pages were read) so the UI can show what was scraped and where each
insight came from.

Runs two passes, both best-effort (offline-safe with the FakeLLM / no web):
  1. deep research over the company's own site + web mentions (CompanyResearchAgent)
  2. buy-signal detection from hiring/expansion/transformation web searches

All writes happen in a single repository update.
"""
from __future__ import annotations

from ...domain.clock import utcnow
from ...domain.entities.company_person import CompanyPerson
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.interest_filter_repository import InterestFilterRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ..agents.buy_signal_agent import BuySignalAgent
from ..agents.company_research_agent import CompanyResearchAgent
from ..agents.people_scrape_agent import PeopleScrapeAgent
from ..errors import NotFoundError
from ..evidence import merge_evidence


class InvestigateCompany:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        research_agent: CompanyResearchAgent,
        buy_signal_agent: BuySignalAgent,
        interest_filters: InterestFilterRepository | None = None,
        people_agent: PeopleScrapeAgent | None = None,
        people: CompanyPersonRepository | None = None,
    ) -> None:
        self._companies = companies
        self._research = research_agent
        self._signals = buy_signal_agent
        self._filters = interest_filters
        self._people_agent = people_agent
        self._people = people

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        research_evidence: list[dict] = []
        # 1) Deep research over the company's own site + web mentions.
        research = self._research.research_company(
            company, filter_summary=self._filter_summary(workspace_id)
        )
        if research is not None:
            company.research_summary = research.summary
            company.fit_score = research.fit_score
            company.fit_reason = research.fit_reason
            company.suggested_approach = research.suggested_approach
            if research.industry and not company.industry:
                company.industry = research.industry
            company.researched_at = utcnow()
            research_evidence = research.evidence

        # 2) Buy signals (hiring / expansion / transformation / problems).
        signals = self._signals.detect(company)
        company.buy_signals = [s.as_dict() for s in signals.signals]
        company.signal_score = signals.score
        company.signals_summary = signals.summary
        company.signals_checked_at = utcnow()

        # 3) Consolidate the evidence both passes actually read.
        merged = merge_evidence(research_evidence, signals.evidence)
        if merged:
            company.research_evidence = merged
            company.evidence_collected_at = utcnow()

        company.touch()
        self._companies.update(company)

        # 4) Pull officials/team mentioned on public pages into the roster.
        self._scrape_people(company)
        return company

    def _scrape_people(self, company: TargetCompany) -> None:
        if self._people_agent is None or self._people is None:
            return
        found = self._people_agent.extract(company)
        if not found:
            return
        existing = {
            p.name.strip().lower() for p in self._people.list_by_company(company.id)
        }
        new_people = [
            CompanyPerson(
                workspace_id=company.workspace_id,
                company_id=company.id,
                name=sp.name,
                title=sp.title,
                source="web",
                details={"source_url": sp.source_url} if sp.source_url else {},
            )
            for sp in found
            if sp.name.strip().lower() not in existing
        ]
        if new_people:
            self._people.add_people(company.id, new_people)

    def _filter_summary(self, workspace_id: str) -> str:
        if self._filters is None:
            return ""
        flt = self._filters.get_for_workspace(workspace_id)
        if flt is None:
            return ""
        parts: list[str] = []
        if flt.keywords:
            parts.append(flt.keywords)
        if flt.industries:
            parts.append("industrias: " + ", ".join(flt.industries))
        if flt.org_locations:
            parts.append("ubicaciones: " + ", ".join(flt.org_locations))
        return " · ".join(parts)
