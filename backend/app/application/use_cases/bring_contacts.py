"""One-click 'bring me the contacts + emails' for a company: make sure the
roster exists, then reveal verified emails for its decision-makers via the
per-person match (capped to limit provider credits)."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.company_qualification import is_decision_maker
from ..agents.site_email_scraper import SiteEmailScraper
from ..errors import NotFoundError
from .company_profile import EnrichCompanyProfile
from .enrich_person import EnrichPerson

logger = logging.getLogger("prospeccion.bring_contacts")

# Channels whose rows never come from the provider's bulk fetch. A roster made
# only of these means the provider was never asked for this company, so the
# one-click must still fetch it. This must be judged per-row, not as "roster
# is empty": the moment the SuperCías seeding put a representative on every
# registry-promoted company, "non-empty" stopped implying "already fetched"
# and the button silently skipped Apollo for all of them. ``mock`` belongs
# here too — demo filler is not a provider roster worth protecting, and
# refetching with a real key configured is exactly how it gets upgraded.
_NON_PROVIDER = frozenset({"pipeline", "supercias", "web", "mock"})


@dataclass
class BringContactsSummary:
    roster: int = 0
    decision_makers: int = 0
    targeted: int = 0
    enriched: int = 0
    message: str = ""


class BringCompanyContacts:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        enrich_company: EnrichCompanyProfile,
        enrich_person: EnrichPerson,
        *,
        max_people: int = 10,
        site_emails: SiteEmailScraper | None = None,
    ) -> None:
        self._companies = companies
        self._people = people
        self._enrich_company = enrich_company
        self._enrich_person = enrich_person
        self._max = max_people
        self._site_emails = site_emails

    def execute(self, workspace_id: str, company_id: str) -> BringContactsSummary:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        roster = self._people.list_by_company(company_id)
        fetch_error: str | None = None
        if all(p.discovered_by in _NON_PROVIDER for p in roster):
            # Fetch the roster first (also fills firmographics) — only when
            # the provider has never contributed a row (true for the empty
            # roster too). Once provider rows exist, refreshing is forbidden:
            # the refresh regenerates its OWN rows from the bulk search, and
            # that search hides the very emails EnrichPerson pays a credit to
            # reveal below — refreshing would undo this use case's whole
            # point. An unrecognised channel therefore also suppresses the
            # fetch: that is the direction that cannot destroy revealed data.
            outcome = self._enrich_company.execute(workspace_id, company_id)
            # Surface a failed fetch instead of silently proceeding with the
            # registry row alone — "1 contactos · 0 con correo" with no
            # explanation reads as the button being broken.
            fetch_error = getattr(outcome, "error", None)
            roster = self._people.list_by_company(company_id)

        # Emails the company PUBLISHES on its own site — the only email source
        # that needs neither Apollo coverage nor a working search engine.
        # Scraped on every click (the site may have changed) and stored on the
        # company, not as fake people: info@ is a mailbox, not a person.
        published = self._refresh_site_emails(company)

        if not roster:
            base = fetch_error or (
                "El proveedor no devolvió empleados para esta empresa "
                "(suele pasar con empresas pequeñas que Apollo no cubre)."
            )
            if published:
                base += f" Eso sí: su web publica {published} correo(s) de contacto."
            return BringContactsSummary(message=base)

        dms = [p for p in roster if is_decision_maker(p.title, p.seniority)]
        # Decision-makers first, then the rest of the roster fills the
        # remaining slots. It used to be `dms or roster`, which broke the day
        # the registry representative arrived: that row is virtually always a
        # decision-maker (GERENTE GENERAL / PRESIDENTE), so `dms` is never
        # empty again, and on a company whose provider roster has no titled
        # decision-makers the whole click was spent on that single name-only
        # row while forty provider rows sat unrevealed.
        dm_ids = {p.id for p in dms}
        targets = [*dms, *(p for p in roster if p.id not in dm_ids)][: self._max]
        enriched = 0
        for p in targets:
            if p.email:  # already have it — don't spend a credit
                continue
            try:
                updated = self._enrich_person.execute(workspace_id, company_id, p.id)
            except Exception:  # pragma: no cover - best-effort per person
                logger.exception("contact enrich failed for %s", p.name)
                continue
            # Only a real, confirmed address counts as "revealed": demo rows
            # and inferred ("guessed") emails are not contacts.
            if (
                updated.email
                and updated.source != "mock"
                and ((updated.details or {}).get("email_status") or "").lower() != "guessed"
            ):
                enriched += 1

        with_email = sum(1 for p in self._people.list_by_company(company_id) if p.email)
        return self._summary(roster, dms, targets, enriched, with_email, published, fetch_error)

    def _refresh_site_emails(self, company) -> int:
        """Scrape and persist the mailboxes published on the company's own
        website; returns how many are now on record. Best-effort: without a
        scraper, a domain, or a reachable site it changes nothing. On success
        the list is REPLACED (a mailbox removed from the site is gone), but a
        crawl that found nothing keeps the previous list — an unreachable site
        today must not erase yesterday's finding."""
        if self._site_emails is None or not (company.domain or "").strip():
            return len(((company.firmographics or {}).get("site_emails")) or [])
        found = self._site_emails.extract(company.domain)
        prior = ((company.firmographics or {}).get("site_emails")) or []
        if not found:
            return len(prior)
        as_dicts = [e.as_dict() for e in found]
        if as_dicts != prior:
            company.firmographics = {
                **(company.firmographics or {}),
                "site_emails": as_dicts,
            }
            company.touch()
            self._companies.update(company)
        return len(as_dicts)

    def _summary(
        self, roster, dms, targets, enriched, with_email, published, fetch_error
    ) -> BringContactsSummary:
        message = (
            f"{len(dms) or len(roster)} contactos · {with_email} con correo "
            f"(revelé {enriched} ahora)."
        )
        if published:
            message += f" Su web publica {published} correo(s) de contacto."
        if fetch_error:
            message += f" No pude traer el roster del proveedor: {fetch_error}."
        return BringContactsSummary(
            roster=len(roster),
            decision_makers=len(dms),
            targeted=len(targets),
            enriched=enriched,
            message=message,
        )
