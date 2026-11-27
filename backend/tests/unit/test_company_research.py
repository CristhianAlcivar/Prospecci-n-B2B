"""Unit tests for the LLM company-research agent and its pipeline node."""
from __future__ import annotations

import json

from app.application.agents.company_research_agent import CompanyResearchAgent
from app.application.dto.external import (
    ProspectFilters,
    ProspectHit,
    ProspectSearchResult,
    TechDetection,
)
from app.application.use_cases.leads import ImportLeads
from app.domain.clock import utcnow
from app.domain.entities.target_company import TargetCompany
from app.domain.services.company_qualification import CompanyQualificationPolicy
from app.infrastructure.graph.company_qualification_graph import CompanyQualificationGraph

from .test_company_pipeline import (
    FakeCompanyRepo,
    FakeLeadRepo,
    FakeRunRepo,
    FakeSearch,
    FakeTech,
    _cmd,
)


class StubLLM:
    """Scripted LLM: returns the given replies in order (last one repeats)."""

    def __init__(self, *replies: str) -> None:
        self._replies = list(replies)
        self.prompts: list[str] = []

    @property
    def name(self) -> str:
        return "stub"

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.prompts.append(prompt)
        return self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]


RESEARCH_JSON = json.dumps(
    {
        "resumen": "BPO ecuatoriano de atención al cliente para banca y retail.",
        "industria": "BPO / Contact Center",
        "tamano_estimado": "51-200 empleados",
        "fit_score": 85,
        "fit_razon": "Opera contact center con tecnología de la competencia.",
        "enfoque_sugerido": "Proponer migración a Genesys destacando costos.",
    }
)


def _company(domain="acme.com", category="competitor") -> TargetCompany:
    return TargetCompany(
        workspace_id="ws1", domain=domain, name="Acme", tech_category=category
    )


def _intel(domain="acme.com") -> TechDetection:
    return TechDetection(
        domain=domain,
        detected_at=utcnow(),
        technologies=["Five9"],
        category="competitor",
        verdict="usa competidor",
        title="Acme BPO",
        description="Atención al cliente 24/7",
        page_text="Acme ofrece servicios de contact center omnicanal...",
    )


def test_research_company_parses_llm_json():
    agent = CompanyResearchAgent(StubLLM(f"Claro, aquí está:\n```json\n{RESEARCH_JSON}\n```"))
    res = agent.research_company(_company(), _intel(), filter_summary="BPO Ecuador")
    assert res is not None
    assert "BPO ecuatoriano" in res.summary
    assert res.fit_score == 85
    assert res.industry == "BPO / Contact Center"
    assert res.suggested_approach.startswith("Proponer migración")


def test_research_prompt_includes_evidence_and_filter():
    llm = StubLLM(RESEARCH_JSON)
    agent = CompanyResearchAgent(llm)
    agent.research_company(_company(), _intel(), filter_summary="BPO en Ecuador")
    prompt = llm.prompts[0]
    assert "acme.com" in prompt
    assert "Texto visible de la portada" in prompt
    assert "BPO en Ecuador" in prompt


def test_research_company_returns_none_on_non_json():
    agent = CompanyResearchAgent(StubLLM("[respuesta simulada del proveedor LLM 'fake']"))
    assert agent.research_company(_company(), _intel()) is None


def test_research_company_survives_llm_exception():
    class BoomLLM(StubLLM):
        def complete(self, *a, **k):
            raise RuntimeError("rate limited")

    agent = CompanyResearchAgent(BoomLLM(""))
    assert agent.research_company(_company(), _intel()) is None


class FakeWebIntel:
    """Scripted WebIntelPort: records calls, returns canned dossiers."""

    def __init__(self) -> None:
        from app.application.ports.web_intel import PageContent, WebIntel

        self.calls: list[tuple[str, list[str] | None, int]] = []
        self._site = WebIntel(
            pages=[
                PageContent(url="https://acme.com", text="Portada de Acme BPO.", source="site"),
                PageContent(
                    url="https://acme.com/nosotros",
                    text="Equipo de 120 personas en Quito.",
                    source="site",
                ),
            ]
        )
        self._extra = WebIntel(
            pages=[
                PageContent(
                    url="https://prensa.com/acme",
                    text="Acme abre 200 posiciones de contact center.",
                    source="web",
                )
            ]
        )

    def collect(self, domain, *, search_queries=None, max_pages=5):
        self.calls.append((domain, search_queries, max_pages))
        return self._site if len(self.calls) == 1 else self._extra


