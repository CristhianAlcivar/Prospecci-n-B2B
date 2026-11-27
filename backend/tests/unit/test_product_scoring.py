"""Catálogo de productos (YAML validado) y motor de puntuación determinista."""
from __future__ import annotations

import copy
import os
from dataclasses import asdict, replace

import pytest
import yaml

from app.config.settings import get_settings
from app.domain.services.product_catalog import PRODUCT_KEYS
from app.domain.services.product_scoring import (
    CompanyFacts,
    resolve_sector,
    score_company,
    score_product,
)
from app.infrastructure.context.product_catalog import (
    ProductCatalogError,
    YamlProductCatalog,
    parse_product_catalog,
)

PATH = get_settings().products_config_path
YEAR = 2026


@pytest.fixture(scope="module")
def raw() -> dict:
    with open(PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture(scope="module")
def catalog():
    return YamlProductCatalog(PATH).get()


FULL = CompanyFacts(
    ciiu_code="K6419.01", activity="BANCOS", employees=500, revenue=20_000_000.0,
    has_phone=True, has_email=True, website="https://x.ec",
    legal_status="ACTIVA", tax_status="ACTIVO", last_balance_year=2025,
)


# --- catálogo ---------------------------------------------------------
def test_catalog_has_the_eight_contract_products(catalog):
    assert tuple(catalog.products) == PRODUCT_KEYS
    assert catalog.products["smartnoc"].prerequisites
    assert any("Genesys Cloud" in v for v in catalog.products["smartnoc"].needs_validation)
    assert "AIVO" not in yaml.safe_dump(catalog.model_dump()).upper()


def test_no_product_proposes_the_legal_representative(catalog):
    for p in catalog.products.values():
        for t in p.titles + [t for u in p.use_cases for t in u.titles]:
            assert "representante legal" not in t.lower()


def test_ai_agents_titles_by_sale_type(catalog):
    uc = {u.key: u for u in catalog.products["agentes_ia"].use_cases}
    assert "Jefe de cobranzas" in uc["cobranzas"].titles
    assert "Gerente comercial" in uc["ventas"].titles


def test_invalid_catalog_gives_clear_error(raw):
    bad = copy.deepcopy(raw)
    del bad["products"]["socialhub"]
    bad["scoring"]["priority_weights"]["affinity"] = -1
    with pytest.raises(ProductCatalogError) as e:
        parse_product_catalog(bad)
    assert "inválido" in str(e.value) and "priority_weights" in str(e.value)


def test_excluded_title_is_rejected(raw):
    bad = copy.deepcopy(raw)
    bad["products"]["cloud_code"]["titles"].append("Representante legal")
    with pytest.raises(ProductCatalogError):
        parse_product_catalog(bad)


def test_product_scoring_override_is_merged(raw):
    cfg = copy.deepcopy(raw)
    cfg["products"]["cx_video"]["scoring"] = {"tiers": {"alta": 90, "media": 50}}
    cat = parse_product_catalog(cfg)
    assert cat.scoring_for("cx_video").tiers.alta == 90
    assert cat.scoring_for("cx_video").priority_weights.affinity == 0.40
    assert cat.scoring_for("agentes_ia").tiers.alta == 65


def test_yaml_reload_by_mtime(tmp_path, raw):
    p = tmp_path / "products.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    os.utime(p, (1, 1_900_000_000))
    loader = YamlProductCatalog(str(p))
    assert loader.get().version == raw["version"]
    raw2 = copy.deepcopy(raw)
    raw2["version"] = "9999"
    p.write_text(yaml.safe_dump(raw2), encoding="utf-8")
    os.utime(p, (1, 2_000_000_000))
    assert loader.get().version == "9999"
    p.write_text("products: [", encoding="utf-8")  # roto: se conserva el anterior
    os.utime(p, (1, 2_100_000_000))
    assert loader.get().version == "9999"


def test_first_load_of_invalid_file_fails_loudly(tmp_path):
    p = tmp_path / "products.yaml"
    p.write_text("version: x\n", encoding="utf-8")
    with pytest.raises(ProductCatalogError):
        YamlProductCatalog(str(p)).get()


# --- sector -----------------------------------------------------------
def test_sector_by_ciiu_longest_prefix_and_keyword_fallback():
    assert resolve_sector("K6512.01", None).sector.key == "medicina_prepagada"
    assert resolve_sector("K6511", None).sector.key == "seguros"
    r = resolve_sector(None, "Servicios de call center para bancos")
    assert (r.sector.key, r.source) == ("call_center", "keyword")
    assert resolve_sector("Z9999", "banco").source == "none"  # con código no se infiere
    assert resolve_sector(None, None).sector is None


# --- motor ------------------------------------------------------------
def test_deterministic(catalog):
    a = score_company(FULL, catalog, reference_year=YEAR)
    b = score_company(FULL, catalog, reference_year=YEAR)
    assert a == b
    assert [asdict(s) for s in a] == [asdict(s) for s in b]
    assert [s.priority for s in a] == sorted((s.priority for s in a), reverse=True)


def test_unknown_is_not_zero(catalog):
    unknown = CompanyFacts(ciiu_code="K6419", employees=None, revenue=None)
    s = score_product(unknown, "genesys_cloud_cx", catalog, reference_year=YEAR)
    assert s.economic_capacity is None
    zero = replace(unknown, employees=5, revenue=0.0)
    z = score_product(zero, "genesys_cloud_cx", catalog, reference_year=YEAR)
    assert z.economic_capacity == 0
    assert "Ventas" in s.missing and "Empleados" in s.missing
    assert s.confidence == "baja"


def test_priority_renormalises_available_components(catalog):
    s = score_product(
        CompanyFacts(ciiu_code="K6419"), "genesys_cloud_cx", catalog, reference_year=YEAR
    )
    assert s.economic_capacity is None
    w = catalog.scoring.priority_weights
    expected = (w.affinity * s.affinity + w.contactability * s.contactability
                + w.data_quality * s.data_quality) / (w.affinity + w.contactability + w.data_quality)
    assert abs(s.priority - expected) <= 0.5
    f = score_product(FULL, "genesys_cloud_cx", catalog, reference_year=YEAR)
    full_expected = (w.affinity * f.affinity + w.economic_capacity * f.economic_capacity
                     + w.contactability * f.contactability + w.data_quality * f.data_quality)
    assert abs(f.priority - full_expected) <= 0.5


def test_non_usd_revenue_without_fx_is_unknown_not_converted(catalog):
    pen = CompanyFacts(ciiu_code="K6419", revenue=50_000_000.0, currency="PEN")
    s = score_product(pen, "genesys_cloud_cx", catalog, reference_year=YEAR)
    assert s.economic_capacity is None
    assert any("moneda sin tipo de cambio" in m for m in s.missing)
    with_fx = score_product(
        pen, "genesys_cloud_cx", catalog, reference_year=YEAR, fx_rates={"PEN": 0.27}
    )
    assert with_fx.economic_capacity is not None
    usd = score_product(
        replace(pen, revenue=13_500_000.0, currency="USD"), "genesys_cloud_cx", catalog,
        reference_year=YEAR,
    )
    assert usd.economic_capacity == with_fx.economic_capacity


def test_size_adjustment_only_when_size_known(catalog):
    base = CompanyFacts(ciiu_code="K6419")
    no_size = score_product(base, "genesys_cloud_cx", catalog, reference_year=YEAR)
    assert no_size.affinity == 90  # peso del sector sin ajuste
    assert all(f.label != "Tamaño frente al ICP" for f in no_size.factors)
    tiny = score_product(replace(base, employees=2), "genesys_cloud_cx", catalog, reference_year=YEAR)
    big = score_product(replace(base, employees=800), "genesys_cloud_cx", catalog, reference_year=YEAR)
    assert tiny.affinity < no_size.affinity < big.affinity <= 100


def test_unknown_sector_uses_default_affinity(catalog):
    s = score_product(CompanyFacts(ciiu_code="A0111"), "smartnoc", catalog, reference_year=YEAR)
    assert s.affinity == catalog.products["smartnoc"].default_affinity
    assert s.confidence == "baja"


def test_keyword_sector_lowers_confidence(catalog):
    by_code = score_product(FULL, "genesys_cloud_cx", catalog, reference_year=YEAR)
    by_kw = score_product(
        replace(FULL, ciiu_code=None, activity="Operación de call center"),
        "genesys_cloud_cx", catalog, reference_year=YEAR,
    )
    assert by_code.confidence == "alta"
    assert by_kw.confidence == "baja"
    assert "Sector por actividad" in by_kw.available


def test_freshness_of_last_balance_affects_quality(catalog):
    fresh = score_product(FULL, "agentes_ia", catalog, reference_year=YEAR)
    stale = score_product(replace(FULL, last_balance_year=2019), "agentes_ia", catalog, reference_year=YEAR)
    assert stale.data_quality < fresh.data_quality


def test_explanation_and_version(catalog):
    s = score_product(FULL, "smartnoc", catalog, reference_year=YEAR)
    assert s.model_version == catalog.scoring.model_version == "scoring-2026-11-27.1"
    assert s.disclaimer.startswith("Afinidad estimada")
    assert s.product_name == "SmartNOC"
    assert any("Genesys Cloud" in v for v in s.needs_validation)
    assert s.suggested_titles == catalog.products["smartnoc"].titles
    assert s.factors[0].label == "Sector" and "K6419" in s.factors[0].detail
    assert "Sector CIIU" in s.available and "Correo corporativo" not in s.missing
    assert s.tier in {"alta", "media", "baja"}
    assert 0 <= s.affinity <= 100 and 0 <= s.priority <= 100
