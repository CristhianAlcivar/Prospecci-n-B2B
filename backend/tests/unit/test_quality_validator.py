"""Validador de calidad del primer contacto + orquestación redactor/validador."""
from __future__ import annotations

from app.application.agents.outreach_account_agent import AccountOutreach, OutreachRecipient
from app.application.agents.quality_validator import OutreachQualityValidator
from app.application.use_cases.account_outreach import GenerateAccountOutreach
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.llm.fake import FakeLLM

GOOD = {
    "email_subject": "Idea para la atención de Acme",
    "email_body": "Hola Carla, vi que Acme atiende por voz y WhatsApp por separado. ¿Te parece si lo vemos 15 minutos?",
    "linkedin": "Hola Carla, sigo a Acme y su operación de atención. ¿Conectamos?",
    "call_script": "Apertura: Hola Carla, te llamo de SETEINFO.",
}


def _v(**kw):
    return OutreachQualityValidator(None).validate(
        {**GOOD, **kw}, company_name="Acme", evidence="Acme tiene 300 agentes", recipient_name="Carla Ruiz"
    )


def test_clean_draft_is_approved():
    r = _v()
    assert r.verdict == "aprobado" and r.score == 100 and r.issues == []


def test_invented_figure_is_an_error_but_known_one_is_not():
    assert any("40%" in i.message for i in _v(email_body=GOOD["email_body"] + " Bajamos el AHT un 40%.").errors)
    assert not _v(email_body=GOOD["email_body"] + " Con sus 300 agentes…").errors


def test_placeholder_and_long_linkedin_are_errors():
    r = _v(email_body="Hola [Nombre], ¿hablamos?", linkedin="Hola Carla " + "x" * 320)
    fields = {(i.field, i.severity) for i in r.issues}
    assert ("email", "error") in fields and ("linkedin", "error") in fields
    assert r.verdict == "rechazado"


def test_wrong_greeting_and_spam_are_flagged():
    r = OutreachQualityValidator(None).validate(
        {**GOOD, "email_body": "Hola Bruno, resultado garantizado. ¿Hablamos?"},
        company_name="Acme",
        recipient_name="Carla Ruiz",
        other_names=["Bruno Paz"],
    )
    msgs = " ".join(i.message for i in r.issues)
    assert "Bruno" in msgs and "garantizado" in msgs


def test_simulated_reviewer_is_ignored():
    r = OutreachQualityValidator(FakeLLM()).validate(GOOD, company_name="Acme")
    assert r.reviewed_by == ["reglas"]


class _Writer:
    """Primera versión con una cifra inventada; la segunda la corrige."""

    model_name = "anthropic:claude-x"

    def __init__(self):
        self.calls = []

    def generate(self, company, recipient=None, feedback=None):
        self.calls.append((recipient, feedback))
        body = GOOD["email_body"] if feedback else GOOD["email_body"] + " Bajamos costos 35%."
        return AccountOutreach(GOOD["email_subject"], body, GOOD["linkedin"], GOOD["call_script"], evidence="")


class _Repo:
    def __init__(self, c):
        self.c = c

    def get(self, _):
        return self.c

    def update(self, c):
        self.c = c


def test_orchestrator_rewrites_once_with_validator_feedback():
    company = TargetCompany(
        workspace_id="ws", domain="acme.ec", name="Acme", pain_hypothesis="p", value_hypothesis="v"
    )
    writer = _Writer()
    uc = GenerateAccountOutreach(_Repo(company), None, writer, validator=OutreachQualityValidator(None))
    out = uc.execute("ws", company.id)

    assert len(writer.calls) == 2 and writer.calls[1][1]  # segunda vuelta con correcciones
    assert out.outreach["quality"]["verdict"] == "aprobado"
    assert "35%" not in out.outreach["email_body"]
    agents = [s["agent"] for s in out.outreach["trace"]]
    assert agents == ["redactor", "validador", "redactor (corrección)"]


def test_recipient_shapes_prompt():
    from app.application.agents.outreach_account_agent import ConsultiveOutreachAgent

    agent = ConsultiveOutreachAgent(FakeLLM())
    company = TargetCompany(workspace_id="ws", domain="acme.ec", name="Acme")
    rec = OutreachRecipient("Diego León", "Gerente de Tecnología", "Decisor técnico", "integración y seguridad")
    prompt, _ev = agent._prompt(company, rec, ["[email] Cita una cifra"])
    assert "## DESTINATARIO" in prompt and "Diego León" in prompt and "integración" in prompt
    assert "CORRECCIONES DEL REVISOR" in prompt
    out = agent.generate(company, rec)
    assert out.email_body.startswith("Hola Diego")
