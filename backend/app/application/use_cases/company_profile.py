"""Enrich one target company Apollo-style: firmographic profile (industry,
size, revenue, funding) + employee roster, persisted for the company detail
view's Empleados/Finanzas/Contactos tabs."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from ...domain.clock import utcnow
from ...domain.entities.company_person import CompanyPerson, source_quality
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.person_name_completion import derive_full_name, match_person
from .. import progress
from ..errors import NotFoundError
from ..ports.company_enrichment import CompanyEnrichmentPort

logger = logging.getLogger("prospeccion.company_profile")

# Discovery channels this use case regenerates on every run, whatever the
# provider answers. ``pipeline`` rows mirror company.key_contacts (the company
# record is their source of truth, so a contact dropped there must leave the
# roster too) and ``mock`` rows are disposable demo filler — never an
# independent finding, so a real refresh is free to sweep them away.
_ALWAYS_OWNED = frozenset({"pipeline", "mock"})
# Additive channels: the roster refresh may ADD rows from them (the composite
# provider scrapes public pages too), but a web person found earlier and not
# re-found this time is still real evidence — never swept.
_NEVER_SWEPT = frozenset({"web", "supercias"})


@dataclass
class CompanyEnrichOutcome:
    company: TargetCompany
    people_count: int
    provider: str
    profile_updated: bool
    error: str | None = None


class EnrichCompanyProfile:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        enrichment: CompanyEnrichmentPort,
        *,
        max_employees: int = 100,
        domain_finder=None,
    ) -> None:
        self._companies = companies
        self._people = people
        self._enrichment = enrichment
        self._max = max_employees
        self._finder = domain_finder

    def execute(self, workspace_id: str, company_id: str) -> CompanyEnrichOutcome:
        return self.begin(workspace_id, company_id)()

    def begin(
        self, workspace_id: str, company_id: str
    ) -> Callable[[], CompanyEnrichOutcome]:
        """Start asking the provider and return the step that finishes the job.

        Firmographics and roster are two independent lookups, each mostly
        waiting on the network, so they are asked side by side. Nothing is
        written until the returned callable runs — in the caller's thread, over
        the company as stored at THAT moment — so a caller may do other work on
        the same company meanwhile (the investigation) without either pass
        overwriting the other."""
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        # Registry-discovered companies have no website yet — find it now so
        # the provider lookups (which key on the domain) have something to use.
        if not company.domain and self._finder is not None:
            hint = (company.firmographics or {}).get("supercias", {}).get("province") or "Ecuador"
            try:
                found = self._finder.find_domain(company.name, hint)
            except Exception:  # pragma: no cover - best-effort
                found = None
            if found:
                company.domain = found
                company.touch()
                self._companies.update(company)

        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="enrich")
        org_job = pool.submit(
            progress.bound(self._enrichment.enrich_organization),
            domain=company.domain,
            name=company.name,
        )
        roster_job = pool.submit(
            progress.bound(self._enrichment.list_employees),
            domain=company.domain,
            name=company.name,
            limit=self._max,
        )
        pool.shutdown(wait=False)

        def finish() -> CompanyEnrichOutcome:
            org, directory = org_job.result(), roster_job.result()
            fresh = self._companies.get(company_id) or company
            profile_updated = self._apply_org_profile(fresh, org)
            people_count, provider, error = self._refresh_roster(fresh, directory)
            if people_count == 0 and not error:
                people_count = self._people.count_by_company(fresh.id)
            return CompanyEnrichOutcome(
                company=fresh,
                people_count=people_count,
                provider=provider or fresh.enrichment_source or "none",
                profile_updated=profile_updated,
                error=error,
            )

        return finish

    # --- firmographics -------------------------------------------------
    def _apply_org_profile(self, company: TargetCompany, org) -> bool:
        if org is None:
            return False

        company.employee_count = org.employee_count or company.employee_count
        company.annual_revenue = org.annual_revenue or company.annual_revenue
        company.founded_year = org.founded_year or company.founded_year
        if org.industry and not company.industry:
            company.industry = org.industry
        if org.employee_count and not company.size:
            company.size = str(org.employee_count)
        company.firmographics = {
            **(company.firmographics or {}),  # keep prior keys (e.g. supercias)
            "description": org.description,
            "location": org.location,
            "phone": org.phone,
            "website_url": org.website_url,
            "linkedin_url": org.linkedin_url,
            "logo_url": org.logo_url,
            "total_funding": org.total_funding,
            "latest_funding_stage": org.latest_funding_stage,
            "latest_funding_date": org.latest_funding_date,
            "funding_events": org.funding_events,
            "publicly_traded_symbol": org.publicly_traded_symbol,
            "market_cap": org.market_cap,
            "keywords": org.keywords,
            "revenue_notes": org.revenue_notes,
            "confidence": org.confidence,
            # Deeper Apollo data
            "technologies": org.technologies,
            "departments": org.departments,
            "secondary_industries": org.secondary_industries,
            "social": org.social,
            "industry_codes": org.industry_codes,
            "alexa_ranking": org.alexa_ranking,
        }
        self._apply_tech_from_stack(company, org.technologies)
        company.enrichment_source = org.source
        company.enriched_at = utcnow()
        company.touch()
        self._companies.update(company)
        return True

    @staticmethod
    def _apply_tech_from_stack(company: TargetCompany, technologies: list[dict]) -> None:
        """Cross-reference Apollo's tech stack with our CCaaS signatures. Apollo
        sees more than a homepage scan, so a CCaaS it reports upgrades a
        company the website scan left as none/unknown (better qualification)."""
        from ...infrastructure.tech_detection.signatures import SIGNATURES

        names = {(t.get("name") or "").strip().lower() for t in technologies}
        hits = [tech for tech in SIGNATURES if tech.lower() in names]
        if not hits:
            return
        cats = {SIGNATURES[t][0] for t in hits}
        category = "target" if "target" in cats else "competitor" if "competitor" in cats else "none"
        # Only upgrade when the homepage scan found nothing definitive.
        if company.tech_category in ("none", "unknown", "error", ""):
            company.tech_category = category
            merged = list(dict.fromkeys([*company.technologies, *hits]))
            company.technologies = merged
            rivals = [t for t in hits if SIGNATURES[t][0] == "competitor"]
            targets = [t for t in hits if SIGNATURES[t][0] == "target"]
            if targets:
                company.tech_verdict = f"USA TU PRODUCTO ({', '.join(targets)}) — vía Apollo"
            elif rivals:
                company.tech_verdict = f"PROSPECTO CALIENTE — usa competidor: {', '.join(rivals)} (vía Apollo)"

    # --- employee roster -------------------------------------------------
    def _refresh_roster(
        self, company: TargetCompany, directory
    ) -> tuple[int, str | None, str | None]:
        if directory.error:
            # Keep whatever roster we already had instead of wiping it.
            logger.warning(
                "employee roster failed for %s: %s", company.domain, directory.error
            )
            return 0, directory.provider, directory.error

        people: list[CompanyPerson] = []

        def _collect(row: CompanyPerson) -> None:
            """One row per human. A name we already hold — under the same or
            another spelling ("Jose Luis Muñoz A." / "José Luis Muñoz Alarcón")
            — is the SAME person, so the newcomer is merged in rather than
            dropped: whichever channel ranks better supplies each field and the
            other backfills the blanks. Dropping the newcomer outright is how
            the pipeline's email used to vanish behind a bare provider row of
            the same name."""
            # Complete an Apollo-censored surname from the row's own free
            # signals (LinkedIn slug, corporate email) BEFORE looking for its
            # twin, so "Alfredo" from the provider and "Alfredo Montoya" from
            # another channel collapse into one row instead of two. Mock rows
            # are excluded: their emails are invented, and deriving a "surname"
            # from them would launder the invention into a name.
            if row.source != "mock":
                derived = derive_full_name(
                    row.name, linkedin_url=row.linkedin_url, email=row.email
                )
                if derived:
                    row.name = derived
            if not (row.name or "").strip():
                return
            idx = match_person(row.name, [p.name for p in people])
            if idx is not None:
                people[idx].merge_duplicate(row)
                return
            people.append(row)

        # The pipeline's decision-makers are real findings and go in first, so
        # that they are the row every duplicate merges INTO.
        for k in company.key_contacts:
            _collect(
                CompanyPerson(
                    workspace_id=company.workspace_id,
                    company_id=company.id,
                    name=k.name,
                    title=k.title,
                    seniority=k.seniority,
                    email=k.email,
                    linkedin_url=k.linkedin_url,
                    source="pipeline",
                )
            )
        for e in directory.employees:
            _collect(
                CompanyPerson(
                    workspace_id=company.workspace_id,
                    company_id=company.id,
                    name=e.name,
                    title=e.title,
                    seniority=e.seniority,
                    department=e.department,
                    location=e.location,
                    email=e.email,
                    phone=e.phone,
                    linkedin_url=e.linkedin_url,
                    photo_url=e.photo_url,
                    headline=e.headline,
                    details={
                        "functions": e.functions,
                        "employment_history": e.employment_history,
                        "twitter": e.twitter_url,
                        "github": e.github_url,
                        "email_status": e.email_status,
                        "apollo_id": (e.raw or {}).get("id"),
                        **(
                            {"source_url": e.raw["source_url"]}
                            if (e.raw or {}).get("source_url")
                            else {}
                        ),
                    },
                    source=e.source,
                )
            )

        kept = self._one_row_per_person(
            self._rows_owned_by_other_channels(company.id, people, directory.provider)
        )
        # A row another channel found keeps its identity: it carries evidence
        # this pass cannot reproduce (the scraper's source_url) and an id the
        # UI already links to, so it is the row that survives — but it absorbs
        # what this pass learned about that person instead of shadowing it.
        for fresh in list(people):
            idx = match_person(fresh.name, [k.name for k in kept])
            if idx is not None:
                kept[idx].merge_duplicate(fresh)
                people.remove(fresh)
        stored = self._people.replace_for_company(company.id, [*people, *kept])
        return stored, directory.provider, None

    @staticmethod
    def _one_row_per_person(rows: list[CompanyPerson]) -> list[CompanyPerson]:
        """Collapse the same human held twice by independent channels (the
        registry's representative and that person scraped off the company
        site). The better-ranked channel's row is the one that survives."""
        merged: list[CompanyPerson] = []
        for row in sorted(rows, key=lambda p: source_quality(p.source)):
            idx = match_person(row.name, [m.name for m in merged])
            if idx is None:
                merged.append(row)
            else:
                merged[idx].merge_duplicate(row)
        return merged

    def _rows_owned_by_other_channels(
        self, company_id: str, people: list[CompanyPerson], provider: str
    ) -> list[CompanyPerson]:
        """Roster rows this refresh must not regenerate, re-sent verbatim so
        that the full-roster replace cannot destroy them.

        The refresh is authoritative only over the rows it produces: its own
        pipeline contacts, whatever the provider returned, and mock filler.
        Anything else was found by an independent channel — InvestigateCompany
        scraping public pages today (``web`` rows, carrying the ``source_url``
        that proves where the name came from), the SuperCías registry from
        Fase 1 on — and deleting them threw away evidence nobody was going to
        fetch again: running *investigar → enriquecer* wiped the people
        InvestigateCompany had just found.

        Ownership is read from ``discovered_by``, NEVER from ``source``.
        ``source`` describes the data on the row and is meant to change when a
        provider enriches it, so asking it "who owns this row?" answered
        "Apollo" for any scraped person the user had clicked *Traer contactos*
        on — and this method then deleted them. ``discovered_by`` records who
        FOUND the person and no pass rewrites it, so a relabel cannot hand a
        foreign row to the sweep.

        The owned set is derived from the data in hand instead of hardcoded so
        neither a new provider nor a new channel needs this file touched: an
        unrecognised channel defaults to "not mine", which is the direction
        that loses nothing (at worst a stale row lingers, clearly badged).
        """
        owned = (
            _ALWAYS_OWNED | {p.discovered_by for p in people} | set(provider.split("+"))
        ) - _NEVER_SWEPT
        return [
            p
            for p in self._people.list_by_company(company_id)
            if p.discovered_by not in owned
        ]
