"""Application settings (composition-root configuration).

Pure configuration object. No business logic lives here — it only
declares how infrastructure adapters should be wired. Every field has
a safe local default so the app runs without external services.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/  (settings.py is at backend/app/config/settings.py)
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"

# Insecure default: fine for local/docker, rejected in production by the
# _guard_prod_secret validator. Override via the JWT_SECRET env var.
_DEFAULT_JWT_SECRET = "dev-insecure-jwt-secret-change-me"
_DEFAULT_SEED_ADMIN_PASSWORD = "changeme123"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App ---
    app_name: str = "Prospección B2B"
    environment: Literal["local", "docker", "production"] = "local"
    debug: bool = True
    api_prefix: str = "/api"
    # Seed fake demo profiles/leads on boot. Set SEED_DEMO=false to keep
    # the database empty (e.g. when working with real data only).
    seed_demo: bool = True

    # --- Auth (JWT + seeded admin) ---
    # HS256-signed access tokens. ALWAYS override jwt_secret in production
    # via JWT_SECRET (enforced by _guard_prod_secret below).
    jwt_secret: str = _DEFAULT_JWT_SECRET
    # Clave para cifrar las API keys que se guardan desde la vista de
    # Configuración. Vacía = se deriva de JWT_SECRET (cambiar JWT_SECRET deja
    # esas claves ilegibles y hay que volver a cargarlas).
    secrets_encryption_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480  # 8 hours

    # Seeded on boot when missing. The seeded company REUSES the existing
    # default workspace, so leads/profiles created earlier stay visible.
    seed_admin_email: str = "admin@seteinfo.local"
    seed_admin_password: str = _DEFAULT_SEED_ADMIN_PASSWORD
    seed_workspace_name: str = "Seteinfo"

    # --- Database ---
    database_url: str = Field(
        default=f"sqlite:///{(DATA_DIR / 'prospeccion.db').as_posix()}"
    )

    # --- CORS ---
    # NoDecode disables pydantic-settings' JSON pre-parse for this complex
    # field, so a comma-separated env value (e.g. "http://a,http://b") reaches
    # the _split_cors validator below instead of failing JSON decoding.
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:4300",
        "http://localhost:4200",
    ]

    # --- LLM ---
    llm_provider: Literal["fake", "openai", "anthropic"] = "fake"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    # Endpoints configurables (proxy, gateway corporativo, Azure OpenAI,
    # servidor compatible con OpenAI). Vacío = el endpoint oficial del SDK.
    openai_base_url: str | None = None
    anthropic_base_url: str | None = None
    # Orquestación multimodelo. Cada agente puede usar su propio modelo y una
    # cadena de respaldo, separada por "|" (si el primero falla, entra el
    # siguiente). Formato: "agente=proveedor:modelo|proveedor:modelo;..."
    #   LLM_ROUTES="research=anthropic:claude-sonnet-5-5|openai:gpt-5.6;validator=openai:gpt-5.6"
    # Agentes: research, signals, brief, outreach, validator, people,
    # orchestrator, memory, identity, notes, filters. Los que no aparecen usan
    # LLM_PROVIDER/LLM_MODEL (+ LLM_FALLBACK si está definido).
    llm_routes: str = ""
    # Respaldo global para el modelo por defecto: "proveedor:modelo|...".
    llm_fallback: str = ""
    # A simulated LLM invents the text that agents then PERSIST
    # (research_summary, buy signals, briefs), and stored fake prose is
    # indistinguishable from real research. Booting simulated stays allowed
    # by default because offline dev and the test suite depend on it — the
    # container just shouts about it (see resolve_llm). Set this to false
    # where invented data would be worse than a failed boot (e.g. the
    # deployment that runs the weekly pipeline against the real database).
    llm_allow_simulated: bool = True

    # --- Embeddings ---
    # "fake" is a hashing vectorizer: it matches SHARED TOKENS, not meaning, so
    # RAG only finds documents that reuse the query's words. Good enough to run
    # offline and for the test suite; switch to "openai" for retrieval that
    # actually grounds a brief. Changing provider or dimension invalidates
    # every stored vector — see `vector_store_recreate_on_dim_change`.
    embedding_provider: Literal["fake", "openai", "sentence_transformers"] = "fake"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 384

    # --- Vector store ---
    vector_store: Literal["auto", "pgvector", "memory"] = "auto"
    # Vectors from two different models are not comparable, so the pgvector
    # table refuses to boot when EMBEDDING_DIM no longer matches the column.
    # Turning this on lets it DROP the indexed vectors and start over; the
    # document text survives, so `POST /knowledge/reindex` rebuilds them.
    vector_store_recreate_on_dim_change: bool = False

    # --- RAG retrieval ---
    # How much retrieved knowledge reaches a prompt, and how relevant it must
    # be to earn the slot. `rag_min_score` is a cosine floor: 0.0 admits
    # anything uncorrelated, which is how an unrelated playbook ends up cited
    # as evidence.
    #
    # 0.30 is measured against text-embedding-3-small, not picked by feel: an
    # off-topic query peaked at 0.226 and an unrelated HR document reached
    # 0.263 on an on-topic query, while real matches all scored above 0.358.
    # Re-measure once the real knowledge base is loaded — this came from a
    # small sample. The floor is meaningless under EMBEDDING_PROVIDER=fake,
    # where retrieval is suppressed entirely (see below).
    rag_top_k: int = 4
    rag_min_score: float = 0.30
    rag_max_per_document: int = 2
    # Let hashed (simulated) embeddings feed the prompts anyway. Off by
    # default: measured on the seed documents, hashed vectors rank an HR
    # policy above the matching playbook, so what they retrieve would enter a
    # brief labelled as the only valid source of facts. Turn on only to
    # exercise the plumbing end to end — never where briefs are trusted.
    rag_allow_simulated_embeddings: bool = False

    # --- Crawler ---
    # none = run the workflow but discover nothing (0 posts/leads), so the
    # app stays empty instead of generating the mock pool.
    crawler_provider: Literal["mock", "crawl4ai", "none"] = "mock"

    # --- Enrichment ---
    # apollo = use Apollo's /people/match (needs APOLLO_API_KEY) to reveal
    # verified emails; http = your own provider via ENRICHMENT_API_URL.
    enrichment_provider: Literal["mock", "http", "apollo"] = "mock"
    enrichment_api_url: str | None = None
    enrichment_api_key: str | None = None

    # --- Apollo (prospect search by filters) ---
    # Requires a PAID Apollo plan with API access. Empty = search disabled.
    apollo_api_key: str | None = None
    apollo_base_url: str = "https://api.apollo.io/api/v1"

    # --- Apify (LinkedIn) — fills empty roles of the buying committee ---
    # Runs a LinkedIn "company employees" actor scoped to the company's
    # LinkedIn page, filtered by the missing roles' titles. Pay-per-result on
    # Apify: APIFY_MAX_PROFILES caps how many profiles one search may return.
    apify_api_token: str | None = None
    apify_base_url: str = "https://api.apify.com/v2"
    apify_linkedin_actor: str = "harvestapi~linkedin-company-employees"
    apify_max_profiles: int = 10

    # When there's no Apollo key, fall back to web-scraping discovery (finds
    # company domains via a search engine, then tech-detects + scrapes each).
    prospect_scraping_enabled: bool = True

    # --- Web search API (optional, for resolving a company's real website) ---
    # Domain discovery (the EC commercial-name resolver, the domain finder)
    # uses search-engine SCRAPING by default, which many networks/datacenters
    # block (DuckDuckGo/Bing return bot challenges). Set a key here to use a
    # real search API instead — scraping stays as the automatic fallback.
    # Provider "serper" = Serper.dev (Google results as JSON, free tier).
    # Provider "openai" = OpenAI's hosted web_search tool: needs no key here
    # (reuses OPENAI_API_KEY) and runs on SEARCH_API_MODEL, default LLM_MODEL.
    search_api_provider: str = "serper"
    search_api_model: str | None = None
    search_api_key: str | None = None
    search_api_base_url: str = "https://google.serper.dev"
    # Self-hosted SearXNG metasearch (docker-compose service "searxng"). When
    # set it is the FIRST search source for every web search (Google, Bing,
    # Brave, DuckDuckGo... fanned out by SearXNG, JSON, no key, no cost); the
    # search API above, then the scraped engines, stay as fallbacks.
    searxng_url: str | None = None
    # Self-hosted OpenSERP (docker-compose service "openserp"): Google, Bing
    # and DuckDuckGo loaded in a real browser. Second source, after SearXNG.
    openserp_url: str | None = None

    # LinkedIn people via search-engine results (site:linkedin.com/in), no
    # Apify: fills the decision map's empty roles for free, from the result
    # title "Nombre - Cargo - Empresa | LinkedIn". Runs before Apify; Apify
    # (when keyed) is only asked for the roles still empty.
    linkedin_web_search_enabled: bool = True

    # --- Company qualification pipeline (weekly, automatic) ---
    # The in-app scheduler runs the discover->detect->research->qualify flow
    # on this cadence for every workspace with an enabled interest filter.
    company_pipeline_enabled: bool = True
    company_pipeline_interval_days: int = 7
    company_pipeline_max_companies: int = 50
    # LLM research over each discovered company (needs a real LLM provider
    # to produce content; with the fake LLM the node simply reports 0).
    company_research_enabled: bool = True
    company_research_max: int = 20  # cap LLM calls per run (cost/latency)
    # Deep research: crawl the company's key site pages + read accessible
    # web-search results, and allow ONE extra model-directed search round.
    company_research_deep: bool = True
    company_research_max_pages: int = 5  # site pages per company

    # --- WhatsApp (experimental connector) ---
    whatsapp_enabled: bool = False
    whatsapp_provider: Literal["stub", "openwa"] = "stub"
    whatsapp_session_dir: str = (DATA_DIR / "wa_sessions").as_posix()

    # --- CAG: cached/static commercial context ---
    cag_config_path: str = (
        BASE_DIR / "app" / "config" / "commercial_context.yaml"
    ).as_posix()
    # Catálogo de productos y reglas de puntuación (descubrimiento).
    products_config_path: str = (
        BASE_DIR / "app" / "config" / "products.yaml"
    ).as_posix()
    # Presupuesto del chat de descubrimiento por turno: cuánto trabajo puede
    # pedir un plan (del LLM, que es dato no confiable). Las investigaciones
    # rastrean la web de forma secuencial, por eso son pocas.
    chat_max_tasks: int = 3
    chat_max_investigations: int = 1

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _guard_prod_secret(self) -> "Settings":
        if self.environment == "production" and self.jwt_secret == _DEFAULT_JWT_SECRET:
            raise ValueError(
                "JWT_SECRET must be set to a strong, unique value in production."
            )
        if (
            self.environment == "production"
            and self.seed_admin_password == _DEFAULT_SEED_ADMIN_PASSWORD
        ):
            raise ValueError(
                "SEED_ADMIN_PASSWORD must not be the default value in production."
            )
        if self.environment == "production":
            self.debug = False  # never expose debug behaviour in production
        return self

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgres")

    @property
    def resolved_vector_store(self) -> str:
        if self.vector_store != "auto":
            return self.vector_store
        return "pgvector" if self.is_postgres else "memory"


@lru_cache
def get_settings() -> Settings:
    return Settings()
