"""Traduce una empresa del catálogo a los hechos neutrales del motor de puntuación."""
from __future__ import annotations

from ..entities.ec_company import EcCompany
from .product_scoring import CompanyFacts


def is_dialable_phone(phone: str | None) -> bool:
    """Solo E.164 ("+593…") es marcable (mismo criterio que el filtro has_phone)."""
    return bool(phone) and phone.startswith("+")


def facts_from_company(c: EcCompany) -> CompanyFacts:
    return CompanyFacts(
        country=c.country or "EC",
        ciiu_code=c.ciiu_code,
        activity=c.activity,
        employees=c.employees,
        revenue=c.revenue,
        currency=c.currency,
        has_phone=is_dialable_phone(c.phone),
        has_email=False,  # el catálogo aún no trae correo corporativo
        website=c.website,
        legal_status=c.legal_status,
        tax_status=c.tax_status,
        last_balance_year=c.last_balance_year or c.fiscal_year,
        directory_updated_at=c.directory_updated_at,
    )
