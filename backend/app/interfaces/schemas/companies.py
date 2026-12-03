from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ...domain.entities.company_person import CompanyPerson
from ...domain.entities.interest_filter import InterestFilter
from ...domain.entities.target_company import TargetCompany


class KeyContactOut(BaseModel):
    name: str
    title: str | None
    linkedin_url: str | None
    email: str | None
    seniority: str | None


class TargetCompanyOut(BaseModel):
    id: str
    domain: str
    name: str
    industry: str | None
    size: str | None
    technologies: list[str]
    tech_category: str
    tech_verdict: str
    qualification_score: int
    status: str
    source_filter: str | None
    research_summary: str | None
    fit_reason: str | None
    suggested_approach: str | None
    fit_score: int | None
    researched_at: datetime | None
    research_evidence: list[dict]
    evidence_collected_at: datetime | None
    employee_count: int | None
    annual_revenue: str | None
    founded_year: int | None
    firmographics: dict
    enriched_at: datetime | None
    enrichment_source: str | None
    # Account brief: A+/A/B/C score (computed on read) + consultative hypothesis.
    account_score: int | None
    account_band: str | None
    account_breakdown: dict
    pain_hypothesis: str | None
    value_hypothesis: str | None
    discovery_questions: list[str]
    brief_generated_at: datetime | None
    outreach: dict
    outreach_generated_at: datetime | None
    buy_signals: list[dict]
    signal_score: int | None
    signals_summary: str | None
    signals_checked_at: datetime | None
    last_band: str | None
    prepared_at: datetime | None
    # "Ya la contacté": set = the account is out of the prospecting rotation.
    contacted_at: datetime | None
    contact_channel: str | None
    contact_note: str | None
    # Commercial process (derived on read when never set explicitly).
    sales_stage: str
    stage_changed_at: datetime | None
    lost_reason: str
    # Cliente actual (None = prospect).
    client_since: datetime | None = None
    is_client: bool = False
    # Counts over the company_people roster + legacy key contacts (see
    # domain/services/company_qualification.py::RosterCounts):
    # people_count = Empleados tab rows, contact_count = Contactos tab entries,
    # decision_maker_count = decision-makers among them.
    people_count: int
    contact_count: int
    decision_maker_count: int = 0
    key_contacts: list[KeyContactOut]
    discovered_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(
        cls,
        c: TargetCompany,
        *,
        people_count: int = 0,
        contact_count: int | None = None,
        decision_maker_count: int = 0,
        account_score: int | None = None,
        account_band: str | None = None,
        account_breakdown: dict | None = None,
    ) -> "TargetCompanyOut":
        return cls(
            id=c.id,
            domain=c.domain,
            name=c.name,
            industry=c.industry,
            size=c.size,
            technologies=c.technologies,
            tech_category=c.tech_category,
            tech_verdict=c.tech_verdict,
            qualification_score=c.qualification_score,
            status=c.status,
            source_filter=c.source_filter,
            research_summary=c.research_summary or None,
            fit_reason=c.fit_reason or None,
            suggested_approach=c.suggested_approach or None,
            fit_score=c.fit_score,
            researched_at=c.researched_at,
            research_evidence=list(c.research_evidence or []),
            evidence_collected_at=c.evidence_collected_at,
            employee_count=c.employee_count,
            annual_revenue=c.annual_revenue,
            founded_year=c.founded_year,
            firmographics=c.firmographics or {},
            enriched_at=c.enriched_at,
            enrichment_source=c.enrichment_source,
            account_score=account_score,
            account_band=account_band,
            account_breakdown=account_breakdown or {},
            pain_hypothesis=c.pain_hypothesis or None,
            value_hypothesis=c.value_hypothesis or None,
            discovery_questions=list(c.discovery_questions or []),
            brief_generated_at=c.brief_generated_at,
            outreach=c.outreach or {},
            outreach_generated_at=c.outreach_generated_at,
            buy_signals=list(c.buy_signals or []),
            signal_score=c.signal_score,
            signals_summary=c.signals_summary or None,
            signals_checked_at=c.signals_checked_at,
            last_band=c.last_band,
            prepared_at=c.prepared_at,
            contacted_at=c.contacted_at,
            contact_channel=c.contact_channel,
            contact_note=c.contact_note or None,
            sales_stage=c.stage,
            stage_changed_at=c.stage_changed_at,
            lost_reason=c.lost_reason,
            client_since=c.client_since,
            is_client=c.is_client,
            people_count=people_count,
            contact_count=c.contact_count if contact_count is None else contact_count,
            decision_maker_count=decision_maker_count,
            key_contacts=[
                KeyContactOut(
                    name=k.name,
                    title=k.title,
                    linkedin_url=k.linkedin_url,
                    email=k.email,
                    seniority=k.seniority,
                )
                for k in c.key_contacts
            ],
            discovered_at=c.discovered_at,
            updated_at=c.updated_at,
        )


