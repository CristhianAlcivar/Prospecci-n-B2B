"""SuperCías directory XLSX parser + merge into ec_companies.

The fixture workbook is built in-test with openpyxl and mirrors the real
file's shape: a preamble ("No. DE FILAS", "FECHA DE ACTUALIZACION"), the
header on a later row WITH accents (TELÉFONO, CANTÓN…), and rows covering
every verified trap: normalisable phones (with and without the trunk zero
that numeric Excel cells eat), a person representative, a company
representative, a row without RUC (matched by expediente) and a company in
liquidation.

Dimension-lie note: openpyxl SAVES fixtures with a correct dimension, so a
naive test could pass even if the parser forgot ``reset_dimensions()``. The
real published file declares dimension "A1" and read-only openpyxl then
yields a single row. ``test_parses_file_that_lies_about_dimensions`` rewrites
the fixture's sheet XML to reproduce that lie, so it FAILS unless the parser
calls ``reset_dimensions()`` unconditionally.
"""
from __future__ import annotations

import re
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import create_engine

from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter
from app.domain.services.genesys_fit import score_genesys_fit
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.external.supercias_directorio import (
    is_company_name,
    iter_directory_rows,
    normalize_phone,
    read_directory_metadata,
)
from app.infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository
from scripts.ingest_supercias_directorio import merge_directory_rows

# Header exactly as the real file spells it — accents included, because the
# parser must match them via NFKD normalisation, not literal comparison.
_HEADERS = [
    "No. FILA", "EXPEDIENTE", "RUC", "NOMBRE", "SITUACIÓN LEGAL",
    "FECHA_CONSTITUCION", "TIPO", "PAÍS", "REGIÓN", "PROVINCIA", "CANTÓN",
    "CIUDAD", "CALLE", "NÚMERO", "INTERSECCIÓN", "BARRIO", "TELÉFONO",
    "REPRESENTANTE", "CARGO", "CAPITAL SUSCRITO", "CIIU NIVEL 1",
    "CIIU NIVEL 6", "ÚLTIMO BALANCE", "PRESENTÓ BALANCE INICIAL",
    "FECHA PRESENTACIÓN BALANCE INICIAL",
]

_ROWS = [
    # Person representative; landline in trunk format ("0" + area code).
    [1, "100", "1790012345001", "SOFTWARE ANDINO S.A.", "ACTIVA",
     datetime(1998, 3, 12), "ANÓNIMA", "ECUADOR", "SIERRA", "PICHINCHA",
     "QUITO", "QUITO", "AV. AMAZONAS", "N26-146", "LA NIÑA", "LA MARISCAL",
     "022762426", "MARIA FERNANDA PEREZ LOPEZ", "GERENTE GENERAL", 5000,
     "J", "J6201", 2024, "SI", None],
    # COMPANY representative (societal suffix) + mobile phone + text date.
    [2, "200", "0990098765001", "ACERO DEL LITORAL S.A.", "ACTIVA",
     "05/06/2001", "ANÓNIMA", "ECUADOR", "COSTA", "GUAYAS", "GUAYAQUIL",
     "GUAYAQUIL", "KM 10 VIA DAULE", None, None, None, "0987654321",
     "DIRECACERO REPRESENTACIONES Y SERVICIOS S.A.", "PRESIDENTE EJECUTIVO",
     100000, "C", "C2410", 2023, "SI", None],
    # No RUC (must be matched by expediente) + unparseable phone kept raw.
    [3, "654321", None, "SIN RUC HOLDING CIA. LTDA.", "ACTIVA", None,
     "RESPONSABILIDAD LIMITADA", "ECUADOR", "SIERRA", "PICHINCHA", "QUITO",
     "QUITO", None, None, None, None, "S/N", "PEDRO PABLO JARAMILLO",
     "GERENTE", None, "K", "K6499", None, "NO", None],
    # In liquidation; NUMERIC phone cell whose leading trunk 0 Excel ate.
    [4, "300", "1390011111001", "DISUELTA DEL PACIFICO S.A.",
     "DISOLUC. LIQUIDAC. OFICIO INSCRITA EN RM", datetime(1985, 1, 20),
     "ANÓNIMA", "ECUADOR", "COSTA", "MANABI", "MANTA", "MANTA", "MALECON",
     "S/N", None, None, 22762426, None, None, 1000, "G", "G4711", 2019,
     "SI", None],
]


