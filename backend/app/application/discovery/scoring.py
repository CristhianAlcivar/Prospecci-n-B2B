"""Puntuación por producto de las filas que muestra el chat y el listado.

Usa lo precalculado (``ec_company_scores``) cuando es de la versión vigente del
modelo y calcula en vivo lo que aún no se puntuó. Es el mismo criterio para el
listado, el chat y el payload guardado del hilo."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ...domain.clock import utcnow
from ...domain.entities.ec_company import EcCompany
from ...domain.services.company_facts import facts_from_company
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_scoring import ProductScore, score_company, score_product


def brief_dict(product_key: str, name: str, affinity: int, priority: int, tier: str, confidence: str) -> dict:
    return {
        "product_key": product_key, "product_name": name, "affinity": affinity,
        "priority": priority, "tier": tier, "confidence": confidence,
    }


def score_brief(sc: ProductScore) -> dict:
    return brief_dict(sc.product_key, sc.product_name, sc.affinity, sc.priority, sc.tier, sc.confidence)


def score_to_dict(sc: ProductScore) -> dict:
    """``ProductScore`` completo con la forma del contrato (``ProductScoreOut``)."""
    out = score_brief(sc)
    out.update(
        economic_capacity=sc.economic_capacity,
        contactability=sc.contactability,
        data_quality=sc.data_quality,
        factors=[{"label": f.label, "detail": f.detail, "points": f.points} for f in sc.factors],
        available=list(sc.available),
        missing=list(sc.missing),
        needs_validation=list(sc.needs_validation),
        suggested_titles=list(sc.suggested_titles),
        model_version=sc.model_version,
        disclaimer=sc.disclaimer,
    )
    return out


@dataclass(frozen=True)
class RowScore:
    best: dict | None  # el producto de mayor prioridad de la empresa
    active: dict | None  # el producto activo (solo si hay uno)


class CompanyScorer:
    def __init__(self, repo, catalog: Callable[[], ProductCatalog]) -> None:
        self._repo = repo
        self._catalog = catalog

    def catalog(self) -> ProductCatalog:
        return self._catalog()

    def live(self, company: EcCompany, product_key: str | None = None) -> list[ProductScore]:
        cat = self._catalog()
        keys = [product_key] if product_key else None
        return score_company(
            facts_from_company(company), cat, reference_year=utcnow().year, product_keys=keys
        )

    def explain(self, company: EcCompany, product_key: str) -> ProductScore:
        return score_product(
            facts_from_company(company), product_key, self._catalog(), reference_year=utcnow().year
        )

    def rows(self, companies: Sequence[EcCompany], active: str | None) -> list[RowScore]:
        cat = self._catalog()
        stored = self._repo.scores_for([(c.country, c.ruc) for c in companies]) if companies else {}
        out: list[RowScore] = []
        for c in companies:
            briefs = self._briefs(c, stored.get((c.country, c.ruc)), cat)
            best = briefs[0] if briefs else None
            act = next((b for b in briefs if b["product_key"] == active), None) if active else None
            out.append(RowScore(best, act))
        return out

    def _briefs(self, c: EcCompany, stored, cat: ProductCatalog) -> list[dict]:
        if stored and len(stored) == len(cat.products) and all(
            s.model_version == cat.scoring_for(s.product_key).model_version for s in stored
        ):
            briefs = [
                brief_dict(s.product_key, cat.products[s.product_key].name, s.affinity,
                           s.priority, s.tier, s.confidence)
                for s in stored if s.product_key in cat.products
            ]
            briefs.sort(key=lambda b: (-b["priority"], b["product_key"]))
            if briefs:
                return briefs
        return [score_brief(sc) for sc in self.live(c)]