class CompanyPersonOut(BaseModel):
    id: str
    name: str
    title: str | None
    seniority: str | None
    department: str | None
    location: str | None
    email: str | None
    phone: str | None
    linkedin_url: str | None
    photo_url: str | None
    headline: str | None
    functions: list[str]
    employment_history: list[dict]
    twitter_url: str | None
    github_url: str | None
    email_status: str | None
    source: str  # apollo | pipeline | mock

    @classmethod
    def from_entity(cls, p: CompanyPerson) -> "CompanyPersonOut":
        d = p.details or {}
        return cls(
            id=p.id,
            name=p.name,
            title=p.title,
            seniority=p.seniority,
            department=p.department,
            location=p.location,
            email=p.email,
            phone=p.phone,
            linkedin_url=p.linkedin_url,
            photo_url=p.photo_url,
            headline=p.headline,
            functions=list(d.get("functions") or []),
            employment_history=list(d.get("employment_history") or []),
            twitter_url=d.get("twitter"),
            github_url=d.get("github"),
            email_status=d.get("email_status"),
            source=p.source,
        )


class CompanyPeopleOut(BaseModel):
    items: list[CompanyPersonOut]
    total: int
    enriched_at: datetime | None
    enrichment_source: str | None


class CompanyContactOut(BaseModel):
    """A decision-maker for the company (from the enriched roster), with their
    contact info and a cross-link to the imported Lead when one exists."""

    person_id: str | None  # company_people id, for per-person enrichment
    name: str
    title: str | None
    seniority: str | None
    headline: str | None
    email: str | None
    phone: str | None
    # The company switchboard (SuperCías directory / provider firmographics).
    # Separate from ``phone`` on purpose: it reaches the person ("llame y
    # pregunte por…") but it is NOT their direct line, and collapsing the two
    # would present a shared number as personal data.
    company_phone: str | None = None
    linkedin_url: str | None
    source: str | None
    lead_id: str | None
    lead_status: str | None
    lead_score: int | None


class BringContactsOut(BaseModel):
    roster: int
    decision_makers: int
    targeted: int
    enriched: int
    message: str


class CompanyEnrichOut(BaseModel):
    company: TargetCompanyOut
    people_count: int
    provider: str
    profile_updated: bool
    error: str | None


class ProspectFromRegistryRequest(BaseModel):
    # Optional: the user can supply the website if auto-detection failed.
    domain: str | None = None


class ProspectFromRegistryOut(BaseModel):
    needs_domain: bool
    domain: str | None
    employees_found: int
    company: TargetCompanyOut | None
    message: str
    # Nombre comercial (marca) resuelto desde la razón social legal, y el sitio
    # sugerido para precargar cuando hay que confirmar el dominio.
    commercial_name: str | None = None
    suggested_domain: str | None = None


class BandUpgradeOut(BaseModel):
    company_id: str
    name: str
    from_band: str
    to_band: str


class PrepareSummaryOut(BaseModel):
    considered: int
    briefs_generated: int
    upgrades: list[BandUpgradeOut]


class DiscoverSummaryOut(BaseModel):
    discovered: int
    names: list[str]
    message: str


class MarkContactedRequest(BaseModel):
    """Mark one or more accounts as already contacted.

    ``company_ids`` is optional on the per-company route (the path already
    carries the id) and required on the bulk route.
    """

    company_ids: list[str] = Field(default_factory=list)
    channel: str | None = None  # email | linkedin | whatsapp | llamada | reunion | otro
    note: str = ""


class MarkContactedOut(BaseModel):
    updated: int
    skipped: int  # already in that state
    message: str
    companies: list[TargetCompanyOut]


class WeeklyDigestItem(BaseModel):
    company: TargetCompanyOut
    new_this_week: bool
    band_up: bool
    decision_makers: int


class WeeklyDigestOut(BaseModel):
    """The AE's weekly prioritized account list: cuentas ordenadas por banda
    A+/A/B/C con sus decisores y su brief consultivo."""

    generated_at: datetime
    totals: dict[str, int]  # {"A+": n, "A": n, "B": n, "C": n, "total": n}
    items: list[WeeklyDigestItem]