def _build_fixture(path: Path, *, preamble_rows: int = 4) -> Path:
    """Real-file-shaped workbook: preamble, accented header, data rows."""
    wb = Workbook()
    ws = wb.active
    preamble = [
        ["DIRECTORIO DE COMPAÑÍAS"],
        ["No. DE FILAS: 4"],
        ["FECHA DE ACTUALIZACION: 16/07/2026"],
    ]
    # Pad with blank rows so tests can move the header further down (the
    # parser must FIND it, never assume "row 5").
    while len(preamble) < preamble_rows:
        preamble.append([None])
    for row in preamble:
        ws.append(row)
    ws.append(_HEADERS)
    for row in _ROWS:
        ws.append(row)
    ws.append([None] * len(_HEADERS))  # trailing blank row must be skipped
    wb.save(path)
    return path


@pytest.fixture()
def xlsx(tmp_path: Path) -> Path:
    return _build_fixture(tmp_path / "directorio.xlsx")


# --- parsing ------------------------------------------------------------
def test_parses_all_company_rows(xlsx: Path):
    rows = list(iter_directory_rows(xlsx))
    assert len(rows) == 4  # blank trailing row skipped

    andino = rows[0]
    assert andino.ruc == "1790012345001"
    assert andino.expediente == "100"
    assert andino.name == "SOFTWARE ANDINO S.A."
    assert andino.legal_status == "ACTIVA"
    assert andino.phone == "+59322762426"  # trunk 0 dropped, +593 added
    assert andino.legal_rep_name == "MARIA FERNANDA PEREZ LOPEZ"
    assert andino.legal_rep_title == "GERENTE GENERAL"
    assert andino.legal_rep_is_company is False  # a person, contactable
    assert andino.address == "AV. AMAZONAS N26-146 Y LA NIÑA, LA MARISCAL"
    assert andino.city == "QUITO" and andino.canton == "QUITO"
    assert andino.subscribed_capital == 5000.0
    assert andino.incorporation_date == date(1998, 3, 12)
    assert andino.ciiu_n6 == "J6201"
    assert andino.last_balance_year == 2024


def test_company_representative_is_flagged(xlsx: Path):
    acero = list(iter_directory_rows(xlsx))[1]
    # "DIRECACERO … S.A." is a holding, not a person: outreach must never
    # treat it as a contact.
    assert acero.legal_rep_is_company is True
    assert acero.legal_rep_title == "PRESIDENTE EJECUTIVO"
    assert acero.phone == "+593987654321"  # mobile, trunk 0 dropped
    assert acero.incorporation_date == date(2001, 6, 5)  # "05/06/2001" text


def test_row_without_ruc_keeps_expediente_key(xlsx: Path):
    sin_ruc = list(iter_directory_rows(xlsx))[2]
    assert sin_ruc.ruc is None
    assert sin_ruc.expediente == "654321"  # the only usable merge key
    assert sin_ruc.phone == "S/N"  # unparseable -> raw, never silently None
    assert sin_ruc.legal_rep_is_company is False


def test_liquidation_status_and_numeric_phone_cell(xlsx: Path):
    disuelta = list(iter_directory_rows(xlsx))[3]
    assert disuelta.legal_status == "DISOLUC. LIQUIDAC. OFICIO INSCRITA EN RM"
    # Numeric cell "22762426" lost its trunk zero; still normalised.
    assert disuelta.phone == "+59322762426"
    assert disuelta.legal_rep_name is None
    assert disuelta.legal_rep_is_company is None  # no rep -> not analysed
    assert disuelta.address == "MALECON S/N"


def test_header_is_searched_not_hardcoded(tmp_path: Path):
    # The real preamble is 4 rows today, but "No. DE FILAS"/"FECHA DE
    # ACTUALIZACION" may grow; the parser must find the header wherever it is.
    moved = _build_fixture(tmp_path / "moved.xlsx", preamble_rows=9)
    rows = list(iter_directory_rows(moved))
    assert [r.ruc for r in rows[:2]] == ["1790012345001", "0990098765001"]
    meta = read_directory_metadata(moved)
    assert meta.header_row == 10


def test_limit_stops_early(xlsx: Path):
    assert len(list(iter_directory_rows(xlsx, limit=2))) == 2


def test_metadata_from_preamble(xlsx: Path):
    meta = read_directory_metadata(xlsx)
    assert meta.updated_at == datetime(2026, 7, 16, tzinfo=timezone.utc)
    assert meta.declared_rows == 4
    assert meta.header_row == 5  # 4 preamble rows + header


