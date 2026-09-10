"""Unit tests for the consultative outreach agent (offline + JSON)."""
from __future__ import annotations

from app.application.agents.outreach_account_agent import ConsultiveOutreachAgent
from app.domain.entities.target_company import KeyContact, TargetCompany
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return self._reply


def _company(**kw) -> TargetCompany:
    return TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme", **kw)


def test_fallback_uses_brief_and_contact():
    company = _company(
        industry="Seguros",
        pain_hypothesis="Canales de atención separados.",
        value_hypothesis="Genesys los unifica.",
        discovery_questions=["¿Qué canales usan?", "¿Cómo miden CSAT?", "¿Qué los frena?"],
        key_contacts=[KeyContact(name="Ana López", title="CX Director")],
    )
    out = ConsultiveOutreachAgent(FakeLLM()).generate(company)

    assert out.email_subject
    assert "Ana" in out.email_body  # personalized to the contact
    assert "Acme" in out.linkedin
    # The call script embeds the discovery questions.
    assert "¿Cómo miden CSAT?" in out.call_script
    assert out.email_body and out.linkedin and out.call_script


def test_llm_json_is_parsed():
    reply = (
        '{"email_asunto":"Atención omnicanal en Acme",'
        '"email_cuerpo":"Hola, vi a Acme...",'
        '"linkedin":"Hola, conectamos?",'
        '"guion_llamada":"Apertura: ..."}'
    )
    out = ConsultiveOutreachAgent(_StubLLM(reply)).generate(_company())
    assert out.email_subject == "Atención omnicanal en Acme"
    assert out.email_body.startswith("Hola, vi a Acme")
    assert out.linkedin == "Hola, conectamos?"


def test_incomplete_json_falls_back():
    # Missing linkedin + call script → template (still complete).
    out = ConsultiveOutreachAgent(_StubLLM('{"email_asunto":"x","email_cuerpo":"y"}')).generate(
        _company()
    )
    assert out.linkedin and out.call_script
