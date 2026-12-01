from __future__ import annotations

from datetime import date, datetime

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ...domain.entities.ec_company import EcCompany
from ...domain.services.genesys_fit import score_genesys_fit


class ProductScoreBrief(BaseModel):
    """Resumen compacto para filas de tabla."""

    product_key: str
    product_name: str
    affinity: int
    priority: int
    tier: str  # alta | media | baja
    confidence: str  # alta | media | baja


class ScoreFactorOut(BaseModel):
    label: str
    detail: str
    points: int


class ProductScoreOut(ProductScoreBrief):
    economic_capacity: int | None  # null = desconocida (sin ventas ni empleados)
    contactability: int
    data_quality: int
    factors: list[ScoreFactorOut] = Field(default_factory=list)
    available: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    needs_validation: list[str] = Field(default_factory=list)
    suggested_titles: list[str] = Field(default_factory=list)
    model_version: str
    disclaimer: str

    @classmethod
    def from_score(cls, sc) -> "ProductScoreOut":
        return cls(
            product_key=sc.product_key, product_name=sc.product_name,
            affinity=sc.affinity, priority=sc.priority, tier=sc.tier,
            confidence=sc.confidence, economic_capacity=sc.economic_capacity,
            contactability=sc.contactability, data_quality=sc.data_quality,
            factors=[ScoreFactorOut(label=f.label, detail=f.detail, points=f.points)
                     for f in sc.factors],
            available=list(sc.available), missing=list(sc.missing),
            needs_validation=list(sc.needs_validation),
            suggested_titles=list(sc.suggested_titles),
            model_version=sc.model_version, disclaimer=sc.disclaimer,
        )

    def brief(self) -> ProductScoreBrief:
        return ProductScoreBrief(
            product_key=self.product_key, product_name=self.product_name,
            affinity=self.affinity, priority=self.priority, tier=self.tier,
            confidence=self.confidence,
        )


class UseCaseOut(BaseModel):
    key: str
    name: str
    description: str


class ProductOut(BaseModel):
    key: str
    name: str
    description: str
    use_cases: list[UseCaseOut]
    departments: list[str]
    titles: list[str]


class ProductsResult(BaseModel):
    version: str
    products: list[ProductOut]