def test_rejects_file_without_directory_header(tmp_path: Path):
    wb = Workbook()
    wb.active.append(["foo", "bar"])
    path = tmp_path / "otro.xlsx"
    wb.save(path)
    with pytest.raises(ValueError, match="RUC"):
        list(iter_directory_rows(path))


# --- the dimension lie --------------------------------------------------
def _lie_about_dimensions(src: Path, dst: Path) -> Path:
    """Rewrite the sheet XML to declare dimension "A1", like the real file.

    openpyxl always saves an honest dimension, so the fixture alone cannot
    reproduce the trap; tampering with the zip does. Without an
    unconditional ``ws.reset_dimensions()`` in the parser, read-only
    openpyxl trusts "A1" and yields a single truncated row.
    """
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data, n = re.subn(
                    rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1"/>', data
                )
                assert n == 1, "fixture layout changed; dimension tag not found"
            zout.writestr(item, data)
    return dst


def test_parses_file_that_lies_about_dimensions(xlsx: Path, tmp_path: Path):
    liar = _lie_about_dimensions(xlsx, tmp_path / "liar.xlsx")
    rows = list(iter_directory_rows(liar))
    # Every row AND every column must survive: a missing reset_dimensions
    # would truncate to cell A1 and this list would be empty.
    assert len(rows) == 4
    assert rows[0].phone == "+59322762426"
    assert rows[0].last_balance_year == 2024  # column Y, far right
    meta = read_directory_metadata(liar)  # preamble also lives beyond "A1"
    assert meta.updated_at == datetime(2026, 7, 16, tzinfo=timezone.utc)


# --- pure helpers -------------------------------------------------------
def test_normalize_phone_variants():
    assert normalize_phone("022762426") == "+59322762426"  # landline
    assert normalize_phone("0987654321") == "+593987654321"  # mobile
    assert normalize_phone("02-276-2426") == "+59322762426"  # separators
    assert normalize_phone("593987654321") == "+593987654321"  # no '+'
    assert normalize_phone(22762426) == "+59322762426"  # numeric cell
    assert normalize_phone("S/N") == "S/N"  # unparseable stays raw
    assert normalize_phone("000000") is None  # all-zero placeholder = junk
    assert normalize_phone("  ") is None
    assert normalize_phone(None) is None


def test_is_company_name_suffixes():
    assert is_company_name("DIRECACERO S.A.") is True
    assert is_company_name("NEGOCIOS DEL SUR CIA. LTDA.") is True
    assert is_company_name("BANCO DEL AUSTRO C.A.") is True
    assert is_company_name("FUNDACION AYUDA") is True
    # Dots removed BEFORE tokenising: an initial must not look like "SA".
    assert is_company_name("JUAN P. PEREZ") is False
    assert is_company_name("MARIA FERNANDA PEREZ LOPEZ") is False
    assert is_company_name(None) is False


# --- merge into ec_companies -------------------------------------------
@pytest.fixture()
def repo_and_factory():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    sf = create_session_factory(engine)
    return SqlEcCompanyRepository(sf), sf


_UPDATED = datetime(2026, 7, 16, tzinfo=timezone.utc)


def _seed_catalogue(repo: SqlEcCompanyRepository) -> None:
    """Pre-existing bi_* rows: one matchable by RUC (with financials the
    genesys score must reuse) and one matchable only by expediente."""
    repo.add_many(
        [
            EcCompany(
                ruc="1790012345001",
                name="SOFTWARE ANDINO SA",
                expediente="100",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS (CALL CENTER)",
                employees=250,
                revenue=6_000_000.0,
            ),
            EcCompany(ruc="9990011111001", name="HOLDING VIEJO SA", expediente="654321"),
        ]
    )


