"""Account scoring A+/A/B/C — the buyer-readiness model Seteinfo asked for.

Weights (total 100):
  * Perfil ICP / industria objetivo  → 40
  * Tamaño (nº de empleados)         → 20
  * Señales de compra                → 30   (PARCIAL: las señales reales —
        contrataciones, expansión, lanzamientos— son la Fase 4 / MVP3 y aún
        no existen; por ahora se estiman de la tecnología instalada + fit IA)
  * Tecnología instalada (Genesys/competencia) → 10

Pure domain logic (no I/O), so it is cheap to compute on read and easy to test.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..entities.target_company import TargetCompany

# Industrias objetivo del ICP (raíces; se buscan en industria + actividad,
# que viene del CIIU de SuperCías en español → cubrir su vocabulario real).
_PRIMARY_INDUSTRIES = (
    "banca", "banco", "financ", "cooperativ", "monetaria", "crédito",
    "seguro",
    "retail", "comercio", "al por menor", "tienda", "supermercado",
    "salud", "clínic", "clinic", "hospital", "médic", "medic", "farmac",
    "educa", "enseñanza", "universidad",
    "logist", "transporte", "almacen", "courier", "carga",
    "telecom",
)
# Núcleo CX: quien ya opera atención/contact center es comprador natural.
# "llamad" cubre "centros de llamadas"/"centro de llamada" (singular y plural).
_CX_CORE = (
    "call center", "llamad", "contact center", "bpo", "tercer",
    "atención al cliente", "customer", "cobranza",
)


@dataclass
class AccountScore:
    score: int
    band: str  # A+ | A | B | C
    breakdown: dict[str, int] = field(default_factory=dict)
    rationale: str = ""


@dataclass
class AccountScoringConfig:
    max_icp: int = 40
    max_size: int = 20
    max_signals: int = 30
    max_tech: int = 10
    # Bands by total score.
    a_plus_at: int = 85
    a_at: int = 70
    b_at: int = 50


class AccountScoringPolicy:
    def __init__(self, config: AccountScoringConfig | None = None) -> None:
        self._c = config or AccountScoringConfig()

    def compute(
        self,
        *,
        industry: str | None,
        employees: int | None,
        tech_category: str,
        activity: str | None = None,
        fit_score: int | None = None,
        signal_points: int | None = None,
    ) -> AccountScore:
        icp = self._icp_points(industry, activity)
        size = self._size_points(employees)
        signals = self._signal_points(tech_category, fit_score, signal_points)
        tech = self._tech_points(tech_category)

        score = max(0, min(100, icp + size + signals + tech))
        band = self._band(score)
        breakdown = {
            "perfil_icp": icp,
            "tamano": size,
            "senales": signals,
            "tecnologia": tech,
        }
        rationale = (
            f"ICP {icp}/{self._c.max_icp} · tamaño {size}/{self._c.max_size} · "
            f"señales {signals}/{self._c.max_signals} (parcial) · "
            f"tecnología {tech}/{self._c.max_tech} → {score}/100 ({band})"
        )
        return AccountScore(score=score, band=band, breakdown=breakdown, rationale=rationale)

    def for_company(self, company: "TargetCompany") -> AccountScore:
        """THE account score of a stored company — every screen (listing,
        ficha, priorities digest, research panel, band snapshots) reads it
        from here so the same account never shows two bands. Once real buy
        signals were detected (``signals_checked_at``) they replace the
        technographic proxy, even when they add up to 0."""
        return self.compute(
            industry=company.industry,
            employees=company.employee_count,
            tech_category=company.tech_category,
            fit_score=company.fit_score,
            signal_points=(
                company.signal_score if company.signals_checked_at else None
            ),
        )

    # --- components ---------------------------------------------------
    def _icp_points(self, industry: str | None, activity: str | None) -> int:
        blob = f"{industry or ''} {activity or ''}".lower()
        if any(s in blob for s in _PRIMARY_INDUSTRIES) or any(s in blob for s in _CX_CORE):
            return self._c.max_icp
        if blob.strip():
            return 12  # industry known but off-target
        return 16  # unknown industry — neutral-ish, don't over-penalize

    def _size_points(self, employees: int | None) -> int:
        if employees is None:
            return 8  # unknown
        if employees >= 1000:
            return self._c.max_size
        if employees >= 200:
            return 18
        if employees >= 50:  # the ICP threshold
            return 14
        return 6

    def _signal_points(
        self, tech_category: str, fit_score: int | None, explicit: int | None
    ) -> int:
        if explicit is not None:  # future: real buy signals (Fase 4)
            return max(0, min(self._c.max_signals, explicit))
        # Proxy until Fase 4 exists: a competitor CCaaS is itself a strong
        # technographic buy signal (active CX spend, displaceable).
        base = {"competitor": 18, "none": 9, "target": 7}.get(tech_category, 9)
        if fit_score is not None:
            base += round((max(0, min(100, fit_score)) - 50) / 50 * 8)
        return max(0, min(self._c.max_signals, base))

    def _tech_points(self, tech_category: str) -> int:
        return {"competitor": 10, "none": 6, "target": 3, "error": 5}.get(tech_category, 6)

    def _band(self, score: int) -> str:
        if score >= self._c.a_plus_at:
            return "A+"
        if score >= self._c.a_at:
            return "A"
        if score >= self._c.b_at:
            return "B"
        return "C"
