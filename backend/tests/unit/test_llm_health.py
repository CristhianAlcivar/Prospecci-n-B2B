"""Unit tests for the LLM selection at the composition root.

The bug these cover: the container used to fall back to FakeLLM in silence
whenever the provider key was missing or the SDK failed. The pipeline stayed
"green" while persisting INVENTED text as `research_summary`, so nobody could
tell a real investigation from a made-up one. The fallback must therefore be
(a) detectable programmatically, and (b) loud in the logs — without ever
leaking the API key it was complaining about.
"""
from __future__ import annotations

import logging

import pytest

from app.config.settings import Settings
from app.container import (
    LLM_REASON_CONFIGURED_FAKE,
    LLM_REASON_MISSING_API_KEY,
    LLM_REASON_PROVIDER_ERROR,
    LLM_REASON_REAL,
    resolve_llm,
)
from app.infrastructure.llm.fake import FakeLLM

# The real backend/.env carries a live OPENAI_API_KEY; loading it here would
# make these tests depend on the developer's machine (and drag a real secret
# into the assertions). _env_file=None pins the config to what each test says.
def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


class _StubLLM:
    name = "stub:real-model"

    def __init__(self, api_key: str, model: str = "") -> None:
        self.api_key = api_key

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return "respuesta real"


def test_default_fake_provider_is_reported_as_simulated():
    sel = resolve_llm(_settings(llm_provider="fake"))

    assert isinstance(sel.llm, FakeLLM)
    assert sel.simulated is True
    assert sel.reason == LLM_REASON_CONFIGURED_FAKE


def test_missing_api_key_falls_back_but_is_flagged_simulated():
    # The silent-corruption path: provider asked for real research, no key.
    sel = resolve_llm(_settings(llm_provider="openai", openai_api_key=None))

    assert isinstance(sel.llm, FakeLLM)
    assert sel.simulated is True
    assert sel.reason == LLM_REASON_MISSING_API_KEY


def test_whitespace_only_api_key_counts_as_missing():
    sel = resolve_llm(_settings(llm_provider="openai", openai_api_key="   "))

    assert sel.simulated is True
    assert sel.reason == LLM_REASON_MISSING_API_KEY


def test_missing_api_key_still_boots():
    """Offline dev and the test suite depend on booting without a key."""
    sel = resolve_llm(_settings(llm_provider="anthropic", anthropic_api_key=None))

    assert sel.llm.complete("hola") != ""  # usable, just not real


def test_real_provider_is_not_flagged_simulated(monkeypatch):
    monkeypatch.setattr("app.infrastructure.llm.openai_llm.OpenAILLM", _StubLLM)

    sel = resolve_llm(_settings(llm_provider="openai", openai_api_key="sk-test-key"))

    assert sel.simulated is False
    assert sel.reason == LLM_REASON_REAL
    assert sel.status["model"] == "stub:real-model"


def test_provider_error_falls_back_and_is_flagged_simulated(monkeypatch):
    def _boom(api_key, model=""):
        raise RuntimeError("openai not installed")

    monkeypatch.setattr("app.infrastructure.llm.openai_llm.OpenAILLM", _boom)

    sel = resolve_llm(_settings(llm_provider="openai", openai_api_key="sk-test-key"))

    assert isinstance(sel.llm, FakeLLM)
    assert sel.simulated is True
    assert sel.reason == LLM_REASON_PROVIDER_ERROR
    assert sel.error_type == "RuntimeError"


def test_silent_fallback_shouts_at_error_level(caplog):
    with caplog.at_level(logging.WARNING, logger="prospeccion.container"):
        resolve_llm(_settings(llm_provider="openai", openai_api_key=None))

    records = [r for r in caplog.records if "SIMULADO" in r.message]
    assert records, "el fallback a FakeLLM debe dejar rastro en el log"
    # An unintended fallback is a misconfiguration, not a nicety: ERROR.
    assert records[0].levelno == logging.ERROR
    assert "TEXTO INVENTADO" in records[0].getMessage()


def test_explicit_fake_warns_but_does_not_error(caplog):
    with caplog.at_level(logging.WARNING, logger="prospeccion.container"):
        resolve_llm(_settings(llm_provider="fake"))

    records = [r for r in caplog.records if "SIMULADO" in r.message]
    assert records
    assert records[0].levelno == logging.WARNING


def test_real_provider_does_not_shout(monkeypatch, caplog):
    monkeypatch.setattr("app.infrastructure.llm.openai_llm.OpenAILLM", _StubLLM)

    with caplog.at_level(logging.WARNING, logger="prospeccion.container"):
        resolve_llm(_settings(llm_provider="openai", openai_api_key="sk-test-key"))

    assert not [r for r in caplog.records if "SIMULADO" in r.message]


def test_failure_never_leaks_the_api_key(monkeypatch, caplog):
    """SDK errors can echo the failing request back; the key must not ride
    along into the logs or into the status the UI will eventually read."""
    secret = "sk-super-secret-value-123"

    def _boom(api_key, model=""):
        raise RuntimeError(f"401 unauthorized for key {api_key}")

    monkeypatch.setattr("app.infrastructure.llm.openai_llm.OpenAILLM", _boom)

    with caplog.at_level(logging.DEBUG, logger="prospeccion.container"):
        sel = resolve_llm(_settings(llm_provider="openai", openai_api_key=secret))

    assert secret not in caplog.text
    assert secret not in repr(sel.status)
    assert secret not in sel.reason


def test_strict_mode_refuses_to_boot_with_a_simulated_llm():
    with pytest.raises(RuntimeError, match="LLM_ALLOW_SIMULATED"):
        resolve_llm(
            _settings(
                llm_provider="openai", openai_api_key=None, llm_allow_simulated=False
            )
        )


def test_strict_mode_allows_a_real_provider(monkeypatch):
    monkeypatch.setattr("app.infrastructure.llm.openai_llm.OpenAILLM", _StubLLM)

    sel = resolve_llm(
        _settings(
            llm_provider="openai",
            openai_api_key="sk-test-key",
            llm_allow_simulated=False,
        )
    )

    assert sel.simulated is False
