from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..controllers.companies_controller import CompaniesController
from ..schemas.companies import (
    BringContactsOut,
    BuyingCommitteeOut,
    FillGapsOut,
    CompanyContactOut,
    CompanyEnrichOut,
    CompanyPeopleOut,
    CompanyPersonOut,
    DiscoverSummaryOut,
    InterestFilterFromPromptRequest,
    InterestFilterOut,
    InterestFilterUpdateRequest,
    MarkContactedOut,
    MarkContactedRequest,
    PrepareSummaryOut,
    ProspectFromRegistryOut,
    ProspectFromRegistryRequest,
    ResearchDashboardOut,
    TargetCompanyOut,
    WeeklyDigestOut,
)
from ..schemas.runs import AgentRunOut
from .deps import get_companies_controller

router = APIRouter(tags=["companies"])


@router.get("/companies", response_model=list[TargetCompanyOut])
def list_companies(
    status: str | None = None,
    tech_category: str | None = None,
    min_score: int | None = None,
    search: str | None = None,
    contacted: bool | None = Query(
        None,
        description="true = solo ya contactadas; false = solo pendientes; omitir = todas.",
    ),
    limit: int = Query(100, le=500),
    offset: int = 0,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    return ctrl.list(
        status=status,
        tech_category=tech_category,
        min_score=min_score,
        search=search,
        contacted=contacted,
        limit=limit,
        offset=offset,
    )


# Static routes BEFORE the dynamic /companies/{id} so they aren't shadowed.
@router.post("/companies/pipeline/run", response_model=AgentRunOut)
def run_company_pipeline(ctrl: CompaniesController = Depends(get_companies_controller)):
    """Run the full discover→detect→qualify pipeline now (trigger=manual)."""
    return ctrl.run_pipeline()


@router.post("/companies/prepare", response_model=PrepareSummaryOut)
def prepare_accounts(ctrl: CompaniesController = Depends(get_companies_controller)):
    """Generate missing briefs for the top accounts and report band upgrades
    (also runs weekly from the scheduler)."""
    return ctrl.prepare()


@router.post(
    "/companies/from-registry/{ruc}", response_model=ProspectFromRegistryOut
)
def prospect_from_registry(
    ruc: str,
    body: ProspectFromRegistryRequest,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Promote a SuperCías company (by RUC) into a prospect: find its website
    and pull its employees from Apollo. Pass ``domain`` to skip auto-detection."""
    return ctrl.prospect_from_registry(ruc, body.domain)


@router.get("/companies/interest-filter", response_model=InterestFilterOut)
def get_interest_filter(ctrl: CompaniesController = Depends(get_companies_controller)):
    return ctrl.get_interest_filter()


@router.put("/companies/interest-filter", response_model=InterestFilterOut)
def save_interest_filter(
    body: InterestFilterUpdateRequest,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    return ctrl.save_interest_filter(body)


@router.post("/companies/interest-filter/from-prompt", response_model=InterestFilterOut)
def build_interest_filter_from_prompt(
    body: InterestFilterFromPromptRequest,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Draft the interest filter from a plain-language description (LLM)."""
    return ctrl.build_interest_filter(body)


@router.get("/companies/digest", response_model=WeeklyDigestOut)
def weekly_digest(
    limit: int = Query(25, le=100),
    period: str = "all",
    include_contacted: bool = Query(
        False,
        description="Incluir las cuentas ya contactadas (por defecto quedan fuera).",
    ),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Weekly prioritized account list for the AE (A+/A/B/C ranked).
    ``period`` = week | 2weeks | month | all. Las cuentas ya contactadas se
    excluyen (``totals.contacted`` dice cuántas se ocultaron)."""
    return ctrl.digest(limit=limit, period=period, include_contacted=include_contacted)


@router.post("/companies/contacted", response_model=MarkContactedOut)
def mark_companies_contacted(
    body: MarkContactedRequest,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Marca VARIAS empresas como ya contactadas: salen de prioridades, de la
    preparación automática y del pipeline de descubrimiento."""
    return ctrl.mark_contacted(body.company_ids, body)


@router.delete("/companies/contacted", response_model=MarkContactedOut)
def unmark_companies_contacted(
    company_ids: list[str] = Query(..., description="Ids a devolver a la rotación."),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Devuelve VARIAS empresas a la rotación de prospección."""
    return ctrl.unmark_contacted(company_ids)


@router.get("/companies/research-dashboard", response_model=ResearchDashboardOut)
def research_dashboard(
    limit: int = Query(12, le=50),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Panel de investigación: cobertura de la investigación IA, páginas
    consultadas (evidencia sitio/web), distribución de fit y señales, más las
    últimas empresas investigadas con sus fuentes."""
    return ctrl.research_dashboard(recent_limit=limit)


@router.post("/companies/discover-registry", response_model=DiscoverSummaryOut)
def discover_registry(ctrl: CompaniesController = Depends(get_companies_controller)):
    """Surface a fresh batch of ICP-matching companies from the SuperCías
    registry that aren't prospected yet (also runs weekly via the scheduler)."""
    return ctrl.discover()


@router.get("/companies/{company_id}", response_model=TargetCompanyOut)
def get_company(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    return ctrl.get(company_id)


@router.post("/companies/{company_id}/contacted", response_model=MarkContactedOut)
def mark_company_contacted(
    company_id: str,
    body: MarkContactedRequest | None = None,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """'Ya la contacté': la cuenta sale de la rotación de prospección (no vuelve
    a aparecer en prioridades ni la retrabaja el pipeline)."""
    return ctrl.mark_contacted([company_id], body or MarkContactedRequest())


@router.delete("/companies/{company_id}/contacted", response_model=MarkContactedOut)
def unmark_company_contacted(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Deshace la marca: la cuenta vuelve a la rotación de prospección."""
    return ctrl.unmark_contacted([company_id])


@router.get("/companies/{company_id}/people", response_model=CompanyPeopleOut)
def get_company_people(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """The company's employee roster (filled by POST /enrich)."""
    return ctrl.people(company_id)


@router.get("/companies/{company_id}/buying-committee", response_model=BuyingCommitteeOut)
def get_buying_committee(
    company_id: str,
    product: str | None = Query(None, description="Clave del producto (products.yaml)"),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Mapa de decisores: rol de compra de cada persona conocida para el
    producto, huecos del comité, primer contacto sugerido y organigrama
    ESTIMADO (agrupado por área y nivel). No llama a proveedores."""
    return ctrl.buying_committee(company_id, product)


@router.post("/companies/{company_id}/buying-committee/fill-gaps", response_model=FillGapsOut)
def fill_buying_committee_gaps(
    company_id: str,
    product: str | None = Query(None, description="Clave del producto (products.yaml)"),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Busca en Apollo solo los cargos de los roles vacíos del comité y los
    suma a la plantilla. No revela correos ni teléfonos."""
    return ctrl.fill_committee_gaps(company_id, product)


@router.get("/companies/{company_id}/contacts", response_model=list[CompanyContactOut])
def get_company_contacts(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Key contacts cross-linked with their imported leads (email/phone)."""
    return ctrl.contacts(company_id)


@router.post(
    "/companies/{company_id}/people/{person_id}/enrich",
    response_model=CompanyPersonOut,
)
def enrich_company_person(
    company_id: str,
    person_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Deep-enrich ONE employee (job history, headline, socials, verified
    email/phone) via the provider's per-person match. Costs a credit."""
    return ctrl.enrich_person(company_id, person_id)


@router.post("/companies/{company_id}/contacts/bring", response_model=BringContactsOut)
def bring_company_contacts(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """One click: ensure the roster exists, then reveal verified emails for the
    company's decision-makers (capped to limit provider credits)."""
    return ctrl.bring_contacts(company_id)


@router.post("/companies/{company_id}/enrich", response_model=CompanyEnrichOut)
def enrich_company(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Refresh the Apollo-style profile: firmographics (industry, size,
    revenue, funding) + employee roster. Uses Apollo when APOLLO_API_KEY is
    set; otherwise an AI/web estimate plus demo roster."""
    return ctrl.enrich(company_id)


@router.post("/companies/{company_id}/brief", response_model=TargetCompanyOut)
def generate_account_brief(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Generate the consultative sales brief: A+/A/B/C buyer-readiness score
    plus probable pain, value hypothesis and 3 discovery questions (LLM)."""
    return ctrl.brief(company_id)


@router.post("/companies/{company_id}/outreach", response_model=TargetCompanyOut)
def generate_account_outreach(
    company_id: str,
    person_id: str | None = Query(None, description="Destinatario (persona de la plantilla)"),
    product: str | None = Query(None, description="Producto para el rol en el comité"),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Generate the first-contact outreach (consultative email + LinkedIn
    message + call script) from the brief, addressed to one person of the
    buying committee (by default the suggested first contact) with the angle
    of their role, and reviewed by the quality validator."""
    return ctrl.outreach(company_id, person_id, product)


@router.post("/companies/{company_id}/signals", response_model=TargetCompanyOut)
def detect_buy_signals(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """Detect buy signals (hiring, expansion, transformation, growth, problems)
    from public web evidence — the real 0-30 'señales' score (Fase 4)."""
    return ctrl.signals(company_id)


@router.post("/companies/{company_id}/investigate", response_model=TargetCompanyOut)
def investigate_company(
    company_id: str,
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """One click: scrape the company's site + public web, run the research and
    buy-signal agents, and persist what they found — including the evidence
    (which pages were read) shown in the 'Evidencia' tab."""
    return ctrl.investigate(company_id)


@router.post("/companies/{company_id}/consolidate", response_model=TargetCompanyOut)
def consolidate_company(
    company_id: str,
    deep: bool = Query(
        False,
        description="Force a fresh deep web search even if evidence already exists.",
    ),
    ctrl: CompaniesController = Depends(get_companies_controller),
):
    """One action that leaves the account 'ready to converse': runs the deep web
    investigation (research + buy signals + people + evidence) AND the
    consultative brief in a single pass, persisting everything. The deep web
    search only runs the first time (or when ``deep=true``); afterwards it reuses
    the stored intel and just refreshes the brief."""
    return ctrl.consolidate(company_id, deep=deep)