class ResearchTotalsOut(BaseModel):
    """Aggregate view of what the research agents produced so far."""

    companies: int
    researched: int
    pending: int  # companies never investigated yet
    with_evidence: int
    evidence_pages: int  # total pages the agents read (site + web)
    evidence_site: int
    evidence_web: int
    avg_fit_score: int | None
    fit_high: int  # fit >= 70
    fit_mid: int  # 40-69
    fit_low: int  # < 40
    with_signals: int
    signals_total: int
    by_status: dict[str, int]  # qualified | review | disqualified


class ResearchedCompanyOut(BaseModel):
    """One investigated company, compact, with the pages the agent consulted."""

    id: str
    name: str
    domain: str
    status: str
    industry: str | None
    fit_score: int | None
    account_score: int | None
    account_band: str | None
    researched_at: datetime | None
    evidence_collected_at: datetime | None
    summary: str | None
    fit_reason: str | None
    suggested_approach: str | None
    evidence: list[dict]  # {url, title, source: site|web, snippet}
    evidence_site: int
    evidence_web: int
    signal_score: int | None
    signals_summary: str | None
    buy_signals_count: int


class ResearchDashboardOut(BaseModel):
    """Panel de investigación: qué encontraron los agentes (cobertura,
    páginas consultadas, fit y señales) + las investigaciones más recientes."""

    generated_at: datetime
    totals: ResearchTotalsOut
    recent: list[ResearchedCompanyOut]


class InterestFilterOut(BaseModel):
    name: str
    titles: list[str]
    seniorities: list[str]
    industries: list[str]
    org_locations: list[str]
    employee_ranges: list[str]
    keywords: str | None
    enabled: bool

    @classmethod
    def from_entity(cls, f: InterestFilter) -> "InterestFilterOut":
        return cls(
            name=f.name,
            titles=f.titles,
            seniorities=f.seniorities,
            industries=f.industries,
            org_locations=f.org_locations,
            employee_ranges=f.employee_ranges,
            keywords=f.keywords,
            enabled=f.enabled,
        )


class InterestFilterUpdateRequest(BaseModel):
    name: str = "Filtro de interés"
    titles: list[str] = Field(default_factory=list)
    seniorities: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    org_locations: list[str] = Field(default_factory=list)
    employee_ranges: list[str] = Field(default_factory=list)
    keywords: str | None = None
    enabled: bool = True


class InterestFilterFromPromptRequest(BaseModel):
    """Describe the ideal customer in plain language; the LLM drafts the
    structured filter. ``save=false`` returns a proposal for review."""

    prompt: str = Field(min_length=8, max_length=2000)
    save: bool = False


# --- mapa de decisores (comité de compra + organigrama estimado) ---------------


class CommitteeMemberOut(BaseModel):
    person_id: str
    name: str
    title: str | None
    role: str
    role_label: str
    reason: str
    confidence: str
    area: str
    area_label: str
    seniority_rank: int
    seniority_label: str
    source: str
    has_email: bool
    has_phone: bool
    linkedin_url: str | None
    angle: str
    is_demo: bool


class CommitteeGapOut(BaseModel):
    role: str
    role_label: str
    search_titles: list[str]
    message: str


class OrgAreaOut(BaseModel):
    key: str
    label: str
    member_ids: list[str]


class BuyingCommitteeOut(BaseModel):
    company_id: str
    product_key: str
    product_name: str
    members: list[CommitteeMemberOut]
    gaps: list[CommitteeGapOut]
    first_contact_id: str | None
    first_contact_reason: str | None
    org_top_ids: list[str]
    org_areas: list[OrgAreaOut]
    estimated: bool = True  # la jerarquía se deduce del cargo, nunca es oficial

    @classmethod
    def from_domain(cls, company_id: str, c) -> "BuyingCommitteeOut":
        from dataclasses import asdict

        return cls(
            company_id=company_id,
            product_key=c.product_key,
            product_name=c.product_name,
            members=[CommitteeMemberOut(**asdict(m)) for m in c.members],
            gaps=[CommitteeGapOut(**asdict(g)) for g in c.gaps],
            first_contact_id=c.first_contact_id,
            first_contact_reason=c.first_contact_reason,
            org_top_ids=list(c.org_top_ids),
            org_areas=[OrgAreaOut(**asdict(a)) for a in c.org_areas],
        )


class FillGapsOut(BaseModel):
    committee: BuyingCommitteeOut
    searched_titles: list[str]
    found: int
    added: int
    merged: int
    message: str
