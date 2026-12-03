from __future__ import annotations

from datetime import timedelta

from ...application.errors import NotFoundError
from ...application.use_cases.company_pipeline import default_interest_filter
from ...container import Container
from ...domain.clock import utcnow
from ...domain.entities.interest_filter import InterestFilter
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.lead_repository import LeadFilter
from ...domain.repositories.target_company_repository import TargetCompanyFilter
from ...domain.services.account_scoring import AccountScore
from ...domain.services.company_qualification import (
    RosterCounts,
    contact_roster,
    legacy_contacts,
    roster_counts,
)
from ..schemas.companies import (
    BandUpgradeOut,
    BringContactsOut,
    BuyingCommitteeOut,
    FillGapsOut,
    CompanyContactOut,
    DiscoverSummaryOut,
    CompanyEnrichOut,
    CompanyPeopleOut,
    CompanyPersonOut,
    InterestFilterFromPromptRequest,
    InterestFilterOut,
    InterestFilterUpdateRequest,
    MarkContactedOut,
    MarkContactedRequest,
    PrepareSummaryOut,
    ProspectFromRegistryOut,
    ResearchDashboardOut,
    ResearchTotalsOut,
    ResearchedCompanyOut,
    TargetCompanyOut,
    WeeklyDigestItem,
    WeeklyDigestOut,
)
from ..schemas.runs import AgentRunOut


