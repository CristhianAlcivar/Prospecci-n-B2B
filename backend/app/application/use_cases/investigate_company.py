"""InvestigateCompany — one click that runs the scraping-backed agents over an
existing company and persists everything they found, including the *evidence*
(which pages were read) so the UI can show what was scraped and where each
insight came from.

Runs two passes, both best-effort (offline-safe with the FakeLLM / no web):
  1. deep research over the company's own site + one web search per
     contact-center sales topic (CompanyResearchAgent), whose ``sales_intel``
     lands in ``firmographics["sales_intel"]`` (a JSON column that already
     exists, so no migration)
  2. buy-signal detection; it reuses the research dossier when that already
     holds web evidence (the topic searches cover hiring, complaints and
     expansion), instead of spending the engines' rate limit twice

All writes happen in a single repository update.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from ...domain.clock import utcnow
from ...domain.entities.company_person import CompanyPerson
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.interest_filter_repository import InterestFilterRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.person_name_completion import match_person
from .. import progress
from ..agents.buy_signal_agent import BuySignalAgent
from ..agents.company_research_agent import CompanyResearchAgent
from ..agents.people_scrape_agent import PeopleScrapeAgent, profile_queries
from ..errors import NotFoundError
from ..evidence import merge_evidence

logger = logging.getLogger("prospeccion.investigate")


class InvestigateCompany:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        research_agent: CompanyResearchAgent,
        buy_signal_agent: BuySignalAgent,
        interest_filters: InterestFilterRepository | None = None,
        people_agent: PeopleScrapeAgent | None = None,
        people: CompanyPersonRepository | None = None,
    ) -> None:
        self._companies = companies
        self._research = research_agent
        self._signals = buy_signal_agent
        self._filters = interest_filters
        self._people_agent = people_agent
        self._people = people

    def execute(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")

        research_evidence: list[dict] = []
        dossier = None
        # 1) Deep research over the company's own site + web mentions.
        research = self._research.research_company(
            company, filter_summary=self._filter_summary(workspace_id)
        )
        if research is not None:
            company.research_summary = research.summary
            company.fit_score = research.fit_score
            company.fit_reason = research.fit_reason
            company.suggested_approach = research.suggested_approach
            if research.industry and not company.industry:
                company.industry = research.industry
            company.researched_at = utcnow()
            research_evidence = research.evidence
            dossier = research.dossier
            if research.sales_intel:
                # Merge, never replace: firmographics also holds the registry
                # data (supercias), site e-mails and the provider profile.
                company.firmographics = {
                    **(company.firmographics or {}),
                    "sales_intel": research.sales_intel,
                }

        # 2) Two specialists read the same dossier side by side: buy signals
        #    (hiring / expansion / transformation / problems) and the people
        #    named on public pages and profiles. Neither needs the other, and
        #    each is mostly waiting on a model or a search — so they wait
        #    together. Only this thread touches the database.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="investigate") as pool:
            people_job = pool.submit(
                progress.bound(self._find_people), company, dossier
            )
            progress.step(
                "Busca señales de compra en la evidencia reunida",
                agent="senales",
                detail=[
                    "Contrataciones de atención al cliente o contact center",
                    "Expansión, nuevas sedes o productos",
                    "Transformación digital y quejas de clientes",
                ],
            )
            signals = (
                self._signals.detect(company, dossier=dossier)
                if dossier is not None
                else self._signals.detect(company)
            )
            found_people = people_job.result()
        progress.done(
            "senales",
            f"{len(signals.signals)} señal(es) de compra",
            detail=[f"{s.category} ({s.strength}): {s.description}" for s in signals.signals],
        )
        company.buy_signals = [s.as_dict() for s in signals.signals]
        company.signal_score = signals.score
        company.signals_summary = signals.summary
        company.signals_checked_at = utcnow()

        # 3) Consolidate the evidence both passes actually read.
        merged = merge_evidence(research_evidence, signals.evidence)
        if merged:
            company.research_evidence = merged
            company.evidence_collected_at = utcnow()

        company.touch()
        self._companies.update(company)

        # 4) Pull officials/team mentioned on public pages into the roster.
        self._save_people(company, found_people)
        return company

    def _find_people(self, company: TargetCompany, dossier=None) -> list:
        if self._people_agent is None or self._people is None:
            return []
        progress.step(
            "Busca directivos y empleados con nombre y cargo",
            agent="contactos",
            detail=[
                f"Páginas de {company.domain} (equipo, alta dirección)",
                "Búsqueda web: " + " · ".join(profile_queries(company.name)),
                "Solo acepta nombres que aparecen en la evidencia leída",
            ],
        )
        try:
            found = (
                self._people_agent.extract(company, dossier=dossier)
                if dossier is not None
                else self._people_agent.extract(company)
            )
        except Exception as exc:  # the roster is a bonus, never the investigation
            logger.warning("people scrape failed for %s: %s", company.domain, exc)
            found = []
        progress.done(
            "contactos",
            f"{len(found)} persona(s) con nombre",
            detail=[f"{p.name} — {p.title}" if p.title else p.name for p in found[:12]],
        )
        return found

    def _save_people(self, company: TargetCompany, found: list) -> None:
        """Add the people found to the roster — one row per human. A name the
        roster already holds under another spelling (registry "Apellidos
        Nombres", an abbreviated surname) is that same person: the row on file
        takes what this pass learned instead of gaining a twin."""
        if not found or self._people is None:
            return
        roster = self._people.list_by_company(company.id)
        on_file = len(roster)
        changed: dict[str, CompanyPerson] = {}
        for sp in found:
            person = CompanyPerson(
                workspace_id=company.workspace_id,
                company_id=company.id,
                name=sp.name,
                title=sp.title,
                department=sp.department,
                location=sp.location,
                linkedin_url=sp.linkedin_url,
                source="web",
                details={"source_url": sp.source_url} if sp.source_url else {},
            )
            idx = match_person(person.name, [p.name for p in roster])
            if idx is None:
                roster.append(person)
                continue
            twin = roster[idx]
            before = (twin.name, twin.title, twin.department, twin.location, twin.linkedin_url)
            twin.merge_duplicate(person)
            after = (twin.name, twin.title, twin.department, twin.location, twin.linkedin_url)
            if idx < on_file and after != before:
                changed[twin.id] = twin
        for twin in changed.values():
            self._people.update(twin)
        if len(roster) > on_file:
            self._people.add_people(company.id, roster[on_file:])

    def _filter_summary(self, workspace_id: str) -> str:
        if self._filters is None:
            return ""
        flt = self._filters.get_for_workspace(workspace_id)
        if flt is None:
            return ""
        parts: list[str] = []
        if flt.keywords:
            parts.append(flt.keywords)
        if flt.industries:
            parts.append("industrias: " + ", ".join(flt.industries))
        if flt.org_locations:
            parts.append("ubicaciones: " + ", ".join(flt.org_locations))
        return " · ".join(parts)
