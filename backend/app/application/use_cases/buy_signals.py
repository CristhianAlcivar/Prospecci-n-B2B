"""Detect a company's buy signals (Fase 4) and persist them + the 0-30 signal
score that the account scoring uses in place of the technographic proxy."""
from __future__ import annotations

from ...domain.clock import utcnow
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ..agents.buy_signal_agent import BuySignalAgent
from ..errors import NotFoundError
from ..evidence import merge_evidence


class DetectBuySignals:
    def __init__(
        self, companies: TargetCompanyRepository, agent: BuySignalAgent
    ) -> None:
        self._companies = companies
        self._agent = agent

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        result = self._agent.detect(company)
        company.buy_signals = [s.as_dict() for s in result.signals]
        company.signal_score = result.score
        company.signals_summary = result.summary
        company.signals_checked_at = utcnow()
        if result.evidence:
            company.research_evidence = merge_evidence(
                company.research_evidence, result.evidence
            )
            company.evidence_collected_at = utcnow()
        company.touch()
        self._companies.update(company)
        return company
