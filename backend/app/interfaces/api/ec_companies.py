from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..controllers.ec_companies_controller import (
    EcChatController,
    EcCompaniesController,
    EcSalesIntelController,
)
from ..schemas.ec_companies import (
    ChatConversationDetailOut,
    ChatConversationsResult,
    ChatRequest,
    ChatResponse,
    EcCompaniesResult,
    EcCompanyOut,
    ProductsResult,
    SalesIntelOut,
    SalesIntelRequest,
)
from ...application.errors import ValidationError
from ...domain.repositories.ec_company_repository import EcCompanyFilter
from .deps import (
    get_ec_chat_controller,
    get_ec_companies_controller,
    get_ec_sales_intel_controller,
)

router = APIRouter(tags=["ec-companies"])


@router.post("/ec-companies/chat", response_model=ChatResponse)
def chat_search(
    body: ChatRequest,
    ctrl: EcChatController = Depends(get_ec_chat_controller),
):
    """Ask in plain language. The orchestrator plans 1..N search tasks,
    workers run them in parallel, and the turn is stored in a persistent
    conversation: pass ``conversation_id`` to continue a thread (follow-ups
    inherit the previous filters), omit it to start a new one."""
    return ctrl.chat(body)


@router.get("/ec-companies/chat/conversations", response_model=ChatConversationsResult)
def list_chat_conversations(
    ctrl: EcChatController = Depends(get_ec_chat_controller),
):
    """The workspace's search threads, most recently active first."""
    return ctrl.conversations()


@router.get(
    "/ec-companies/chat/conversations/{conversation_id}",
    response_model=ChatConversationDetailOut,
)
def get_chat_conversation(
    conversation_id: str,
    ctrl: EcChatController = Depends(get_ec_chat_controller),
):
    """Full thread with its messages in sequence order (seq 1, 2, 3…)."""
    return ctrl.conversation(conversation_id)


@router.post("/ec-companies/{ruc}/sales-intel", response_model=SalesIntelOut)
def ec_company_sales_intel(
    ruc: str,
    body: SalesIntelRequest | None = None,
    refresh: bool = False,
    ctrl: EcSalesIntelController = Depends(get_ec_sales_intel_controller),
):
    """Ficha de venta of a registry company: promotes it to an account (or
    reuses the existing one), investigates it and builds the consultative brief.

    Slow the first time (sequential web scraping); a ficha investigated in the
    last days is served from storage unless ``refresh`` (query or body) is set.
    When the official website cannot be confirmed it answers
    ``status="needs_domain"`` without investigating — send ``domain`` then."""
    body = body or SalesIntelRequest()
    return ctrl.sales_intel(ruc, domain=body.domain, refresh=refresh or body.refresh)


_COUNTRIES = {"EC", "PE"}
_TIERS = {"alta", "media"}


@router.get("/products", response_model=ProductsResult)
def list_products(
    ctrl: EcCompaniesController = Depends(get_ec_companies_controller),
):
    """Catálogo de productos SETEINFO (config/products.yaml)."""
    return ctrl.products()


@router.get("/ec-companies", response_model=EcCompaniesResult)
def list_ec_companies(
    q: str | None = None,
    province: str | None = None,
    ciiu: str | None = None,
    activity: str | None = None,
    company_type: str | None = None,
    min_revenue: float | None = None,
    max_revenue: float | None = None,
    min_employees: int | None = None,
    max_employees: int | None = None,
    has_financials: bool | None = None,
    legal_status: str | None = None,
    has_phone: bool | None = None,
    city: str | None = None,
    country: str | None = Query(None, description="EC, PE o EC,PE"),
    product: str | None = Query(None, description="Clave de producto (GET /products)"),
    min_tier: str | None = Query(None, description="alta | media"),
    exclude_defunct: bool = False,
    order_by: str = "revenue",
    descending: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctrl: EcCompaniesController = Depends(get_ec_companies_controller),
):
    """Search Ecuador's company registry (SuperCías open data).

    ``order_by`` accepts revenue | employees | net_profit | assets | name |
    genesys_score (contact-center fit) | priority (puntuación del ``product``
    activo, o Genesys si no se indica, nulos al final); ``exclude_defunct=true`` hides
    dissolved/liquidated companies while keeping rows whose SITUACIÓN LEGAL
    is unknown.
    """
    countries = tuple(
        c.strip().upper() for c in (country or "").split(",") if c.strip()
    )
    if any(c not in _COUNTRIES for c in countries):
        raise ValidationError("country debe ser EC, PE o EC,PE")
    if min_tier is not None and min_tier not in _TIERS:
        raise ValidationError("min_tier debe ser 'alta' o 'media'")
    if product is not None and product not in ctrl.product_keys():
        raise ValidationError(f"Producto desconocido: {product}")
    filter_kwargs: dict = dict(
        countries=countries,
        product_key=product,
        min_tier=min_tier,
        q=q,
        province=province,
        ciiu=ciiu,
        activity=activity,
        company_type=company_type,
        min_revenue=min_revenue,
        max_revenue=max_revenue,
        min_employees=min_employees,
        max_employees=max_employees,
        has_financials=has_financials,
        legal_status=legal_status,
        has_phone=has_phone,
        city=city,
        order_by=order_by,
        descending=descending,
        limit=limit,
        offset=offset,
    )
    # `exclude_defunct` is being added to EcCompanyFilter in a parallel
    # change; the guard keeps this router importable and working whether or
    # not that field has landed yet (the param is simply ignored until then).
    if "exclude_defunct" in EcCompanyFilter.__dataclass_fields__:
        filter_kwargs["exclude_defunct"] = exclude_defunct
    return ctrl.list(EcCompanyFilter(**filter_kwargs))


@router.get("/ec-companies/stats")
def ec_companies_stats(
    ctrl: EcCompaniesController = Depends(get_ec_companies_controller),
):
    """Catalogue size + freshness (how many rows, how many with financials)."""
    return ctrl.stats()


@router.get("/ec-companies/{ruc}", response_model=EcCompanyOut)
def get_ec_company(
    ruc: str,
    country: str = Query("EC", description="EC o PE"),
    ctrl: EcCompaniesController = Depends(get_ec_companies_controller),
):
    """Detalle de la empresa con ``opportunities``: ProductScore completo por
    producto, calculado en vivo, de mayor a menor prioridad."""
    if country.strip().upper() not in _COUNTRIES:
        raise ValidationError("country debe ser EC o PE")
    return ctrl.get(ruc, country.strip().upper())
