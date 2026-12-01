"""Multi-source company enrichment: Apollo + public web + AI estimate.

``container._build_company_enrichment`` used to pick exactly ONE adapter: with
an Apollo key every "Enriquecer datos" / "Buscar empleados" went to Apollo
only, and the public-web channel (``PeopleScrapeAgent``) and the AI/web
firmographic estimate never ran. This adapter chains them instead:

* **Firmographics** — Apollo first (licensed, richest). When Apollo has no
  record (typical for small .ec companies) or no key is set, fall back to the
  AI estimate built from the company's site + web searches. The deterministic
  mock profile is used ONLY when no real source is configured at all, so it
  never overwrites a company that Apollo simply didn't know.
* **Roster** — Apollo's employees PLUS the people named on public web pages
  (own site "equipo / quiénes somos", press mentions), each row tagged with
  its own ``source`` so the UI badge stays honest. Dedup by name happens in
  ``EnrichCompanyProfile`` (it merges field-by-field), so both lists are
  passed through. Mock filler only appears when no real source found anyone
  and no Apollo key exists — never mixed with real people.
* **Targeted title search** (filling the buying committee's empty roles) —
  Apollo AND LinkedIn read from search results (free), merged; then LinkedIn
  via Apify (pay per profile) ONLY for the titles nobody covered yet. Dedup by
  name happens in ``FillCommitteeGaps``. The web roster channel cannot search
  by title and the mock roster must never fill a real role.
* **Per-person match** — Apollo only: the web has no per-person deep profile,
  and the mock one is invented.

One source failing never sinks the others; an error is reported only when
every roster source came back empty.
"""
from __future__ import annotations

import logging

from ...application.agents.people_scrape_agent import PeopleScrapeAgent
from ...application.dto.external import (
    EmployeeDirectory,
    EmployeeRecord,
    OrganizationProfile,
)
from ...application.ports.company_enrichment import CompanyEnrichmentPort
from ...domain.entities.target_company import TargetCompany
from .apify_linkedin import ApifyLinkedInPeople
from .search_linkedin import SearchLinkedInPeople, matches_title
from .fallback_company_enrichment import FallbackCompanyEnrichment

logger = logging.getLogger("prospeccion.enrichment")

_WEB_LIMIT = 25