def test_deep_research_includes_dossier_pages_in_prompt():
    llm = StubLLM(RESEARCH_JSON)
    web = FakeWebIntel()
    agent = CompanyResearchAgent(llm, web_intel=web, max_pages=4)
    res = agent.research_company(_company(), _intel(), filter_summary="BPO Ecuador")

    assert res is not None
    assert web.calls[0][0] == "acme.com" and web.calls[0][2] == 4
    prompt = llm.prompts[0]
    assert "PÁGINAS LEÍDAS" in prompt
    assert "acme.com/nosotros" in prompt and "120 personas" in prompt


def test_deep_research_runs_one_extra_search_round_when_model_asks():
    first = json.dumps(
        {
            "resumen": "Estimación inicial.",
            "fit_score": 50,
            "fit_razon": "evidencia parcial",
            "enfoque_sugerido": "x",
            "busquedas_adicionales": ["acme ecuador empleados", "acme noticias"],
        }
    )
    final = RESEARCH_JSON  # second reply: the refined verdict
    llm = StubLLM(first, final)
    web = FakeWebIntel()
    agent = CompanyResearchAgent(llm, web_intel=web)
    res = agent.research_company(_company(), _intel())

    assert len(llm.prompts) == 2  # exactly one extra round
    assert web.calls[1][1] == ["acme ecuador empleados", "acme noticias"]
    assert "prensa.com/acme" in llm.prompts[1]  # extra evidence reached round 2
    assert "ronda final" in llm.prompts[1]
    assert res is not None and res.summary.startswith("BPO ecuatoriano")  # refined wins


def test_deep_research_skips_the_extra_round_when_most_topics_are_covered():
    """A first answer that already backs most sales topics with a source is
    the ficha: asking again would double the wait to polish it."""
    from app.application.agents.company_research_agent import _ENOUGH_TOPICS, _TOPICS

    first = json.dumps(
        {
            "resumen": "Ficha completa.",
            "fit_score": 70,
            "busquedas_adicionales": ["acme noticias"],
            "hallazgos": [
                {"tema": t, "hallazgo": f"dato de {t}", "fuente": "https://acme.com/nosotros"}
                for t in list(_TOPICS)[:_ENOUGH_TOPICS]
            ],
        }
    )
    llm = StubLLM(first, RESEARCH_JSON)
    web = FakeWebIntel()
    res = CompanyResearchAgent(llm, web_intel=web).research_company(_company(), _intel())

    assert len(llm.prompts) == 1 and len(web.calls) == 1
    assert res is not None and res.summary == "Ficha completa."


def test_deep_research_keeps_first_answer_if_refinement_fails():
    first = json.dumps(
        {
            "resumen": "Mi mejor estimación.",
            "fit_score": 40,
            "fit_razon": "r",
            "enfoque_sugerido": "e",
            "busquedas_adicionales": ["algo"],
        }
    )
    llm = StubLLM(first, "esto no es json")
    agent = CompanyResearchAgent(llm, web_intel=FakeWebIntel())
    res = agent.research_company(_company(), _intel())
    assert res is not None
    assert res.summary == "Mi mejor estimación." and res.fit_score == 40


def test_research_without_web_intel_never_iterates():
    reply = json.dumps(
        {
            "resumen": "Sin dossier.",
            "fit_score": 60,
            "fit_razon": "r",
            "enfoque_sugerido": "e",
            "busquedas_adicionales": ["pide pero no hay crawler"],
        }
    )
    llm = StubLLM(reply)
    agent = CompanyResearchAgent(llm)  # no web_intel
    res = agent.research_company(_company(), _intel())
    assert len(llm.prompts) == 1
    assert "ronda final" in llm.prompts[0]  # shallow mode asks for the final verdict
    assert res is not None and res.summary == "Sin dossier."


def test_plan_search_queries_parses_array():
    llm = StubLLM('["call center Quito", "BPO atención al cliente Ecuador"]')
    agent = CompanyResearchAgent(llm)
    queries = agent.plan_search_queries(
        ProspectFilters(keywords="contact center", org_locations=["Ecuador"])
    )
    assert queries == ["call center Quito", "BPO atención al cliente Ecuador"]


def test_plan_search_queries_empty_without_filter_signals():
    agent = CompanyResearchAgent(StubLLM('["x"]'))
    assert agent.plan_search_queries(ProspectFilters()) == []


