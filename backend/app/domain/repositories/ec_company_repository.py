from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..entities.ec_company import EcCompany

# genesys_score is orderable so the DB can rank by fit BEFORE the LIMIT cut;
# ordering by revenue first used to hide high-fit / mid-revenue companies.
# "priority" ordena por la puntuación precalculada del producto activo
# (tabla ec_company_scores), con nulos al final.
_ORDERABLE = {
    "revenue", "employees", "net_profit", "assets", "name", "genesys_score", "priority",
}

# Producto que se usa para ordenar/contar cuando el filtro no nombra ninguno.
DEFAULT_PRODUCT_KEY = "genesys_cloud_cx"
TIER_RANK = {"baja": 0, "media": 1, "alta": 2}


@dataclass
class EcCompanyFilter:
    q: str | None = None  # matches name / activity / ruc
    province: str | None = None
    ciiu: str | None = None  # CIIU code prefix (section letter or detailed)
    # Sector search: ANY of these CIIU prefixes (see domain/services/sectors).
    # Codes are exact where the activity text is registry prose the user's
    # words rarely match. ``sector`` is the catalogue key they came from —
    # informational (labels, coverage notes), it filters nothing by itself.
    ciiu_prefixes: tuple[str, ...] = ()
    sector: str | None = None
    activity: str | None = None  # industry text (matches the CIIU description)
    company_type: str | None = None
    min_revenue: float | None = None
    max_revenue: float | None = None
    min_employees: int | None = None
    max_employees: int | None = None
    has_financials: bool | None = None
    # SITUACIÓN LEGAL, exact match (case-insensitive): "ACTIVA" must not also
    # match dissolution states that merely contain the word. Use it when the
    # user names a CONCRETE situation ("busca las liquidadas").
    legal_status: str | None = None
    # Default posture for sector searches: drop only the KNOWN-dead rows
    # (disolución/liquidación/cancelación/inactiva) while KEEPING rows whose
    # situation is unknown (legal_status IS NULL — e.g. the ~112k catalogue
    # companies the directory join does not cover). This is deliberately NOT
    # the same as legal_status="ACTIVA": exact equality never matches NULL,
    # which used to erase every non-directory company from sector results.
    exclude_defunct: bool = False
    # True = a DIALABLE phone: only E.164 numbers ("+593…") qualify. The
    # directory also carries raw legacy 6-7 digit values without area code
    # ("452482", shared by 163 companies) that cannot be called — the "con
    # teléfono" promise must not include them.
    has_phone: bool | None = None
    city: str | None = None  # partial, case-insensitive (ILIKE-style)
    # --- multipaís y puntuación por producto (iteración 1) ---
    # Vacío = todos los países. Valores: "EC", "PE".
    countries: tuple[str, ...] = ()
    # Producto activo (clave de products.yaml): une la tabla de puntuaciones.
    product_key: str | None = None
    # "alta" | "media": nivel MÍNIMO del producto activo (o Genesys si no hay).
    min_tier: str | None = None
    # Current clients (see application/client_exclusion): RUCs dropped
    # exactly, names dropped when the LIKE pattern matches (already lowercase
    # and wildcarded — "%banco%pichincha%").
    exclude_rucs: tuple[str, ...] = ()
    exclude_name_patterns: tuple[str, ...] = ()
    order_by: str = "revenue"  # one of _ORDERABLE
    descending: bool = True
    limit: int = 50
    offset: int = 0

    @property
    def safe_order_by(self) -> str:
        return self.order_by if self.order_by in _ORDERABLE else "revenue"


# Banda "alto" de genesys_fit: se replica aquí para poder contar en SQL las
# empresas de alta afinidad sin traerlas todas a memoria.
HIGH_FIT_SCORE = 65


@dataclass(frozen=True)
class EcCompanyInsight:
    """Panorama agregado del conjunto que cumple un filtro — el conteo, la
    plata y la distribución de TODAS las coincidencias, no solo de la página
    de 20 filas que devuelve ``list``.

    Es lo que hace que el chat pueda *informar* ("de los 1.240 call centers,
    el 46% está en Guayas y 380 tienen teléfono") en vez de limitarse a
    mostrar una tabla.
    """

    total: int = 0
    with_phone: int = 0  # teléfono marcable (E.164)
    with_financials: int = 0
    high_fit: int = 0  # genesys_score >= HIGH_FIT_SCORE
    revenue_total: float | None = None
    employees_total: int | None = None
    with_employees: int = 0  # denominador para el promedio de empleados
    # (etiqueta, cuántas) ordenado de mayor a menor, top N.
    by_province: list[tuple[str, int]] = field(default_factory=list)
    by_activity: list[tuple[str, int]] = field(default_factory=list)
    # (país, cuántas), de mayor a menor.
    by_country: list[tuple[str, int]] = field(default_factory=list)
    # Empresas con tier "alta" para el producto activo (o Genesys), sobre TODO
    # el conjunto filtrado. 0 si aún no se han calculado las puntuaciones.
    high_affinity: int = 0


@dataclass(frozen=True)
class StoredProductScore:
    """Fila precalculada de ``ec_company_scores`` (solo los números; la
    explicación se calcula en vivo con el motor)."""

    product_key: str
    affinity: int
    economic_capacity: int | None
    contactability: int
    data_quality: int
    priority: int
    tier: str
    confidence: str
    model_version: str


class EcCompanyRepository(ABC):
    @abstractmethod
    def get_by_ruc(self, ruc: str, country: str | None = None) -> EcCompany | None: ...

    @abstractmethod
    def scores_for(
        self, keys: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[StoredProductScore]]:
        """Puntuaciones precalculadas por (country, ruc)."""
        ...

    @abstractmethod
    def list(self, flt: EcCompanyFilter) -> list[EcCompany]: ...

    @abstractmethod
    def count(self, flt: EcCompanyFilter) -> int: ...

    @abstractmethod
    def stats(self) -> dict: ...

    @abstractmethod
    def insight(self, flt: EcCompanyFilter, *, top: int = 6) -> EcCompanyInsight:
        """Agregados sobre TODO el conjunto filtrado (ignora limit/offset)."""
        ...

    @abstractmethod
    def clear(self) -> int:
        """Remove the whole catalogue (an ingest is a full refresh)."""
        ...

    @abstractmethod
    def add_many(self, companies: list[EcCompany]) -> int: ...
