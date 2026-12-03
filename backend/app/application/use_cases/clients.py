"""Clientes actuales: the accounts we already work with.

A client is an ACCOUNT (``TargetCompany``) with ``client_since`` set, so its
projects, contacts and follow-up live where they always did. What changes is
that it stops being a prospect: every search (catalogue chat, the catalogue
table, Apollo / web, the weekly discovery) drops it — see
``application/client_exclusion.py``.

An account becomes a client three ways: by hand (Clientes → Agregar, or the
toggle on the account), by uploading a list (CSV / Excel / pasted text), or
automatically when one of its projects is won (``mark_won``).
"""
from __future__ import annotations

import csv
import io
import logging
import re
from dataclasses import dataclass, field

from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.ec_company_repository import EcCompanyFilter, EcCompanyRepository
from ...domain.repositories.sales_project_repository import (
    SalesProjectFilter,
    SalesProjectRepository,
)
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.services.sales_process import WON_PROJECT_STATUSES
from ..client_exclusion import account_ruc, normalize_domain, name_tokens
from ..errors import ValidationError
from .sales_stage import require_company

logger = logging.getLogger("prospeccion.clients")

_MAX_ROWS = 2000
_MAX_NAME = 300
_NAME_HEADERS = {
    "nombre", "name", "empresa", "cliente", "razon social", "razón social",
    "compania", "compañia", "compañía", "company", "nombre comercial",
}
_RUC_HEADERS = {"ruc", "identificacion", "identificación", "nit", "tax id"}
_DOMAIN_HEADERS = {"dominio", "domain", "web", "sitio", "sitio web", "website", "url", "pagina web"}
_RUC_RE = re.compile(r"^\d{10,13}$")


@dataclass
class ClientRow:
    name: str = ""
    ruc: str | None = None
    domain: str | None = None


@dataclass
class ClientView:
    company: TargetCompany
    projects: int = 0
    won_projects: int = 0
    won_amount: float = 0.0


@dataclass
class ImportSummary:
    received: int = 0
    marked: int = 0  # existing accounts now flagged as clients
    created: int = 0  # new accounts created as clients
    already: int = 0  # were clients already
    errors: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    # The accounts touched, in row order (not serialized).
    companies: list[TargetCompany] = field(default_factory=list, repr=False)

    @property
    def message(self) -> str:
        done = self.marked + self.created
        parts = [f"{done} cliente(s) cargado(s)"]
        if self.created:
            parts.append(f"{self.created} cuenta(s) nueva(s)")
        if self.already:
            parts.append(f"{self.already} ya eran clientes")
        if self.errors:
            parts.append(f"{len(self.errors)} fila(s) con problemas")
        return ", ".join(parts) + "."


# --- parsing --------------------------------------------------------------
def _clean_cell(value) -> str:
    return " ".join(str(value if value is not None else "").split())


def _fold_header(value: str) -> str:
    return _clean_cell(value).lower().strip(" :*")


def rows_from_table(table: list[list]) -> list[ClientRow]:
    """Rows of cells → ClientRow, with or without a header row.

    With a recognizable header the columns are picked by name. Without one
    the first column is the name, and any other cell that looks like a RUC
    (10-13 digits) or a domain fills those fields.
    """
    table = [[_clean_cell(c) for c in row] for row in table if any(_clean_cell(c) for c in row)]
    if not table:
        return []
    header = [_fold_header(c) for c in table[0]]
    cols = {
        "name": next((i for i, h in enumerate(header) if h in _NAME_HEADERS), None),
        "ruc": next((i for i, h in enumerate(header) if h in _RUC_HEADERS), None),
        "domain": next((i for i, h in enumerate(header) if h in _DOMAIN_HEADERS), None),
    }
    out: list[ClientRow] = []
    if any(v is not None for v in cols.values()):
        for row in table[1:]:
            def cell(key: str) -> str:
                i = cols[key]
                return row[i] if i is not None and i < len(row) else ""

            out.append(ClientRow(cell("name"), cell("ruc") or None, cell("domain") or None))
        return out
    for row in table:
        r = ClientRow()
        for i, value in enumerate(row):
            compact = re.sub(r"[\s.-]", "", value)
            if _RUC_RE.match(compact) and not r.ruc:
                r.ruc = compact
            elif "." in value and " " not in value and not r.domain and i > 0:
                r.domain = value
            elif not r.name:
                r.name = value
        out.append(r)
    return out


