"""Parse SuperCías open-data CSVs into ``EcCompany`` entities (pure, no DB).

Official open data, NO captcha — the captcha portal must NOT be automated.
Files (base ``SUPERCIAS_BASE``), UTF-8, comma-separated, text padded with
trailing spaces; financial figures use ``.`` as decimal separator:

  * bi_compania.csv — expediente, ruc, nombre, tipo, pro_codigo, provincia
  * bi_ciiu.csv     — ciiu, descripcion (industry text by level)
  * bi_ranking.csv  — anio, expediente, ingresos_ventas, …, n_empleados,
                      ciiu_n1, ciiu_n6 (one row per company × year)

We keep, per ``expediente``, the latest fiscal year's figures (that row also
carries the populated CIIU codes). Everything here is best-effort: malformed
numbers degrade to ``None`` so a partial file still imports.
"""
from __future__ import annotations

import csv
import sys
from collections import namedtuple
from collections.abc import Iterator
from pathlib import Path

from ...domain.entities.ec_company import EcCompany

# CSV reader hits very long financial rows; lift the field-size cap.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

SUPERCIAS_BASE = "https://appscvsmovil.supercias.gob.ec/ranking/recursos"
FILES = {
    "compania": "bi_compania.csv",
    "ciiu": "bi_ciiu.csv",
    "ranking": "bi_ranking.csv",
}

Fin = namedtuple(
    "Fin",
    "anio revenue total_income assets equity net_profit employees ciiu_n1 ciiu_n6",
)


def _num(value: str | None) -> float | None:
    s = (value or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _int(value: str | None) -> int | None:
    n = _num(value)
    return int(n) if n is not None else None


def _cell(row: list[str], idx: dict[str, int], key: str) -> str:
    i = idx.get(key, -1)
    return row[i] if 0 <= i < len(row) else ""


def load_ciiu(path: str | Path) -> dict[str, str]:
    """{ciiu_code: descripcion} for every CIIU level."""
    out: dict[str, str] = {}
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader, None)  # header: ciiu, descripcion
        for row in reader:
            if len(row) < 2:
                continue
            code = row[0].strip()
            if code:
                out[code] = row[1].strip()
    return out


def load_financials(path: str | Path) -> dict[str, Fin]:
    """Latest-fiscal-year figures per ``expediente`` from bi_ranking.csv."""
    best: dict[str, Fin] = {}
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header is None:
            return best
        idx = {name.strip(): i for i, name in enumerate(header)}
        for row in reader:
            exp = _cell(row, idx, "expediente").strip()
            if not exp:
                continue
            year = _int(_cell(row, idx, "anio")) or 0
            current = best.get(exp)
            if current is not None and year <= current.anio:
                continue
            best[exp] = Fin(
                anio=year,
                revenue=_num(_cell(row, idx, "ingresos_ventas")),
                total_income=_num(_cell(row, idx, "ingresos_totales")),
                assets=_num(_cell(row, idx, "activos")),
                equity=_num(_cell(row, idx, "patrimonio")),
                net_profit=_num(_cell(row, idx, "utilidad_neta"))
                or _num(_cell(row, idx, "utilidad_ejercicio")),
                employees=_int(_cell(row, idx, "n_empleados")),
                ciiu_n1=_cell(row, idx, "ciiu_n1").strip(),
                ciiu_n6=_cell(row, idx, "ciiu_n6").strip(),
            )
    return best


def iter_companies(
    compania_path: str | Path,
    financials: dict[str, Fin],
    ciiu_desc: dict[str, str],
    *,
    limit: int | None = None,
) -> Iterator[EcCompany]:
    """Join bi_compania.csv with the financials + CIIU description. Dedupes by
    RUC (the column is uniquely indexed)."""
    seen: set[str] = set()
    yielded = 0
    with open(compania_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ruc = (row.get("ruc") or "").strip()
            name = (row.get("nombre") or "").strip()
            if not ruc or not name or ruc in seen:
                continue
            seen.add(ruc)
            exp = (row.get("expediente") or "").strip()
            fin = financials.get(exp)
            ciiu6 = (fin.ciiu_n6 if fin else "") or ""
            ciiu1 = (fin.ciiu_n1 if fin else "") or ""
            activity = ciiu_desc.get(ciiu6) or ciiu_desc.get(ciiu1)
            yield EcCompany(
                ruc=ruc,
                name=name,
                expediente=exp or None,
                company_type=(row.get("tipo") or "").strip() or None,
                province=(row.get("provincia") or "").strip() or None,
                province_code=(row.get("pro_codigo") or "").strip() or None,
                ciiu_code=ciiu6 or None,
                ciiu_section=ciiu1 or None,
                activity=activity,
                fiscal_year=(fin.anio or None) if fin else None,
                revenue=fin.revenue if fin else None,
                total_income=fin.total_income if fin else None,
                assets=fin.assets if fin else None,
                equity=fin.equity if fin else None,
                net_profit=fin.net_profit if fin else None,
                employees=fin.employees if fin else None,
            )
            yielded += 1
            if limit and yielded >= limit:
                return