class EcCompanyOut(BaseModel):
    id: str
    ruc: str
    name: str
    expediente: str | None
    company_type: str | None
    province: str | None
    ciiu_code: str | None
    ciiu_section: str | None
    activity: str | None
    fiscal_year: int | None
    revenue: float | None
    total_income: float | None
    assets: float | None
    equity: float | None
    net_profit: float | None
    employees: int | None
    has_financials: bool
    # --- SuperCías directory contact fields. Default None: rows ingested
    # before the directory join simply serialise without them, so no caller
    # or fixture built around the old shape breaks. ---
    phone: str | None = None  # E.164 ("+5932…") when normalisable
    legal_status: str | None = None  # SITUACIÓN LEGAL (ACTIVA, DISOLUC.…)
    legal_rep_name: str | None = None  # REPRESENTANTE
    legal_rep_title: str | None = None  # CARGO
    # True when REPRESENTANTE is itself a company (S.A./CIA/LTDA…) and must
    # never be treated as a person to contact; None = not analysed.
    legal_rep_is_company: bool | None = None
    city: str | None = None
    # --- Detail-page directory fields. Same compatibility contract as the
    # contact fields above: default None so rows ingested before the directory
    # join (and callers built around the old shape) keep working unchanged. ---
    canton: str | None = None
    address: str | None = None  # CALLE + NÚMERO + INTERSECCIÓN + BARRIO
    subscribed_capital: float | None = None  # CAPITAL SUSCRITO
    incorporation_date: date | None = None  # FECHA_CONSTITUCION
    last_balance_year: int | None = None  # ÚLTIMO BALANCE
    directory_updated_at: datetime | None = None  # file's FECHA DE ACTUALIZACION
    # Probabilidad (0-100) de que la empresa necesite un contact center tipo
    # Genesys, estimada con los datos del registro (sector + tamaño + ventas).
    genesys_score: int
    genesys_tier: str  # alto | medio | bajo
    genesys_sector: str
    genesys_reason: str
    # --- multipaís y puntuación por producto (aditivo; defaults = filas antiguas) ---
    country: str = "EC"
    currency: str | None = "USD"
    tax_status: str | None = None  # situación TRIBUTARIA (SRI/SUNAT)
    website: str | None = None
    best_product: ProductScoreBrief | None = None
    product_score: ProductScoreBrief | None = None  # solo con producto activo
    # Solo en el detalle: ProductScore completo, de mayor a menor prioridad.
    opportunities: list[ProductScoreOut] | None = None

    @classmethod
    def from_entity(cls, c: EcCompany) -> "EcCompanyOut":
        fit = score_genesys_fit(
            activity=c.activity, employees=c.employees, revenue=c.revenue, ciiu=c.ciiu_code
        )
        # Prefer the score precomputed at ingest time: it backs the DB ORDER BY,
        # so the number on screen must match the ranking the server applied.
        # Fall back to the live computation only for rows ingested before the
        # column existed (genesys_score is None there).
        score = c.genesys_score if c.genesys_score is not None else fit.score
        return cls(
            id=c.id,
            ruc=c.ruc,
            name=c.name,
            expediente=c.expediente,
            company_type=c.company_type,
            province=c.province,
            ciiu_code=c.ciiu_code,
            ciiu_section=c.ciiu_section,
            activity=c.activity,
            fiscal_year=c.fiscal_year,
            revenue=c.revenue,
            total_income=c.total_income,
            assets=c.assets,
            equity=c.equity,
            net_profit=c.net_profit,
            employees=c.employees,
            has_financials=c.has_financials,
            phone=c.phone,
            legal_status=c.legal_status,
            legal_rep_name=c.legal_rep_name,
            legal_rep_title=c.legal_rep_title,
            legal_rep_is_company=c.legal_rep_is_company,
            city=c.city,
            canton=c.canton,
            address=c.address,
            subscribed_capital=c.subscribed_capital,
            incorporation_date=c.incorporation_date,
            last_balance_year=c.last_balance_year,
            directory_updated_at=c.directory_updated_at,
            genesys_score=score,
            genesys_tier=fit.tier,
            genesys_sector=fit.sector,
            genesys_reason=fit.reason,
            country=c.country or "EC",
            currency=c.currency,
            tax_status=c.tax_status,
            website=c.website,
        )


class EcCompaniesResult(BaseModel):
    items: list[EcCompanyOut]
    total: int
    offset: int = 0
    limit: int = 50
    # Presente cuando se pidió un país sin catálogo cargado (p. ej. PE).
    coverage_note: str | None = None


class ChatContext(BaseModel):
    """Lo que la UI tiene elegido en pantalla (se aplica como filtro del usuario)."""

    model_config = ConfigDict(extra="forbid")

    countries: list[str] = Field(default_factory=list)
    product: str | None = None


class ChatPatch(BaseModel):
    """Cambio determinista sobre el estado de la última búsqueda del hilo.
    Los campos admitidos en ``set``/``remove`` se validan contra el contrato
    (422 si hay uno desconocido)."""

    model_config = ConfigDict(extra="forbid")

    set: dict[str, Any] = Field(default_factory=dict)
    remove: list[str] = Field(default_factory=list)
    select: list[str] = Field(default_factory=list)
    deselect: list[str] = Field(default_factory=list)
    offset: int | None = Field(default=None, ge=0)


class ChatRequest(BaseModel):
    # Vacío solo es válido con ``patch`` (el parche no pasa por el planificador).
    message: str = ""
    # Continue an existing thread; omit (or null) to start a new conversation.
    conversation_id: str | None = None
    context: ChatContext | None = None
    patch: ChatPatch | None = None
    # Tamaño de página (por defecto 20).
    limit: int | None = Field(default=None, ge=1, le=100)