class CompositeCompanyEnrichment(CompanyEnrichmentPort):
    def __init__(
        self,
        *,
        primary: CompanyEnrichmentPort | None,
        fallback: FallbackCompanyEnrichment,
        people_agent: PeopleScrapeAgent | None = None,
        linkedin: ApifyLinkedInPeople | None = None,
        linkedin_web: SearchLinkedInPeople | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._people_agent = people_agent
        self._linkedin = linkedin
        self._linkedin_web = linkedin_web

    # --- firmographics ------------------------------------------------
    def enrich_organization(
        self, *, domain: str, name: str
    ) -> OrganizationProfile | None:
        if self._primary is not None:
            try:
                org = self._primary.enrich_organization(domain=domain, name=name)
            except Exception as exc:  # a provider must never sink the others
                logger.warning("primary org enrich crashed for %s: %s", domain, exc)
                org = None
            if org is not None:
                return org
            # Apollo didn't know the company: try the web/AI estimate, but do
            # NOT fall to the mock profile — inventing firmographics for a
            # company a real provider was asked about would be a lie.
            return self._fallback.estimate_organization(domain=domain, name=name)
        return self._fallback.enrich_organization(domain=domain, name=name)

    # --- employee roster -------------------------------------------------
    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        employees: list[EmployeeRecord] = []
        contributing: list[str] = []
        errors: list[str] = []

        if self._primary is not None:
            try:
                primary = self._primary.list_employees(domain=domain, name=name, limit=limit)
            except Exception as exc:
                logger.warning("primary roster crashed for %s: %s", domain, exc)
                primary = EmployeeDirectory(provider="apollo", error=str(exc))
            if primary.error:
                errors.append(primary.error)
            if primary.employees:
                employees.extend(primary.employees)
                contributing.append(primary.provider or "apollo")

        web = self._web_people(domain, name)
        if web:
            # Always kept on top of the provider's cap: a handful of named
            # public officials is exactly what Apollo tends to miss.
            employees.extend(web)
            contributing.append("web")

        if employees:
            return EmployeeDirectory(
                employees=employees,
                total=len(employees),
                provider="+".join(dict.fromkeys(contributing)),
            )
        if self._primary is not None:
            # Real source configured but nobody found: say why, keep roster.
            return EmployeeDirectory(
                provider="apollo",
                error=" | ".join(errors) or None,
            )
        # No licensed source at all: the demo roster (flagged mock in the UI).
        return self._fallback.list_employees(domain=domain, name=name, limit=limit)

    def find_people(
        self,
        *,
        domain: str,
        name: str,
        titles: list[str],
        limit: int = 10,
        linkedin_url: str | None = None,
    ) -> EmployeeDirectory:
        """Targeted search goes to sources that search BY TITLE: Apollo,
        LinkedIn read from search results (free) and LinkedIn via Apify (pay
        per profile). The web roster channel cannot search by title and the
        demo roster must never fill a real committee role. Apify runs last and
        only for the titles the others left uncovered; one source failing
        never sinks the others."""
        if self._primary is None and self._linkedin is None and self._linkedin_web is None:
            return super().find_people(domain=domain, name=name, titles=titles, limit=limit)
        results: list[EmployeeDirectory] = []
        if self._primary is not None:
            try:
                results.append(
                    self._primary.find_people(domain=domain, name=name, titles=titles, limit=limit)
                )
            except Exception as exc:  # never sink the request
                logger.warning("primary title search crashed for %s: %s", domain, exc)
                results.append(EmployeeDirectory(provider="apollo", error=str(exc)))
        if self._linkedin_web is not None:
            try:
                results.append(
                    self._linkedin_web.find_people(
                        linkedin_url=linkedin_url,
                        name=name,
                        titles=titles,
                        limit=limit,
                        domain=domain,
                    )
                )
            except Exception as exc:  # never sink the request
                logger.warning("linkedin web title search crashed for %s: %s", name, exc)
                results.append(EmployeeDirectory(provider="linkedin_web", error=str(exc)))
        if self._linkedin is not None:
            found = [e for r in results for e in r.employees]
            # Pay only for what the free sources could not find.
            missing = [t for t in titles if not any(matches_title(e.title, t) for e in found)]
            if missing:
                try:
                    results.append(
                        self._linkedin.find_people(
                            linkedin_url=linkedin_url, name=name, titles=missing, limit=limit
                        )
                    )
                except Exception as exc:  # never sink the request
                    logger.warning("linkedin title search crashed for %s: %s", name, exc)
                    results.append(EmployeeDirectory(provider="linkedin", error=str(exc)))
        employees = [e for r in results for e in r.employees]
        errors = [f"{r.provider}: {r.error}" for r in results if r.error]
        if employees:
            return EmployeeDirectory(
                employees=employees,
                total=len(employees),
                provider="+".join(dict.fromkeys(r.provider for r in results if r.employees)),
                # Partial failure is still worth telling the user.
                error=" | ".join(errors) or None,
            )
        return EmployeeDirectory(
            provider="+".join(r.provider for r in results),
            error=" | ".join(errors) or None,
        )

    def _web_people(self, domain: str, name: str) -> list[EmployeeRecord]:
        if self._people_agent is None or not (domain or "").strip():
            return []
        company = TargetCompany(workspace_id="", domain=domain, name=name)
        try:
            found = self._people_agent.extract(company, limit=_WEB_LIMIT)
        except Exception as exc:  # best-effort channel
            logger.warning("web people scrape failed for %s: %s", domain, exc)
            return []
        return [
            EmployeeRecord(
                name=p.name,
                title=p.title,
                department=p.department,
                location=p.location,
                linkedin_url=p.linkedin_url,
                source="web",
                raw={"source_url": p.source_url} if p.source_url else {},
            )
            for p in found
        ]

    # --- deep per-person match ------------------------------------------
    def match_person(
        self,
        *,
        name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        person_id: str | None = None,
    ) -> EmployeeRecord | None:
        if self._primary is None:
            return self._fallback.match_person(
                name=name, linkedin_url=linkedin_url, company=company, person_id=person_id
            )
        try:
            rec = self._primary.match_person(
                name=name, linkedin_url=linkedin_url, company=company, person_id=person_id
            )
        except Exception as exc:  # a provider must never sink the others
            logger.warning("primary person match crashed for %s: %s", name, exc)
            rec = None
        # The provider not knowing a person (or its key being rejected) is not
        # the end: the public web often says what they do and where.
        return rec or self._web_person(name, company)

    def _web_person(self, name: str, company: str | None) -> EmployeeRecord | None:
        if self._people_agent is None or not (name or "").strip() or not (company or "").strip():
            return None
        try:
            found = self._people_agent.detail(company, [name]).get(name.strip())
        except Exception as exc:  # best-effort channel
            logger.warning("web person lookup failed for %s: %s", name, exc)
            return None
        if found is None:
            return None
        return EmployeeRecord(
            name=name.strip(),
            title=found.title,
            department=found.department,
            location=found.location,
            linkedin_url=found.linkedin_url,
            source="web",
            raw={"source_url": found.source_url} if found.source_url else {},
        )
