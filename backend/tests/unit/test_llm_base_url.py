"""An empty *_BASE_URL in the environment must not reach the SDK clients.

docker-compose renders ``${OPENAI_BASE_URL:-}`` as ``""``; the OpenAI SDK then
used it verbatim as the endpoint and every call failed with "Connection error"
(the AI filter generator silently fell back to keywords-only).
"""
import pytest

pytest.importorskip("openai")

from app.infrastructure.llm.openai_llm import OpenAILLM, openai_base_url  # noqa: E402


def test_empty_env_base_url_falls_back_to_official_endpoint(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    llm = OpenAILLM("sk-test", "gpt-4o-mini")
    assert str(llm._client.base_url).rstrip("/") == "https://api.openai.com/v1"


def test_configured_base_url_is_kept():
    assert openai_base_url(" https://proxy.local/v1/ ") == "https://proxy.local/v1"


def test_anthropic_empty_env_base_url(monkeypatch):
    pytest.importorskip("anthropic")
    from app.infrastructure.llm.anthropic_llm import AnthropicLLM

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "")
    llm = AnthropicLLM("sk-ant-test")
    assert str(llm._client.base_url).rstrip("/") == "https://api.anthropic.com"