class AppliedFilter(BaseModel):
    """The structured filter the assistant inferred from the message — shown
    back to the user so they see how their question was interpreted."""

    q: str | None
    # Sector search by CIIU code (domain/services/sectors): the catalogue key,
    # its label for the chip, and — when SuperCías does not register that
    # sector (banks, cooperatives) — the note the UI must show.
    sector: str | None = None
    sector_label: str | None = None
    coverage_note: str | None = None
    province: str | None
    min_revenue: float | None
    max_revenue: float | None
    min_employees: int | None
    max_employees: int | None
    order_by: str
    # Directory-era filters (SITUACIÓN LEGAL / phone / city). Default None =
    # "not applied": call sites that predate them keep validating, and the UI
    # only draws a chip when a value is actually present.
    legal_status: str | None = None
    has_phone: bool | None = None
    city: str | None = None
    # True when dissolved/liquidated companies were filtered out of the
    # results (the chat's default for sector searches). Default False =
    # "not applied", mirroring the EcCompanyFilter field.
    exclude_defunct: bool = False
    # --- iteración 1 ---
    countries: list[str] = Field(default_factory=list)
    product: str | None = None
    min_tier: str | None = None


class InsightBucket(BaseModel):
    label: str
    count: int


class ChatInsight(BaseModel):
    """Aggregates over ALL the matches of a task (not just the 20 rows shown)
    — what lets the chat inform ("de las 1.240, el 46% está en Guayas")."""

    total: int
    with_phone: int
    with_financials: int
    high_fit: int  # genesys_score >= 65 (banda "alto")
    revenue_total: float | None = None
    employees_total: int | None = None
    with_employees: int = 0
    by_province: list[InsightBucket] = Field(default_factory=list)
    by_activity: list[InsightBucket] = Field(default_factory=list)
    # --- iteración 1 ---
    by_country: list[tuple[str, int]] = Field(default_factory=list)
    # Empresas con tier "alta" para el producto activo (o Genesys), sobre todo
    # el universo de coincidencias.
    high_affinity: int | None = None
    # Responsables identificados: null = aún no disponible (nunca se muestra como 0).
    with_people: int | None = None


class StateFilterOut(BaseModel):
    field: str
    label: str
    value: str | int | float | bool | None
    origin: str  # user | inherited | default
    removable: bool = True


class ChatState(BaseModel):
    """Memoria de la búsqueda tras el turno (forma exacta del contrato)."""

    model_config = ConfigDict(extra="forbid")

    objective: str | None = None
    product: str | None = None
    use_case: str | None = None
    countries: list[str] = Field(default_factory=list)
    filters: list[StateFilterOut] = Field(default_factory=list)
    order_by: str | None = None
    result_set_id: str | None = None
    selected: list[str] = Field(default_factory=list)
    excluded: list[str] = Field(default_factory=list)


class SalesFindingOut(BaseModel):
    topic: str  # plataforma | canales | operacion | decisores | quejas | vacantes | noticias
    finding: str
    confidence: str  # alta | media | baja
    source: str | None = None


class SalesSignalOut(BaseModel):
    category: str
    description: str
    strength: str
    source: str | None = None


class SalesContactOut(BaseModel):
    name: str
    title: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    source: str | None = None


class SalesEvidenceOut(BaseModel):
    url: str
    title: str | None = None
    source: str
    snippet: str


class SalesIntelRequest(BaseModel):
    # Official website when the automatic resolution could not confirm it.
    domain: str | None = None
    # Re-investigate even if a recent ficha is stored.
    refresh: bool = False