class CompaniesController:
    def __init__(self, container: Container, workspace_id: str, actor: str = "") -> None:
        self._c = container
        self._ws = workspace_id
        self._actor = actor  # author of the stage-change activity of a mark

    def list(
        self,
        *,
        status: str | None = None,
        tech_category: str | None = None,
        min_score: int | None = None,
        search: str | None = None,
        contacted: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TargetCompanyOut]:
        flt = TargetCompanyFilter(
            workspace_id=self._ws,
            status=status,
            tech_category=tech_category,
            min_score=min_score,
            search=search,
            contacted=contacted,
            limit=limit,
            offset=offset,
        )
        return self._outs(self._c.target_companies_repo.list(flt))

    def mark_contacted(
        self, company_ids: list[str], body: MarkContactedRequest
    ) -> MarkContactedOut:
        """'Ya la contacté': the account leaves the prospecting rotation."""
        summary = self._c.mark_companies_contacted_uc.execute(
            self._ws, company_ids, channel=body.channel, note=body.note, actor=self._actor
        )
        return self._contacted_out(summary)

    def unmark_contacted(self, company_ids: list[str]) -> MarkContactedOut:
        """Undo the mark: the account goes back into the rotation."""
        summary = self._c.mark_companies_contacted_uc.undo(self._ws, company_ids)
        return self._contacted_out(summary)

    def _contacted_out(self, summary) -> MarkContactedOut:
        return MarkContactedOut(
            updated=summary.updated,
            skipped=summary.skipped,
            message=summary.message,
            companies=self._outs(summary.companies),
        )

    def get(self, company_id: str) -> TargetCompanyOut:
        company = self._require(company_id)
        return self._out(company)

    def people(self, company_id: str) -> CompanyPeopleOut:
        company = self._require(company_id)
        items = self._c.company_people_repo.list_by_company(company.id)
        return CompanyPeopleOut(
            items=[CompanyPersonOut.from_entity(p) for p in items],
            total=len(items),
            enriched_at=company.enriched_at,
            enrichment_source=company.enrichment_source,
        )

    def buying_committee(self, company_id: str, product: str | None = None) -> BuyingCommitteeOut:
        committee = self._c.buying_committee_uc.execute(self._ws, company_id, product)
        return BuyingCommitteeOut.from_domain(company_id, committee)

    def fill_committee_gaps(self, company_id: str, product: str | None = None) -> FillGapsOut:
        out = self._c.fill_committee_gaps_uc.execute(self._ws, company_id, product)
        return FillGapsOut(
            committee=BuyingCommitteeOut.from_domain(company_id, out.committee),
            searched_titles=out.searched_titles,
            found=out.found,
            added=out.added,
            merged=out.merged,
            message=out.message,
        )

    def enrich_person(self, company_id: str, person_id: str) -> CompanyPersonOut:
        person = self._c.enrich_person_uc.execute(self._ws, company_id, person_id)
        return CompanyPersonOut.from_entity(person)

    def contacts(self, company_id: str) -> list[CompanyContactOut]:
        """The company's decision-makers (from the enriched roster) plus every
        roster person with a contact channel on record; falls back to the whole
        roster, then to legacy key contacts, so the tab is never empty when
        there ARE people."""
        company = self._require(company_id)
        roster = self._c.company_people_repo.list_by_company(company.id)
        # Same selection ``contact_count`` reports in the listing.
        people = contact_roster(roster)

        # The company switchboard: the way to reach a contact who has no
        # direct line ("llame y pregunte por el gerente"). SuperCías records
        # it for ~214k companies — first from the firmographics of a fresh
        # promotion, else from the seeded representative's provenance (the
        # backfilled companies never re-ran _apply_registry), else whatever
        # the provider filed.
        firmo = company.firmographics or {}
        switchboard = (
            (firmo.get("supercias") or {}).get("phone")
            or next(
                (
                    (p.details or {}).get("company_phone")
                    for p in roster
                    if (p.details or {}).get("company_phone")
                ),
                None,
            )
            or firmo.get("phone")
        )

        leads_by_name: dict[str, str] = {}
        flt = LeadFilter(workspace_id=self._ws, search=company.name, limit=300)
        for lead in self._c.leads_repo.list(flt):
            leads_by_name.setdefault(lead.full_name.strip().lower(), lead.id)

        out: list[CompanyContactOut] = []
        for p in people:
            lead_id = leads_by_name.get(p.name.strip().lower())
            email, phone, status, score = p.email, p.phone, None, None
            if lead_id:
                lead = self._c.leads_repo.get(lead_id)
                if lead is not None:
                    status = lead.status.value
                    score = lead.score_value
                    if lead.enrichment is not None:
                        email = email or lead.enrichment.email
                        phone = phone or lead.enrichment.phone
            out.append(
                CompanyContactOut(
                    person_id=p.id,
                    name=p.name,
                    title=p.title,
                    seniority=p.seniority,
                    headline=p.headline,
                    email=email,
                    phone=phone,
                    company_phone=switchboard,
                    linkedin_url=p.linkedin_url,
                    source=p.source,
                    lead_id=lead_id,
                    lead_status=status,
                    lead_score=score,
                )
            )
        # Legacy key contacts not already present in the roster.
        for k in legacy_contacts(company.key_contacts, people):
            nm = k.name.strip().lower()
            out.append(
                CompanyContactOut(
                    person_id=None,
                    name=k.name,
                    title=k.title,
                    seniority=k.seniority,
                    headline=None,
                    email=k.email,
                    phone=None,
                    company_phone=switchboard,
                    linkedin_url=k.linkedin_url,
                    source="pipeline",
                    lead_id=leads_by_name.get(nm),
                    lead_status=None,
                    lead_score=None,
                )
            )
        # Contacts with an email first.
        out.sort(key=lambda c: c.email is None)
        return out

    def bring_contacts(self, company_id: str) -> BringContactsOut:
        """One click: ensure the roster exists, then reveal verified emails for
        the company's decision-makers (capped to limit provider credits)."""
        summary = self._c.bring_contacts_uc.execute(self._ws, company_id)
        return BringContactsOut(
            roster=summary.roster,
            decision_makers=summary.decision_makers,
            targeted=summary.targeted,
            enriched=summary.enriched,
            message=summary.message,
        )

    def enrich(self, company_id: str) -> CompanyEnrichOut:
        outcome = self._c.enrich_company_uc.execute(self._ws, company_id)
        return CompanyEnrichOut(
            company=self._out(outcome.company),
            people_count=outcome.people_count,
            provider=outcome.provider,
            profile_updated=outcome.profile_updated,
            error=outcome.error,
        )

    def brief(self, company_id: str) -> TargetCompanyOut:
        """Generate the consultative sales brief (A+/A/B/C + pain/value/questions)."""
        company = self._c.generate_account_brief_uc.execute(self._ws, company_id)
        return self._out(company)

    def outreach(
        self, company_id: str, person_id: str | None = None, product: str | None = None
    ) -> TargetCompanyOut:
        """Generate first-contact outreach (email + LinkedIn + call script),
        addressed to ``person_id`` or to the suggested first contact."""
        company = self._c.generate_account_outreach_uc.execute(
            self._ws, company_id, person_id=person_id, product_key=product
        )
        return self._out(company)

    def signals(self, company_id: str) -> TargetCompanyOut:
        """Detect buy signals (Fase 4) and refresh the real signal score."""
        company = self._c.detect_buy_signals_uc.execute(self._ws, company_id)
        return self._out(company)

    def investigate(self, company_id: str) -> TargetCompanyOut:
        """One click: run the scraping-backed research + buy-signal agents and
        persist what they found, including the evidence (pages read)."""
        company = self._c.investigate_company_uc.execute(self._ws, company_id)
        return self._out(company)

    def consolidate(self, company_id: str, *, deep: bool = False) -> TargetCompanyOut:
        """One action: investigate (deep web — only the first time, or when
        ``deep``) AND (re)generate the consultative brief, persisting everything
        so the account arrives consolidated in a single pass."""
        company = self._c.consolidate_company_uc.execute(
            self._ws, company_id, deep=deep
        )
        return self._out(company)

    def prospect_from_registry(
        self, ruc: str, domain: str | None
    ) -> ProspectFromRegistryOut:
        """Promote a SuperCías catalogue company into a prospect and pull its
        employees (find website → Apollo)."""
        outcome = self._c.prospect_ec_company_uc.execute(self._ws, ruc, domain=domain)
        company_out = (
            self._out(outcome.company)
            if outcome.company is not None
            else None
        )
        return ProspectFromRegistryOut(
            needs_domain=outcome.needs_domain,
            domain=outcome.domain,
            employees_found=outcome.employees_found,
            company=company_out,
            message=outcome.message,
            commercial_name=outcome.commercial_name,
            suggested_domain=outcome.suggested_domain,
        )

    def prepare(self) -> PrepareSummaryOut:
        """Generate missing briefs for the top accounts and flag band upgrades."""
        summary = self._c.prepare_accounts_uc.execute(self._ws)
        return PrepareSummaryOut(
            considered=summary.considered,
            briefs_generated=summary.briefs_generated,
            upgrades=[
                BandUpgradeOut(
                    company_id=u.company_id,
                    name=u.name,
                    from_band=u.from_band,
                    to_band=u.to_band,
                )
                for u in summary.upgrades
            ],
        )

    def discover(self) -> DiscoverSummaryOut:
        """Surface a fresh batch of ICP companies from the registry (deduped)."""
        s = self._c.discover_from_registry_uc.execute(self._ws)
        return DiscoverSummaryOut(discovered=s.discovered, names=s.names, message=s.message)

    def digest(
        self, *, limit: int = 25, period: str = "all", include_contacted: bool = False
    ) -> WeeklyDigestOut:
        """The weekly prioritized account list for the AE: every company scored
        A+/A/B/C, ranked, with decision-maker count and 'new this week' flag.
        ``period`` filters by discovery date: week | 2weeks | month | all.

        Accounts already contacted are OUT of the list by default — that work is
        done, and repeating it is the whole thing this list exists to avoid.
        ``totals['contacted']`` reports how many were hidden so the UI can say
        so; ``include_contacted=true`` brings them back for review."""
        companies = self._c.target_companies_repo.list(
            TargetCompanyFilter(workspace_id=self._ws, limit=500)
        )
        days = {"week": 7, "2weeks": 14, "month": 30}.get(period)
        if days is not None:
            cutoff = utcnow() - timedelta(days=days)

            def _within(dt) -> bool:
                if dt is None:
                    return False
                ref = cutoff.replace(tzinfo=None) if dt.tzinfo is None else cutoff
                return dt >= ref

            companies = [c for c in companies if _within(c.discovered_at)]
        # Counted AFTER the period filter so the "N ocultas" note the UI shows
        # matches the list the user is actually looking at.
        # Current clients are not prospects: never in the weekly priorities.
        companies = [c for c in companies if not c.is_client]
        contacted_hidden = sum(1 for c in companies if c.is_contacted)
        if not include_contacted:
            companies = [c for c in companies if not c.is_contacted]
        # The same score the listing and the ficha show (real buy signals
        # included) — never a variant of it.
        scored = [(c, self._c.account_scoring_policy.for_company(c)) for c in companies]

        cutoff = utcnow() - timedelta(days=7)

        def _is_new(dt) -> bool:
            if dt is None:
                return False
            # SQLite returns naive datetimes, Postgres tz-aware — align them.
            ref = cutoff.replace(tzinfo=None) if dt.tzinfo is None else cutoff
            return dt >= ref

        # Rank by discovery DAY (newest first), then by score within the day —
        # so the freshest batch tops the list (the list visibly "updates" each
        # week instead of the big incumbents monopolising it) while still
        # showing the highest buy-probability accounts first within each day.
        # (Ranking by the raw timestamp would order a batch by insertion order
        # and bury a high-value new account below low-value ones discovered
        # milliseconds earlier.)
        def _disc_day(dt) -> int:
            return dt.date().toordinal() if dt is not None else 0

        scored.sort(
            key=lambda t: (_disc_day(t[0].discovered_at), t[1].score), reverse=True
        )

        totals = {
            "A+": 0,
            "A": 0,
            "B": 0,
            "C": 0,
            "total": len(scored),
            "contacted": contacted_hidden,
        }
        for _c, s in scored:
            totals[s.band] = totals.get(s.band, 0) + 1

        rank = {"C": 0, "B": 1, "A": 2, "A+": 3}
        page = scored[:limit]
        # One roster query for the whole page (not one per account).
        rosters = self._c.company_people_repo.list_by_companies([c.id for c, _s in page])
        items = []
        for c, s in page:
            counts = roster_counts(rosters.get(c.id, []), c.key_contacts)
            items.append(
                WeeklyDigestItem(
                    company=self._out(c, counts=counts, score=s),
                    new_this_week=_is_new(c.discovered_at),
                    band_up=bool(
                        c.last_band and rank.get(s.band, 0) > rank.get(c.last_band, 0)
                    ),
                    decision_makers=counts.decision_makers,
                )
            )
        return WeeklyDigestOut(generated_at=utcnow(), totals=totals, items=items)

    def research_dashboard(self, *, recent_limit: int = 12) -> ResearchDashboardOut:
        """Panel de investigación: aggregate what the research agents produced
        (coverage, pages consulted, fit distribution, buy signals) plus the
        most recently investigated companies with their evidence."""
        companies = self._c.target_companies_repo.list(
            TargetCompanyFilter(workspace_id=self._ws, limit=500)
        )

        def _src_count(c: TargetCompany, source: str) -> int:
            return sum(
                1
                for e in (c.research_evidence or [])
                if (e.get("source") or "site") == source
            )

        researched = [c for c in companies if c.researched_at is not None]
        fits = [c.fit_score for c in researched if c.fit_score is not None]
        site_pages = sum(_src_count(c, "site") for c in companies)
        web_pages = sum(_src_count(c, "web") for c in companies)
        by_status: dict[str, int] = {}
        for c in companies:
            by_status[c.status] = by_status.get(c.status, 0) + 1

        totals = ResearchTotalsOut(
            companies=len(companies),
            researched=len(researched),
            pending=len(companies) - len(researched),
            with_evidence=sum(1 for c in companies if c.research_evidence),
            evidence_pages=site_pages + web_pages,
            evidence_site=site_pages,
            evidence_web=web_pages,
            avg_fit_score=round(sum(fits) / len(fits)) if fits else None,
            fit_high=sum(1 for f in fits if f >= 70),
            fit_mid=sum(1 for f in fits if 40 <= f < 70),
            fit_low=sum(1 for f in fits if f < 40),
            with_signals=sum(1 for c in companies if c.buy_signals),
            signals_total=sum(len(c.buy_signals or []) for c in companies),
            by_status=by_status,
        )

        # SQLite returns naive datetimes, Postgres tz-aware — align for sorting.
        researched.sort(
            key=lambda c: c.researched_at.replace(tzinfo=None), reverse=True
        )
        recent = []
        for c in researched[:recent_limit]:
            score = self._c.account_scoring_policy.for_company(c)
            recent.append(
                ResearchedCompanyOut(
                    id=c.id,
                    name=c.name,
                    domain=c.domain,
                    status=c.status,
                    industry=c.industry,
                    fit_score=c.fit_score,
                    account_score=score.score,
                    account_band=score.band,
                    researched_at=c.researched_at,
                    evidence_collected_at=c.evidence_collected_at,
                    summary=c.research_summary or None,
                    fit_reason=c.fit_reason or None,
                    suggested_approach=c.suggested_approach or None,
                    evidence=list(c.research_evidence or []),
                    evidence_site=_src_count(c, "site"),
                    evidence_web=_src_count(c, "web"),
                    signal_score=c.signal_score,
                    signals_summary=c.signals_summary or None,
                    buy_signals_count=len(c.buy_signals or []),
                )
            )
        return ResearchDashboardOut(
            generated_at=utcnow(), totals=totals, recent=recent
        )

    def _require(self, company_id: str) -> TargetCompany:
        company = self._c.target_companies_repo.get(company_id)
        # Hide companies from other workspaces behind a 404.
        if company is None or company.workspace_id != self._ws:
            raise NotFoundError(f"Company {company_id} not found")
        return company

    def _outs(self, companies: list[TargetCompany]) -> list[TargetCompanyOut]:
        """Many companies at once: their rosters come in ONE query."""
        rosters = self._c.company_people_repo.list_by_companies([c.id for c in companies])
        return [
            self._out(c, counts=roster_counts(rosters.get(c.id, []), c.key_contacts))
            for c in companies
        ]

    def _out(
        self,
        company: TargetCompany,
        *,
        counts: RosterCounts | None = None,
        score: AccountScore | None = None,
    ) -> TargetCompanyOut:
        """Build the API model, computing the A+/A/B/C account score on read
        (deterministic from the company's data — no LLM, always fresh; see
        ``AccountScoringPolicy.for_company``) and the people/contact/
        decision-maker counts from its ``company_people`` roster. ``counts``
        is passed by list views, which load every roster in one query."""
        if counts is None:
            counts = roster_counts(
                self._c.company_people_repo.list_by_company(company.id),
                company.key_contacts,
            )
        if score is None:
            score = self._c.account_scoring_policy.for_company(company)
        return TargetCompanyOut.from_entity(
            company,
            people_count=counts.people,
            contact_count=counts.contacts,
            decision_maker_count=counts.decision_makers,
            account_score=score.score,
            account_band=score.band,
            account_breakdown=score.breakdown,
        )

    def run_pipeline(self) -> AgentRunOut:
        run = self._c.run_company_pipeline_uc.execute_for_workspace(
            self._ws,
            trigger="manual",
            max_companies=self._c.settings.company_pipeline_max_companies,
        )
        return AgentRunOut.from_entity(run)

    def get_interest_filter(self) -> InterestFilterOut:
        flt = self._c.interest_filters_repo.get_for_workspace(self._ws) or default_interest_filter(
            self._ws
        )
        return InterestFilterOut.from_entity(flt)

    def build_interest_filter(self, body: InterestFilterFromPromptRequest) -> InterestFilterOut:
        flt = self._c.build_interest_filter_uc.execute(
            self._ws, body.prompt, save=body.save
        )
        return InterestFilterOut.from_entity(flt)

    def save_interest_filter(self, body: InterestFilterUpdateRequest) -> InterestFilterOut:
        flt = InterestFilter(
            workspace_id=self._ws,
            name=body.name,
            titles=body.titles,
            seniorities=body.seniorities,
            industries=body.industries,
            org_locations=body.org_locations,
            employee_ranges=body.employee_ranges,
            keywords=body.keywords,
            enabled=body.enabled,
        )
        return InterestFilterOut.from_entity(self._c.interest_filters_repo.upsert(flt))