def test_merge_matches_inserts_and_scores(repo_and_factory, xlsx: Path):
    repo, sf = repo_and_factory
    _seed_catalogue(repo)

    stats = merge_directory_rows(
        sf, iter_directory_rows(xlsx), updated_at=_UPDATED, batch_size=2
    )

    assert stats.read == 4
    assert stats.matched_ruc == 1  # SOFTWARE ANDINO by RUC
    assert stats.matched_expediente == 1  # the RUC-less row, by expediente
    assert stats.inserted == 2  # ACERO + DISUELTA were not in the catalogue
    assert stats.skipped_no_key == 0
    assert stats.with_phone == 4 and stats.with_phone_e164 == 3  # "S/N" raw
    assert stats.with_person_rep == 2  # ACERO's rep is a company, row 4 has none
    assert stats.legal_status["ACTIVA"] == 3

    # RUC match: directory columns land, bi_* financials survive, and the
    # genesys score is computed from the UNION of both.
    andino = repo.get_by_ruc("1790012345001")
    assert andino is not None
    assert andino.phone == "+59322762426"
    assert andino.legal_status == "ACTIVA"
    assert andino.legal_rep_name == "MARIA FERNANDA PEREZ LOPEZ"
    assert andino.legal_rep_is_company is False
    assert andino.revenue == 6_000_000.0 and andino.employees == 250
    assert andino.directory_updated_at is not None
    expected = score_genesys_fit(
        activity="ACTIVIDADES DE CENTROS DE LLAMADAS (CALL CENTER)",
        employees=250,
        revenue=6_000_000.0,
    )
    assert andino.genesys_score == expected.score and expected.tier == "alto"

    # Expediente fallback: the RUC-less directory row updated the old row
    # in place, keeping its catalogue RUC.
    viejo = repo.get_by_ruc("9990011111001")
    assert viejo is not None
    assert viejo.legal_rep_name == "PEDRO PABLO JARAMILLO"
    assert viejo.phone == "S/N"

    # Inserted rows exist with directory data + code-shaped CIIU backfill.
    acero = repo.get_by_ruc("0990098765001")
    assert acero is not None
    assert acero.legal_rep_is_company is True
    assert acero.province == "GUAYAS"
    assert acero.ciiu_code == "C2410" and acero.ciiu_section == "C"
    # No financials nor activity for a fresh directory-only row.
    assert acero.genesys_score == score_genesys_fit(
        activity=None, employees=None, revenue=None
    ).score

    disuelta = repo.get_by_ruc("1390011111001")
    assert disuelta is not None
    assert disuelta.legal_status == "DISOLUC. LIQUIDAC. OFICIO INSCRITA EN RM"


def test_merge_passes_ciiu_code_to_the_scorer(repo_and_factory, tmp_path: Path):
    """La fila del directorio trae el código N8220.01 (call center) y NINGÚN
    texto de actividad: el score debe salir de la banda call center vía el
    código. Sin pasar `ciiu` al scorer, esta empresa (perfil PLUS SERVICES:
    1.133 empleados, US$19,2M) quedaría en 30/bajo."""
    repo, sf = repo_and_factory
    repo.add_many(
        [
            EcCompany(
                ruc="1798220001001",
                name="CONTACTOS DEL ECUADOR S.A.",
                employees=1133,
                revenue=19_262_271.57,
            )
        ]
    )

    wb = Workbook()
    ws = wb.active
    ws.append(["DIRECTORIO DE COMPAÑÍAS"])
    ws.append(["No. DE FILAS: 1"])
    ws.append(["FECHA DE ACTUALIZACION: 16/07/2026"])
    ws.append([None])
    ws.append(_HEADERS)
    ws.append(
        [1, "900", "1798220001001", "CONTACTOS DEL ECUADOR S.A.", "ACTIVA",
         datetime(2005, 2, 1), "ANÓNIMA", "ECUADOR", "SIERRA", "PICHINCHA",
         "QUITO", "QUITO", "AV. ELOY ALFARO", None, None, None, "022000000",
         "ANA LUCIA TORRES", "GERENTE GENERAL", 10000, "N", "N8220.01",
         2024, "SI", None]
    )
    path = tmp_path / "callcenter.xlsx"
    wb.save(path)

    merge_directory_rows(sf, iter_directory_rows(path), updated_at=_UPDATED)

    row = repo.get_by_ruc("1798220001001")
    assert row is not None
    assert row.ciiu_code == "N8220.01"
    assert row.activity is None  # la celda CIIU era código, no prosa
    expected = score_genesys_fit(
        activity=None, employees=1133, revenue=19_262_271.57, ciiu="N8220.01"
    )
    assert expected.tier == "alto"
    assert row.genesys_score == expected.score


def test_merge_is_idempotent(repo_and_factory, xlsx: Path):
    repo, sf = repo_and_factory
    _seed_catalogue(repo)

    merge_directory_rows(sf, iter_directory_rows(xlsx), updated_at=_UPDATED)
    again = merge_directory_rows(sf, iter_directory_rows(xlsx), updated_at=_UPDATED)

    # Second run finds every row by key: nothing new, nothing duplicated.
    assert again.inserted == 0
    assert again.matched_ruc == 3  # the 2 first-run inserts now match by RUC
    assert again.matched_expediente == 1
    assert repo.count(EcCompanyFilter()) == 4  # 2 seeded + 2 inserted, stable
    assert repo.get_by_ruc("1790012345001").phone == "+59322762426"
