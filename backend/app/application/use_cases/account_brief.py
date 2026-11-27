"""Generate an account's sales brief: A+/A/B/C score + consultative hypothesis
(probable pain, value hypothesis, 3 discovery questions). The score is pure and
recomputed on read; the LLM hypothesis is generated here and persisted."""
from __future__ import annotations

from .. import progress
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
        return self._scoring.for_company(company)

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        progress.step(
            "Arma la ficha de venta con lo investigado",
            agent="enfoque",
            detail=[
                "Usa: resumen de la investigación, señales de compra y tecnología detectada",
                "Produce: dolor probable, hipótesis de valor y preguntas de descubrimiento",
            ],
        )
        hyp = self._agent.generate(company)
        progress.done(
            "enfoque", "Ficha de venta lista", detail=[f"Dolor probable: {hyp.pain}"]
        )
        company.pain_hypothesis = hyp.pain
        company.value_hypothesis = hyp.value
        company.discovery_questions = hyp.questions
        company.brief_generated_at = utcnow()
        company.touch()
        self._companies.update(company)
        return company
