"""Unit tests for the people-from-scraping agent."""
from __future__ import annotations

from app.application.agents.people_scrape_agent import PeopleScrapeAgent
from app.application.ports.web_intel import PageContent, WebIntel
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return self._reply


class _StubWeb:
    def __init__(self, pages):
        self._pages = pages

    def collect(self, domain, *, search_queries=None, max_pages=5):
        return WebIntel(pages=self._pages)


def _company():
    return TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme")


def test_extracts_people_from_pages_and_filters_noise():
    pages = [PageContent(url="https://acme.com/equipo", text="Equipo de Acme", title="Equipo")]
    reply = (
        '{"personas": ['
        '{"nombre": "María Pérez", "cargo": "Gerente General", "fuente": "https://acme.com/equipo"},'
        '{"nombre": "Acme", "cargo": "empresa", "fuente": null},'  # company name → dropped
        '{"nombre": "Juan", "cargo": "CEO"},'  # single token → dropped
        '{"nombre": "Luis Vega", "cargo": "CTO"}'
        ']}'
    )
    people = PeopleScrapeAgent(_StubLLM(reply), web_intel=_StubWeb(pages)).extract(_company())

    names = [p.name for p in people]
    assert names == ["María Pérez", "Luis Vega"]  # noise filtered
    assert people[0].title == "Gerente General"
    assert people[0].source_url == "https://acme.com/equipo"


def test_no_web_intel_returns_empty():
    assert PeopleScrapeAgent(FakeLLM(), web_intel=None).extract(_company()) == []


def test_no_pages_returns_empty():
    agent = PeopleScrapeAgent(_StubLLM("{}"), web_intel=_StubWeb([]))
    assert agent.extract(_company()) == []
