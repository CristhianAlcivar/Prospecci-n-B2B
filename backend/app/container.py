"""Composition root. The ONLY place that knows about concrete adapters.

Wires settings -> infrastructure -> use cases -> workflow, choosing
providers from env with safe fallbacks (fake LLM, mock crawler, in-memory
vector store) so the app always boots.

The LLM fallback is the one that is NOT quiet: see `resolve_llm`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .application.ports.llm import LLMPort
from .application.agents.company_research_agent import CompanyResearchAgent
from .application.agents.conversation_memory_agent import ConversationMemoryAgent
from .application.agents.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from .application.agents.lead_scoring_agent import LeadScoringAgent
from .application.agents.outreach_agent import OutreachAgent
from .application.agents.research_agent import ResearchAgent
from .application.dto.commands import (
    CreateSalesProfileCommand,
    RunProspectingCommand,
)
from .application.use_cases.agent_runs import GetAgentRun, ListAgentRuns
from .application.use_cases.auth import AuthenticateUser, CreateUser, UpdateUser
from .application.use_cases.discovery import (
    DiscoverRecentPosts,
    ExtractPostEngagers,
    FilterPostsByTopic,
)
from .application.use_cases.knowledge import (
    ListKnowledge,
    ReindexKnowledgeBase,
    SearchKnowledgeBase,
    UploadKnowledgeDocument,
)
from .application.prompt_context import ContextAssembler
from .application.use_cases.leads import (
    AnalyzeCommentSentiment,
    EnrichLead,
    GetLead,
    ImportLeads,
    ListLeads,
    NormalizeAndDeduplicateLeads,
    ScoreLead,
    UpdateLead,
)
from .application.use_cases.outreach import (
    ApproveDraft,
    GenerateOutreachDraft,
    ListDrafts,
    ListLeadDrafts,
    RejectDraft,
)
from .application.use_cases.company_pipeline import (
    BuildInterestFilterFromPrompt,
    RunCompanyPipeline,
    default_interest_filter,
)
from .application.agents.buy_signal_agent import BuySignalAgent
from .application.agents.consultive_agent import ConsultiveHypothesisAgent
from .application.agents.outreach_account_agent import ConsultiveOutreachAgent
from .application.agents.quality_validator import OutreachQualityValidator
from .application.agents.people_scrape_agent import PeopleScrapeAgent
from .application.agents.search_orchestrator import SearchOrchestrator
from .application.discovery.scoring import CompanyScorer
from .application.use_cases.account_brief import GenerateAccountBrief
from .application.use_cases.account_outreach import GenerateAccountOutreach
from .application.use_cases.buying_committee import FillCommitteeGaps, GetBuyingCommittee
from .application.use_cases.bring_contacts import BringCompanyContacts
from .application.use_cases.buy_signals import DetectBuySignals
from .application.use_cases.company_contact import MarkCompaniesContacted
from .application.use_cases.sales_board import SalesBoard
from .application.use_cases.sales_followup import SalesActivities, SalesTasks
from .application.use_cases.sales_note import InterpretSalesNote
from .application.use_cases.sales_projects import SalesProjects
from .application.use_cases.sales_forecast import SalesForecast
from .application.use_cases.sales_stage import ChangeSalesStage
from .application.use_cases.discover_registry import DiscoverFromRegistry
from .application.use_cases.prepare_accounts import PrepareAccounts
from .application.use_cases.conversational_search import ConversationalCompanySearch
from .application.use_cases.company_profile import EnrichCompanyProfile
from .application.use_cases.consolidate_company import ConsolidateCompany
from .application.use_cases.ec_sales_intel import EcSalesIntel
from .application.use_cases.enrich_person import EnrichPerson
from .application.use_cases.investigate_company import InvestigateCompany
from .application.use_cases.prospect_ec_company import ProspectEcCompany
from .application.use_cases.resolve_ec_identity import EcIdentityResolver
from .application.use_cases.prospect_search import (
    DiscoverCompanyEmployees,
    SearchProspects,
)
from .application.use_cases.prospecting import RunProspectingWorkflow
from .application.use_cases.tech_detection import AnalyzeCompanies
from .application.use_cases.sales_profiles import (
    CreateSalesProfile,
    ImportSalesProfiles,
    ListSalesProfiles,
)
from .config.settings import Settings, get_settings
from .domain.services.account_scoring import AccountScoringPolicy
from .domain.services.company_qualification import CompanyQualificationPolicy
from .domain.services.scoring_policy import LeadScoringPolicy, ScoringConfig
from .domain.value_objects.enums import KnowledgeType
from .infrastructure.context.product_catalog import YamlProductCatalog
from .infrastructure.context.yaml_context import YamlCommercialContext
from .infrastructure.crawlers.mock_crawler import MockCrawler
from .infrastructure.crawlers.null_crawler import NullCrawler
from .infrastructure.tech_detection.http_detector import HttpTechDetector
from .infrastructure.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
)
from .infrastructure.events.logging_publisher import LoggingEventPublisher
from .infrastructure.external.apollo_search import (
    ApolloProspectSearch,
    DisabledProspectSearch,
)
from .infrastructure.external.mock_enrichment import MockEnrichmentProvider
from .infrastructure.graph.company_qualification_graph import CompanyQualificationGraph
from .infrastructure.graph.prospecting_graph import ProspectingGraph
from .infrastructure.llm.embeddings import FakeEmbedding
from .infrastructure.llm.fake import FakeLLM
from .infrastructure.llm.sentiment import HeuristicSentimentAdapter
from .infrastructure.repositories.agent_run_repo import SqlAgentRunRepository
from .infrastructure.repositories.conversation_repo import SqlConversationRepository
from .infrastructure.repositories.engagement_repo import SqlEngagementRepository
from .infrastructure.repositories.identity_repo import (
    SqlUserRepository,
    SqlWorkspaceRepository,
)
from .infrastructure.repositories.company_person_repo import SqlCompanyPersonRepository
from .infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository
from .infrastructure.repositories.interest_filter_repo import SqlInterestFilterRepository
from .infrastructure.repositories.target_company_repo import SqlTargetCompanyRepository
from .infrastructure.repositories.sales_activity_repo import SqlSalesActivityRepository
from .infrastructure.repositories.sales_project_repo import SqlSalesProjectRepository
from .infrastructure.repositories.sales_target_repo import SqlSalesTargetRepository
from .infrastructure.repositories.sales_task_repo import SqlSalesTaskRepository
from .infrastructure.repositories.knowledge_repo import SqlKnowledgeRepository
from .infrastructure.repositories.lead_repo import SqlLeadRepository
from .infrastructure.repositories.message_draft_repo import SqlMessageDraftRepository
from .infrastructure.repositories.post_repo import SqlPostRepository
from .infrastructure.repositories.sales_profile_repo import SqlSalesProfileRepository
from .infrastructure.repositories.search_conversation_repo import (
    SqlSearchConversationRepository,
)
from .infrastructure.security.passwords import BcryptPasswordHasher
from .infrastructure.security.tokens import JwtTokenService
from .infrastructure.vector_store.memory_store import InMemoryVectorStore
from .infrastructure.whatsapp.stub_connector import StubWhatsAppConnector

logger = logging.getLogger("prospeccion.container")


# --- LLM health -----------------------------------------------------
# Falling back to FakeLLM is not a harmless degradation like a mock
# crawler: the agents PERSIST whatever the model returns
# (research_summary, buy signals, briefs), so a silent fallback writes
# invented prose into the database that nobody can later tell apart from
# real research. An expired key would keep the pipeline "green" while
# quietly corrupting it. Hence the selection below is explicit, loud and
# reportable instead of a bare `return FakeLLM()`.

# Stable identifiers (not prose): logs, tests and eventually the UI branch
# on these, so they must survive wording changes.
LLM_REASON_REAL = "real"
LLM_REASON_CONFIGURED_FAKE = "configured_fake"
LLM_REASON_MISSING_API_KEY = "missing_api_key"
LLM_REASON_PROVIDER_ERROR = "provider_error"


@dataclass(frozen=True, slots=True)
class LLMSelection:
    """Which LLM got wired, and WHY — so the fallback can be surfaced."""

    llm: LLMPort
    provider: str
    simulated: bool
    reason: str
    # Exception CLASS name when reason == provider_error, never the
    # exception message: provider SDKs can echo the failing request (and
    # with it the API key) into their error text, and this value is meant
    # to travel to logs and eventually to the UI. Only an identifier that
    # cannot carry secret material is allowed through.
    error_type: str | None = None

    @property
    def status(self) -> dict[str, object]:
        """Serializable snapshot for whoever ends up showing this."""
        return {
            "provider": self.provider,
            "model": self.llm.name,
            "simulated": self.simulated,
            "reason": self.reason,
            "error_type": self.error_type,
        }


def _base_url_kw(url: str | None) -> dict:
    """Pass ``base_url`` only when configured: the official endpoint stays the
    SDK default and adapters built without one keep their old signature."""
    return {"base_url": url.strip()} if (url or "").strip() else {}


def _select_llm(settings: Settings) -> LLMSelection:
    """Pure provider choice: no logging, no policy. See `resolve_llm`."""
    s = settings
    provider = s.llm_provider
    if provider == "fake":
        return LLMSelection(FakeLLM(), provider, True, LLM_REASON_CONFIGURED_FAKE)

    # A whitespace-only key counts as missing: it would otherwise pass the
    # truthiness check and only blow up later, mid-pipeline, per call.
    keys = {"openai": s.openai_api_key, "anthropic": s.anthropic_api_key}
    api_key = (keys.get(provider) or "").strip()
    if not api_key:
        return LLMSelection(FakeLLM(), provider, True, LLM_REASON_MISSING_API_KEY)

    try:
        if provider == "openai":
            from .infrastructure.llm.openai_llm import OpenAILLM

            return LLMSelection(
                OpenAILLM(api_key, s.llm_model, **_base_url_kw(s.openai_base_url)),
                provider,
                False,
                LLM_REASON_REAL,
            )
        from .infrastructure.llm.anthropic_llm import AnthropicLLM

        return LLMSelection(
            AnthropicLLM(api_key, s.llm_model, **_base_url_kw(s.anthropic_base_url)),
            provider,
            False,
            LLM_REASON_REAL,
        )
    except Exception as exc:
        # Deliberately NOT falling through to the other provider: silently
        # answering with a model the operator never configured is the same
        # class of surprise this whole module is trying to remove.
        return LLMSelection(
            FakeLLM(), provider, True, LLM_REASON_PROVIDER_ERROR, type(exc).__name__
        )


def resolve_llm(settings: Settings, *, log: logging.Logger = logger) -> LLMSelection:
    """Build the configured LLM, or fall back to FakeLLM *loudly*.

    Booting without a key keeps working on purpose (offline dev and the
    test suite depend on it), so this does not fail by default — it shouts
    and records the reason. Set LLM_ALLOW_SIMULATED=false to turn the shout
    into a refusal where invented data is worse than no boot at all.
    """
    selection = _select_llm(settings)
    if not selection.simulated:
        log.info("LLM provider ready: %s", selection.llm.name)
        return selection

    if selection.reason == LLM_REASON_CONFIGURED_FAKE:
        # Explicitly requested, so not a misconfiguration — but the output
        # is still invented, and it still reaches the database.
        level, cause = logging.WARNING, "LLM_PROVIDER=fake configurado explícitamente"
    elif selection.reason == LLM_REASON_MISSING_API_KEY:
        level, cause = (
            logging.ERROR,
            f"LLM_PROVIDER={selection.provider} pero su API key está vacía",
        )
    else:
        level, cause = (
            logging.ERROR,
            f"LLM_PROVIDER={selection.provider} no se pudo construir "
            f"({selection.error_type})",
        )

    log.log(
        level,
        "LLM SIMULADO ACTIVO (motivo=%s): %s. Las respuestas del modelo son "
        "TEXTO INVENTADO: lo que el pipeline persista a partir de ahora "
        "(research_summary, señales de compra, briefs, borradores) NO es "
        "información real y no se distingue de una investigación auténtica. "
        "Revisa la configuración del proveedor antes de fiarte de esos datos.",
        selection.reason,
        cause,
    )

    if not settings.llm_allow_simulated:
        # Logged first on purpose: the operator gets the diagnosis, not just
        # the refusal.
        raise RuntimeError(
            f"LLM simulado rechazado por LLM_ALLOW_SIMULATED=false "
            f"(motivo={selection.reason}). Configura un proveedor LLM real."
        )
    return selection


class Container:
    def __init__(self, settings: Settings | None = None, *, reuse: dict | None = None) -> None:
        # ``base_settings`` = .env + entorno; ``settings`` = eso + lo guardado
        # desde la vista de Configuración (que manda). Rebuilding the container
        # from ``base_settings`` is how a change made in the view goes live.
        self.base_settings = settings or get_settings()
        self.settings = self.base_settings
        # Stateful pieces a rebuild may carry over (the in-memory vector index).
        self._reuse = reuse or {}

        # --- database & repositories ---
        self.engine = create_db_engine(self.settings)
        init_db(self.engine)
        self.session_factory = create_session_factory(self.engine)

        # --- integraciones configuradas desde la vista (claves cifradas) ---
        from .application.integrations import apply_overrides
        from .infrastructure.repositories.integration_settings_repo import (
            SqlIntegrationSettingsStore,
        )
        from .infrastructure.security.secret_box import SecretBox

        self.integration_store = SqlIntegrationSettingsStore(
            self.session_factory,
            SecretBox(self.base_settings.secrets_encryption_key or self.base_settings.jwt_secret),
        )
        self.settings = apply_overrides(self.base_settings, self.integration_store)

        self.workspace_repo = SqlWorkspaceRepository(self.session_factory)
        self.user_repo = SqlUserRepository(self.session_factory)
        self.profiles_repo = SqlSalesProfileRepository(self.session_factory)
        self.posts_repo = SqlPostRepository(self.session_factory)
        self.engagements_repo = SqlEngagementRepository(self.session_factory)
        self.leads_repo = SqlLeadRepository(self.session_factory)
        self.drafts_repo = SqlMessageDraftRepository(self.session_factory)
        self.conversations_repo = SqlConversationRepository(self.session_factory)
        self.search_conversations_repo = SqlSearchConversationRepository(
            self.session_factory
        )
        self.knowledge_repo = SqlKnowledgeRepository(self.session_factory)
        self.runs_repo = SqlAgentRunRepository(self.session_factory)
        self.target_companies_repo = SqlTargetCompanyRepository(self.session_factory)
        self.interest_filters_repo = SqlInterestFilterRepository(self.session_factory)
        self.company_people_repo = SqlCompanyPersonRepository(self.session_factory)
        self.ec_companies_repo = SqlEcCompanyRepository(self.session_factory)
        self.sales_activities_repo = SqlSalesActivityRepository(self.session_factory)
        self.sales_tasks_repo = SqlSalesTaskRepository(self.session_factory)
        self.sales_projects_repo = SqlSalesProjectRepository(self.session_factory)
        self.sales_targets_repo = SqlSalesTargetRepository(self.session_factory)

        self.workspace = self.workspace_repo.ensure_default(self.settings.seed_workspace_name)
        self.default_workspace_id = self.workspace.id

        # --- security (password hashing + JWT access tokens) ---
        self.password_hasher = BcryptPasswordHasher()
        self.token_service = JwtTokenService(
            secret=self.settings.jwt_secret,
            algorithm=self.settings.jwt_algorithm,
            expire_minutes=self.settings.access_token_expire_minutes,
        )
        self.authenticate_user_uc = AuthenticateUser(self.user_repo, self.password_hasher)
        self.create_user_uc = CreateUser(self.user_repo, self.password_hasher)
        self.update_user_uc = UpdateUser(self.user_repo, self.password_hasher)

        # --- CAG static context ---
        self.context = YamlCommercialContext(self.settings.cag_config_path)
        # Clientes actuales (clientes_actuales en el YAML): ninguna búsqueda
        # los devuelve como prospectos. Se relee en cada llamada.
        from .application.client_exclusion import exclusion_provider

        self.client_exclusion = exclusion_provider(self.context, self.target_companies_repo)
        # Catálogo de productos + reglas de puntuación (valida al arrancar).
        self.product_catalog = YamlProductCatalog(self.settings.products_config_path)
        self.product_catalog.get()

        # --- swappable adapters (env-selected, with fallbacks) ---
        self.llm = self._build_llm()
        # Orquestación multimodelo: cada agente pide su LLM al router
        # (LLM_ROUTES); sin rutas, todos reciben el modelo por defecto.
        from .infrastructure.llm.router import LLMRouter

        self.llm_router = LLMRouter(self.settings, self.llm)
        self.llm = self.llm_router.default
        self.embeddings = self._build_embeddings()
        self.vector_store = self._build_vector_store()
        self.crawler = self._build_crawler()
        self.enrichment = self._build_enrichment()
        self.tech_detector = HttpTechDetector()
        # Built HERE, before the two searchers below, because they borrow it by
        # composition (see `_build_search_ladder`). It is deliberately not
        # `self.web_intel`: that name stays gated behind COMPANY_RESEARCH_DEEP
        # further down, and domain resolution must not depend on that flag.
        self.search_ladder = self._build_search_ladder()
        from .application.client_exclusion import ExcludingProspectSearch

        self.prospect_search = ExcludingProspectSearch(
            self._build_prospect_search(), self.client_exclusion
        )
        self.sentiment = HeuristicSentimentAdapter()
        self.events = LoggingEventPublisher()
        self.whatsapp = StubWhatsAppConnector(
            self.settings.whatsapp_enabled, self.settings.whatsapp_provider
        )

        # --- domain policy fed by CAG scoring rules ---
        self.scoring_policy = LeadScoringPolicy(
            ScoringConfig.from_mapping(self.context.get().scoring_rules)
        )

        # --- agents ---
        self.knowledge_agent = KnowledgeRetrievalAgent(self.embeddings, self.vector_store)
        # The single CAG+RAG composition point. Every LLM agent takes THIS,
        # not the raw context port, so they all see the same commercial context
        # and the same retrieved knowledge under the same relevance rules.
        self.context_assembler = ContextAssembler(
            self.context,
            self.knowledge_agent,
            top_k=self.settings.rag_top_k,
            min_score=self.settings.rag_min_score,
            max_per_document=self.settings.rag_max_per_document,
            allow_simulated=self.settings.rag_allow_simulated_embeddings,
        )
        self.outreach_agent = OutreachAgent(self.llm_router.for_agent("outreach"), self.context_assembler)
        self.memory_agent = ConversationMemoryAgent(self.conversations_repo, self.llm_router.for_agent("memory"))

        # --- use cases ---
        self.analyze_sentiment_uc = AnalyzeCommentSentiment(self.sentiment)
        self.discover_uc = DiscoverRecentPosts(self.crawler)
        self.filter_uc = FilterPostsByTopic()
        self.extract_uc = ExtractPostEngagers(self.crawler, self.analyze_sentiment_uc)
        self.research_agent = ResearchAgent(self.discover_uc, self.filter_uc, self.extract_uc)

        self.normalize_uc = NormalizeAndDeduplicateLeads(self.leads_repo)
        self.enrich_uc = EnrichLead(self.enrichment)
        self.score_uc = ScoreLead(self.scoring_policy)
        self.scoring_agent = LeadScoringAgent(self.score_uc)
        self.analyze_companies_uc = AnalyzeCompanies(self.tech_detector)
        self.search_prospects_uc = SearchProspects(self.prospect_search)

        self.create_profile_uc = CreateSalesProfile(self.profiles_repo)
        self.import_profiles_uc = ImportSalesProfiles(self.profiles_repo)
        self.list_profiles_uc = ListSalesProfiles(self.profiles_repo)

        self.list_leads_uc = ListLeads(self.leads_repo)
        self.get_lead_uc = GetLead(self.leads_repo)
        self.update_lead_uc = UpdateLead(self.leads_repo)
        self.import_leads_uc = ImportLeads(self.leads_repo, self.scoring_policy)
        self.discover_company_uc = DiscoverCompanyEmployees(
            self.prospect_search, self.import_leads_uc
        )

        self.generate_draft_uc = GenerateOutreachDraft(
            self.leads_repo, self.drafts_repo, self.outreach_agent, self.memory_agent
        )
        self.list_lead_drafts_uc = ListLeadDrafts(self.drafts_repo)
        self.list_drafts_uc = ListDrafts(self.drafts_repo)
        self.approve_draft_uc = ApproveDraft(self.drafts_repo)
        self.reject_draft_uc = RejectDraft(self.drafts_repo)

        self.upload_knowledge_uc = UploadKnowledgeDocument(
            self.knowledge_repo, self.knowledge_agent
        )
        self.search_knowledge_uc = SearchKnowledgeBase(self.knowledge_agent)
        self.list_knowledge_uc = ListKnowledge(self.knowledge_repo)
        self.reindex_knowledge_uc = ReindexKnowledgeBase(
            self.knowledge_repo, self.knowledge_agent
        )

        self.list_runs_uc = ListAgentRuns(self.runs_repo)
        self.get_run_uc = GetAgentRun(self.runs_repo)

        # --- workflow (LangGraph) ---
        self.prospecting_graph = ProspectingGraph(
            profiles_repo=self.profiles_repo,
            posts_repo=self.posts_repo,
            engagements_repo=self.engagements_repo,
            leads_repo=self.leads_repo,
            drafts_repo=self.drafts_repo,
            runs_repo=self.runs_repo,
            research_agent=self.research_agent,
            scoring_agent=self.scoring_agent,
            outreach_agent=self.outreach_agent,
            normalize_uc=self.normalize_uc,
            enrich_uc=self.enrich_uc,
            context=self.context,
            events=self.events,
        )
        self.run_prospecting_uc = RunProspectingWorkflow(self.prospecting_graph)

        # --- company qualification pipeline (weekly, single integrated flow) ---
        self.company_qualification_policy = CompanyQualificationPolicy()
        # The DEEP crawler stays behind its flag: `company_research_deep=false`
        # must keep meaning "do not go read company sites page by page", so the
        # consumers below still get None. The search ladder that the same object
        # provides is NOT gated — see `search_ladder` above.
        self.web_intel = (
            self.search_ladder if self.settings.company_research_deep else None
        )
        self.company_research_agent = CompanyResearchAgent(
            self.llm_router.for_agent("research"),
            self.context,
            web_intel=self.web_intel,
            max_pages=self.settings.company_research_max_pages,
        )
        self.company_pipeline_graph = CompanyQualificationGraph(
            search=self.prospect_search,
            tech_detector=self.tech_detector,
            import_leads=self.import_leads_uc,
            companies_repo=self.target_companies_repo,
            runs_repo=self.runs_repo,
            policy=self.company_qualification_policy,
            research_agent=(
                self.company_research_agent
                if self.settings.company_research_enabled
                else None
            ),
            research_max=self.settings.company_research_max,
        )
        self.run_company_pipeline_uc = RunCompanyPipeline(
            self.company_pipeline_graph, self.interest_filters_repo
        )
        self.build_interest_filter_uc = BuildInterestFilterFromPrompt(
            self.llm_router.for_agent("filters"), self.interest_filters_repo
        )

        # --- Apollo-style company profile (firmographics + employee roster) ---
        # Find a company's website by name so a registry hit (no domain) can
        # still be enriched with Apollo. Prefer a real search API when a key is
        # set (scraping is blocked on many networks); fall back to scraping.
        self.domain_finder = self._build_domain_finder()
        self.company_enrichment = self._build_company_enrichment()
        self.enrich_company_uc = EnrichCompanyProfile(
            self.target_companies_repo,
            self.company_people_repo,
            self.company_enrichment,
            domain_finder=self.domain_finder,
        )
        self.enrich_person_uc = EnrichPerson(
            self.target_companies_repo,
            self.company_people_repo,
            self.company_enrichment,
        )
        # Site-published mailboxes ride the UNGATED ladder (search_ladder, not
        # web_intel): reading the company's own contacto page is not deep
        # research, and it must keep working with COMPANY_RESEARCH_DEEP off.
        from .application.agents.site_email_scraper import SiteEmailScraper

        self.site_email_scraper = SiteEmailScraper(self.search_ladder)
        self.bring_contacts_uc = BringCompanyContacts(
            self.target_companies_repo,
            self.company_people_repo,
            self.enrich_company_uc,
            self.enrich_person_uc,
            site_emails=self.site_email_scraper,
        )

        # (The conversational search over the Ecuador catalogue is wired after
        # the consolidate use case below: its "investigar" worker needs it.)
        # Resolve the real commercial name + official website of a registry
        # company (its legal razón social alone leads Apollo to a foreign
        # namesake) before pulling employees.
        self.ec_identity_resolver = EcIdentityResolver(self.llm_router.for_agent("identity"), self.domain_finder)
        self.prospect_ec_company_uc = ProspectEcCompany(
            self.ec_companies_repo,
            self.target_companies_repo,
            self.enrich_company_uc,
            self.domain_finder,
            tech_detector=self.tech_detector,
            identity=self.ec_identity_resolver,
            people=self.company_people_repo,
        )

        # --- account brief: A+/A/B/C scoring + consultative hypothesis ---
        self.account_scoring_policy = AccountScoringPolicy()
        self.consultive_agent = ConsultiveHypothesisAgent(self.llm_router.for_agent("brief"), self.context_assembler)
        self.generate_account_brief_uc = GenerateAccountBrief(
            self.target_companies_repo, self.account_scoring_policy, self.consultive_agent
        )
        # --- mapa de decisores (comité de compra por producto) ---
        self.buying_committee_uc = GetBuyingCommittee(
            self.target_companies_repo, self.company_people_repo, self.product_catalog.get
        )
        self.fill_committee_gaps_uc = FillCommitteeGaps(
            self.buying_committee_uc,
            self.target_companies_repo,
            self.company_people_repo,
            self.company_enrichment,
        )
        self.consultive_outreach_agent = ConsultiveOutreachAgent(
            self.llm_router.for_agent("outreach"), self.context_assembler
        )
        # Revisor de calidad: con LLM_ROUTES puede ser OTRO modelo que el redactor.
        self.outreach_validator = OutreachQualityValidator(self.llm_router.for_agent("validator"))
        self.generate_account_outreach_uc = GenerateAccountOutreach(
            self.target_companies_repo,
            self.consultive_agent,
            self.consultive_outreach_agent,
            committee=self.buying_committee_uc,
            validator=self.outreach_validator,
        )
        # --- buy signals (Fase 4): real signals replace the scoring proxy ---
        self.buy_signal_agent = BuySignalAgent(
            self.llm_router.for_agent("signals"), self.context_assembler, web_intel=self.web_intel
        )
        self.detect_buy_signals_uc = DetectBuySignals(
            self.target_companies_repo, self.buy_signal_agent
        )
        # --- one-click "investigate": research + signals + evidence + people ---
        self.people_scrape_agent = PeopleScrapeAgent(self.llm_router.for_agent("people"), web_intel=self.web_intel)
        self.investigate_company_uc = InvestigateCompany(
            self.target_companies_repo,
            self.company_research_agent,
            self.buy_signal_agent,
            self.interest_filters_repo,
            people_agent=self.people_scrape_agent,
            people=self.company_people_repo,
        )
        # --- one-click "consolidate": investigate (deep, first time only) + brief ---
        self.consolidate_company_uc = ConsolidateCompany(
            self.target_companies_repo,
            self.investigate_company_uc,
            self.generate_account_brief_uc,
        )
        # --- ficha de venta by RUC: promote (or reuse) + consolidate + read ---
        self.ec_sales_intel_uc = EcSalesIntel(
            self.ec_companies_repo,
            self.target_companies_repo,
            self.company_people_repo,
            self.prospect_ec_company_uc,
            self.consolidate_company_uc,
            self.generate_account_brief_uc,
            self.account_scoring_policy,
        )
        # --- conversational search over the Ecuador (SuperCías) catalogue ---
        # Orchestrator–worker: a planner LLM decomposes each message into
        # 1..3 catalogue tasks, worker threads run them in parallel (the SQL
        # repo opens a session per call, so concurrent reads are safe), and a
        # synthesis step writes one grounded answer. An "investigar" task runs
        # the ficha de venta above in the calling thread (web scraping must
        # stay single-threaded). Threads persist with an explicit
        # per-conversation sequence.
        self.company_scorer = CompanyScorer(self.ec_companies_repo, self.product_catalog.get)
        self.search_orchestrator = SearchOrchestrator(
            self.llm_router.for_agent("orchestrator"),
            self.ec_companies_repo,
            max_tasks=self.settings.chat_max_tasks,
            max_investigations=self.settings.chat_max_investigations,
            catalog=self.product_catalog.get,
            scorer=self.company_scorer,
            # Respaldo cuando el registro no tiene coincidencias: Apollo + web.
            external_search=self.prospect_search,
            sales_intel=self.ec_sales_intel_uc,
            tax_registry=self._build_tax_registry(),
            exclusion=self.client_exclusion,
        )
        self.conversational_search_uc = ConversationalCompanySearch(
            self.search_orchestrator, self.search_conversations_repo
        )
        # --- weekly auto-preparation: briefs + band snapshots + upgrades ---
        self.prepare_accounts_uc = PrepareAccounts(
            self.target_companies_repo,
            self.account_scoring_policy,
            self.generate_account_brief_uc,
        )
        # --- weekly discovery: fresh ICP companies from the registry (deduped) ---
        self.discover_from_registry_uc = DiscoverFromRegistry(
            self.ec_companies_repo,
            self.target_companies_repo,
            self.interest_filters_repo,
            exclusion=self.client_exclusion,
        )
        # --- "ya la contacté": takes the account out of the rotation ---
        # (wired to the activity log so the mark moves the sales stage too)
        self.mark_companies_contacted_uc = MarkCompaniesContacted(
            self.target_companies_repo, self.sales_activities_repo
        )
        # --- commercial process: stages, follow-up, projects ---
        self.change_sales_stage_uc = ChangeSalesStage(
            self.target_companies_repo, self.sales_activities_repo
        )
        self.sales_activities_uc = SalesActivities(
            self.target_companies_repo,
            self.sales_activities_repo,
            self.sales_tasks_repo,
            self.sales_projects_repo,
        )
        self.sales_tasks_uc = SalesTasks(
            self.target_companies_repo, self.sales_tasks_repo, self.sales_projects_repo
        )
        # --- clientes actuales (cuentas marcadas como cliente) ---
        from .application.use_cases.clients import ManageClients

        self.clients_uc = ManageClients(
            self.target_companies_repo, self.sales_projects_repo, self.ec_companies_repo
        )
        self.sales_projects_uc = SalesProjects(
            self.target_companies_repo,
            self.sales_projects_repo,
            self.sales_activities_repo,
            self.sales_tasks_repo,
        )
        self.sales_board_uc = SalesBoard(
            self.target_companies_repo,
            self.sales_activities_repo,
            self.sales_tasks_repo,
            self.sales_projects_repo,
        )
        self.sales_forecast_uc = SalesForecast(
            self.sales_projects_repo, self.sales_targets_repo, self.user_repo
        )
        self.interpret_sales_note_uc = InterpretSalesNote(
            self.target_companies_repo, self.llm_router.for_agent("notes"), llm_is_simulated=self.llm_is_simulated
        )

    # --- adapter builders -------------------------------------------
    def _build_llm(self):
        # Keep the whole selection, not just the adapter: `self.llm` alone
        # cannot tell callers that its output is invented.
        self._llm_selection = resolve_llm(self.settings)
        return self._llm_selection.llm

    @property
    def llm_is_simulated(self) -> bool:
        """True when `self.llm` returns INVENTED text (no real provider).

        Exposed so an API/UI can warn that anything researched in this
        process is not real. Nothing in the container branches on it —
        wiring stays identical either way.
        """
        return self._llm_selection.simulated

    @property
    def llm_status(self) -> dict[str, object]:
        """Serializable LLM health snapshot (provider/model/simulated/reason).

        Secret-free by construction (see LLMSelection.error_type), so it is
        safe to hand to a controller as-is.
        """
        return {**self._llm_selection.status, "routes": self.llm_router.status()}

    def _build_embeddings(self):
        s = self.settings
        if s.embedding_provider == "openai" and s.openai_api_key:
            try:
                from .infrastructure.llm.embeddings import OpenAIEmbedding

                return OpenAIEmbedding(s.openai_api_key, s.embedding_model, s.embedding_dim)
            except Exception as exc:  # pragma: no cover
                logger.warning("OpenAI embeddings unavailable (%s); using fake.", exc)
        return FakeEmbedding(s.embedding_dim)

    def _build_vector_store(self):
        reused = self._reuse.get("vector_store")
        if isinstance(reused, InMemoryVectorStore):
            # A rebuild after saving an integration must not wipe the knowledge
            # index (in memory with SQLite): no reindex, no embedding calls.
            return reused
        if self.settings.resolved_vector_store == "pgvector":
            from .infrastructure.vector_store.pgvector_store import (
                PgVectorStore,
                VectorDimensionMismatch,
            )

            try:
                return PgVectorStore(
                    self.engine,
                    self.settings.embedding_dim,
                    recreate_on_dim_change=self.settings.vector_store_recreate_on_dim_change,
                )
            except VectorDimensionMismatch:
                # Not survivable by falling back: an in-memory store starts
                # EMPTY, so every retrieval would return nothing and the agents
                # would quietly write briefs with no grounding — the exact
                # failure this whole change is meant to remove. Refuse to boot.
                raise
            except Exception as exc:  # pragma: no cover
                logger.warning("pgvector unavailable (%s); using in-memory store.", exc)
        return InMemoryVectorStore()

    def _build_crawler(self):
        if self.settings.crawler_provider == "none":
            return NullCrawler()
        if self.settings.crawler_provider == "crawl4ai":
            try:
                from .infrastructure.crawlers.crawl4ai_crawler import Crawl4AICrawler

                return Crawl4AICrawler()
            except Exception as exc:  # pragma: no cover
                logger.warning("crawl4ai unavailable (%s); using mock crawler.", exc)
        return MockCrawler()

    def _build_enrichment(self):
        s = self.settings
        if s.enrichment_provider == "apollo" and s.apollo_api_key:
            from .infrastructure.external.apollo_enrichment import ApolloEnrichmentProvider

            return ApolloEnrichmentProvider(s.apollo_api_key, s.apollo_base_url)
        if s.enrichment_provider == "http" and s.enrichment_api_url:
            from .infrastructure.external.http_enrichment import HttpEnrichmentProvider

            return HttpEnrichmentProvider(s.enrichment_api_url, s.enrichment_api_key)
        return MockEnrichmentProvider()

    def _build_prospect_search(self):
        """Aggregate every AVAILABLE prospect source instead of picking one.

        The old logic returned exactly one provider by priority (Apollo first),
        so with an Apollo key the web-scraping source never ran and results only
        ever came from Apollo. Now we build every enabled source and combine
        them through ``CompositeProspectSearch`` (Apollo first = it wins dedup
        ties as the richer source; scraping adds companies Apollo missed). With
        a single source available it behaves exactly as before.
        """
        s = self.settings
        providers = []
        if s.apollo_api_key:
            providers.append(ApolloProspectSearch(s.apollo_api_key, s.apollo_base_url))
        if s.prospect_scraping_enabled:
            from .infrastructure.external.web_scraping_search import WebScrapingProspectSearch

            # Without this ladder the adapter is DuckDuckGo-only, and DDG
            # answers HTTP 202 (bot challenge) from this network, so every
            # search would come back empty.
            providers.append(WebScrapingProspectSearch(web_intel=self.search_ladder))
        if not providers:
            return DisabledProspectSearch()
        if len(providers) == 1:
            return providers[0]
        from .infrastructure.external.composite_search import CompositeProspectSearch

        return CompositeProspectSearch(providers)

    def _build_search_ladder(self):
        """The ONE multi-engine search ladder (DDG -> Startpage -> Mojeek ->
        Brave, per-engine cooldown, optional Serper API), shared process-wide.

        A single instance on purpose: its rate-limit budget is per-IP, so two
        instances would each keep a private cooldown table and re-hammer engines
        the other already knows are parked. Safe to share across threads: the
        scraped ladder (`_last_search`, `_cooldowns`) runs under `_scrape_lock`,
        so concurrent callers (e.g. the investigation's signals + people pass)
        queue for the engines instead of bursting them.

        Built unconditionally, unlike `web_intel`: resolving a company's domain
        is not deep research, so it must not disappear when COMPANY_RESEARCH_DEEP
        is off.
        """
        from .infrastructure.external.site_crawler import HttpWebIntel

        # With a search API key the deep research reads real (Google) results;
        # engine scraping rate-limits after 2-3 queries and stays the fallback.
        s = self.settings
        search_api = None
        if s.search_api_key and (s.search_api_provider or "serper").lower() == "serper":
            from .infrastructure.external.http_search import SerperSearch

            search_api = SerperSearch(s.search_api_key, s.search_api_base_url)
        elif (s.search_api_provider or "").lower() == "openai" and s.openai_api_key:
            # No search key of its own: rides the OpenAI key via the hosted
            # web_search tool. Pricier per query than Serper, but it answers
            # where every scraped engine challenges us.
            from .infrastructure.external.openai_search import OpenAIWebSearch

            search_api = OpenAIWebSearch(
                s.openai_api_key, s.search_api_model or s.llm_model
            )
        # Self-hosted search goes FIRST: free, no key. SearXNG (fast, many
        # engines) then OpenSERP (a real browser, turned away less often); the
        # API above only answers what both could not, and the scraped engines
        # stay behind everything.
        search_api = self._with_self_hosted(search_api)
        return HttpWebIntel(search_api=search_api)

    def _with_self_hosted(self, search_api):
        """``search_api`` with the configured SearXNG and OpenSERP in front of
        it, in that order. Unchanged when neither URL is set."""
        from .infrastructure.external.searxng_search import ChainedSearch, SearxngSearch

        sources = []
        if (self.settings.searxng_url or "").strip():
            sources.append(SearxngSearch(self.settings.searxng_url.strip()))
        if (self.settings.openserp_url or "").strip():
            from .infrastructure.external.openserp_search import OpenserpSearch

            sources.append(OpenserpSearch(self.settings.openserp_url.strip()))
        if search_api is not None:
            sources.append(search_api)
        if not sources:
            return None
        chain = sources[-1]
        for source in reversed(sources[:-1]):
            chain = ChainedSearch(source, chain)
        return chain

    def _build_tax_registry(self):
        from .infrastructure.external.sri_registry import SriRegistry

        # Name -> RUC needs a search API; scraped engines are not reliable
        # enough to resolve an identity, so without one only RUCs resolve.
        return SriRegistry(getattr(self.search_ladder, "_search_api", None))

    def _build_domain_finder(self):
        from .infrastructure.external.web_scraping_search import WebScrapingProspectSearch

        # Same shared ladder as `prospect_search`: one cooldown table, one clock,
        # so the two adapters throttle each other instead of racing to burn
        # Startpage (today the only engine that answers from this network).
        scraper = WebScrapingProspectSearch(web_intel=self.search_ladder)
        s = self.settings
        api = None
        if s.search_api_key and (s.search_api_provider or "serper").lower() == "serper":
            from .infrastructure.external.http_search import SerperSearch

            api = SerperSearch(s.search_api_key, s.search_api_base_url)
        api = self._with_self_hosted(api)
        if api is not None:
            from .infrastructure.external.http_search import CompositeDomainFinder

            return CompositeDomainFinder(api, scraper)
        return scraper

    def _build_company_enrichment(self):
        """Chain every source instead of picking one: Apollo (when keyed) +
        people named on public web pages + the AI/web firmographic estimate.
        Before, an Apollo key meant Apollo ONLY — the web channel never ran."""
        s = self.settings
        from .infrastructure.external.composite_company_enrichment import (
            CompositeCompanyEnrichment,
        )
        from .infrastructure.external.fallback_company_enrichment import (
            FallbackCompanyEnrichment,
        )

        primary = None
        if s.apollo_api_key:
            from .infrastructure.external.apollo_company import ApolloCompanyEnrichment

            primary = ApolloCompanyEnrichment(s.apollo_api_key, s.apollo_base_url)
        # Reading the company's own "equipo / quiénes somos" pages is not deep
        # research, so the roster's web channel rides the UNGATED ladder (like
        # SiteEmailScraper) and keeps working with COMPANY_RESEARCH_DEEP off.
        people_agent = (
            PeopleScrapeAgent(self.llm_router.for_agent("people"), web_intel=self.search_ladder)
            if s.prospect_scraping_enabled
            else None
        )
        # web_intel is already built for the research agent; reuse it so the
        # AI estimate reads the same site/search evidence.
        # LinkedIn via Apify: only fills the decision map's empty roles
        # (pay-per-profile), never the bulk roster.
        linkedin = None
        if s.apify_api_token:
            from .infrastructure.external.apify_linkedin import ApifyLinkedInPeople

            linkedin = ApifyLinkedInPeople(
                s.apify_api_token,
                s.apify_base_url,
                s.apify_linkedin_actor,
                max_profiles=s.apify_max_profiles,
            )
        # LinkedIn from search results (free) runs BEFORE Apify: Apify is
        # then asked only for the roles the free search left empty.
        linkedin_web = None
        if s.linkedin_web_search_enabled:
            from .infrastructure.external.search_linkedin import SearchLinkedInPeople

            linkedin_web = SearchLinkedInPeople(self.search_ladder)
        return CompositeCompanyEnrichment(
            primary=primary,
            fallback=FallbackCompanyEnrichment(self.llm_router.for_agent("research"), self.web_intel),
            people_agent=people_agent,
            linkedin=linkedin,
            linkedin_web=linkedin_web,
        )

    # --- auth seed (idempotent) -------------------------------------
    def seed_admin(self) -> None:
        """Create the seeded admin if no user has that email yet.

        Idempotent: editing SEED_ADMIN_PASSWORD does NOT overwrite an
        existing user's password. The admin joins the default workspace,
        so previously created leads/profiles stay visible to them.
        """
        email = self.settings.seed_admin_email.strip().lower()
        if self.user_repo.get_by_email(email) is not None:
            return
        try:
            self.create_user_uc.execute(
                workspace_id=self.default_workspace_id,
                email=email,
                full_name="Administrador",
                password=self.settings.seed_admin_password,
                role="admin",
            )
            logger.info("Seeded admin user %s", email)
        except Exception:  # pragma: no cover - best-effort seed
            logger.exception("seed admin failed")

    # --- interest filter seed (idempotent) --------------------------
    def seed_interest_filter(self) -> None:
        """Ensure the default workspace has an enabled interest filter so the
        weekly company pipeline (and its scheduler) has something to run."""
        ws = self.default_workspace_id
        if self.interest_filters_repo.get_for_workspace(ws) is not None:
            return
        try:
            self.interest_filters_repo.upsert(default_interest_filter(ws))
            logger.info("Seeded default interest filter")
        except Exception:  # pragma: no cover - best-effort seed
            logger.exception("seed interest filter failed")

    # --- demo seed (idempotent) -------------------------------------
    def seed_demo(self) -> None:
        ws = self.default_workspace_id
        ctx = self.context.get()

        if not self.profiles_repo.list(ws):
            demo = [
                ("https://www.linkedin.com/in/demo-sales-leader", "Líder de Ventas Demo", "prospección con IA"),
                ("https://www.linkedin.com/in/growth-expert-demo", "Experta en Growth", "growth B2B"),
            ]
            for url, name, topic in demo:
                try:
                    self.create_profile_uc.execute(CreateSalesProfileCommand(ws, url, name, topic))
                except Exception:  # pragma: no cover - best-effort seed
                    logger.exception("seed profile failed")

        if not self.knowledge_repo.list(ws):
            docs = [
                (
                    "Playbook de primer contacto",
                    KnowledgeType.PLAYBOOK,
                    "Primer contacto: personaliza el mensaje con un gancho del titular del "
                    "lead, aporta una idea de valor concreta, propón una charla breve y deja "
                    "una salida fácil. Evita el spam y los mensajes genéricos.",
                ),
                ("Oferta comercial", KnowledgeType.OFFER, ctx.offer or "Plataforma de prospección B2B con IA."),
                ("Perfil de cliente ideal (ICP)", KnowledgeType.COMPANY, ctx.icp or "Equipos de ventas B2B."),
            ]
            for title, doc_type, content in docs:
                try:
                    self.upload_knowledge_uc.execute(ws, title, content, doc_type)
                except Exception:  # pragma: no cover
                    logger.exception("seed knowledge failed")

        if not self.runs_repo.list(ws):
            try:
                self.run_prospecting_uc.execute(
                    RunProspectingCommand(
                        workspace_id=ws, posts_per_profile=3, engagers_per_post=8, trigger="seed"
                    )
                )
            except Exception:  # pragma: no cover
                logger.exception("seed prospecting run failed")