def parse_text(text: str) -> list[ClientRow]:
    """Pasted text: one company per line, optionally with RUC/domain after a
    comma, semicolon or tab (copied from Excel)."""
    text = (text or "").strip()
    if not text:
        return []
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if "\t" in text else (";" if ";" in text else ",")
    lines = text.splitlines()
    if not any(delimiter in line for line in lines):
        return rows_from_table([[line] for line in lines])
    return rows_from_table(list(csv.reader(io.StringIO(text), delimiter=delimiter)))


def parse_file(filename: str, content: bytes) -> list[ClientRow]:
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:  # optional dependency
            raise ValidationError(
                "No puedo leer Excel en este servidor: guarda el archivo como CSV y súbelo de nuevo."
            ) from exc
        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise ValidationError("El archivo Excel no se pudo abrir.") from exc
        sheet = wb.worksheets[0]
        return rows_from_table([list(r) for r in sheet.iter_rows(values_only=True)])
    if name.endswith(".xls"):
        raise ValidationError("El formato .xls antiguo no se admite: guárdalo como .xlsx o CSV.")
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return parse_text(content.decode(encoding))
        except UnicodeDecodeError:
            continue
    raise ValidationError("No pude leer el archivo: usa CSV (UTF-8) o Excel.")


# --- use case ---------------------------------------------------------------
class ManageClients:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        projects: SalesProjectRepository,
        registry: EcCompanyRepository | None = None,
    ) -> None:
        self._companies = companies
        self._projects = projects
        self._registry = registry

    # --- read ---
    def list(self, workspace_id: str, *, search: str | None = None) -> list[ClientView]:
        clients = self._companies.list(
            TargetCompanyFilter(
                workspace_id=workspace_id,
                client=True,
                search=(search or "").strip() or None,
                limit=5000,
            )
        )
        projects = self._projects.list(SalesProjectFilter(workspace_id=workspace_id))
        by_company: dict[str, list] = {}
        for p in projects:
            by_company.setdefault(p.company_id, []).append(p)
        views = []
        for c in clients:
            own = by_company.get(c.id, [])
            won = [p for p in own if p.status in WON_PROJECT_STATUSES]
            views.append(
                ClientView(
                    company=c,
                    projects=len(own),
                    won_projects=len(won),
                    won_amount=sum(p.amount or 0 for p in won),
                )
            )
        views.sort(key=lambda v: v.company.name.lower())
        return views

    # --- write ---
    def mark(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = require_company(self._companies, workspace_id, company_id)
        if company.mark_client():
            self._companies.update(company)
        return company

    def unmark(self, workspace_id: str, company_id: str) -> TargetCompany:
        company = require_company(self._companies, workspace_id, company_id)
        if company.unmark_client():
            self._companies.update(company)
        return company

    def mark_won(self, workspace_id: str, company_id: str) -> None:
        """A won project makes its account a client (best-effort)."""
        try:
            self.mark(workspace_id, company_id)
        except Exception:  # never fail the project update over this
            logger.exception("could not mark %s as client", company_id)

    def add(
        self,
        workspace_id: str,
        *,
        name: str = "",
        ruc: str | None = None,
        domain: str | None = None,
    ) -> tuple[TargetCompany, str]:
        """Flag (or create) one client. Returns the account and what
        happened: ``created`` | ``marked`` | ``already``."""
        summary = self.import_rows(workspace_id, [ClientRow(name, ruc, domain)])
        if not summary.companies:
            raise ValidationError(summary.errors[0] if summary.errors else "Cliente no válido.")
        company = summary.companies[0]
        status = "created" if summary.created else ("marked" if summary.marked else "already")
        return company, status

    def import_rows(self, workspace_id: str, rows: list[ClientRow]) -> ImportSummary:
        summary = ImportSummary(received=len(rows))
        if not rows:
            raise ValidationError("No encontré ninguna empresa en lo que enviaste.")
        if len(rows) > _MAX_ROWS:
            raise ValidationError(f"Como máximo {_MAX_ROWS} clientes por carga.")
        index = self._index(workspace_id)
        for n, row in enumerate(rows, start=1):
            row = ClientRow(
                name=_clean_cell(row.name)[:_MAX_NAME],
                ruc=re.sub(r"\D", "", row.ruc or "") or None,
                domain=normalize_domain(row.domain) or None,
            )
            if row.ruc and not _RUC_RE.match(row.ruc):
                summary.errors.append(f"Fila {n}: el RUC «{row.ruc}» no es válido.")
                row.ruc = None
            self._from_registry(row)
            if not row.name and not row.ruc and not row.domain:
                summary.errors.append(f"Fila {n}: sin nombre, RUC ni dominio.")
                continue
            if not row.name:
                row.name = row.domain or row.ruc or ""
            company = index.find(row)
            if company is None:
                company = self._new_account(workspace_id, row)
                company.mark_client()
                self._companies.add(company)
                index.add(company)
                summary.created += 1
            elif company.is_client:
                summary.already += 1
                if self._fill_identity(company, row):
                    self._companies.update(company)
                summary.companies.append(company)
                continue
            else:
                self._fill_identity(company, row)
                company.mark_client()
                self._companies.update(company)
                summary.marked += 1
            summary.names.append(company.name)
            summary.companies.append(company)
        return summary

    def import_file(self, workspace_id: str, filename: str, content: bytes) -> ImportSummary:
        if not content:
            raise ValidationError("El archivo está vacío.")
        return self.import_rows(workspace_id, parse_file(filename, content))

    def import_text(self, workspace_id: str, text: str) -> ImportSummary:
        return self.import_rows(workspace_id, parse_text(text))

    # --- helpers ---
    def _index(self, workspace_id: str) -> "_AccountIndex":
        accounts = self._companies.list(TargetCompanyFilter(workspace_id=workspace_id, limit=20000))
        return _AccountIndex(accounts)

    def _from_registry(self, row: ClientRow) -> None:
        """Complete name/RUC from the SuperCías catalogue when it is certain:
        the exact RUC, or a single company whose name is exactly the one given."""
        if self._registry is None:
            return
        try:
            if row.ruc:
                found = self._registry.get_by_ruc(row.ruc)
                if found is not None and not row.name:
                    row.name = found.name
                return
            if row.name and len(" ".join(name_tokens(row.name))) >= 4:
                wanted = name_tokens(row.name)
                hits = self._registry.list(EcCompanyFilter(q=row.name, limit=5))
                exact = [h for h in hits if name_tokens(h.name) == wanted]
                if len(exact) == 1:
                    row.ruc = exact[0].ruc
        except Exception:  # the catalogue is a nice-to-have here
            logger.debug("registry lookup failed for %s", row, exc_info=True)

    @staticmethod
    def _fill_identity(company: TargetCompany, row: ClientRow) -> bool:
        """Complete the account's domain/RUC from the row. True if changed."""
        changed = False
        if row.domain and not company.domain:
            company.domain = row.domain
            changed = True
        if row.ruc and not account_ruc(company):
            supercias = dict((company.firmographics or {}).get("supercias") or {})
            supercias["ruc"] = row.ruc
            company.firmographics = {**(company.firmographics or {}), "supercias": supercias}
            changed = True
        return changed

    def _new_account(self, workspace_id: str, row: ClientRow) -> TargetCompany:
        company = TargetCompany(
            workspace_id=workspace_id,
            domain=row.domain or "",
            name=row.name,
            source_filter="Clientes",
        )
        ec = None
        if row.ruc and self._registry is not None:
            try:
                ec = self._registry.get_by_ruc(row.ruc)
            except Exception:
                ec = None
        if ec is not None:
            company.industry = ec.activity[:120] if ec.activity else None
            company.employee_count = ec.employees
            company.size = str(ec.employees) if ec.employees else None
            company.annual_revenue = f"US$ {ec.revenue:,.0f}" if ec.revenue else None
            company.firmographics = {
                "supercias": {
                    "ruc": ec.ruc, "province": ec.province, "employees": ec.employees,
                    "fiscal_year": ec.fiscal_year, "revenue": ec.revenue,
                    "net_profit": ec.net_profit, "ciiu": ec.ciiu_code,
                }
            }
        elif row.ruc:
            company.firmographics = {"supercias": {"ruc": row.ruc}}
        return company


class _AccountIndex:
    """Find an existing account for a client row: RUC, then domain, then the
    exact distinctive name (so "Banco Pichincha C.A." == "BANCO PICHINCHA")."""

    def __init__(self, accounts: list[TargetCompany]) -> None:
        self._by_ruc: dict[str, TargetCompany] = {}
        self._by_domain: dict[str, TargetCompany] = {}
        self._by_name: dict[tuple[str, ...], TargetCompany] = {}
        for a in accounts:
            self.add(a)

    def add(self, a: TargetCompany) -> None:
        ruc = account_ruc(a)
        if ruc:
            self._by_ruc.setdefault(ruc, a)
        d = normalize_domain(a.domain)
        if d:
            self._by_domain.setdefault(d, a)
        tokens = tuple(name_tokens(a.name))
        if tokens:
            self._by_name.setdefault(tokens, a)

    def find(self, row: ClientRow) -> TargetCompany | None:
        if row.ruc and row.ruc in self._by_ruc:
            return self._by_ruc[row.ruc]
        d = normalize_domain(row.domain)
        if d and d in self._by_domain:
            return self._by_domain[d]
        tokens = tuple(name_tokens(row.name))
        return self._by_name.get(tokens) if tokens else None
