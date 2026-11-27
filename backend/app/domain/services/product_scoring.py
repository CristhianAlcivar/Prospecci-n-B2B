"""Motor de puntuación por producto: determinista, puro y sin IO.

Mismas entradas (hechos de la empresa + catálogo + año de referencia) dan la
misma salida. No lee reloj, red ni base de datos: el año de referencia se
recibe como argumento.

Componentes (todos 0-100):
  - afinidad: peso del sector para el producto, ajustado por el encaje de
    tamaño con el ICP SOLO cuando el tamaño es conocido.
  - capacidad económica: ventas en USD y empleados; ``None`` si ambos son
    desconocidos (desconocido != 0).
  - contactabilidad: teléfono marcable, correo y web.
  - calidad de datos: completitud y antigüedad del último balance.
La prioridad es la suma ponderada de los componentes DISPONIBLES con los
pesos renormalizados. Es una afinidad estimada, no probabilidad de cierre.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from .product_catalog import ProductCatalog, ProductSpec, ScoringConfig
from .sectors import SECTORS, Sector, match_sector


@dataclass(frozen=True)
class CompanyFacts:
    """Hechos neutrales de una empresa (sin depender de la entidad ni la BD)."""

    country: str = "EC"
    ciiu_code: str | None = None
    activity: str | None = None
    employees: int | None = None
    revenue: float | None = None
    currency: str | None = "USD"
    has_phone: bool = False  # teléfono marcable (E.164)
    has_email: bool = False
    website: str | None = None
    legal_status: str | None = None
    tax_status: str | None = None
    last_balance_year: int | None = None
    directory_updated_at: datetime | None = None


@dataclass(frozen=True)
class ScoreFactor:
    label: str
    detail: str
    points: int


@dataclass(frozen=True)
class ProductScore:
    product_key: str
    product_name: str
    affinity: int
    economic_capacity: int | None
    contactability: int
    data_quality: int
    priority: int
    tier: str  # alta | media | baja
    confidence: str  # alta | media | baja
    factors: list[ScoreFactor] = field(default_factory=list)
    available: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    needs_validation: list[str] = field(default_factory=list)
    suggested_titles: list[str] = field(default_factory=list)
    model_version: str = ""
    disclaimer: str = ""


@dataclass(frozen=True)
class SectorResolution:
    sector: Sector | None
    source: str  # "ciiu" | "keyword" | "none"
    code: str | None


def normalize_ciiu(code: str | None) -> str | None:
    if not code:
        return None
    norm = "".join(str(code).upper().split()).replace(".", "")
    return norm or None


def resolve_sector(ciiu_code: str | None, activity: str | None) -> SectorResolution:
    """Sector por prefijo CIIU (el más largo gana); si no hay código, por
    palabras clave de la actividad."""
    code = normalize_ciiu(ciiu_code)
    if code:
        best: tuple[int, Sector] | None = None
        for sector in SECTORS:
            for prefix in sector.ciiu:
                p = normalize_ciiu(prefix) or ""
                if p and code.startswith(p) and (best is None or len(p) > best[0]):
                    best = (len(p), sector)
        return SectorResolution(best[1] if best else None, "ciiu" if best else "none", code)
    sector = match_sector(activity)
    return SectorResolution(sector, "keyword" if sector else "none", None)


def _round(x: float) -> int:
    return int(math.floor(x + 0.5))


def _clamp(x: float) -> float:
    return max(0.0, min(100.0, x))


def _log_scale(value: float, floor: float, ceiling: float) -> float:
    if value <= floor:
        return 0.0
    return _clamp(100.0 * math.log10(value / floor) / math.log10(ceiling / floor))


def revenue_in_usd(facts: CompanyFacts, fx: Mapping[str, float] | None = None) -> float | None:
    """Ventas en USD o ``None`` (desconocidas). Moneda ausente se asume USD
    (el catálogo de Ecuador está dolarizado); otra moneda exige tipo de cambio."""
    if facts.revenue is None:
        return None
    cur = (facts.currency or "USD").upper()
    if cur == "USD":
        return float(facts.revenue)
    rate = (fx or {}).get(cur)
    if rate is None or rate <= 0:
        return None
    return float(facts.revenue) * rate


def _known_employees(facts: CompanyFacts) -> int | None:
    # 0 en el registro significa "no reportó", no "sin empleados".
    return facts.employees if facts.employees and facts.employees > 0 else None


def _sector_weight(spec: ProductSpec, res: SectorResolution) -> tuple[int, bool]:
    """(peso, ¿el producto lo tiene como objetivo?). Gana la coincidencia más
    específica (prefijo más largo); a igual largo, el mayor peso."""
    best: tuple[int, int] | None = None  # (largo del prefijo, peso)
    for t in spec.target_industries:
        if t.ciiu and res.code and res.code.startswith(t.ciiu):
            cand = (len(t.ciiu), t.weight)
        elif t.sector and res.sector is not None and t.sector == res.sector.key:
            length = 0
            if res.code:
                length = max(
                    (len(normalize_ciiu(p) or "") for p in res.sector.ciiu
                     if res.code.startswith(normalize_ciiu(p) or "\0")),
                    default=0,
                )
            cand = (length, t.weight)
        else:
            continue
        if best is None or cand > best:
            best = cand
    if best is None:
        return spec.default_affinity, False
    return best[1], True


def _size_adjustment(
    spec: ProductSpec, cfg: ScoringConfig, employees: int | None, revenue_usd: float | None
) -> tuple[float, str] | None:
    """Ajuste de afinidad por tamaño frente al ICP o ``None`` si no hay
    tamaño conocido con el que comparar."""
    parts: list[float] = []
    notes: list[str] = []
    rules = cfg.size_fit

    def one(value: float, minimum: float, label: str, fmt: str) -> None:
        r = value / minimum
        if r >= 1:
            adj = rules.max_bonus * (0.5 + 0.5 * min(1.0, math.log10(r)))
        else:
            adj = -rules.max_penalty * (1.0 - r)
        parts.append(adj)
        notes.append(f"{label} {fmt.format(value)} vs. mínimo {fmt.format(minimum)}")

    if employees is not None and spec.icp.min_employees:
        one(employees, spec.icp.min_employees, "empleados", "{:,.0f}")
    if revenue_usd is not None and spec.icp.min_revenue_usd:
        one(revenue_usd, spec.icp.min_revenue_usd, "ventas USD", "{:,.0f}")
    if not parts:
        return None
    return sum(parts) / len(parts), "; ".join(notes)


def _economic(
    cfg: ScoringConfig, employees: int | None, revenue_usd: float | None
) -> tuple[int | None, str]:
    e = cfg.economic
    rev = (
        _log_scale(revenue_usd, e.revenue_floor_usd, e.revenue_ceiling_usd)
        if revenue_usd is not None
        else None
    )
    emp = (
        _log_scale(employees, e.employees_floor, e.employees_ceiling)
        if employees is not None
        else None
    )
    if rev is None and emp is None:
        return None, "Sin ventas en USD ni empleados conocidos"
    if rev is not None and emp is not None:
        value = e.revenue_share * rev + (1 - e.revenue_share) * emp
        detail = f"Ventas USD {revenue_usd:,.0f} y {employees} empleados"
    elif rev is not None:
        value, detail = rev, f"Ventas USD {revenue_usd:,.0f} (empleados desconocidos)"
    else:
        value, detail = emp, f"{employees} empleados (ventas desconocidas)"
    return _round(_clamp(value)), detail


def _contactability(cfg: ScoringConfig, facts: CompanyFacts) -> int:
    c = cfg.contactability
    total = (c.phone if facts.has_phone else 0) + (c.email if facts.has_email else 0)
    total += c.website if (facts.website or "").strip() else 0
    return _round(_clamp(total))


def _data_quality(cfg: ScoringConfig, facts: CompanyFacts, reference_year: int) -> int:
    fields = (
        bool(normalize_ciiu(facts.ciiu_code)),
        bool((facts.activity or "").strip()),
        _known_employees(facts) is not None,
        facts.revenue is not None,
        facts.has_phone,
        bool((facts.website or "").strip()),
        facts.has_email,
        bool((facts.legal_status or "").strip()),
        bool((facts.tax_status or "").strip()),
        facts.last_balance_year is not None,
    )
    completeness = 100.0 * sum(fields) / len(fields)
    if facts.last_balance_year is None:
        freshness = 0.0
    else:
        age = max(0, reference_year - facts.last_balance_year)
        table = cfg.data_quality.freshness_by_age
        freshness = float(table[min(age, len(table) - 1)])
    share = cfg.data_quality.completeness_share
    return _round(_clamp(share * completeness + (1 - share) * freshness))


def score_product(
    facts: CompanyFacts,
    product_key: str,
    catalog: ProductCatalog,
    *,
    reference_year: int,
    fx_rates: Mapping[str, float] | None = None,
) -> ProductScore:
    spec = catalog.products[product_key]
    cfg = catalog.scoring_for(product_key)
    fx = fx_rates if fx_rates is not None else cfg.fx_to_usd

    employees = _known_employees(facts)
    revenue_usd = revenue_in_usd(facts, fx)
    res = resolve_sector(facts.ciiu_code, facts.activity)

    # --- afinidad ---
    weight, targeted = _sector_weight(spec, res)
    adj = _size_adjustment(spec, cfg, employees, revenue_usd)
    affinity = _round(_clamp(weight + (adj[0] if adj else 0.0)))

    if res.sector is None:
        sector_detail = (
            f"Sector no identificado (CIIU {res.code})" if res.code else "Sector no identificado"
        )
    else:
        how = f"CIIU {res.code}" if res.source == "ciiu" else "por palabras de la actividad"
        suffix = "" if targeted else ", fuera del objetivo del producto"
        sector_detail = f"{res.sector.label} ({how}{suffix})"

    economic, economic_detail = _economic(cfg, employees, revenue_usd)
    contact = _contactability(cfg, facts)
    quality = _data_quality(cfg, facts, reference_year)

    # --- prioridad: componentes disponibles con pesos renormalizados ---
    w = cfg.priority_weights
    parts = [(w.affinity, affinity), (w.contactability, contact), (w.data_quality, quality)]
    if economic is not None:
        parts.append((w.economic_capacity, economic))
    total_w = sum(pw for pw, _ in parts)
    priority = _round(_clamp(sum(pw * v for pw, v in parts) / total_w)) if total_w > 0 else 0
    tier = "alta" if priority >= cfg.tiers.alta else "media" if priority >= cfg.tiers.media else "baja"

    # --- confianza ---
    cr = cfg.confidence
    if economic is None or res.source != "ciiu":
        confidence = "baja"
    elif quality >= cr.high_min_data_quality and contact >= cr.high_min_contactability:
        confidence = "alta"
    else:
        confidence = "media"

    # --- explicación ---
    factors = [ScoreFactor("Sector", sector_detail, weight)]
    if adj:
        factors.append(ScoreFactor("Tamaño frente al ICP", adj[1], _round(adj[0])))
    if economic is not None:
        factors.append(ScoreFactor("Capacidad económica", economic_detail, economic))
    factors.append(ScoreFactor("Contactabilidad", _contact_detail(facts), contact))
    factors.append(ScoreFactor("Calidad de datos", _quality_detail(facts, reference_year), quality))

    available: list[str] = []
    missing: list[str] = []
    if res.source == "ciiu":
        available.append("Sector CIIU")
    elif res.source == "keyword":
        available.append("Sector por actividad")
    else:
        missing.append("Código CIIU" if not res.code else "Sector identificable")
    (available if employees is not None else missing).append("Empleados")
    if revenue_usd is not None:
        year = f" {facts.last_balance_year}" if facts.last_balance_year else ""
        available.append(f"Ventas{year}")
    elif facts.revenue is not None:
        missing.append("Ventas en USD (moneda sin tipo de cambio)")
    else:
        missing.append("Ventas")
    (available if facts.has_phone else missing).append("Teléfono marcable")
    (available if facts.has_email else missing).append("Correo corporativo")
    (available if (facts.website or "").strip() else missing).append("Sitio web")
    (available if facts.last_balance_year is not None else missing).append("Último balance")

    return ProductScore(
        product_key=product_key,
        product_name=spec.name,
        affinity=affinity,
        economic_capacity=economic,
        contactability=contact,
        data_quality=quality,
        priority=priority,
        tier=tier,
        confidence=confidence,
        factors=factors,
        available=available,
        missing=missing,
        needs_validation=list(spec.needs_validation),
        suggested_titles=list(spec.titles),
        model_version=cfg.model_version,
        disclaimer=catalog.disclaimer,
    )


def score_company(
    facts: CompanyFacts,
    catalog: ProductCatalog,
    *,
    reference_year: int,
    product_keys: list[str] | None = None,
    fx_rates: Mapping[str, float] | None = None,
) -> list[ProductScore]:
    """Puntuación de la empresa para cada producto, de mayor a menor
    prioridad (desempate estable por clave de producto)."""
    keys = product_keys if product_keys is not None else list(catalog.products)
    scores = [
        score_product(facts, k, catalog, reference_year=reference_year, fx_rates=fx_rates)
        for k in keys
    ]
    return sorted(scores, key=lambda s: (-s.priority, s.product_key))


def _contact_detail(facts: CompanyFacts) -> str:
    bits = [
        "teléfono marcable" if facts.has_phone else "sin teléfono marcable",
        "correo" if facts.has_email else "sin correo",
        "web" if (facts.website or "").strip() else "sin web",
    ]
    return ", ".join(bits)


def _quality_detail(facts: CompanyFacts, reference_year: int) -> str:
    if facts.last_balance_year is None:
        return "Último balance desconocido"
    return f"Último balance {facts.last_balance_year} (referencia {reference_year})"
