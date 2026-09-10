"""Generate an account's sales brief: A+/A/B/C score + consultative hypothesis
(probable pain, value hypothesis, 3 discovery questions). The score is pure and
recomputed on read; the LLM hypothesis is generated here and persisted."""
from __future__ import annotations

from ...domain.clock import utcnow
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.account_scoring import AccountScore, AccountScoringPolicy
from ..agents.consultive_agent import ConsultiveHypothesisAgent
from ..errors import NotFoundError


class GenerateAccountBrief:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        scoring: AccountScoringPolicy,
        agent: ConsultiveHypothesisAgent,
    ) -> None:
        self._companies = companies
        self._scoring = scoring
        self._agent = agent

    def score_for(self, company: TargetCompany) -> AccountScore:
        return self._scoring.compute(
            industry=company.industry,
            employees=company.employee_count,
            tech_category=company.tech_category,
            fit_score=company.fit_score,
        )

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        hyp = self._agent.generate(company)
        company.pain_hypothesis = hyp.pain
        company.value_hypothesis = hyp.value
        company.discovery_questions = hyp.questions
        company.brief_generated_at = utcnow()
        company.touch()
        self._companies.update(company)
        return company
