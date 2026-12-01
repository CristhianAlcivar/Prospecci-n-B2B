"""Orquestación multimodelo: rutas por agente, cadena de respaldo y URLs."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.application.ports.llm import LLMPort
from app.infrastructure.llm import router as router_mod
from app.infrastructure.llm.fake import FakeLLM
from app.infrastructure.llm.router import (
    ChainLLM,
    LLMRouter,
    RouteConfigError,
    RouteSpec,
    parse_chain,
    parse_routes,
)


class _LLM(LLMPort):
    def __init__(self, name, fail=False):
        self._name, self.fail, self.calls = name, fail, 0

    @property
    def name(self):
        return self._name

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.calls += 1
        if self.fail:
            raise TimeoutError("caído")
        return f"respuesta de {self._name}"


def _settings(**kw):
    base = dict(
        llm_routes="", llm_fallback="", openai_api_key="sk-o", anthropic_api_key="sk-a",
        openai_base_url=None, anthropic_base_url=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_parse_routes_and_chain():
    routes = parse_routes("research=anthropic:claude-x|openai:gpt-y; validator=openai:gpt-y")
    assert routes["research"] == [RouteSpec("anthropic", "claude-x"), RouteSpec("openai", "gpt-y")]
    assert routes["validator"] == [RouteSpec("openai", "gpt-y")]


@pytest.mark.parametrize("bad", ["nadie=openai:x", "research=gemini:x", "research=openai", "research"])
def test_invalid_routes_fail_loudly(bad):
    with pytest.raises(RouteConfigError):
        parse_routes(bad)


def test_chain_falls_back_and_records_who_answered():
    a, b = _LLM("anthropic:x", fail=True), _LLM("openai:y")
    chain = ChainLLM([a, b])
    assert chain.complete("hola") == "respuesta de openai:y"
    assert chain.last_used == "openai:y"
    assert chain.name == "anthropic:x → openai:y"


def test_chain_raises_when_every_model_fails():
    with pytest.raises(RuntimeError, match="Todos los modelos"):
        ChainLLM([_LLM("a", fail=True), _LLM("b", fail=True)]).complete("x")


def test_router_assigns_models_per_agent(monkeypatch):
    built = []

    def _build(spec, settings):
        built.append((spec.label, settings.anthropic_base_url if spec.provider == "anthropic" else settings.openai_base_url))
        return _LLM(spec.label)

    monkeypatch.setattr(router_mod, "build_provider_llm", _build)
    r = LLMRouter(
        _settings(
            llm_routes="research=anthropic:claude-x|openai:gpt-y;validator=openai:gpt-y",
            anthropic_base_url="https://gw.interno/anthropic",
        ),
        default=_LLM("openai:default"),
    )
    assert r.for_agent("research").name == "anthropic:claude-x → openai:gpt-y"
    assert r.for_agent("validator").name == "openai:gpt-y"
    assert r.for_agent("brief").name == "openai:default"  # sin ruta → por defecto
    assert ("anthropic:claude-x", "https://gw.interno/anthropic") in built
    assert r.status()["research"].startswith("anthropic:claude-x")


def test_route_without_api_key_is_dropped_not_swapped():
    r = LLMRouter(
        _settings(llm_routes="validator=anthropic:claude-x", anthropic_api_key=""),
        default=_LLM("openai:default"),
    )
    assert r.for_agent("validator").name == "openai:default"


def test_simulated_default_is_never_wrapped():
    fake = FakeLLM()
    r = LLMRouter(_settings(llm_fallback="openai:gpt-y"), default=fake)
    assert r.default is fake and r.default.is_simulated


def test_real_adapters_receive_base_url(monkeypatch):
    seen = {}

    class _FakeOpenAI:
        def __init__(self, **kw):
            seen.update(kw)

    import openai

    monkeypatch.setattr(openai, "OpenAI", _FakeOpenAI)
    llm = router_mod.build_provider_llm(
        RouteSpec("openai", "gpt-y"), _settings(openai_base_url="https://proxy.local/v1/")
    )
    assert llm.name == "openai:gpt-y"
    assert seen == {"api_key": "sk-o", "base_url": "https://proxy.local/v1"}
