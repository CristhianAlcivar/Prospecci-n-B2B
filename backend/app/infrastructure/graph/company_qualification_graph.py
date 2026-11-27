"""CompanyQualificationGraph — the single integrated company pipeline.

Nodes (each depends on the previous):
  discover_companies -> detect_technologies -> research_companies
    -> import_contacts -> qualify -> consolidate

Discover relevant companies by the interest filter (Apollo, or LLM-planned
web searches as fallback), detect their CCaaS technology (Genesys vs
competitor, free website scan), investigate each with the LLM research agent
(summary, fit vs. the filter, suggested approach), import their key contacts
as leads, qualify each company (competitor = top, fit refines), and upsert
the consolidated list of TargetCompany rows. Mirrors ProspectingGraph:
LangGraph when available, sequential fallback otherwise; every step is
tracked on an AgentRun for observability.
"""
from __future__ import annotations

import logging
from typing import Any, TypedDict

from ...application.agents.company_research_agent import CompanyResearchAgent
from ...application.dto.commands import RunCompanyPipelineCommand
from ...application.dto.external import LeadImport, ProspectFilters
from ...application.ports.prospect_search import ProspectSearchPort
from ...application.ports.tech_detector import TechDetectorPort
from ...application.use_cases.leads import ImportLeads
from ...application.workflows.company_pipeline import CompanyPipelineWorkflow
from ...domain.clock import utcnow
from ...domain.entities.agent_run import AgentRun
from ...domain.entities.target_company import KeyContact, TargetCompany
from ...domain.repositories.agent_run_repository import AgentRunRepository
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.services.company_qualification import (
    CompanyQualificationPolicy,
    is_decision_maker,
)

logger = logging.getLogger("prospeccion.graph")

NODE_ORDER = [
    "discover_companies",
    "detect_technologies",
    "research_companies",
    "import_contacts",
    "qualify",
    "consolidate",
]

# Research the most actionable companies first when capped (competitor =
# displacement target, none = greenfield, target = existing Genesys).
_RESEARCH_PRIORITY = {"competitor": 0, "none": 1, "unknown": 2, "target": 3, "error": 4}


class PipelineState(TypedDict, total=False):
    command: Any
    run: Any
    companies: list
    intel: dict
    contacts_saved: int
    provider: str
    error: str