def _graph_with_research(llm) -> tuple[CompanyQualificationGraph, FakeCompanyRepo]:
    hits = [ProspectHit(name="Ana CTO", title="CTO", company="Acme", company_domain="acme.com")]
    tech = {
        "acme.com": TechDetection(
            domain="acme.com", detected_at=utcnow(), technologies=["Five9"],
            category="competitor", verdict="usa competidor", page_text="Acme BPO...",
        )
    }
    company_repo = FakeCompanyRepo()
    graph = CompanyQualificationGraph(
        search=FakeSearch(ProspectSearchResult(hits=hits, total=1, provider="apollo")),
        tech_detector=FakeTech(tech),
        import_leads=ImportLeads(FakeLeadRepo()),
        companies_repo=company_repo,
        runs_repo=FakeRunRepo(),
        policy=CompanyQualificationPolicy(),
        research_agent=CompanyResearchAgent(llm),
    )
    return graph, company_repo


def test_pipeline_research_node_fills_company_and_boosts_score():
    graph, company_repo = _graph_with_research(StubLLM(RESEARCH_JSON))
    run = graph.run(_cmd())

    assert run.stats["researched"] == 1
    acme = company_repo.find_by_domain("ws1", "acme.com")
    assert acme.research_summary.startswith("BPO ecuatoriano")
    assert acme.fit_score == 85
    assert acme.researched_at is not None
    assert acme.industry == "BPO / Contact Center"  # filled from research
    # fit 85 -> +7 over the no-research baseline (55 tech + 4 contact + 6 dm)
    assert acme.qualification_score == 72


def test_pipeline_research_survives_non_json_llm():
    graph, company_repo = _graph_with_research(StubLLM("no soy json"))
    run = graph.run(_cmd())

    assert run.stats["researched"] == 0
    acme = company_repo.find_by_domain("ws1", "acme.com")
    assert acme.research_summary == ""
    assert acme.fit_score is None
    assert acme.qualification_score == 65  # unchanged baseline


def test_consolidate_preserves_previous_research_when_not_refreshed():
    # First run researches; second run has a non-JSON LLM (no fresh research).
    graph1, repo = _graph_with_research(StubLLM(RESEARCH_JSON))
    graph1.run(_cmd())

    hits = [ProspectHit(name="Ana CTO", title="CTO", company="Acme", company_domain="acme.com")]
    tech = {
        "acme.com": TechDetection(
            domain="acme.com", detected_at=utcnow(), technologies=["Five9"],
            category="competitor", verdict="usa competidor",
        )
    }
    graph2 = CompanyQualificationGraph(
        search=FakeSearch(ProspectSearchResult(hits=hits, total=1, provider="apollo")),
        tech_detector=FakeTech(tech),
        import_leads=ImportLeads(FakeLeadRepo()),
        companies_repo=repo,  # same store: upsert path
        runs_repo=FakeRunRepo(),
        policy=CompanyQualificationPolicy(),
        research_agent=CompanyResearchAgent(StubLLM("no json esta vez")),
    )
    graph2.run(_cmd())

    acme = repo.find_by_domain("ws1", "acme.com")
    assert len(repo.items) == 1
    assert acme.research_summary.startswith("BPO ecuatoriano")  # kept
    assert acme.fit_score == 85


def test_pipeline_leads_inherit_relevance_and_score_from_research():
    from app.domain.services.scoring_policy import LeadScoringPolicy
    from app.domain.value_objects.enums import LeadStatus

    hits = [ProspectHit(name="Ana CTO", title="CTO", company="Acme", company_domain="acme.com")]
    tech = {
        "acme.com": TechDetection(
            domain="acme.com", detected_at=utcnow(), technologies=["Five9"],
            category="competitor", verdict="usa competidor", page_text="Acme BPO...",
        )
    }
    lead_repo = FakeLeadRepo()
    graph = CompanyQualificationGraph(
        search=FakeSearch(ProspectSearchResult(hits=hits, total=1, provider="apollo")),
        tech_detector=FakeTech(tech),
        import_leads=ImportLeads(lead_repo, LeadScoringPolicy()),
        companies_repo=FakeCompanyRepo(),
        runs_repo=FakeRunRepo(),
        policy=CompanyQualificationPolicy(),
        research_agent=CompanyResearchAgent(StubLLM(RESEARCH_JSON)),
    )
    graph.run(_cmd())

    lead = lead_repo.added[0]
    assert lead.relevant is True  # fit 85 >= 50
    assert lead.status == LeadStatus.QUALIFIED
    assert lead.relevance_reason.startswith("Opera contact center")  # fit_razon
    # relevance(+30) + topic fit(+8.5) + baselines -> a real, non-empty score
    assert lead.score is not None and lead.score.value >= 45


