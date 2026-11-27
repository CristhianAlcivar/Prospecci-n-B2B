"""Modelo (pydantic) del catálogo de productos y de la configuración de
puntuación. Es solo datos validados: la carga desde YAML (IO) vive en
``infrastructure/context/product_catalog.py`` y el cálculo en
``product_scoring.py``.
"""
from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from .sectors import SECTORS

PRODUCT_KEYS = (
    "genesys_cloud_cx",
    "agentes_ia",
    "socialhub",
    "smartnoc",
    "cx_video",
    "cloud_code",
    "consultoria_cx",
    "contact_center_bpo",
)

_SECTOR_KEYS = {s.key for s in SECTORS}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PriorityWeights(_Strict):
    affinity: float = Field(ge=0)
    economic_capacity: float = Field(ge=0)
    contactability: float = Field(ge=0)
    data_quality: float = Field(ge=0)

    @model_validator(mode="after")
    def _some_weight(self) -> "PriorityWeights":
        if self.affinity + self.economic_capacity + self.contactability + self.data_quality <= 0:
            raise ValueError("priority_weights: al menos un peso debe ser mayor que 0")
        return self


class TierThresholds(_Strict):
    alta: int = Field(ge=0, le=100)
    media: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _ordered(self) -> "TierThresholds":
        if self.media > self.alta:
            raise ValueError("tiers: 'media' no puede superar a 'alta'")
        return self


class ConfidenceRules(_Strict):
    high_min_data_quality: int = Field(ge=0, le=100)
    high_min_contactability: int = Field(ge=0, le=100)


class SizeFitRules(_Strict):
    max_bonus: float = Field(ge=0, le=50)
    max_penalty: float = Field(ge=0, le=50)


class EconomicRules(_Strict):
    revenue_floor_usd: float = Field(gt=0)
    revenue_ceiling_usd: float = Field(gt=0)
    employees_floor: float = Field(gt=0)
    employees_ceiling: float = Field(gt=0)
    revenue_share: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> "EconomicRules":
        if self.revenue_ceiling_usd <= self.revenue_floor_usd:
            raise ValueError("economic: revenue_ceiling_usd debe ser mayor que revenue_floor_usd")
        if self.employees_ceiling <= self.employees_floor:
            raise ValueError("economic: employees_ceiling debe ser mayor que employees_floor")
        return self


class ContactabilityRules(_Strict):
    phone: int = Field(ge=0, le=100)
    email: int = Field(ge=0, le=100)
    website: int = Field(ge=0, le=100)


class DataQualityRules(_Strict):
    completeness_share: float = Field(ge=0, le=1)
    freshness_by_age: list[int] = Field(min_length=1)


class ScoringConfig(_Strict):
    model_version: str = Field(min_length=1)
    priority_weights: PriorityWeights
    tiers: TierThresholds
    confidence: ConfidenceRules
    size_fit: SizeFitRules
    economic: EconomicRules
    contactability: ContactabilityRules
    data_quality: DataQualityRules
    fx_to_usd: dict[str, float] = Field(default_factory=dict)


class UseCase(_Strict):
    key: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    titles: list[str] = Field(default_factory=list)
    # Frases (sin acentos, en minúsculas) con que alguien pide este caso de uso
    # en el chat ("automatizar cobranzas"); solo sirven para detectarlo.
    synonyms: list[str] = Field(default_factory=list)


class TargetIndustry(_Strict):
    sector: str | None = None
    ciiu: str | None = None
    weight: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _one_key(self) -> "TargetIndustry":
        if bool(self.sector) == bool(self.ciiu):
            raise ValueError("target_industries: indique exactamente uno de 'sector' o 'ciiu'")
        if self.sector and self.sector not in _SECTOR_KEYS:
            raise ValueError(f"target_industries: sector desconocido '{self.sector}'")
        if self.ciiu:
            self.ciiu = self.ciiu.strip().upper().replace(".", "")
        return self


class Icp(_Strict):
    min_employees: int | None = Field(default=None, ge=0)
    min_revenue_usd: float | None = Field(default=None, ge=0)
    traits: list[str] = Field(default_factory=list)


class ProductSpec(_Strict):
    key: str = ""  # lo completa el catálogo con la clave del mapa
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    # Palabras con que se nombra el producto en el chat (detección sin LLM).
    synonyms: list[str] = Field(default_factory=list)
    use_cases: list[UseCase] = Field(default_factory=list)
    target_industries: list[TargetIndustry] = Field(default_factory=list)
    default_affinity: int = Field(ge=0, le=100)
    icp: Icp = Field(default_factory=Icp)
    relevant_traits: list[str] = Field(default_factory=list)
    departments: list[str] = Field(default_factory=list)
    titles: list[str] = Field(default_factory=list)
    affinity_criteria: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    needs_validation: list[str] = Field(default_factory=list)
    # Sobrescritura parcial del bloque global `scoring` (fusión clave a clave).
    scoring: dict[str, Any] | None = None


class ProductCatalog(_Strict):
    version: str = Field(min_length=1)
    disclaimer: str = Field(min_length=1)
    excluded_titles: list[str] = Field(default_factory=list)
    scoring: ScoringConfig
    products: dict[str, ProductSpec]
    _scoring_cache: dict[str, ScoringConfig] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> "ProductCatalog":
        missing = [k for k in PRODUCT_KEYS if k not in self.products]
        extra = [k for k in self.products if k not in PRODUCT_KEYS]
        if missing or extra:
            raise ValueError(
                f"products: faltan {missing or '-'} / sobran {extra or '-'} respecto de las claves del contrato"
            )
        banned = [t.lower() for t in self.excluded_titles]
        for key, p in self.products.items():
            p.key = key
            all_titles = list(p.titles) + [t for u in p.use_cases for t in u.titles]
            for title in all_titles:
                if any(b in title.lower() for b in banned):
                    raise ValueError(f"products.{key}: el cargo '{title}' está excluido como comprador")
            # La sobrescritura de scoring debe producir una configuración válida.
            try:
                self.scoring_for(key)
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"products.{key}.scoring inválido: {exc}") from exc
        return self

    def scoring_for(self, product_key: str) -> ScoringConfig:
        """Configuración efectiva: la global con la sobrescritura del producto."""
        cached = self._scoring_cache.get(product_key)
        if cached is not None:
            return cached
        override = self.products[product_key].scoring
        if not override:
            cfg = self.scoring
        else:
            cfg = ScoringConfig.model_validate(_deep_merge(self.scoring.model_dump(), override))
        self._scoring_cache[product_key] = cfg
        return cfg

    def product(self, key: str) -> ProductSpec | None:
        return self.products.get(key)


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out
