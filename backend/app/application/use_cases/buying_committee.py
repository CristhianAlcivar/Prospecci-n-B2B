"""Mapa de decisores de una cuenta para un producto del catálogo.

Lee la plantilla de personas que ya tenemos (``CompanyPerson``) y la ordena con
el servicio de dominio ``build_committee``. No llama a proveedores ni gasta
créditos: rellenar huecos es otra acción, explícita (``FillCommitteeGaps``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ...domain.entities.company_person import CompanyPerson
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.buying_committee import BuyingCommittee, build_committee
from ...domain.services.person_name_completion import match_person
from ...domain.services.product_catalog import ProductCatalog
from ..dto.external import EmployeeRecord
from ..errors import NotFoundError, ValidationError
from ..ports.company_enrichment import CompanyEnrichmentPort

# El pipeline de empresas (TargetCompany) nació para vender Genesys: es el
# producto por defecto mientras la cuenta no diga otra cosa.
DEFAULT_PRODUCT = "genesys_cloud_cx"

_PROVIDER_LABEL = {
    "apollo": "Apollo",
    "linkedin": "LinkedIn (Apify)",
    "linkedin_web": "LinkedIn (buscadores)",
}


class GetBuyingCommittee:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        catalog: Callable[[], ProductCatalog],
    ) -> None:
        self._companies = companies
        self._people = people
        self._catalog = catalog

    def execute(
        self, workspace_id: str, company_id: str, product_key: str | None = None
    ) -> BuyingCommittee:
        company = self._companies.get(company_id)
        if company is None or company.workspace_id != workspace_id:
            raise NotFoundError(f"Company {company_id} not found")
        catalog = self._catalog()
        key = product_key or DEFAULT_PRODUCT
        product = catalog.product(key)
        if product is None:
            raise ValidationError(f"Producto desconocido: {key}")
        roster = self._people.list_by_company(company.id)
        return build_committee(roster, product, excluded_titles=catalog.excluded_titles)


@dataclass
class FillGapsOutcome:
    committee: BuyingCommittee
    searched_titles: list[str]
    found: int = 0
    added: int = 0
    merged: int = 0
    message: str = ""


class FillCommitteeGaps:
    """Busca en los proveedores (Apollo, LinkedIn vía buscadores y vía Apify) SOLO los cargos de los roles vacíos del
    comité y los suma a la plantilla. Es una búsqueda, no un revelado: no
    trae correos ni teléfonos y no gasta créditos de revelado; revelar a una
    persona sigue siendo una acción explícita por persona."""

    def __init__(
        self,
        get_committee: GetBuyingCommittee,
        companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        enrichment: CompanyEnrichmentPort,
        *,
        limit: int = 10,
    ) -> None:
        self._get = get_committee
        self._companies = companies
        self._people = people
        self._enrichment = enrichment
        self._limit = limit

    def execute(
        self, workspace_id: str, company_id: str, product_key: str | None = None
    ) -> FillGapsOutcome:
        committee = self._get.execute(workspace_id, company_id, product_key)
        if not committee.gaps:
            return FillGapsOutcome(
                committee=committee, searched_titles=[], message="El comité ya está completo."
            )
        company = self._companies.get(company_id)
        titles: list[str] = []
        for gap in committee.gaps:
            titles.extend(t for t in gap.search_titles if t not in titles)

        directory = self._enrichment.find_people(
            domain=company.domain or "",
            name=company.name,
            titles=titles,
            limit=self._limit,
            # «Enriquecer datos» guarda la página de LinkedIn en los firmográficos.
            linkedin_url=(company.firmographics or {}).get("linkedin_url"),
        )
        if directory.error and not directory.employees:
            return FillGapsOutcome(
                committee=committee,
                searched_titles=titles,
                message=f"No pude buscar los cargos que faltan: {directory.error}",
            )

        roster = self._people.list_by_company(company.id)
        new_rows: list[CompanyPerson] = []
        merged = 0
        for rec in directory.employees:
            row = _to_person(company.workspace_id, company.id, rec)
            if not (row.name or "").strip() or row.name == "(sin nombre)":
                continue
            idx = match_person(row.name, [p.name for p in roster + new_rows])
            if idx is None:
                new_rows.append(row)
                continue
            if idx < len(roster):
                roster[idx].merge_duplicate(row)
                self._people.update(roster[idx])
            else:
                new_rows[idx - len(roster)].merge_duplicate(row)
            merged += 1
        added = self._people.add_people(company.id, new_rows) if new_rows else 0

        after = self._get.execute(workspace_id, company_id, product_key)
        still = [g.role_label.lower() for g in after.gaps]
        via = " + ".join(_PROVIDER_LABEL.get(p, p) for p in (directory.provider or "").split("+") if p)
        message = f"{via or 'El proveedor'} devolvió {len(directory.employees)} persona(s): {added} nueva(s)."
        message += f" Aún falta: {', '.join(still)}." if still else " El comité quedó cubierto."
        if directory.error:
            message += f" Aviso: {directory.error}."
        return FillGapsOutcome(
            committee=after,
            searched_titles=titles,
            found=len(directory.employees),
            added=added,
            merged=merged,
            message=message,
        )


def _to_person(workspace_id: str, company_id: str, e: EmployeeRecord) -> CompanyPerson:
    return CompanyPerson(
        workspace_id=workspace_id,
        company_id=company_id,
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
            "apollo_id": (e.raw or {}).get("id") if e.source in ("apollo", "none") else None,
        },
        source=e.source or "apollo",
    )