def test_discover_uses_planned_queries_for_scraping_provider():
    class MultiSearch:
        """Base scraping search returns 1 domain; planned queries add more."""

        def __init__(self) -> None:
            self.queries: list[str | None] = []

        def search(self, filters):
            self.queries.append(filters.keywords)
            domain = {
                None: "base.com",
                "contact center": "base.com",
                "q1": "extra1.com",
                "q2": "extra2.com",
            }.get(filters.keywords, "otros.com")
            hit = ProspectHit(name=domain, company=domain, company_domain=domain)
            return ProspectSearchResult(hits=[hit], total=1, provider="scraping")

    llm = StubLLM('["q1", "q2"]', "no json")  # planner first; research calls fail
    search = MultiSearch()
    tech = FakeTech(
        {
            d: TechDetection(domain=d, detected_at=utcnow(), category="none", verdict="-")
            for d in ("base.com", "extra1.com", "extra2.com")
        }
    )
    repo = FakeCompanyRepo()
    graph = CompanyQualificationGraph(
        search=search,
        tech_detector=tech,
        import_leads=ImportLeads(FakeLeadRepo()),
        companies_repo=repo,
        runs_repo=FakeRunRepo(),
        policy=CompanyQualificationPolicy(),
        research_agent=CompanyResearchAgent(llm),
    )
    cmd = _cmd()
    cmd.filters.keywords = "contact center"
    run = graph.run(cmd)

    assert run.stats["companies"] == 3  # base + 2 planned-query domains
    assert "q1" in search.queries and "q2" in search.queries


# --- contact-center sales intel -------------------------------------------
class _TopicWeb:
    """WebIntelPort double that answers the topic searches with snippets."""

    def __init__(self, *, web=True, report_queries=True) -> None:
        self.calls: list[tuple[str, list[str] | None, int]] = []
        self._web = web
        self._report = report_queries

    def collect(self, domain, *, search_queries=None, max_pages=5):
        from app.application.ports.web_intel import PageContent, SearchHit, WebIntel

        self.calls.append((domain, search_queries, max_pages))
        site = [
            PageContent(
                url="https://acme.com",
                text="Inicio | Productos | " * 80
                + "Atendemos por WhatsApp y en nuestro call center de Quito.",
                source="site",
            )
        ]
        hits = []
        if self._web and search_queries:
            hits = [
                SearchHit(
                    url="https://empleos.ec/acme-asesores",
                    title="Acme busca 40 asesores de call center",
                    snippet="Vacante: asesor de servicio al cliente, Guayaquil.",
                    query=search_queries[min(5, len(search_queries) - 1)],
                )
            ]
        return WebIntel(
            pages=site,
            hits=hits,
            queries_run=list(search_queries or []) if self._report else None,
        )


def _intel_reply(**extra) -> str:
    base = json.loads(RESEARCH_JSON)
    base.update(extra)
    return json.dumps(base)


def test_research_queries_cover_every_sales_topic():
    agent = CompanyResearchAgent(StubLLM(RESEARCH_JSON))
    plan = agent.research_queries(_company())
    assert set(plan.values()) == {
        "plataforma", "canales", "operacion", "decisores", "quejas", "vacantes", "noticias"
    }
    assert all('"Acme"' in q for q in plan)
    assert len(CompanyResearchAgent(StubLLM("x"), max_queries=3).research_queries(_company())) == 3
    assert len(agent.research_queries(_company(), limit=1)) == 1


