"""Unit tests for the OpenAI web_search adapter: only rows the tool vouches
for survive, whatever the model writes."""
from __future__ import annotations

from types import SimpleNamespace as NS

from app.infrastructure.external.openai_search import OpenAIWebSearch


def _search(sources: list[str], text: str) -> OpenAIWebSearch:
    response = NS(
        output=[
            NS(type="web_search_call", action=NS(sources=[NS(url=u) for u in sources])),
            NS(type="message", content=[NS(text=text)]),
        ]
    )
    s = OpenAIWebSearch.__new__(OpenAIWebSearch)
    s._model = "m"
    s._client = NS(responses=NS(create=lambda **_: response))
    return s


def test_results_drop_urls_the_tool_did_not_report():
    s = _search(
        ["https://acme.com/equipo?utm_source=openai"],
        '{"resultados": ['
        '{"url": "https://acme.com/equipo", "titulo": "Equipo", "extracto": "Ana Ruiz, CEO"},'
        '{"url": "https://inventada.com/x", "titulo": "Nada", "extracto": null}]}',
    )

    assert s.results("acme equipo") == [
        {"url": "https://acme.com/equipo", "title": "Equipo", "snippet": "Ana Ruiz, CEO"}
    ]


def test_profile_results_keep_only_profiles_whose_title_matches_the_slug():
    ana = "https://ec.linkedin.com/in/ana-ruiz-1a2b"
    luis = "https://ec.linkedin.com/in/luis-vega"
    s = _search(
        [ana, luis, "https://www.linkedin.com/company/acme"],
        '{"resultados": ['
        f'{{"url": "{ana}", "titulo": "Ana Ruiz - Acme | LinkedIn", "extracto": null}},'
        f'{{"url": "{luis}", "titulo": "Pedro Paz - Acme | LinkedIn", "extracto": null}},'
        '{"url": "https://www.linkedin.com/company/acme", "titulo": "Acme", "extracto": null}]}',
    )

    assert [r["url"] for r in s.profile_results('site:linkedin.com/in "Acme"')] == [ana]