class CompanyQualificationGraph(CompanyPipelineWorkflow):
    def __init__(
        self,
        *,
        search: ProspectSearchPort,
        tech_detector: TechDetectorPort,
        import_leads: ImportLeads,
        companies_repo: TargetCompanyRepository,
        runs_repo: AgentRunRepository,
        policy: CompanyQualificationPolicy,
        research_agent: CompanyResearchAgent | None = None,
        research_max: int = 20,
        research_queries: int = 2,
    ) -> None:
        self._search = search
        self._tech = tech_detector
        self._import = import_leads
        self._companies = companies_repo
        self._runs = runs_repo
        self._policy = policy
        self._research = research_agent
        self._research_max = research_max
        self._research_queries = research_queries

        self._nodes = {
            "discover_companies": self._discover_companies,
            "detect_technologies": self._detect_technologies,
            "research_companies": self._research_companies,
            "import_contacts": self._import_contacts,
            "qualify": self._qualify,
            "consolidate": self._consolidate,
        }
        self._app = self._compile_graph()

    # --- public API (port) ------------------------------------------
    def run(self, cmd: RunCompanyPipelineCommand) -> AgentRun:
        run = AgentRun(
            workspace_id=cmd.workspace_id,
            workflow="CompanyQualificationGraph",
            trigger=cmd.trigger,
            params={"max_companies": cmd.max_companies, "filter": cmd.source_filter_name},
        )
        run.start()
        self._runs.add(run)

        state: PipelineState = {
            "command": cmd,
            "run": run,
            "companies": [],
            "contacts_saved": 0,
        }
        try:
            final = self._invoke(state)
            run.complete(self._stats(final))
        except Exception as exc:  # noqa: BLE001 - surface any node failure on the run
            logger.exception("CompanyQualificationGraph failed")
            run.fail(repr(exc))
        self._runs.update(run)
        return run

    # --- execution engines ------------------------------------------
    def _invoke(self, state: PipelineState) -> PipelineState:
        if self._app is not None:
            return self._app.invoke(state)  # LangGraph
        for name in NODE_ORDER:  # sequential fallback
            update = self._nodes[name](state)
            if update:
                state.update(update)
        return state

    def _compile_graph(self):
        try:
            from langgraph.graph import END, START, StateGraph
        except Exception:  # pragma: no cover - optional engine
            logger.warning("LangGraph unavailable; using sequential runner.")
            return None

        graph = StateGraph(PipelineState)
        for name, fn in self._nodes.items():
            graph.add_node(name, fn)
        graph.add_edge(START, NODE_ORDER[0])
        for prev, nxt in zip(NODE_ORDER, NODE_ORDER[1:]):
            graph.add_edge(prev, nxt)
        graph.add_edge(NODE_ORDER[-1], END)
        return graph.compile()

    @staticmethod
    def _stats(state: PipelineState) -> dict:
        companies = state.get("companies", [])
        by_tech: dict[str, int] = {}
        for c in companies:
            by_tech[c.tech_category] = by_tech.get(c.tech_category, 0) + 1
        return {
            "provider": state.get("provider", "none"),
            "companies": len(companies),
            "qualified": sum(1 for c in companies if c.status == "qualified"),
            "researched": sum(1 for c in companies if c.researched_at is not None),
            "contacts_saved": state.get("contacts_saved", 0),
            "by_tech": by_tech,
            "error": state.get("error"),
        }

    # --- nodes ------------------------------------------------------
    def _discover_companies(self, state: PipelineState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("discover_companies")
        result = self._search.search(cmd.filters)

        # Accounts the AE already contacted are DONE: dropping their domains
        # here (instead of at the end) means no tech scan, no LLM research and
        # no contact import is ever spent on them again.
        skip = self._contacted_domains(cmd.workspace_id)

        by_domain: dict[str, TargetCompany] = {}
        dropped = self._merge_hits(by_domain, result.hits, cmd, skip)

        # Web-scraping discovery is only as good as its single concatenated
        # query. Let the research agent plan several distinct searches and
        # merge the extra domains (also recovers from a blocked/empty search).
        extra_queries = 0
        if self._research is not None and result.provider == "scraping":
            for query in self._research.plan_search_queries(cmd.filters):
                if len(by_domain) >= cmd.max_companies:
                    break
                extra = self._search.search(
                    ProspectFilters(keywords=query, per_page=cmd.filters.per_page)
                )
                if extra.error:
                    continue
                extra_queries += 1
                dropped |= self._merge_hits(by_domain, extra.hits, cmd, skip)

        companies = list(by_domain.values())
        if result.error and not companies:
            run.finish_node(node, f"proveedor no disponible: {result.error[:80]}")
            return {"companies": [], "provider": result.provider, "error": result.error}

        contacts = sum(c.contact_count for c in companies)
        plan_note = f" · {extra_queries} búsquedas IA extra" if extra_queries else ""
        skip_note = f" · {len(dropped)} omitidas (ya contactadas)" if dropped else ""
        run.finish_node(
            node, f"{len(companies)} empresas · {contacts} contactos{plan_note}{skip_note}"
        )
        return {"companies": companies, "provider": result.provider}

    def _contacted_domains(self, workspace_id: str) -> set[str]:
        """Domains of the workspace's already-contacted accounts, lowercased.

        The ``contacted_at is not None`` re-check keeps the rule correct even
        against a repository that ignores the filter.
        """
        contacted = self._companies.list(
            TargetCompanyFilter(workspace_id=workspace_id, contacted=True, limit=2000)
        )
        return {
            c.domain.strip().lower()
            for c in contacted
            if c.contacted_at is not None and c.domain
        }

    @staticmethod
    def _merge_hits(
        by_domain: dict[str, TargetCompany],
        hits: list,
        cmd: RunCompanyPipelineCommand,
        skip_domains: set[str] | None = None,
    ) -> set[str]:
        """Fold the search hits into ``by_domain``; returns the domains skipped
        because they were already contacted."""
        skip_domains = skip_domains or set()
        dropped: set[str] = set()
        for h in hits:
            dom = (h.company_domain or "").strip().lower()
            if not dom:
                continue  # can't scan tech without a domain
            if dom in skip_domains:
                dropped.add(dom)
                continue
            company = by_domain.get(dom)
            if company is None:
                if len(by_domain) >= cmd.max_companies:
                    continue
                company = TargetCompany(
                    workspace_id=cmd.workspace_id,
                    domain=dom,
                    name=h.company or dom,
                    source_filter=cmd.source_filter_name,
                )
                by_domain[dom] = company
            # Apollo hits are people; web-scraping hits are company placeholders
            # (name == company, no title/email). Only keep real people here — the
            # homepage contact is synthesized later in detect_technologies.
            if h.title or h.email or (h.name and h.name != company.name):
                company.key_contacts.append(
                    KeyContact(
                        name=h.name,
                        title=h.title,
                        linkedin_url=h.linkedin_url,
                        email=h.email,
                        seniority=h.seniority,
                    )
                )
        return dropped

    def _detect_technologies(self, state: PipelineState) -> dict:
        run = state["run"]
        node = run.begin_node("detect_technologies")
        companies = state.get("companies", [])
        intel: dict[str, Any] = {}
        for c in companies:
            td = self._tech.detect(c.domain)
            intel[c.domain] = td  # homepage intel feeds the research node
            c.technologies = td.technologies
            c.tech_category = td.category
            c.tech_verdict = td.verdict
            # Web-scraping path: the search returned companies without people,
            # so seed a contact from the homepage's public email / LinkedIn.
            if not c.key_contacts and (td.emails or td.linkedin_url):
                c.key_contacts.append(
                    KeyContact(
                        name=c.name,
                        title="Contacto general (web)",
                        email=td.emails[0] if td.emails else None,
                        linkedin_url=td.linkedin_url,
                    )
                )
        competitors = sum(1 for c in companies if c.tech_category == "competitor")
        run.finish_node(node, f"{len(companies)} sitios · {competitors} con competencia")
        return {"companies": companies, "intel": intel}

    def _research_companies(self, state: PipelineState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("research_companies")
        companies = state.get("companies", [])
        if self._research is None:
            run.finish_node(node, "investigación IA desactivada (sin agente LLM)")
            return {}
        if not companies:
            run.finish_node(node, "nada que investigar")
            return {}

        intel = state.get("intel", {})
        filter_summary = self._filter_summary(cmd)
        ranked = sorted(
            companies, key=lambda c: _RESEARCH_PRIORITY.get(c.tech_category, 2)
        )
        researched = failed = 0
        for c in ranked[: self._research_max]:
            # Batch mode: a small query budget per company (platform +
            # channels). Up to `research_max` companies per run share the
            # engines' per-IP rate limit; the full contact-center sweep runs
            # on the one-click investigation instead.
            res = self._research.research_company(
                c,
                intel.get(c.domain),
                filter_summary=filter_summary,
                max_queries=self._research_queries,
            )
            if res is None:
                failed += 1
                continue
            c.research_summary = res.summary
            c.fit_reason = res.fit_reason
            c.suggested_approach = res.suggested_approach
            c.fit_score = res.fit_score
            c.researched_at = utcnow()
            if res.industry and not c.industry:
                c.industry = res.industry
            if res.size_estimate and not c.size:
                c.size = res.size_estimate
            researched += 1

        skipped = max(0, len(companies) - self._research_max)
        note = f"{researched} empresas investigadas con IA"
        if failed:
            note += f" · {failed} sin respuesta del LLM"
        if skipped:
            note += f" · {skipped} fuera del tope ({self._research_max})"
        run.finish_node(node, note)
        return {"companies": companies}

    @staticmethod
    def _filter_summary(cmd: RunCompanyPipelineCommand) -> str:
        f = cmd.filters
        parts: list[str] = []
        if cmd.source_filter_name:
            parts.append(f"Filtro: {cmd.source_filter_name}")
        if f.keywords:
            parts.append(f"Palabras clave: {f.keywords}")
        if f.titles:
            parts.append(f"Cargos buscados: {', '.join(f.titles[:6])}")
        if f.org_locations:
            parts.append(f"Ubicaciones: {', '.join(f.org_locations[:6])}")
        if f.employee_ranges:
            parts.append(f"Tamaños (empleados): {', '.join(f.employee_ranges[:4])}")
        return "\n".join(parts)

    def _import_contacts(self, state: PipelineState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("import_contacts")
        saved = 0
        for c in state.get("companies", []):
            # Contacts inherit relevance/score signals from their company:
            # the AI research fit when available, else the tech verdict.
            relevant: bool | None = None
            note: str | None = None
            topic_relevance = 0.0
            if c.researched_at is not None and c.fit_score is not None:
                relevant = c.fit_score >= 50
                note = c.fit_reason or c.research_summary[:300]
                topic_relevance = c.fit_score / 100
            elif c.tech_category == "competitor":
                relevant = True
                note = c.tech_verdict
                topic_relevance = 0.8
            items = [
                LeadImport(
                    full_name=k.name,
                    headline=k.title,
                    company=c.name,
                    linkedin_url=k.linkedin_url,
                    email=k.email,
                    tags=["pipeline", c.domain],
                    relevant=relevant,
                    relevance_note=note,
                    seniority=k.seniority,
                    topic_relevance=topic_relevance,
                )
                for k in c.key_contacts
                if k.name
            ]
            if items:
                summary = self._import.execute(cmd.workspace_id, items)
                saved += summary.created
        run.finish_node(node, f"{saved} contactos nuevos guardados como leads")
        return {"contacts_saved": saved}

    def _qualify(self, state: PipelineState) -> dict:
        run = state["run"]
        node = run.begin_node("qualify")
        companies = state.get("companies", [])
        for c in companies:
            dm = sum(1 for k in c.key_contacts if is_decision_maker(k.title, k.seniority))
            res = self._policy.compute(
                tech_category=c.tech_category,
                contact_count=c.contact_count,
                decision_maker_count=dm,
                fit_score=c.fit_score,
            )
            c.qualification_score = res.score
            c.status = res.status
        qualified = sum(1 for c in companies if c.status == "qualified")
        run.finish_node(node, f"{qualified}/{len(companies)} calificadas")
        return {"companies": companies}

    def _consolidate(self, state: PipelineState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("consolidate")
        for c in state.get("companies", []):
            existing = self._companies.find_by_domain(cmd.workspace_id, c.domain)
            if existing is not None:
                c.id = existing.id
                c.created_at = existing.created_at
                # The pipeline builds each company from scratch, so carry over
                # the "already contacted" mark — losing it would put the
                # account back into the rotation on the next weekly run.
                c.contacted_at = existing.contacted_at
                c.contact_channel = existing.contact_channel
                c.contact_note = existing.contact_note
                # Keep a previous run's AI research when this run didn't
                # refresh it (e.g. the company fell outside the research cap).
                if c.researched_at is None and existing.researched_at is not None:
                    c.research_summary = existing.research_summary
                    c.fit_reason = existing.fit_reason
                    c.suggested_approach = existing.suggested_approach
                    c.fit_score = existing.fit_score
                    c.researched_at = existing.researched_at
                c.touch()
                self._companies.update(c)
            else:
                self._companies.add(c)
        run.finish_node(node, "lista consolidada lista para contacto")
        return {}
