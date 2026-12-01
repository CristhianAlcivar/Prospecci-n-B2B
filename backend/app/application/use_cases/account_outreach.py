"""Primer contacto de una cuenta, orquestado entre agentes:

1. **Brief** (``ConsultiveHypothesisAgent``) si falta: dolor, valor, preguntas.
2. **Destinatario** del mapa de decisores: la persona pedida o, si no se pide
   ninguna, el primer contacto sugerido. Su rol decide el ángulo.
3. **Redactor** (``ConsultiveOutreachAgent``): correo, LinkedIn y guion.
4. **Validador** (``OutreachQualityValidator``, idealmente otro modelo): reglas
   + revisión. Si encuentra errores, el redactor hace UNA segunda versión con
   esas correcciones y se queda la mejor de las dos.

Cada paso deja una línea en ``outreach["trace"]`` (qué agente, qué modelo,
qué pasó) para que el comercial vea quién escribió y quién revisó.
"""
from __future__ import annotations

from ...domain.clock import utcnow
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ..agents.consultive_agent import ConsultiveHypothesisAgent
from ..agents.outreach_account_agent import ConsultiveOutreachAgent, OutreachRecipient
from ..agents.quality_validator import OutreachQualityValidator
from ..errors import NotFoundError
from .buying_committee import GetBuyingCommittee


class GenerateAccountOutreach:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        hypothesis_agent: ConsultiveHypothesisAgent,
        outreach_agent: ConsultiveOutreachAgent,
        *,
        committee: GetBuyingCommittee | None = None,
        validator: OutreachQualityValidator | None = None,
    ) -> None:
        self._companies = companies
        self._hypothesis = hypothesis_agent
        self._outreach = outreach_agent
        self._committee = committee
        self._validator = validator

    def execute(
        self,
        workspace_id: str,
        company_id: str,
        *,
        person_id: str | None = None,
        product_key: str | None = None,
    ) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")
        trace: list[dict] = []

        # The outreach is grounded in the brief — fill it if it's empty.
        if not company.pain_hypothesis or not company.value_hypothesis:
            hyp = self._hypothesis.generate(company)
            company.pain_hypothesis = hyp.pain
            company.value_hypothesis = hyp.value
            company.discovery_questions = hyp.questions
            company.brief_generated_at = company.brief_generated_at or utcnow()
            trace.append(_step("brief", _model(self._hypothesis), "Generó dolor, valor y preguntas."))

        recipient, member, others, committee = self._recipient(
            workspace_id, company_id, person_id, product_key
        )
        if member is not None:
            trace.append(
                _step(
                    "mapa de decisores",
                    "reglas",
                    f"Destinatario: {member.name} ({member.role_label})"
                    + ("" if person_id else " — primer contacto sugerido") + ".",
                )
            )

        out = self._outreach.generate(company, recipient)
        trace.append(_step("redactor", self._outreach.model_name, "Plantilla (el modelo no respondió)." if out.from_template else "Primera versión."))

        report = None
        if self._validator is not None:
            report = self._validate(out, company, recipient, member, others)
            trace.append(_step("validador", " + ".join(report.reviewed_by), f"{report.verdict} · {report.score}/100"))
            if report.errors and not out.from_template:
                retry = self._outreach.generate(company, recipient, feedback=report.feedback())
                retry_report = self._validate(retry, company, recipient, member, others)
                kept = retry_report.score >= report.score and not retry.from_template
                trace.append(
                    _step(
                        "redactor (corrección)",
                        self._outreach.model_name,
                        f"Segunda versión con {len(report.issues)} observación(es): "
                        f"{retry_report.score}/100 — "
                        + ("se queda esta." if kept else "se conserva la primera."),
                    )
                )
                if kept:
                    out, report = retry, retry_report

        company.outreach = {
            **out.as_dict(),
            "recipient": _recipient_dict(member, committee),
            "quality": report.as_dict() if report else None,
            "trace": trace,
        }
        company.outreach_generated_at = utcnow()
        company.touch()
        self._companies.update(company)
        return company

    # --- helpers ---------------------------------------------------------------
    def _recipient(self, workspace_id, company_id, person_id, product_key):
        if self._committee is None:
            if person_id:
                raise NotFoundError("El mapa de decisores no está disponible")
            return None, None, [], None
        committee = self._committee.execute(workspace_id, company_id, product_key)
        target = person_id or committee.first_contact_id
        if not target:
            return None, None, [m.name for m in committee.members], committee
        member = committee.member(target)
        if member is None:
            raise NotFoundError(f"Person {person_id} not found in this company")
        recipient = OutreachRecipient(
            name=member.name, title=member.title, role_label=member.role_label, angle=member.angle
        )
        others = [m.name for m in committee.members if m.person_id != member.person_id]
        return recipient, member, others, committee

    def _validate(self, out, company, recipient, member, others):
        return self._validator.validate(
            out.as_dict(),
            company_name=company.name,
            evidence=out.evidence,
            recipient_name=recipient.name if recipient else None,
            recipient_role=member.role_label if member else None,
            other_names=others,
        )


def _model(agent) -> str:
    llm = getattr(agent, "_llm", None)
    return getattr(llm, "name", "?")


def _step(agent: str, model: str, detail: str) -> dict:
    return {"agent": agent, "model": model, "detail": detail}


def _recipient_dict(member, committee) -> dict | None:
    if member is None:
        return None
    return {
        "product_key": committee.product_key,
        "product_name": committee.product_name,
        "person_id": member.person_id,
        "name": member.name,
        "title": member.title,
        "role": member.role,
        "role_label": member.role_label,
        "angle": member.angle,
    }
