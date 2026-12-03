"""Unit tests for the people-from-scraping agent."""
from __future__ import annotations

from app.application.agents.people_scrape_agent import PeopleScrapeAgent
from app.application.ports.web_intel import PageContent, SearchHit, WebIntel
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        return self._reply


class _StubWeb:
    def __init__(self, pages, profiles=()):
        self._pages = pages
        self._profiles = list(profiles)

    def collect(self, domain, *, search_queries=None, max_pages=5):
        return WebIntel(pages=self._pages)

    def profile_hits(self, queries, *, limit=10):
        return self._profiles

    def person_hits(self, queries, *, limit=6):
        return [list(getattr(self, "person", {}).get(q.split('"')[1], [])) for q in queries]


def _company():
    return TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme")


def test_extracts_people_from_pages_and_filters_noise():
    pages = [
        PageContent(
            url="https://acme.com/equipo",
            text="Equipo de Acme: Maria Perez, Gerente General. Luis Vega, CTO. Juan, CEO.",
            title="Equipo",
        )
    ]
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


def test_drops_names_absent_from_the_evidence():
    pages = [PageContent(url="https://acme.com/equipo", text="Ana Ruiz, Gerente Comercial")]
    reply = (
        '{"personas": ['
        '{"nombre": "Ana Ruiz", "cargo": "Gerente Comercial"},'
        '{"nombre": "Pedro Inventado", "cargo": "CEO"}'  # not in the page → dropped
        ']}'
    )
    people = PeopleScrapeAgent(_StubLLM(reply), web_intel=_StubWeb(pages)).extract(_company())

    assert [p.name for p in people] == ["Ana Ruiz"]


def test_extracts_people_from_public_linkedin_results_without_site_pages():
    profile = "https://ec.linkedin.com/in/carla-mora"
    profiles = [
        SearchHit(url=profile, title="Carla Mora - Jefa de Servicio al Cliente - Acme | LinkedIn")
    ]
    reply = (
        '{"personas": [{"nombre": "Carla Mora", '
        f'"cargo": "Jefa de Servicio al Cliente", "fuente": "{profile}"}}]}}'
    )
    agent = PeopleScrapeAgent(_StubLLM(reply), web_intel=_StubWeb([], profiles))

    people = agent.extract(_company())

    assert [p.name for p in people] == ["Carla Mora"]
    assert people[0].linkedin_url == profile
    assert people[0].source_url == profile


def test_person_quoted_in_someone_elses_profile_does_not_get_that_linkedin():
    profile = "https://ec.linkedin.com/in/carla-mora"
    profiles = [
        SearchHit(
            url=profile,
            title="Carla Mora - Acme | LinkedIn",
            snippet="Acme anunció a Diego Salas como nuevo Gerente General.",
        )
    ]
    reply = (
        '{"personas": [{"nombre": "Diego Salas", "cargo": "Gerente General", '
        f'"fuente": "{profile}"}}]}}'
    )
    agent = PeopleScrapeAgent(_StubLLM(reply), web_intel=_StubWeb([], profiles))

    people = agent.extract(_company())

    assert people[0].name == "Diego Salas"
    assert people[0].linkedin_url is None
    assert people[0].source_url == profile


def test_second_pass_for_the_same_company_reuses_the_first():
    pages = [PageContent(url="https://acme.com/equipo", text="Ana Ruiz, Gerente Comercial")]
    llm = _StubLLM('{"personas": [{"nombre": "Ana Ruiz", "cargo": "Gerente Comercial"}]}')
    calls = []
    llm.complete = lambda *a, **k: calls.append(1) or llm._reply

    first = PeopleScrapeAgent(llm, web_intel=_StubWeb(pages)).extract(_company())
    again = PeopleScrapeAgent(llm, web_intel=_StubWeb(pages)).extract(_company())

    assert [p.name for p in again] == [p.name for p in first] == ["Ana Ruiz"]
    assert len(calls) == 1


def test_detail_keeps_only_what_each_persons_results_say():
    web = _StubWeb([])
    web.person = {
        "Carla Mora": [
            SearchHit(
                url="https://ec.linkedin.com/in/carla-mora",
                title="Carla Mora - Jefa de Servicio al Cliente - Acme | LinkedIn",
                snippet="Quito, Pichincha, Ecuador · 500 contactos",
            )
        ],
        "Luis Vega": [SearchHit(url="https://x.ec/n", title="Luis Vega", snippet="Acme abre vacante")],
    }
    reply = (
        '{"personas": ['
        '{"nombre": "Carla Mora", "cargo": "Jefa de Servicio al Cliente", "area": null, '
        '"ubicacion": "Quito, Ecuador", "fuente": "https://ec.linkedin.com/in/carla-mora"},'
        '{"nombre": "Luis Vega", "cargo": "Gerente General", "area": null, "ubicacion": null}'
        ']}'
    )

    found = PeopleScrapeAgent(_StubLLM(reply), web_intel=web).detail("Acme", ["Carla Mora", "Luis Vega"])

    assert set(found) == {"Carla Mora"}  # Luis's invented role is not in his results
    carla = found["Carla Mora"]
    assert carla.title == "Jefa de Servicio al Cliente"
    assert carla.location == "Quito, Ecuador"
    assert carla.linkedin_url == "https://ec.linkedin.com/in/carla-mora"


def test_no_web_intel_returns_empty():
    assert PeopleScrapeAgent(FakeLLM(), web_intel=None).extract(_company()) == []


