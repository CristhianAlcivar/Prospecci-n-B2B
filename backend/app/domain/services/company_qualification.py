"""Company-level qualification policy.

Per the user's rule: a company is most sales-ready when it runs a
**competitor** CCaaS (Five9/NICE/Talkdesk/...) — a displacement opportunity
for Genesys. Greenfield (no CCaaS) is mid; a company already on Genesys
(``target``) is low priority (expansion, not a new sale).
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Title/seniority keywords that mark a decision-maker contact.
_DECISION_MAKER = (
    "chief", "ceo", "cto", "coo", "cmo", "cxo", "cio", "founder", "owner",
    "president", "vp", "vice president", "head", "director", "gerente",
    "manager", "lead", "responsable",
)


def is_decision_maker(title: str | None, seniority: str | None = None) -> bool:
    blob = f"{title or ''} {seniority or ''}".lower()
    return any(k in blob for k in _DECISION_MAKER)


@dataclass
class QualificationConfig:
    # Base points by detected technology category.
    competitor: int = 55  # displacement target — the prime case
    none: int = 30  # greenfield / unknown CCaaS
    target: int = 15  # already on Genesys — expansion, lower priority
    error: int = 10  # site unreachable — can't tell
    # Contact signals.
    per_contact: int = 4  # capped
    max_contact_points: int = 16
    per_decision_maker: int = 6  # capped
    max_decision_maker_points: int = 18
    # AI research fit (0-100 from the research agent) maps to ±max_fit_points
    # around a neutral 50 — research refines but never dominates the score.
    max_fit_points: int = 10
    # Thresholds.
    qualified_at: int = 60
    review_at: int = 35


@dataclass
class QualificationResult:
    score: int
    status: str  # qualified | review | disqualified
    breakdown: dict[str, int] = field(default_factory=dict)
    rationale: str = ""


class CompanyQualificationPolicy:
    def __init__(self, config: QualificationConfig | None = None) -> None:
        self._c = config or QualificationConfig()

    def compute(
        self,
        *,
        tech_category: str,
        contact_count: int,
        decision_maker_count: int,
        fit_score: int | None = None,
    ) -> QualificationResult:
        c = self._c
        tech_points = {
            "competitor": c.competitor,
            "none": c.none,
            "target": c.target,
            "error": c.error,
        }.get(tech_category, c.none)

        contact_points = min(contact_count * c.per_contact, c.max_contact_points)
        dm_points = min(decision_maker_count * c.per_decision_maker, c.max_decision_maker_points)
        fit_points = 0
        if fit_score is not None:
            fit_points = round((max(0, min(100, fit_score)) - 50) / 50 * c.max_fit_points)

        score = max(0, min(100, tech_points + contact_points + dm_points + fit_points))
        if score >= c.qualified_at:
            status = "qualified"
        elif score >= c.review_at:
            status = "review"
        else:
            status = "disqualified"

        breakdown = {
            "tecnologia": tech_points,
            "contactos": contact_points,
            "decisores": dm_points,
        }
        if fit_score is not None:
            breakdown["fit_ia"] = fit_points
        label = {
            "competitor": "usa competencia (desplazar)",
            "none": "sin CCaaS detectado",
            "target": "ya usa Genesys (expansión)",
            "error": "sitio no accesible",
        }.get(tech_category, "tecnología desconocida")
        fit_part = f" · fit IA: {fit_points:+d}" if fit_score is not None else ""
        rationale = (
            f"{label}: +{tech_points} · contactos: +{contact_points} · "
            f"decisores: +{dm_points}{fit_part} → {score}/100 ({status})"
        )
        return QualificationResult(score=score, status=status, breakdown=breakdown, rationale=rationale)
