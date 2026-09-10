"""Unit tests for the consultative-hypothesis agent (offline + JSON)."""
from __future__ import annotations

from app.application.agents.consultive_agent import ConsultiveHypothesisAgent
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return self._reply


def _company(**kw) -> TargetCompany:
    return TargetCompany(
        workspace_id="ws1", domain="acme.com", name="Acme", **kw
    )


def test_fallback_template_for_competitor_is_usable():
    company = _company(tech_category="competitor", technologies=["Five9"])
    hyp = ConsultiveHypothesisAgent(FakeLLM()).generate(company)

    assert "Five9" in hyp.pain
    assert "Genesys" in hyp.value
    assert len(hyp.questions) == 3


def test_llm_json_is_parsed():
    reply = (
        '{"dolor":"Atención fragmentada entre voz y WhatsApp.",'
        '"hipotesis_valor":"Genesys Cloud unifica los canales.",'
        '"preguntas":["¿Cómo miden CSAT?","¿Qué canales usan?","¿Cuántos agentes son?"]}'
    )
    hyp = ConsultiveHypothesisAgent(_StubLLM(reply)).generate(_company(tech_category="none"))

    assert hyp.pain.startswith("Atención fragmentada")
    assert "unifica" in hyp.value
    assert hyp.questions == ["¿Cómo miden CSAT?", "¿Qué canales usan?", "¿Cuántos agentes son?"]


def test_incomplete_json_falls_back_to_template():
    # Missing value + too few questions → template (still usable).
    hyp = ConsultiveHypothesisAgent(_StubLLM('{"dolor":"algo"}')).generate(
        _company(tech_category="none")
    )
    assert hyp.value  # filled by template
    assert len(hyp.questions) == 3
