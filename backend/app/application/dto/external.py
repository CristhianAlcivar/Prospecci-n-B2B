"""Data contracts crossing the application boundary to/from adapters.

These are plain DTOs (no behaviour) used by the ports so that
infrastructure adapters never leak their own types into use cases.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawPost:
    """Raw post returned by a crawler adapter."""

    post_url: str
    author_name: str
    content: str
    posted_at: datetime | None = None
    engagement_count: int = 0
    raw: dict = field(default_factory=dict)


@dataclass
class RawEngager:
    """A person who interacted with a post, as returned by a crawler."""

    name: str
    profile_url: str | None = None
    headline: str | None = None
    engagement_type: str = "like"  # like | comment | repost | reaction
    comment_text: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class EnrichmentResult:
    """Result of an enrichment provider lookup (replaceable source)."""

    email: str | None = None
    phone: str | None = None
    company: str | None = None
    company_domain: str | None = None
    company_size: str | None = None
    industry: str | None = None
    seniority: str | None = None
    country: str | None = None
    source: str = "mock"
    confidence: float = 0.0
    raw: dict = field(default_factory=dict)


@dataclass
class VectorRecord:
    """An item to store in the vector DB (one knowledge chunk)."""

    id: str
    embedding: list[float]
    content: str
    workspace_id: str
    metadata: dict = field(default_factory=dict)


@dataclass
class VectorMatch:
    """A semantic-search hit from the vector DB."""

    id: str
    content: str
    score: float
    metadata: dict = field(default_factory=dict)


@dataclass
class TechDetection:
    """Result of scanning one company website for known technologies."""

    domain: str
    detected_at: datetime
    technologies: list[str] = field(default_factory=list)
    category: str = "none"  # target | competitor | none | error
    verdict: str = ""
    # Extra free intel scraped from the homepage (context beyond CCaaS).
    title: str | None = None
    description: str | None = None
    stack: list[str] = field(default_factory=list)  # general (non-CCaaS) tech
    emails: list[str] = field(default_factory=list)
    linkedin_url: str | None = None
    page_text: str = ""  # visible homepage text (capped) for LLM research
    error: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class ProspectFilters:
    """Filters for a prospect search (mirror Apollo people-search params)."""

    titles: list[str] = field(default_factory=list)
    seniorities: list[str] = field(default_factory=list)
    person_locations: list[str] = field(default_factory=list)
    org_locations: list[str] = field(default_factory=list)
    org_domains: list[str] = field(default_factory=list)
    employee_ranges: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    keywords: str | None = None
    page: int = 1
    per_page: int = 25


@dataclass
class ProspectHit:
    """One person/company returned by a prospect search."""

    name: str
    title: str | None = None
    company: str | None = None
    company_domain: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    email: str | None = None
    seniority: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class ProspectSearchResult:
    """A page of prospect-search results from a provider."""

    hits: list[ProspectHit] = field(default_factory=list)
    total: int = 0
    page: int = 1
    provider: str = "none"
    error: str | None = None


@dataclass
class LeadImport:
    """One prospect to import as a Lead (from discovery / CSV / etc.)."""

    full_name: str
    headline: str | None = None
    company: str | None = None
    linkedin_url: str | None = None
    email: str | None = None
    location: str | None = None
    tags: list[str] = field(default_factory=list)
    notes: str | None = None
    # Optional scoring signals known at import time (e.g. derived from the
    # company pipeline's AI research). None = unknown, don't (dis)qualify.
    relevant: bool | None = None
    relevance_note: str | None = None
    seniority: str | None = None
    topic_relevance: float = 0.0  # 0..1 (e.g. company fit_score / 100)


@dataclass
class ImportSummary:
    """Outcome of a lead import (created vs deduplicated/skipped)."""

    total: int = 0
    created: int = 0
    skipped: int = 0


@dataclass
class CompanyDiscoveryResult:
    """Outcome of discovering a company's employees and saving them as leads
    (company domain -> people via the search provider -> imported leads)."""

    domain: str
    provider: str = "none"
    found: int = 0
    created: int = 0
    skipped: int = 0
    error: str | None = None
    employees: list[ProspectHit] = field(default_factory=list)


@dataclass
class OrganizationProfile:
    """Firmographic profile of one company (Apollo organization enrichment,
    or an AI/web estimate when no provider is configured)."""

    name: str | None = None
    domain: str | None = None
    industry: str | None = None
    description: str | None = None
    employee_count: int | None = None
    annual_revenue: str | None = None  # human-readable, e.g. "US$ 12,5M"
    founded_year: int | None = None
    location: str | None = None
    phone: str | None = None
    website_url: str | None = None
    linkedin_url: str | None = None
    logo_url: str | None = None
    total_funding: str | None = None
    latest_funding_stage: str | None = None
    latest_funding_date: str | None = None
    funding_events: list[dict] = field(default_factory=list)
    publicly_traded_symbol: str | None = None
    market_cap: str | None = None
    keywords: list[str] = field(default_factory=list)
    # Deeper firmographics (Apollo): tech stack, dept headcount, socials, codes.
    technologies: list[dict] = field(default_factory=list)  # [{name, category}]
    departments: dict = field(default_factory=dict)  # {sales: 12, engineering: 30, ...}
    secondary_industries: list[str] = field(default_factory=list)
    social: dict = field(default_factory=dict)  # {twitter, facebook, blog, crunchbase}
    industry_codes: dict = field(default_factory=dict)  # {sic: [...], naics: [...]}
    alexa_ranking: int | None = None
    # Caveats/rationale when the numbers are an estimate, not provider data.
    revenue_notes: str | None = None
    source: str = "none"  # apollo | ai_estimate | mock
    confidence: float = 0.0
    raw: dict = field(default_factory=dict)


@dataclass
class EmployeeRecord:
    """One employee of a company as returned by an enrichment provider."""

    name: str
    title: str | None = None
    seniority: str | None = None
    department: str | None = None
    location: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    photo_url: str | None = None
    # Deeper person data (Apollo): headline, job history, functions, socials.
    headline: str | None = None
    functions: list[str] = field(default_factory=list)
    employment_history: list[dict] = field(default_factory=list)  # [{company, title, start, end, current}]
    twitter_url: str | None = None
    github_url: str | None = None
    email_status: str | None = None  # verified | guessed | unavailable
    source: str = "none"
    raw: dict = field(default_factory=dict)


@dataclass
class EmployeeDirectory:
    """The employee roster of one company from a provider lookup."""

    employees: list[EmployeeRecord] = field(default_factory=list)
    total: int = 0
    provider: str = "none"
    error: str | None = None
