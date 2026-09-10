"""ProspectingGraph — the main LangGraph workflow.

Nodes (in order): load_profiles -> discover_posts -> filter_posts_by_topic
-> extract_engagers -> normalize_leads -> enrich_leads -> score_leads ->
generate_recommendations -> persist_results.

It implements the application ``ProspectingWorkflow`` port. If LangGraph is
unavailable it transparently falls back to a sequential runner, so the
pipeline always runs.
"""
from __future__ import annotations

import logging
from typing import Any, TypedDict

from ...application.agents.lead_scoring_agent import LeadScoringAgent
from ...application.agents.outreach_agent import OutreachAgent
from ...application.agents.research_agent import ResearchAgent
from ...application.dto.commands import RunProspectingCommand
from ...application.ports.context import CommercialContextPort
from ...application.ports.events import EventPublisher
from ...application.use_cases.leads import EnrichLead, NormalizeAndDeduplicateLeads
from ...application.workflows.prospecting import ProspectingWorkflow
from ...domain.entities.agent_run import AgentRun
from ...domain.events.workflow_events import ProspectingCompleted
from ...domain.repositories.agent_run_repository import AgentRunRepository
from ...domain.repositories.engagement_repository import EngagementRepository
from ...domain.repositories.lead_repository import LeadRepository
from ...domain.repositories.message_draft_repository import MessageDraftRepository
from ...domain.repositories.post_repository import PostRepository
from ...domain.repositories.sales_profile_repository import SalesProfileRepository

logger = logging.getLogger("prospeccion.graph")

NODE_ORDER = [
    "load_profiles",
    "discover_posts",
    "filter_posts_by_topic",
    "extract_engagers",
    "normalize_leads",
    "enrich_leads",
    "score_leads",
    "generate_recommendations",
    "persist_results",
]


class GraphState(TypedDict, total=False):
    command: Any
    run: Any
    profiles: list
    posts: list
    engagements: list
    leads: list
    recommendations: list
    profile_by_id: dict
    post_by_id: dict
    engagement_by_id: dict
    icp_keywords: list


