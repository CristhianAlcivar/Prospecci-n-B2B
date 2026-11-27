from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class EcCompany:
    """A company from Ecuador's official registry (SuperCías open data).

    This is a *reference catalogue* row (the whole universe of Ecuadorian
    companies), distinct from ``TargetCompany`` (the ones actively being
    prospected). Financials are the latest fiscal year filed with SuperCías;
    ``None`` means the company filed nothing for that figure.
    """

    ruc: str
    name: str
    expediente: str | None = None
    company_type: str | None = None  # tipo (ANÓNIMA, RESPONSABILIDAD LIMITADA…)
    province: str | None = None
    province_code: str | None = None
    ciiu_code: str | None = None  # detailed CIIU (ciiu_n6)
    ciiu_section: str | None = None  # CIIU section letter (ciiu_n1)
    activity: str | None = None  # human-readable CIIU description (industry)
    fiscal_year: int | None = None
    revenue: float | None = None  # ingresos_ventas
    total_income: float | None = None  # ingresos_totales
    assets: float | None = None  # activos
    equity: float | None = None  # patrimonio
    net_profit: float | None = None  # utilidad_neta / utilidad_ejercicio
    employees: int | None = None  # n_empleados
    # --- SuperCías directory fields (all optional: rows ingested before the
    # directory join, or rows the directory misses, simply keep None) -----
    phone: str | None = None  # E.164 when normalisable ("+5932…")
    legal_status: str | None = None  # SITUACIÓN LEGAL (ACTIVA, DISOLUC.…)
    legal_rep_name: str | None = None  # REPRESENTANTE
    legal_rep_title: str | None = None  # CARGO
    # True when REPRESENTANTE is itself a company (S.A./CIA/LTDA…), so it
    # must never be treated as a person to contact. None = not analysed.
    legal_rep_is_company: bool | None = None
    city: str | None = None
    canton: str | None = None
    address: str | None = None  # CALLE + NÚMERO + INTERSECCIÓN + BARRIO
    subscribed_capital: float | None = None  # CAPITAL SUSCRITO
    incorporation_date: date | None = None  # FECHA_CONSTITUCION
    last_balance_year: int | None = None  # ÚLTIMO BALANCE
    directory_updated_at: datetime | None = None  # file's FECHA DE ACTUALIZACION
    # Precomputed Genesys-fit (0-100); None = pending, serializer recomputes.
    genesys_score: int | None = None
    # --- multipaís (aditivo): país + moneda original de los importes ---
    country: str = "EC"
    currency: str | None = "USD"
    tax_status: str | None = None  # situación TRIBUTARIA (SRI/SUNAT)
    website: str | None = None
    data_sources: dict | None = None
    id: str = field(default_factory=new_id)
    updated_at: datetime = field(default_factory=utcnow)

    @property
    def has_financials(self) -> bool:
        return self.revenue is not None or self.employees is not None
