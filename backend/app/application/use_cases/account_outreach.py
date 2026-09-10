"""Generate a company's first-contact outreach (email + LinkedIn + call
script) from its consultative brief. If the brief is missing, generate it
first so the messages have material to work from."""
from __future__ import annotations

from ...domain.clock import utcnow
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ..agents.consultive_agent import ConsultiveHypothesisAgent
from ..agents.outreach_account_agent import ConsultiveOutreachAgent
from ..errors import NotFoundError


class GenerateAccountOutreach:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        hypothesis_agent: ConsultiveHypothesisAgent,
        outreach_agent: ConsultiveOutreachAgent,
    ) -> None:
        self._companies = companies
        self._hypothesis = hypothesis_agent
        self._outreach = outreach_agent

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        # The outreach is grounded in the brief — fill it if it's empty.
        if not company.pain_hypothesis or not company.value_hypothesis:
            hyp = self._hypothesis.generate(company)
            company.pain_hypothesis = hyp.pain
            company.value_hypothesis = hyp.value
            company.discovery_questions = hyp.questions
            company.brief_generated_at = company.brief_generated_at or utcnow()

        out = self._outreach.generate(company)
        company.outreach = out.as_dict()
        company.outreach_generated_at = utcnow()
        company.touch()
        self._companies.update(company)
        return company