def test_no_pages_returns_empty():
    agent = PeopleScrapeAgent(_StubLLM("{}"), web_intel=_StubWeb([]))
    assert agent.extract(_company()) == []


def test_two_passes_at_once_extract_the_company_only_once(monkeypatch):
    """The roster and the investigation ask for the same people side by side:
    the second waits for the first and reuses its answer."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from app.application.agents import people_scrape_agent as mod

    calls: list[str] = []
    gate = threading.Event()

    def slow_extract(self, company, cache_key, *, limit, dossier):
        calls.append(company.name)
        gate.wait(timeout=5)
        found = [mod.ScrapedPerson(name="Ana Ruiz", title="Gerente General")]
        with mod._CACHE_LOCK:
            mod._CACHE[cache_key] = (mod.time.monotonic(), found)
        return found

    monkeypatch.setattr(mod.PeopleScrapeAgent, "_extract", slow_extract)
    company = TargetCompany(workspace_id="ws", domain="acme.ec", name="Acme")
    agents = [mod.PeopleScrapeAgent(llm=None), mod.PeopleScrapeAgent(llm=None)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(a.extract, company) for a in agents]
        gate.set()
        results = [j.result(timeout=10) for j in jobs]

    assert calls == ["Acme"]
    assert [[p.name for p in r] for r in results] == [["Ana Ruiz"], ["Ana Ruiz"]]


class _LeadershipWeb(_StubWeb):
    """Answers the people agent's management-page search with that page."""

    def __init__(self, profiles=()):
        super().__init__([], profiles)
        self.queries: list[list[str]] = []

    def collect(self, domain, *, search_queries=None, max_pages=5):
        self.queries.append(list(search_queries or []))
        return WebIntel(
            pages=[
                PageContent(url="https://acme.com", text="home"),  # already in the dossier
                PageContent(
                    url="https://acme.com/conoce/alta-direccion",
                    text="Alta dirección: Rosa Vera, Gerente General.",
                    title="Alta dirección",
                ),
            ]
        )


def test_reused_dossier_without_management_page_searches_for_it():
    sales_dossier = WebIntel(
        pages=[PageContent(url="https://acme.com", text="Productos y servicios.")]
        + [PageContent(url=f"https://acme.com/p{i}", text="Producto.") for i in range(9)]
    )
    web = _LeadershipWeb()
    llm = _StubLLM('{"personas":[{"nombre":"Rosa Vera","cargo":"Gerente General"}]}')
    llm.prompts = []
    complete = llm.complete
    llm.complete = lambda prompt, **kw: (llm.prompts.append(prompt), complete(prompt, **kw))[1]

    people = PeopleScrapeAgent(llm, web_intel=web).extract(_company(), dossier=sales_dossier)

    assert web.queries == [
        ["site:acme.com alta dirección equipo gerencial gerente general directorio"]
    ]
    assert [p.name for p in people] == ["Rosa Vera"]
    # The management page is read first, ahead of the 10 pages already held.
    prompt = llm.prompts[0]
    assert prompt.index("alta-direccion") < prompt.index("acme.com/p0")
    assert prompt.count("### https://acme.com\n") == 1  # homepage not duplicated


def test_reused_dossier_with_management_page_is_not_searched_again():
    dossier = WebIntel(
        pages=[PageContent(url="https://acme.com/equipo", text="Rosa Vera, Gerente General.")]
    )
    web = _LeadershipWeb()
    llm = _StubLLM('{"personas":[{"nombre":"Rosa Vera","cargo":"Gerente General"}]}')
    PeopleScrapeAgent(llm, web_intel=web).extract(_company(), dossier=dossier)
    assert web.queries == []


def test_foreign_linkedin_profiles_are_not_the_companys_staff():
    profiles = [
        SearchHit(url="https://pe.linkedin.com/in/victor-montero",
                  title="Víctor Montero - VP Banca Mayorista - Acme | LinkedIn"),
        SearchHit(url="https://ec.linkedin.com/in/carla-mora",
                  title="Carla Mora - Jefa de Servicio al Cliente - Acme | LinkedIn"),
    ]
    reply = (
        '{"personas":[{"nombre":"Víctor Montero","cargo":"VP",'
        '"fuente":"https://pe.linkedin.com/in/victor-montero"},'
        '{"nombre":"Carla Mora","cargo":"Jefa de Servicio al Cliente",'
        '"fuente":"https://ec.linkedin.com/in/carla-mora"}]}'
    )
    people = PeopleScrapeAgent(_StubLLM(reply), web_intel=_StubWeb([], profiles)).extract(
        _company()
    )
    assert [p.name for p in people] == ["Carla Mora"]  # Víctor never reached the evidence


def test_profile_search_uses_plain_queries_without_operators():
    """DuckDuckGo pide captcha con ``site:`` y Bing lo ignora (probado en vivo)."""
    from app.application.agents.people_scrape_agent import profile_queries

    class _Recorder(_StubWeb):
        def profile_hits(self, queries, *, limit=10):
            self.asked = list(queries)
            return []

    web = _Recorder(pages=[])
    PeopleScrapeAgent(None, web_intel=web)._profiles(_company())
    assert web.asked == ["Acme gerente linkedin", "Acme director linkedin"]
    assert not any("site:" in q or " OR " in q for q in web.asked)
    assert profile_queries("  ") == []
