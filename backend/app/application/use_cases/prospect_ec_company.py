"""Promote a company found in the SuperCías catalogue into a prospect: find
its website, create a TargetCompany carrying the registry data (industry,
employees, revenue), and pull its employees from Apollo (LinkedIn-sourced).

This is the bridge that makes the Ecuador search "deep": the registry gives
financials but no website/people, so here we locate the domain and enrich.

The registry does name ONE person — the legal representative — and that row is
seeded here too, because it is the only contact channel that depends on neither
a paid provider nor a working search engine.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ...domain.entities.company_person import CompanyPerson
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.ec_company_repository import EcCompanyRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.person_name_completion import name_tokens
from ..errors import NotFoundError, ValidationError
from .company_profile import EnrichCompanyProfile

logger = logging.getLogger("prospeccion.prospect_ec")


@dataclass
class ProspectOutcome:
    company: TargetCompany | None
    domain: str | None
    needs_domain: bool
    employees_found: int
    message: str
    commercial_name: str | None = None
    suggested_domain: str | None = None


class _IdentityResolver:  # structural typing for EcIdentityResolver.resolve
    def resolve(
        self, *, name: str, ruc: str = "", province: str = "", activity: str = ""
    ): ...


class _DomainFinder:  # structural typing for WebScrapingProspectSearch.find_domain
    def find_domain(self, name: str, hint: str = "") -> str | None: ...


class ProspectEcCompany:
    def __init__(
        self,
        ec_companies: EcCompanyRepository,
        target_companies: TargetCompanyRepository,
        enrich: EnrichCompanyProfile,
        domain_finder: _DomainFinder,
        tech_detector=None,
        identity: _IdentityResolver | None = None,
        people: CompanyPersonRepository | None = None,
    ) -> None:
        self._ec = ec_companies
        self._targets = target_companies
        self._enrich = enrich
        self._finder = domain_finder
        self._tech = tech_detector
        self._identity = identity
        self._people = people

    def execute(
        self, workspace_id: str, ruc: str, *, domain: str | None = None
    ) -> ProspectOutcome:
        ec = self._ec.get_by_ruc(ruc)
        if ec is None:
            raise NotFoundError(f"Compañía con RUC {ruc} no encontrada")

        # 1) Resolve the company's REAL website before any provider lookup. The
        # registry name is the legal "razón social", which on its own leads
        # Apollo to a foreign namesake and the wrong employees. The user can
        # also override the website explicitly (trusted, skips resolution).
        commercial_name: str | None = None
        user_domain = _clean_domain(domain)
        if user_domain:
            domain = user_domain
        elif self._identity is not None:
            identity = self._identity.resolve(
                name=ec.name,
                ruc=ec.ruc,
                province=ec.province or "",
                activity=ec.activity or "",
            )
            commercial_name = identity.commercial_name
            if identity.verified and identity.domain:
                domain = identity.domain
            else:
                # Couldn't confirm the right Ecuadorian company's site — ask the
                # user instead of pulling some other company's roster.
                return self._needs_domain(ec, identity)
        else:  # no resolver wired (e.g. tests): fall back to the first hit
            domain = self._finder.find_domain(ec.name, ec.province or "Ecuador")
            if not domain:
                return self._needs_domain(ec, None)

        company = self._targets.find_by_domain(workspace_id, domain)
        created = company is None
        if company is None:
            company = TargetCompany(
                workspace_id=workspace_id, domain=domain, name=ec.name
            )
        self._apply_registry(company, ec)
        self._apply_commercial_name(company, ec, commercial_name)
        self._apply_tech(company, domain)
        if created:
            self._targets.add(company)
        else:
            company.touch()
            self._targets.update(company)

        outcome = self._enrich.execute(workspace_id, company.id)
        # After the provider pass, never before: that pass replaces the whole
        # roster and only spares rows owned by other channels.
        rep = self._seed_legal_rep(company, ec)
        n = outcome.people_count
        label = commercial_name or ec.name
        if n:
            msg = f"Encontré {n} empleados de {label} ({domain}, vía {outcome.provider})."
        else:
            msg = (
                f"Agregué {label} como cuenta, pero el proveedor no devolvió "
                f"empleados para {domain}. Verifica el dominio."
            )
        if rep:
            msg += f" Representante legal según SuperCías: {rep}."
        return ProspectOutcome(
            company=outcome.company,
            domain=domain,
            needs_domain=False,
            employees_found=n,
            message=msg,
            commercial_name=commercial_name,
        )

    def _needs_domain(self, ec, identity) -> ProspectOutcome:
        """We could not confirm the official website with confidence, so we
        ask the user for it (carrying the best hint we found)."""
        commercial = getattr(identity, "commercial_name", None)
        suggestion = getattr(identity, "domain", None) or (
            (getattr(identity, "candidates", None) or [None])[0]
        )
        extra = ""
        if commercial and commercial.strip().lower() != ec.name.strip().lower():
            extra = f" Parece operar como “{commercial}”."
        message = (
            f"No pude confirmar el sitio web oficial de {ec.name} en Ecuador, "
            f"así que no busqué empleados (evito traer los de otra empresa "
            f"homónima).{extra} Escribe su sitio (p. ej. empresa.com.ec) para "
            "buscar a sus empleados."
        )
        return ProspectOutcome(
            company=None,
            domain=None,
            needs_domain=True,
            employees_found=0,
            message=message,
            commercial_name=commercial,
            suggested_domain=suggestion,
        )

    def _seed_legal_rep(self, company: TargetCompany, ec) -> str | None:
        """Put the SuperCías legal representative on the roster, returning the
        name added (or None when there is nothing to add).

        This is the one contact channel that needs neither a paid provider nor
        a working web search: the registry files a REPRESENTANTE with their
        CARGO for ~218k of the 339k companies ingested. Apollo covers a small
        slice of Ecuadorian SMEs and the public-page scraper depends on search
        engines that turn this network away, so for most of the catalogue this
        row is the only person on file — and it is the decision-maker, since
        two thirds of those cargos are GERENTE GENERAL or PRESIDENTE.

        No email: no Ecuadorian open dataset carries one. The company's
        switchboard is recorded in ``details`` rather than in ``phone``, which
        would present a shared number as this person's direct line.
        """
        if self._people is None or ec.legal_rep_is_company:
            return None
        name = _registry_case(ec.legal_rep_name)
        if not name:
            return None
        roster = self._people.list_by_company(company.id)
        if any(_same_person(name, p.name) for p in roster):
            return None
        self._people.add_people(
            company.id,
            [
                CompanyPerson(
                    workspace_id=company.workspace_id,
                    company_id=company.id,
                    name=name,
                    title=_registry_case(ec.legal_rep_title),
                    source="supercias",
                    details={
                        # Verbatim registry values: the row must stay traceable
                        # to the filing it came from.
                        "registry_name": ec.legal_rep_name,
                        "ruc": ec.ruc,
                        "company_phone": ec.phone,
                    },
                )
            ],
        )
        return name

    def _apply_tech(self, company: TargetCompany, domain: str) -> None:
        """Detect the CCaaS technology on the prospect's website (best-effort)
        so its account score reflects Genesys/competitor displacement."""
        if self._tech is None:
            return
        try:
            td = self._tech.detect(domain)
        except Exception as exc:  # adapter is best-effort, but be safe
            logger.warning("tech detect failed for %s: %s", domain, exc)
            return
        company.technologies = td.technologies
        company.tech_category = td.category
        company.tech_verdict = td.verdict

    @staticmethod
    def _apply_commercial_name(
        company: TargetCompany, ec, commercial_name: str | None
    ) -> None:
        """Keep the legal razón social on record, but surface the commercial
        brand as the account name (what the user recognizes, and a better hint
        for people lookups)."""
        company.firmographics = {
            **(company.firmographics or {}),
            "razon_social": ec.name,
            "commercial_name": commercial_name or None,
        }
        if commercial_name and commercial_name.strip():
            company.name = commercial_name.strip()

    @staticmethod
    def _apply_registry(company: TargetCompany, ec) -> None:
        """Carry the SuperCías data onto the prospect (don't overwrite richer
        values already present)."""
        if ec.activity and not company.industry:
            company.industry = ec.activity[:120]
        if ec.employees and not company.employee_count:
            company.employee_count = ec.employees
            company.size = company.size or str(ec.employees)
        if ec.revenue and not company.annual_revenue:
            company.annual_revenue = f"US$ {ec.revenue:,.0f}"
        company.source_filter = company.source_filter or "SuperCías"
        registry = {
            "ruc": ec.ruc,
            "phone": ec.phone,
            "province": ec.province,
            "employees": ec.employees,
            "fiscal_year": ec.fiscal_year,
            "revenue": ec.revenue,
            "net_profit": ec.net_profit,
            "ciiu": ec.ciiu_code,
        }
        company.firmographics = {**(company.firmographics or {}), "supercias": registry}


def _registry_case(value: str | None) -> str | None:
    """Registry text is filed in ALL CAPS ("DIAZ TORRES SANTIAGO JAVIER").

    Case and runs of whitespace (the filings are full of double spaces) are the
    only things touched. The token ORDER is left exactly as filed — SuperCías
    writes surnames first, and there is no reliable way to tell where the given
    names begin ("HIGUITA CARLOS ARTURO" is one surname, the next row has two),
    so reordering would end up addressing people by their mother's surname.
    Wrong guess > verbatim, as everywhere else on this roster.
    """
    text = " ".join((value or "").split())
    return text.title() if text else None


def _same_person(registry_name: str, roster_name: str | None) -> bool:
    """Is this roster row already the registry's representative?

    The two channels write names differently: SuperCías files "DIAZ TORRES
    SANTIAGO JAVIER", Apollo returns "Santiago Diaz". So the test is order-free
    and set-based — every token of one name must appear in the other, with at
    least two tokens on each side. A single shared token is not an identity
    (half of Ecuador shares a "Maria"), and an Apollo row censored down to a
    bare first name therefore does NOT suppress the registry row: a duplicate
    the user can see beats silently dropping the only official contact.
    """
    filed, roster = set(name_tokens(registry_name)), set(name_tokens(roster_name))
    if len(filed) < 2 or len(roster) < 2:
        return False
    return filed <= roster or roster <= filed


def _clean_domain(value: str | None) -> str | None:
    if not value:
        return None
    d = value.strip().lower()
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix) :]
    if d.startswith("www."):
        d = d[4:]
    d = d.split("/")[0].split("?")[0]
    if not d or "." not in d:
        raise ValidationError("Dominio no válido (ej.: empresa.com)")
    return d