class SalesIntelOut(BaseModel):
    """Ficha de venta of a registry company (mirrors ``SalesIntel.as_dict``).

    ``status="needs_domain"``: the website could not be confirmed, nothing was
    investigated; ``message`` asks for it and ``suggested_domain`` carries the
    best hint. ``company_id`` is the TargetCompany (UI route /companies/{id})."""

    status: str  # ok | needs_domain
    message: str
    suggested_domain: str | None = None
    commercial_name: str | None = None
    ruc: str
    company_id: str | None = None
    name: str | None = None
    domain: str | None = None
    account_band: str | None = None  # A+ | A | B | C
    summary: str = ""
    fit_score: int | None = None
    fit_reason: str = ""
    suggested_approach: str = ""
    pain_hypothesis: str = ""
    value_hypothesis: str = ""
    discovery_questions: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    tech_verdict: str = ""
    findings: list[SalesFindingOut] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    web_evidence: bool = False
    buy_signals: list[SalesSignalOut] = Field(default_factory=list)
    signals_summary: str = ""
    contacts: list[SalesContactOut] = Field(default_factory=list)
    evidence: list[SalesEvidenceOut] = Field(default_factory=list)
    researched_at: str | None = None  # ISO-8601


class ExternalCompanyOut(BaseModel):
    """Empresa hallada fuera del registro (no verificada en SuperCías)."""

    name: str
    domain: str | None = None
    location: str | None = None
    contacts: int = 0
    titles: list[str] = Field(default_factory=list)
    providers: list[str] = Field(default_factory=list)


class ChatTaskResult(BaseModel):
    """One task the search orchestrator planned and a worker executed."""

    label: str
    # sector | empresa | analisis | investigar
    kind: str = "sector"
    lookup: bool
    error: str | None = None
    applied_filter: AppliedFilter
    total: int
    results: list[EcCompanyOut]
    # Present only for analysis tasks (a "consultar" turn).
    insight: ChatInsight | None = None
    # Present only for kind="investigar" once the company was resolved.
    sales_intel: SalesIntelOut | None = None
    # --- iteración 1: paginación, restricciones descartadas y explicación ---
    offset: int = 0
    limit: int = 20
    has_more: bool = False
    # Lo que el validador del plan descartó o corrigió (el redactor lo explica).
    notes: list[str] = Field(default_factory=list)
    # Solo en la intención explicar_puntuacion: la puntuación completa.
    score_explanation: ProductScoreOut | None = None
    # Respaldo fuera del registro (Apollo / web) cuando el catálogo no dio nada.
    external_results: list[ExternalCompanyOut] = Field(default_factory=list)
    external_note: str | None = None


class ChatResponse(BaseModel):
    answer: str
    intent: str
    # "buscar" (the table answers) | "consultar" (the text answers).
    mode: str = "buscar"
    # Clickable follow-up questions computed for this turn.
    suggestions: list[str] = Field(default_factory=list)
    # Primary task (the first one) — kept at the top level so existing
    # clients built around the single-search shape keep working unchanged.
    applied_filter: AppliedFilter
    results: list[EcCompanyOut]
    total: int
    # --- conversational thread ---
    conversation_id: str | None = None
    title: str | None = None
    # Sequence number of the assistant turn inside its conversation.
    seq: int | None = None
    # Every task the orchestrator ran for this turn (1..N, primary first).
    tasks: list[ChatTaskResult] = Field(default_factory=list)
    # --- iteración 1 ---
    state: ChatState | None = None
    intent_type: str | None = None
    notes: list[str] = Field(default_factory=list)


class ChatMessageOut(BaseModel):
    seq: int
    role: str  # "user" | "assistant"
    content: str
    created_at: datetime
    # Assistant turns carry their structured trace: {intent, mode,
    # suggestions, tasks: [...]}, where each task mirrors ChatTaskResult
    # (results as plain dicts; ``kind`` and ``sales_intel`` — the full
    # SalesIntelOut of an "investigar" task — included).
    payload: dict | None = None


class ChatConversationSummaryOut(BaseModel):
    id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ChatConversationsResult(BaseModel):
    items: list[ChatConversationSummaryOut]


class ChatConversationDetailOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    # In seq order (1, 2, 3…): the full replayable dialogue.
    messages: list[ChatMessageOut]
