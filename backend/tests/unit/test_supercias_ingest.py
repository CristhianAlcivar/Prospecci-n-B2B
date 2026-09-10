"""Unit tests for the SuperCías open-data CSV parser (pure, no network/DB)."""
from __future__ import annotations

from pathlib import Path

from app.infrastructure.external.supercias_ingest import (
    iter_companies,
    load_ciiu,
    load_financials,
)

# Mirrors the real files: latin-1, trailing-space padding, '.' decimals,
# bi_ranking has one row per company×year (older years have empty CIIU).
_CIIU = "ciiu,descripcion\n" "J            ,INFORMACIÓN Y COMUNICACIÓN.\n" 'J6201          ,"PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA."\n'

_RANKING = (
    "anio,expediente,posicion_general,cia_imvalores,id_estado_financiero,"
    "ingresos_ventas,activos,patrimonio,utilidad_an_imp,impuesto_renta,"
    "n_empleados,ingresos_totales,utilidad_ejercicio,utilidad_neta,cod_segmento,"
    "ciiu_n1,ciiu_n6\n"
    # 2019 row for exp 100 — older, must be overridden by 2023
    "2019,100,1,0,16,500000.00,100.00,50.00,0,0,10.00,,,,,,\n"
    # 2023 row for exp 100 — latest: revenue 1.2M, 45 employees, CIIU J6201
    "2023,100,1,0,16,1200000.50,900000.00,400000.00,0,0,45.00,1250000.00,,210000.75,,J,J6201\n"
    # exp 200 — different company, 2022
    "2022,200,1,0,16,0.00,5000.00,-100.00,0,0,0.00,,,,,J,J6201\n"
)

_COMPANIA = (
    "expediente,ruc,nombre,tipo,pro_codigo,provincia\n"
    "100,1790012345001,SOFTWARE ANDINO SA,ANÓNIMA          ,17,PICHINCHA        \n"
    "200,0990098765001,DATOS DEL LITORAL CIA LTDA,RESPONSABILIDAD LIMITADA,9,GUAYAS           \n"
    # exp 999 has no financials row -> nulls, but still imported
    "999,1390011111001,SIN BALANCES SA,ANÓNIMA          ,13,MANABI           \n"
)


def _write(tmp: Path, name: str, content: str) -> Path:
    p = tmp / name
    p.write_text(content, encoding="utf-8")
    return p


def test_load_ciiu_strips_padding(tmp_path: Path):
    ciiu = load_ciiu(_write(tmp_path, "bi_ciiu.csv", _CIIU))
    assert ciiu["J6201"] == "PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA."
    assert ciiu["J"] == "INFORMACIÓN Y COMUNICACIÓN."


def test_load_financials_keeps_latest_year(tmp_path: Path):
    fin = load_financials(_write(tmp_path, "bi_ranking.csv", _RANKING))
    assert set(fin) == {"100", "200"}
    latest = fin["100"]
    assert latest.anio == 2023  # 2019 row discarded
    assert latest.revenue == 1200000.50
    assert latest.employees == 45
    assert latest.net_profit == 210000.75
    assert latest.ciiu_n6 == "J6201"


def test_iter_companies_joins_and_imports_all(tmp_path: Path):
    ciiu = load_ciiu(_write(tmp_path, "bi_ciiu.csv", _CIIU))
    fin = load_financials(_write(tmp_path, "bi_ranking.csv", _RANKING))
    companies = list(
        iter_companies(_write(tmp_path, "bi_compania.csv", _COMPANIA), fin, ciiu)
    )

    assert len(companies) == 3
    by_ruc = {c.ruc: c for c in companies}

    andino = by_ruc["1790012345001"]
    assert andino.name == "SOFTWARE ANDINO SA"
    assert andino.company_type == "ANÓNIMA"  # padding stripped
    assert andino.province == "PICHINCHA"
    assert andino.revenue == 1200000.50
    assert andino.employees == 45
    assert andino.fiscal_year == 2023
    assert andino.activity == "PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA."  # CIIU joined
    assert andino.has_financials is True

    # Company with no ranking row still imports, with empty financials.
    sin = by_ruc["1390011111001"]
    assert sin.revenue is None and sin.employees is None
    assert sin.has_financials is False


def test_iter_companies_respects_limit(tmp_path: Path):
    ciiu = load_ciiu(_write(tmp_path, "bi_ciiu.csv", _CIIU))
    fin = load_financials(_write(tmp_path, "bi_ranking.csv", _RANKING))
    companies = list(
        iter_companies(
            _write(tmp_path, "bi_compania.csv", _COMPANIA), fin, ciiu, limit=2
        )
    )
    assert len(companies) == 2
