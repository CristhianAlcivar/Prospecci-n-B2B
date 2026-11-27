"""Deep-enrich ONE roster person on demand: pull their full profile (job
history, headline, socials, verified email/phone) via the provider's
per-person match (Apollo people/match — costs a credit per person)."""
from __future__ import annotations

from ...domain.entities.company_person import CompanyPerson, source_quality
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository

# The name-extension judgement lives in the domain service so the free
# surname derivation (LinkedIn slug / corporate email) shares the exact same
# notion of "still the same human" instead of drifting into a second copy.
from ...domain.services.person_name_completion import (
    derive_full_name,
    extends_name,
    name_tokens,
)
from ..errors import NotFoundError
from ..ports.company_enrichment import CompanyEnrichmentPort


class EnrichPerson:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        enrichment: CompanyEnrichmentPort,
    ) -> None:
        self._companies = companies
        self._people = people
        self._enrichment = enrichment

    def execute(
        self, workspace_id: str, company_id: str, person_id: str
    ) -> CompanyPerson:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")
        person = self._people.get(person_id)
        if person is None or person.company_id != company_id:
            raise NotFoundError(f"Person {person_id} not found")

        rec = self._enrichment.match_person(
            name=person.name,
            linkedin_url=person.linkedin_url,
            company=company.name,
            person_id=(person.details or {}).get("apollo_id"),
        )
        if rec is None:
            return person  # provider had nothing — leave the row unchanged
        if rec.source == "mock" and person.source != "mock":
            # Demo/simulated data must never touch a real row: nothing in it
            # is a verified fact about this person.
            return person
        # An inferred address is not a confirmed contact: never adopt it.
        guessed = (rec.email_status or "").lower() == "guessed"

        # Overlay the richer data (keep existing values when the match is blank).
        # The name too: search rows arrive with the last name censored
        # ("Alexandra"), and the match is the moment the full name unlocks.
        # Never from the demo fallback though — a person's identity is the one
        # field where an invented value can't be walked back once adopted.
        if rec.source != "mock" and extends_name(person.name, rec.name):
            person.name = rec.name.strip()
        person.title = rec.title or person.title
        person.seniority = rec.seniority or person.seniority
        person.department = rec.department or person.department
        person.location = rec.location or person.location
        if not guessed:
            person.email = rec.email or person.email
        person.phone = rec.phone or person.phone
        person.linkedin_url = rec.linkedin_url or person.linkedin_url
        person.photo_url = rec.photo_url or person.photo_url
        person.headline = rec.headline or person.headline
        # Merge, never rebuild: ``details`` also holds keys no match response
        # carries. Dropping ``apollo_id`` (saved by the roster refresh) sent
        # the NEXT match back to the weak name-only lookup, which can resolve
        # to a different person and staple their data onto a real contact;
        # dropping ``source_url`` erased the proof of where a scraped name
        # came from.
        prev = person.details or {}
        person.details = {
            **prev,
            "functions": rec.functions or prev.get("functions") or [],
            "employment_history": rec.employment_history or prev.get("employment_history") or [],
            "twitter": rec.twitter_url or prev.get("twitter"),
            "github": rec.github_url or prev.get("github"),
            "email_status": (None if guessed else rec.email_status) or prev.get("email_status"),
            # Also backfill it: a row first found by another channel has no
            # apollo_id until a match answers with one.
            "apollo_id": prev.get("apollo_id") or (rec.raw or {}).get("id"),
            "enriched": True,
        }
        # The badge and the SQL ranking must describe the data the row now
        # holds: a placeholder overlaid with a real provider match is no
        # longer a placeholder. Upgrade only — a match must never relabel a
        # better-sourced row as its own (the demo fallback answers every match
        # with source="mock", and a pipeline finding outranks any provider).
        #
        # This rewrites the DATA's provenance only. Who discovered the person
        # is a separate, immutable fact kept in details["discovered_by"] (the
        # dict merge above preserves it), because the roster refresh decides
        # what it may delete from it: while ownership was read off `source`,
        # this very upgrade handed scraped rows to the next refresh to delete.
        if rec.source and source_quality(rec.source) < source_quality(person.source):
            person.source = rec.source
        # Last resort for the censored surname: the match itself may not have
        # extended the name (locked row, weak fallback answer), but the row's
        # own LinkedIn slug / corporate email — match values already overlaid
        # above — often spell it out for free. Guarded on BOTH sources being
        # real: a mock row's email is invented, and a mock match just overlaid
        # an invented email onto this row, so deriving a "surname" from either
        # would launder the invention into the person's identity.
        if (
            rec.source != "mock"
            and person.source != "mock"
            and len(name_tokens(person.name)) == 1
        ):
            derived = derive_full_name(
                person.name, linkedin_url=person.linkedin_url, email=person.email
            )
            if derived:
                person.name = derived
        self._people.update(person)
        return person
