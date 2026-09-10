"""Streaming parser for SuperCías' company directory XLSX (pure, no DB).

``directorio_companias.xlsx`` (official open data, no captcha) is the only
open Ecuadorian source carrying phone + legal representative per company
(~224k rows, ~36 MB). This module turns it into clean ``DirectoryRow``
values without ever holding the whole sheet in memory.

Hard-won quirks of the REAL file (verified live — do not "simplify"):

* The workbook lies about its dimension: it declares ``"A1"`` while holding
  224k rows. ``openpyxl`` in read-only mode trusts that declaration and
  yields a single row, so ``ws.reset_dimensions()`` is mandatory even when
  a given copy of the file happens to declare the right range.
* ``pandas.read_excel`` decompresses the sheet to ~278 MB of XML in memory;
  ``load_workbook(read_only=True, data_only=True)`` + ``iter_rows`` streams.
* Headers carry accents (``TELÉFONO`` != ``TELEFONO`` byte-wise) and Excel
  round-trips can re-encode them, so they are matched after NFKD
  accent-stripping, never by literal string comparison.
* The header row is *searched* (the first row containing both RUC and
  NOMBRE) instead of hardcoding "row 5": the preamble ("No. DE FILAS",
  "FECHA DE ACTUALIZACION") may grow between monthly publications.
* Phones come in local trunk format ("022762426"), and numeric cells even
  lose the leading zero ("22762426"). Both are normalised to E.164 (+593…);
  values that do not parse are kept RAW so no data is silently dropped.
* ~0.8% of REPRESENTANTE values are *companies* (S.A./CIA/LTDA/…), which
  must never be treated as a person to contact — hence the
  ``legal_rep_is_company`` flag computed here, next to the raw value.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from openpyxl import load_workbook

# How many leading rows may precede the header before we declare the file
# unrecognisable. The real preamble is 4 rows; 100 leaves room for growth
# while still failing fast on a completely different file.
_MAX_PREAMBLE_ROWS = 100

# dd/mm/yyyy (the format used by "FECHA DE ACTUALIZACION: 16/07/2026").
_DATE_RE = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})")

# Code-shaped CIIU values ("J", "J6201", "G4711.01"). Anything else in the
# CIIU columns is prose (a description), which callers may prefer as
# human-readable activity text.
_CIIU_CODE_RE = re.compile(r"^[A-Z]\d{0,6}(\.\d{1,2})?$")

# Corporate suffixes/markers that identify REPRESENTANTE as a company, not a
# person. Matched as whole tokens AFTER dots are removed ("S.A." -> "SA"),
# so a person's middle initial ("JUAN P. PEREZ" -> token "P") cannot match.
_COMPANY_TOKENS = frozenset(
    {
        "SA", "CA", "SAS", "SCC", "CIA", "LTDA", "EP",
        "CORP", "CORPORACION", "HOLDING", "HOLDINGS",
        "INC", "LLC", "COMPANIA", "CONSORCIO", "ASOCIACION",
        "FUNDACION", "BANCO", "COOPERATIVA", "FIDEICOMISO", "MUTUALISTA",
    }
)

# Normalised header text -> internal field name. Keys are what the header
# cells look like AFTER `_norm_header` (accents stripped, "_" -> space), so
# both "FECHA_CONSTITUCION" and a hypothetical "FECHA CONSTITUCIÓN" map.
_HEADER_FIELDS: dict[str, str] = {
    "EXPEDIENTE": "expediente",
    "RUC": "ruc",
    "NOMBRE": "name",
    "SITUACION LEGAL": "legal_status",
    "FECHA CONSTITUCION": "incorporation_date",
    "TIPO": "company_type",
    "PROVINCIA": "province",
    "CANTON": "canton",
    "CIUDAD": "city",
    "CALLE": "calle",
    "NUMERO": "numero",
    "INTERSECCION": "interseccion",
    "BARRIO": "barrio",
    "TELEFONO": "phone",
    "REPRESENTANTE": "legal_rep_name",
    "CARGO": "legal_rep_title",
    "CAPITAL SUSCRITO": "subscribed_capital",
    "CIIU NIVEL 1": "ciiu_n1",
    "CIIU NIVEL 6": "ciiu_n6",
    "ULTIMO BALANCE": "last_balance",
}


@dataclass(frozen=True, slots=True)
class DirectoryRow:
    """One cleaned company row from the directory XLSX."""

    name: str
    ruc: str | None = None  # ~2.1% of rows have none -> match by expediente
    expediente: str | None = None
    legal_status: str | None = None
    company_type: str | None = None
    province: str | None = None
    canton: str | None = None
    city: str | None = None
    address: str | None = None  # CALLE + NÚMERO + INTERSECCIÓN + BARRIO
    phone: str | None = None  # E.164 when parseable, otherwise the raw text
    legal_rep_name: str | None = None
    legal_rep_title: str | None = None
    # None = no representative at all; bool = analysed. Kept tri-state so
    # "unknown" is distinguishable from "verified person".
    legal_rep_is_company: bool | None = None
    subscribed_capital: float | None = None
    incorporation_date: date | None = None
    ciiu_n1: str | None = None  # raw cell: section letter OR prose
    ciiu_n6: str | None = None  # raw cell: detailed code OR prose
    last_balance_year: int | None = None


@dataclass(frozen=True, slots=True)
class DirectoryMeta:
    """Preamble facts: how fresh the file is and what it claims to hold."""

    updated_at: datetime | None  # "FECHA DE ACTUALIZACION" (UTC midnight)
    declared_rows: int | None  # "No. DE FILAS" (may differ from actual)
    header_row: int  # 1-based Excel row where the header was found


# --- text / number cleanup ---------------------------------------------
def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _norm_header(value: object) -> str:
    """Header cell -> comparable key: accents out, ``_`` -> space, one
    space between words. Case-folded to upper because the file shouts."""
    if value is None:
        return ""
    text = _strip_accents(str(value)).upper().replace("_", " ")
    return " ".join(text.split())


def _clean(value: object) -> str | None:
    """Cell -> stripped text or None. Excel hands numeric-looking cells back
    as int/float; ``str(2.0)`` would produce "2.0", so integral floats are
    printed as integers to keep identifiers (RUC, expediente) intact."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        s = str(int(value))
    else:
        s = str(value)
    s = s.strip()
    return s or None


