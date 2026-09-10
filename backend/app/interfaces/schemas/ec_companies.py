from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from ...domain.entities.ec_company import EcCompany
from ...domain.services.genesys_fit import score_genesys_fit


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

    @classmethod
    def from_entity(cls, c: EcCompany) -> "EcCompanyOut":
        fit = score_genesys_fit(
            activity=c.activity, employees=c.employees, revenue=c.revenue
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
        )


class EcCompaniesResult(BaseModel):
    items: list[EcCompanyOut]
    total: int


class ChatRequest(BaseModel):
    message: str
    # Continue an existing thread; omit (or null) to start a new conversation.
    conversation_id: str | None = None


class AppliedFilter(BaseModel):
    """The structured filter the assistant inferred from the message — shown
    back to the user so they see how their question was interpreted."""

    q: str | None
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


class ChatTaskResult(BaseModel):
    """One task the search orchestrator planned and a worker executed."""

    label: str
    lookup: bool
    error: str | None = None
    applied_filter: AppliedFilter
    total: int
    results: list[EcCompanyOut]
    # Present only for analysis tasks (a "consultar" turn).
    insight: ChatInsight | None = None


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


class ChatMessageOut(BaseModel):
    seq: int
    role: str  # "user" | "assistant"
    content: str
    created_at: datetime
    # Assistant turns carry their structured trace: {intent, tasks: [...]},
    # where each task mirrors ChatTaskResult (results as plain dicts).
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
