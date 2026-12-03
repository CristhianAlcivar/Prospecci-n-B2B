from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..services.sales_process import STAGES, derive_stage, reaches_contact
from ..value_objects.enums import SalesStage
from ..value_objects.identifiers import new_id


@dataclass
class KeyContact:
    """A decision-maker found at the company (saved as a Lead too)."""

    name: str
    title: str | None = None
    linkedin_url: str | None = None
    email: str | None = None
    seniority: str | None = None


@dataclass
class TargetCompany:
    """A company discovered by the qualification pipeline.

    Qualification is driven mainly by the detected CCaaS technology:
    ``competitor`` (Five9/NICE/...) is the prime displacement target for
    Genesys, ``none`` is greenfield, ``target`` (Genesys) is expansion.
    """

    workspace_id: str
    domain: str
    name: str
    industry: str | None = None
    size: str | None = None
    technologies: list[str] = field(default_factory=list)
    tech_category: str = "unknown"  # target | competitor | none | error | unknown
    tech_verdict: str = ""
    key_contacts: list[KeyContact] = field(default_factory=list)
    qualification_score: int = 0
    status: str = "review"  # qualified | review | disqualified
    source_filter: str | None = None
    # AI research (filled by the LLM research node; empty = not researched).
    research_summary: str = ""
    fit_reason: str = ""
    suggested_approach: str = ""
    fit_score: int | None = None  # 0-100 vs. the interest filter
    researched_at: datetime | None = None
    # Scraping evidence: the pages the agents actually read (site + web),
    # each {url, title, source: "site"|"web", snippet}. Kept so the UI can
    # show WHAT was scraped and WHERE each insight came from.
    research_evidence: list[dict] = field(default_factory=list)
    evidence_collected_at: datetime | None = None
    # Firmographics (filled by the company enrichment: Apollo or AI estimate).
    employee_count: int | None = None
    annual_revenue: str | None = None  # human-readable, e.g. "US$ 10M–25M"
    founded_year: int | None = None
    # Full financial/profile detail: description, location, funding rounds,
    # market cap, keywords... (shape documented in OrganizationProfile).
    firmographics: dict = field(default_factory=dict)
    enriched_at: datetime | None = None
    enrichment_source: str | None = None  # apollo | ai_estimate | mock
    # Consultative sales brief (LLM; A+/A/B/C score is computed on read).
    pain_hypothesis: str = ""
    value_hypothesis: str = ""
    discovery_questions: list[str] = field(default_factory=list)
    brief_generated_at: datetime | None = None
    # First-contact outreach: {email_subject, email_body, linkedin, call_script}
    outreach: dict = field(default_factory=dict)
    outreach_generated_at: datetime | None = None
    # Buy signals (Fase 4): list of {category, description, strength, source}
    buy_signals: list[dict] = field(default_factory=list)
    signal_score: int | None = None  # 0-30, feeds the account scoring
    signals_summary: str = ""
    signals_checked_at: datetime | None = None
    # Last A+/A/B/C band snapshot (set when the account is prepared) so the
    # weekly run can flag accounts that moved UP a band.
    last_band: str | None = None
    prepared_at: datetime | None = None
    # Already reached out to (the AE contacted them by email/phone/LinkedIn).
    # A contacted account is DONE for prospecting: it drops out of the weekly
    # priorities, of the automatic preparation and of the discovery pipeline,
    # so the same company is never worked twice.
    contacted_at: datetime | None = None
    contact_channel: str | None = None  # email | linkedin | whatsapp | llamada | reunion | otro
    contact_note: str = ""
    # Commercial process. "" = never moved explicitly (NULL column): the
    # stage is then DERIVED on read (see ``stage``), so an untouched account
    # follows its qualification/contact state instead of freezing.
    sales_stage: str = ""
    stage_changed_at: datetime | None = None
    lost_reason: str = ""  # only meaningful while the stage is "perdida"
    # CLIENTE ACTUAL: we already work with this company. Set by hand, by a
    # bulk upload or when one of its projects is won. A client never comes
    # back as a prospect (searches and the prospecting rotation drop it), but
    # its projects, contacts and follow-up stay right here.
    client_since: datetime | None = None
    discovered_at: datetime = field(default_factory=utcnow)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def touch(self) -> None:
        self.updated_at = utcnow()

    @property
    def contact_count(self) -> int:
        return len(self.key_contacts)

    @property
    def is_client(self) -> bool:
        return self.client_since is not None

    def mark_client(self, when: datetime | None = None) -> bool:
        """Idempotent: keeps the FIRST date. True when it changed."""
        if self.client_since is not None:
            return False
        self.client_since = when or utcnow()
        self.touch()
        return True

    def unmark_client(self) -> bool:
        if self.client_since is None:
            return False
        self.client_since = None
        self.touch()
        return True

    @property
    def is_contacted(self) -> bool:
        return self.contacted_at is not None

    def mark_contacted(
        self,
        *,
        channel: str | None = None,
        note: str = "",
        when: datetime | None = None,
    ) -> None:
        """Record that the company was already contacted (idempotent: a second
        call refreshes channel/note but keeps the FIRST contact date, which is
        what 'ya la trabajé' means)."""
        self.contacted_at = self.contacted_at or when or utcnow()
        if channel:
            self.contact_channel = channel
        if note:
            self.contact_note = note
        self.touch()

    def clear_contact(self) -> None:
        """Undo the mark: the account goes back into the prospecting rotation.

        The commercial stage does NOT move back: a derived "contacto" is pinned
        first, otherwise clearing ``contacted_at`` would silently demote it."""
        self.pin_stage()
        self.contacted_at = None
        self.contact_channel = None
        self.contact_note = ""
        self.touch()

    # --- commercial process ----------------------------------------
    @property
    def stage(self) -> str:
        """Current sales stage: the explicit one, or the derived default."""
        return self.sales_stage or derive_stage(
            contacted_at=self.contacted_at, status=self.status
        )

    def pin_stage(self) -> None:
        """Freeze a derived stage so later changes to status/contact do not
        move it behind the seller's back."""
        if not self.sales_stage:
            self.sales_stage = self.stage

    def change_stage(
        self, stage: str, *, lost_reason: str = "", when: datetime | None = None
    ) -> str | None:
        """Move the account to ``stage``. Returns the PREVIOUS stage, or None
        when nothing changed (same stage: no duplicate stage-change activity).

        Reaching "contacto" or beyond implies the account was contacted, so
        the "ya la contacté" mark is set too (keeping an earlier date)."""
        if stage not in STAGES:
            raise ValueError(f"Etapa no válida: {stage}")
        previous = self.stage
        reason = (lost_reason or "").strip()[:500]
        if stage == previous:
            if stage == SalesStage.PERDIDA.value and reason:
                self.lost_reason = reason
                self.touch()
            return None
        self.sales_stage = stage
        self.stage_changed_at = when or utcnow()
        self.lost_reason = reason if stage == SalesStage.PERDIDA.value else ""
        if reaches_contact(stage) and not self.is_contacted:
            self.mark_contacted(when=self.stage_changed_at)
        self.touch()
        return previous