class ProspectingGraph(ProspectingWorkflow):
    def __init__(
        self,
        *,
        profiles_repo: SalesProfileRepository,
        posts_repo: PostRepository,
        engagements_repo: EngagementRepository,
        leads_repo: LeadRepository,
        drafts_repo: MessageDraftRepository,
        runs_repo: AgentRunRepository,
        research_agent: ResearchAgent,
        scoring_agent: LeadScoringAgent,
        outreach_agent: OutreachAgent,
        normalize_uc: NormalizeAndDeduplicateLeads,
        enrich_uc: EnrichLead,
        context: CommercialContextPort,
        events: EventPublisher,
    ) -> None:
        self._profiles = profiles_repo
        self._posts = posts_repo
        self._engagements = engagements_repo
        self._leads = leads_repo
        self._drafts = drafts_repo
        self._runs = runs_repo
        self._research = research_agent
        self._scoring = scoring_agent
        self._outreach = outreach_agent
        self._normalize = normalize_uc
        self._enrich = enrich_uc
        self._context = context
        self._events = events

        self._nodes = {
            "load_profiles": self._load_profiles,
            "discover_posts": self._discover_posts,
            "filter_posts_by_topic": self._filter_posts,
            "extract_engagers": self._extract_engagers,
            "normalize_leads": self._normalize_leads,
            "enrich_leads": self._enrich_leads,
            "score_leads": self._score_leads,
            "generate_recommendations": self._generate_recommendations,
            "persist_results": self._persist_results,
        }
        self._app = self._compile_graph()

    # --- public API (port) ------------------------------------------
    def run(self, cmd: RunProspectingCommand) -> AgentRun:
        run = AgentRun(
            workspace_id=cmd.workspace_id,
            workflow="ProspectingGraph",
            trigger=cmd.trigger,
            params={
                "posts_per_profile": cmd.posts_per_profile,
                "engagers_per_post": cmd.engagers_per_post,
                "sales_profile_ids": cmd.sales_profile_ids,
            },
        )
        run.start()
        self._runs.add(run)

        state: GraphState = {
            "command": cmd,
            "run": run,
            "posts": [],
            "engagements": [],
            "leads": [],
            "recommendations": [],
        }
        try:
            final = self._invoke(state)
            run.complete(self._stats(final))
            self._events.publish(
                ProspectingCompleted(
                    run_id=run.id, workspace_id=cmd.workspace_id, stats=run.stats
                )
            )
        except Exception as exc:  # noqa: BLE001 - surface any node failure on the run
            logger.exception("ProspectingGraph failed")
            run.fail(repr(exc))
        self._runs.update(run)
        return run

    # --- execution engines ------------------------------------------
    def _invoke(self, state: GraphState) -> GraphState:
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

        graph = StateGraph(GraphState)
        for name, fn in self._nodes.items():
            graph.add_node(name, fn)
        graph.add_edge(START, NODE_ORDER[0])
        for prev, nxt in zip(NODE_ORDER, NODE_ORDER[1:]):
            graph.add_edge(prev, nxt)
        graph.add_edge(NODE_ORDER[-1], END)
        return graph.compile()

    @staticmethod
    def _stats(state: GraphState) -> dict:
        leads = state.get("leads", [])
        return {
            "profiles": len(state.get("profiles", [])),
            "posts": len(state.get("posts", [])),
            "engagements": len(state.get("engagements", [])),
            "leads": len(leads),
            "relevant": sum(1 for lead in leads if lead.relevant),
            "hot": sum(1 for lead in leads if lead.score_band and lead.score_band.value == "hot"),
            "drafts": len(state.get("recommendations", [])),
        }

    # --- nodes ------------------------------------------------------
    def _load_profiles(self, state: GraphState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("load_profiles")
        if cmd.sales_profile_ids:
            profiles = [
                p for pid in cmd.sales_profile_ids if (p := self._profiles.get(pid)) is not None
            ]
        else:
            profiles = self._profiles.list(cmd.workspace_id, active_only=True)
        run.finish_node(node, f"{len(profiles)} perfiles")
        return {
            "profiles": profiles,
            "profile_by_id": {p.id: p for p in profiles},
            "icp_keywords": self._context.get().icp_keywords,
        }

    def _discover_posts(self, state: GraphState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("discover_posts")
        posts: list = []
        for profile in state.get("profiles", []):
            posts.extend(self._research.discover_posts(profile, cmd.posts_per_profile))
        run.finish_node(node, f"{len(posts)} publicaciones")
        return {"posts": posts}

    def _filter_posts(self, state: GraphState) -> dict:
        run = state["run"]
        node = run.begin_node("filter_posts_by_topic")
        profile_by_id = state.get("profile_by_id", {})
        icp = state.get("icp_keywords", [])

        grouped: dict[str, list] = {}
        for post in state.get("posts", []):
            grouped.setdefault(post.sales_profile_id, []).append(post)

        kept: list = []
        for spid, group in grouped.items():
            profile = profile_by_id.get(spid)
            topic = profile.topic if profile else ""
            kept.extend(self._research.filter_posts(group, topic, icp))

        run.finish_node(node, f"{len(kept)} relevantes")
        return {"posts": kept, "post_by_id": {p.id: p for p in kept}}

    def _extract_engagers(self, state: GraphState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("extract_engagers")
        engagements = self._research.extract_engagers(
            state.get("posts", []), cmd.engagers_per_post
        )
        run.finish_node(node, f"{len(engagements)} interacciones")
        return {"engagements": engagements, "engagement_by_id": {e.id: e for e in engagements}}

    def _normalize_leads(self, state: GraphState) -> dict:
        cmd, run = state["command"], state["run"]
        node = run.begin_node("normalize_leads")
        leads = self._normalize.execute(
            state.get("engagements", []), state.get("posts", []), cmd.workspace_id
        )
        run.finish_node(node, f"{len(leads)} leads únicos")
        return {"leads": leads}

    def _enrich_leads(self, state: GraphState) -> dict:
        run = state["run"]
        node = run.begin_node("enrich_leads")
        leads = state.get("leads", [])
        for lead in leads:
            self._enrich.execute(lead)
        run.finish_node(node, f"{len(leads)} enriquecidos")
        return {"leads": leads}

    def _score_leads(self, state: GraphState) -> dict:
        run = state["run"]
        node = run.begin_node("score_leads")
        profile_by_id = state.get("profile_by_id", {})
        post_by_id = state.get("post_by_id", {})
        eng_by_id = state.get("engagement_by_id", {})
        icp = state.get("icp_keywords", [])
        leads = state.get("leads", [])
        for lead in leads:
            post = post_by_id.get(lead.source_post_id)
            eng = eng_by_id.get(lead.source_engagement_id)
            profile = profile_by_id.get(lead.sales_profile_id)
            self._scoring.score(
                lead,
                topic=profile.topic if profile else "",
                icp_keywords=icp,
                engagement_type=eng.type if eng else None,
                topic_relevance=post.topic_relevance if post else 0.0,
            )
        run.finish_node(node, "leads puntuados")
        return {"leads": leads}

    def _generate_recommendations(self, state: GraphState) -> dict:
        run = state["run"]
        node = run.begin_node("generate_recommendations")
        leads = state.get("leads", [])
        candidates = sorted(
            (lead for lead in leads if lead.relevant and (lead.score_value or 0) >= 40),
            key=lambda lead: lead.score_value or 0,
            reverse=True,
        )
        recs = [self._outreach.generate(lead) for lead in candidates[:5]]
        run.finish_node(node, f"{len(recs)} mensajes sugeridos")
        return {"recommendations": recs}

    def _persist_results(self, state: GraphState) -> dict:
        run = state["run"]
        node = run.begin_node("persist_results")
        self._posts.add_many(state.get("posts", []))
        self._engagements.add_many(state.get("engagements", []))
        for lead in state.get("leads", []):
            self._leads.update(lead)  # upsert (insert if new)
        for draft in state.get("recommendations", []):
            self._drafts.add(draft)
        for profile in state.get("profiles", []):
            profile.mark_run()
            self._profiles.update(profile)
        run.finish_node(node, "resultados persistidos")
        return {}