def test_sales_intel_keeps_only_findings_backed_by_evidence():
    reply = _intel_reply(
        hallazgos=[
            {"tema": "vacantes", "hallazgo": "Busca 40 asesores de call center",
             "confianza": "alta", "fuente": "https://empleos.ec/acme-asesores/"},
            {"tema": "canales", "hallazgo": "Atiende por WhatsApp", "confianza": "MEDIA",
             "fuente": "http://www.acme.com"},
            {"tema": "plataforma", "hallazgo": "Usa Genesys (inventado)",
             "confianza": "alta", "fuente": "https://no-leida.com/x"},  # not read -> dropped
            {"tema": "decisores", "hallazgo": "Sin fuente", "confianza": "alta",
             "fuente": None},  # unbacked -> dropped
            {"tema": "otro", "hallazgo": "tema inválido", "fuente": "https://acme.com"},
        ],
        vacios=["No se encontró la plataforma actual"],
    )
    llm = StubLLM(reply)
    web = _TopicWeb()
    res = CompanyResearchAgent(llm, web_intel=web).research_company(_company(), _intel())

    intel = res.sales_intel
    assert set(intel) == {"findings", "gaps", "queries", "web_evidence", "generated_at"}
    assert [(f["topic"], f["confidence"]) for f in intel["findings"]] == [
        ("vacantes", "alta"), ("canales", "media")
    ]
    assert intel["findings"][0]["source"] == "https://empleos.ec/acme-asesores"
    assert intel["web_evidence"] is True
    assert intel["queries"] == web.calls[0][1] and len(intel["queries"]) == 7
    assert intel["generated_at"].endswith("+00:00")
    gaps = " ".join(intel["gaps"]).lower()
    assert "plataforma actual" in gaps  # model's own gap kept...
    assert "sin evidencia: plataforma" not in gaps  # ...and not duplicated
    assert "quejas" in gaps and "decisores" in gaps  # uncovered topics -> gaps
    # The prompt got the relevant passage (not the menu) and the snippets.
    prompt = llm.prompts[0]
    assert "call center de Quito" in prompt
    assert "RESULTADOS DE BÚSQUEDA" in prompt and "40 asesores" in prompt
    assert '"hallazgos"' in prompt
    assert res.dossier is not None


def test_sales_intel_is_honest_without_web_evidence():
    reply = _intel_reply(
        hallazgos=[{"tema": "quejas", "hallazgo": "Muchas quejas", "fuente": "https://x.com"}]
    )
    llm = StubLLM(reply)
    res = CompanyResearchAgent(llm, web_intel=_TopicWeb(web=False)).research_company(_company())
    intel = res.sales_intel
    assert intel["web_evidence"] is False
    assert intel["findings"] == []
    assert "sin evidencia web" in intel["gaps"][0].lower()
    assert len(intel["gaps"]) == 1 + 7  # web gap + every topic
    assert "NO inventes" in llm.prompts[0]


def test_sales_intel_queries_fall_back_to_requested_when_adapter_does_not_report():
    web = _TopicWeb(report_queries=False)
    res = CompanyResearchAgent(StubLLM(RESEARCH_JSON), web_intel=web).research_company(_company())
    assert res.sales_intel["queries"] == web.calls[0][1]


def test_sales_intel_without_web_intel_has_no_queries():
    res = CompanyResearchAgent(StubLLM(RESEARCH_JSON)).research_company(_company(), _intel())
    assert res.sales_intel["queries"] == []
    assert res.sales_intel["web_evidence"] is False
    assert res.dossier is None


def test_fit_score_is_capped_by_the_solid_evidence_behind_it():
    """A deep research with one solid topic cannot claim 85/100: the cap is
    40 + 12 per topic with an alta/media finding, and the reason says so."""
    reply = _intel_reply(
        hallazgos=[
            {"tema": "vacantes", "hallazgo": "Busca 40 asesores de call center",
             "confianza": "alta", "fuente": "https://empleos.ec/acme-asesores/"},
        ]
    )
    res = CompanyResearchAgent(StubLLM(reply), web_intel=_TopicWeb()).research_company(_company())
    assert res.fit_score == 52
    assert "limitado a 52/100" in res.fit_reason
    assert res.fit_reason.startswith("Opera contact center")


def test_fit_score_is_not_capped_without_deep_research():
    res = CompanyResearchAgent(StubLLM(RESEARCH_JSON)).research_company(_company(), _intel())
    assert res.fit_score == 85 and "limitado" not in res.fit_reason


def test_finding_that_does_not_talk_about_its_topic_is_never_confident():
    reply = _intel_reply(
        hallazgos=[
            {"tema": "operacion", "hallazgo": "Ofrece banca en línea y móvil",
             "confianza": "alta", "fuente": "http://www.acme.com"},
            {"tema": "canales", "hallazgo": "Atiende por WhatsApp", "confianza": "alta",
             "fuente": "http://www.acme.com"},
        ]
    )
    res = CompanyResearchAgent(StubLLM(reply), web_intel=_TopicWeb()).research_company(_company())
    assert [(f["topic"], f["confidence"]) for f in res.sales_intel["findings"]] == [
        ("operacion", "baja"), ("canales", "alta")
    ]
    assert res.fit_score == 52  # only "canales" counts as solid
