"""Unit tests for the buy-signal agent (Fase 4)."""
from __future__ import annotations

from app.application.agents.buy_signal_agent import BuySignalAgent
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return self._reply


def _company(**kw) -> TargetCompany:
    return TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme", **kw)


def test_parses_signals_and_clamps_score():
    reply = (
        '{"senales":['
        '{"categoria":"contratacion","descripcion":"Busca un Gerente de CX","fuerza":"alta","fuente":"http://x"},'
        '{"categoria":"expansion","descripcion":"Abre sucursal en Cuenca","fuerza":"media"},'
        '{"categoria":"invalida","descripcion":"se ignora","fuerza":"alta"}'
        '],"score_0_30":45,"resumen":"Momento ideal"}'
    )
    res = BuySignalAgent(_StubLLM(reply)).detect(_company())

    assert len(res.signals) == 2  # invalid category dropped
    assert res.signals[0].category == "contratacion"
    assert res.signals[0].strength == "alta"
    assert res.signals[0].source == "http://x"
    assert res.score == 30  # clamped from 45
    assert res.summary == "Momento ideal"


def test_empty_signals_when_none_found():
    res = BuySignalAgent(_StubLLM('{"senales":[],"score_0_30":0,"resumen":""}')).detect(
        _company()
    )
    assert res.signals == []
    assert res.score == 0


def test_fallback_infers_from_competitor_tech():
    company = _company(tech_category="competitor", technologies=["Five9"])
    res = BuySignalAgent(FakeLLM()).detect(company)  # FakeLLM → fallback
    assert len(res.signals) == 1
    assert res.signals[0].category == "transformacion"
    assert "Five9" in res.signals[0].description
    assert 0 < res.score <= 30