def _num(value: object) -> float | None:
    """Tolerant numeric parse: a malformed cell degrades to None instead of
    aborting a 224k-row ingest."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace("$", "").replace(" ", "")
    if not s:
        return None
    try:
        return float(s.replace(",", ""))  # "1,234.56" (US separators)
    except ValueError:
        pass
    try:
        return float(s.replace(".", "").replace(",", "."))  # "1.234,56"
    except ValueError:
        return None


def _parse_date(value: object) -> date | None:
    if isinstance(value, datetime):  # datetime IS a date; check it first
        return value.date()
    if isinstance(value, date):
        return value
    s = _clean(value)
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_year(value: object) -> int | None:
    """ÚLTIMO BALANCE is usually a year but some cells hold full dates."""
    if isinstance(value, (datetime, date)):
        return value.year
    n = _num(value)
    if n is not None and 1800 <= int(n) <= 2100:
        return int(n)
    d = _parse_date(value)
    return d.year if d else None


def _clean_ruc(value: object) -> str | None:
    ruc = _clean(value)
    if ruc and ruc.isdigit() and len(ruc) == 12:
        # Numeric Excel cells eat the leading zero of coastal RUCs
        # ("0990…" -> "990…"). A valid RUC is always 13 digits, so a
        # 12-digit all-numeric value can only be a zero-stripped one.
        ruc = ruc.zfill(13)
    return ruc


def normalize_phone(raw: object) -> str | None:
    """Best-effort E.164 for Ecuadorian numbers; raw text when unparseable.

    The file stores local trunk format ("022762426" landline, "0987654321"
    mobile) and numeric cells additionally lose the leading zero. Returning
    the raw string on failure is deliberate: a weird value is still a lead
    for a human, whereas None would erase it.
    """
    s = _clean(raw)
    if not s:
        return None
    digits = re.sub(r"\D", "", s)
    if digits and set(digits) == {"0"}:
        # "000000" placeholders (thousands in the real file) are junk, not a
        # weird-but-usable number: keeping them would make has_phone lie.
        return None
    if digits.startswith("593") and 11 <= len(digits) <= 12:
        return f"+{digits}"  # already in country format, just missing '+'
    if digits.startswith("0") and len(digits) in (9, 10):
        return f"+593{digits[1:]}"  # drop the trunk 0, add country code
    if digits and not digits.startswith("0") and len(digits) in (8, 9):
        return f"+593{digits}"  # numeric cell ate the trunk 0
    return s


def is_company_name(name: str | None) -> bool:
    """True when a REPRESENTANTE value is a company, not a person.

    Detection is token-based on corporate suffixes (S.A., CIA, LTDA, …)
    after removing dots, because "DIRECACERO … S.A." must match while
    "JUAN P. PEREZ" (initial "P") must not.
    """
    if not name:
        return False
    blob = _strip_accents(name).upper().replace(".", "").replace(",", " ")
    return bool(set(blob.split()) & _COMPANY_TOKENS)


# --- CIIU helpers (exported for the ingest) -----------------------------
def ciiu_code(value: str | None) -> str | None:
    """The value when it is a code ("J6201"), else None."""
    return value if value and _CIIU_CODE_RE.fullmatch(value) else None


def ciiu_description(value: str | None) -> str | None:
    """The value when it is prose (a description), else None. Useful as an
    ``activity`` fallback for rows the bi_* ingest never saw."""
    if not value or _CIIU_CODE_RE.fullmatch(value):
        return None
    # A description is words, not a short identifier-ish token.
    return value if len(value) > 8 and " " in value.strip() else None


# --- workbook plumbing --------------------------------------------------
def _open_sheet(path: str | Path):
    """Read-only workbook + its first sheet with dimensions RESET.

    ``reset_dimensions()`` is unconditional: the published file declares
    dimension "A1" (a lie) and openpyxl read-only mode would then yield a
    single row. Calling it on an honest file is a no-op, so there is no
    safe reason to skip it.
    """
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    ws.reset_dimensions()
    return wb, ws


def _try_header(cells: tuple) -> dict[int, str] | None:
    """{column index: field} when this row is the header, else None."""
    normed = {i: _norm_header(v) for i, v in enumerate(cells) if v is not None}
    names = set(normed.values())
    # RUC + NOMBRE together only ever occur on the header row; preamble
    # lines ("No. DE FILAS…") and data rows cannot contain both literals.
    if not {"RUC", "NOMBRE"} <= names:
        return None
    return {
        i: _HEADER_FIELDS[name]
        for i, name in normed.items()
        if name in _HEADER_FIELDS
    }


def _cell(cells: tuple, index_of: dict[str, int], field: str) -> object:
    i = index_of.get(field, -1)
    # After reset_dimensions rows are only as wide as their last non-empty
    # cell, so an in-range header index can still fall off a short row.
    return cells[i] if 0 <= i < len(cells) else None


def _build_address(
    calle: str | None, numero: str | None, interseccion: str | None, barrio: str | None
) -> str | None:
    """CALLE NÚMERO [Y INTERSECCIÓN][, BARRIO] — one printable line, the
    way Ecuadorian addresses are actually written."""
    street = " ".join(p for p in (calle, numero) if p)
    if interseccion:
        street = f"{street} Y {interseccion}" if street else interseccion
    parts = [p for p in (street, barrio) if p]
    return ", ".join(parts) or None


def _build_row(cells: tuple, index_of: dict[str, int]) -> DirectoryRow | None:
    name = _clean(_cell(cells, index_of, "name"))
    if not name:
        return None  # blank / summary rows carry no company
    rep = _clean(_cell(cells, index_of, "legal_rep_name"))
    return DirectoryRow(
        name=name,
        ruc=_clean_ruc(_cell(cells, index_of, "ruc")),
        expediente=_clean(_cell(cells, index_of, "expediente")),
        legal_status=_clean(_cell(cells, index_of, "legal_status")),
        company_type=_clean(_cell(cells, index_of, "company_type")),
        province=_clean(_cell(cells, index_of, "province")),
        canton=_clean(_cell(cells, index_of, "canton")),
        city=_clean(_cell(cells, index_of, "city")),
        address=_build_address(
            _clean(_cell(cells, index_of, "calle")),
            _clean(_cell(cells, index_of, "numero")),
            _clean(_cell(cells, index_of, "interseccion")),
            _clean(_cell(cells, index_of, "barrio")),
        ),
        phone=normalize_phone(_cell(cells, index_of, "phone")),
        legal_rep_name=rep,
        legal_rep_title=_clean(_cell(cells, index_of, "legal_rep_title")),
        legal_rep_is_company=is_company_name(rep) if rep else None,
        subscribed_capital=_num(_cell(cells, index_of, "subscribed_capital")),
        incorporation_date=_parse_date(_cell(cells, index_of, "incorporation_date")),
        ciiu_n1=_clean(_cell(cells, index_of, "ciiu_n1")),
        ciiu_n6=_clean(_cell(cells, index_of, "ciiu_n6")),
        last_balance_year=_parse_year(_cell(cells, index_of, "last_balance")),
    )


def iter_directory_rows(
    path: str | Path, *, limit: int | None = None
) -> Iterator[DirectoryRow]:
    """Stream cleaned ``DirectoryRow`` values from the directory XLSX.

    Raises ``ValueError`` when no header shows up within the first
    ``_MAX_PREAMBLE_ROWS`` rows: silently yielding nothing would make a
    corrupt download look like an empty-but-successful ingest.
    """
    wb, ws = _open_sheet(path)
    try:
        index_of: dict[str, int] | None = None
        scanned = 0
        yielded = 0
        for cells in ws.iter_rows(values_only=True):
            if index_of is None:
                header = _try_header(cells)
                if header is not None:
                    # Invert to {field: column} once; per-row lookups then
                    # cost a dict get instead of a scan.
                    index_of = {field: i for i, field in header.items()}
                    continue
                scanned += 1
                if scanned > _MAX_PREAMBLE_ROWS:
                    raise ValueError(
                        f"{path}: no header row with RUC+NOMBRE in the first "
                        f"{_MAX_PREAMBLE_ROWS} rows — not a SuperCías directory file?"
                    )
                continue
            row = _build_row(cells, index_of)
            if row is None:
                continue
            yield row
            yielded += 1
            if limit is not None and yielded >= limit:
                return
        if index_of is None:
            raise ValueError(
                f"{path}: no header row with RUC+NOMBRE found — file has only "
                f"{scanned} rows and none looks like the directory header"
            )
    finally:
        wb.close()


def read_directory_metadata(path: str | Path) -> DirectoryMeta:
    """Extract preamble facts (update date, declared row count).

    Separate from ``iter_directory_rows`` on purpose: the caller needs the
    file's freshness BEFORE deciding to run a 224k-row merge, and a
    generator cannot hand back metadata before being consumed. Re-opening
    read-only is cheap — only the preamble rows are actually parsed.
    """
    wb, ws = _open_sheet(path)
    try:
        updated_at: datetime | None = None
        declared_rows: int | None = None
        for row_number, cells in enumerate(ws.iter_rows(values_only=True), start=1):
            if _try_header(cells) is not None:
                return DirectoryMeta(updated_at, declared_rows, row_number)
            texts = [c for c in cells if isinstance(c, str)]
            joined = " ".join(texts)
            norm = _strip_accents(joined).upper()
            if updated_at is None and "FECHA DE ACTUALIZACION" in norm:
                updated_at = _extract_update_date(joined, cells)
            if declared_rows is None and "FILAS" in norm:
                declared_rows = _extract_declared_rows(joined, cells)
            if row_number > _MAX_PREAMBLE_ROWS:
                break
        raise ValueError(
            f"{path}: no header row with RUC+NOMBRE in the first "
            f"{_MAX_PREAMBLE_ROWS} rows — not a SuperCías directory file?"
        )
    finally:
        wb.close()


def _extract_update_date(joined: str, cells: tuple) -> datetime | None:
    m = _DATE_RE.search(joined)
    if m:
        day, month, year = (int(g) for g in m.groups())
        try:
            return datetime(year, month, day, tzinfo=timezone.utc)
        except ValueError:
            return None
    # The label and the value may live in different cells, with the value
    # as a real Excel date instead of text.
    for cell in cells:
        if isinstance(cell, datetime):
            return cell.replace(tzinfo=cell.tzinfo or timezone.utc)
        if isinstance(cell, date):
            return datetime(cell.year, cell.month, cell.day, tzinfo=timezone.utc)
    return None


def _extract_declared_rows(joined: str, cells: tuple) -> int | None:
    # "No. DE FILAS: 224.866" — the label's "No." holds no digits, so the
    # first digit run in the line is the count itself.
    m = re.search(r"(\d[\d.,]*)", joined)
    if m:
        return int(re.sub(r"\D", "", m.group(1)))
    for cell in cells:
        if isinstance(cell, (int, float)) and not isinstance(cell, bool):
            return int(cell)
    return None
