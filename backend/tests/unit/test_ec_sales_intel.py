"""Unit tests for the ficha de venta use case (EcSalesIntel)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.application.errors import NotFoundError
from app.application.use_cases.ec_sales_intel import EcSalesIntel, rank_contacts
from app.application.use_cases.prospect_ec_company import ProspectOutcome
from app.domain.clock import utcnow
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.ec_company import EcCompany
from app.domain.entities.target_company import TargetCompany
from app.domain.services.account_scoring import AccountScoringPolicy

_RUC = "0991234567001"


class _Ec:
    def get_by_ruc(self, ruc):
        return EcCompany(ruc=_RUC, name="ACME S.A.") if ruc == _RUC else None


class _Targets:
    def __init__(self, *companies):
        self.rows = {c.id: c for c in companies}

    def get(self, cid):
        return self.rows.get(cid)

    def find_by_domain(self, ws, domain):
        return next(
            (c for c in self.rows.values() if c.workspace_id == ws and c.domain == domain),
            None,
        )

    def list(self, flt):
        rows = [c for c in self.rows.values() if c.workspace_id == flt.workspace_id]
        return rows[flt.offset : flt.offset + flt.limit]

    def add(self, c):
        self.rows[c.id] = c
        return c

    def update(self, c):
        self.rows[c.id] = c
        return c


class _People:
    def __init__(self, people=()):
        self.people = list(people)

    def list_by_company(self, cid):
        return [p for p in self.people if p.company_id == cid]


class _Prospect:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []

    def execute(self, ws, ruc, *, domain=None):
        self.calls.append((ws, ruc, domain))
        return self.outcome


class _Consolidate:
    def __init__(self, targets):
        self._t = targets
        self.calls = []

    def execute(self, ws, cid, *, deep=False):
        self.calls.append((cid, deep))
        c = self._t.get(cid)
        c.researched_at = utcnow()
        c.signals_checked_at = utcnow()
        c.research_summary = "Retail con 40 tiendas."
        c.brief_generated_at = utcnow()
        return c


class _Brief:
    def __init__(self, targets):
        self._t = targets
        self.calls = []

    def execute(self, ws, cid):
        self.calls.append(cid)
        c = self._t.get(cid)
        c.brief_generated_at = utcnow()
        return c


def _account(**kw) -> TargetCompany:
    base = dict(
        workspace_id="ws1",
        domain="acme.com.ec",
        name="Acme",
        firmographics={"supercias": {"ruc": _RUC}},
    )
    base.update(kw)
    return TargetCompany(**base)


def _uc(*accounts, outcome=None, people=()):
    targets = _Targets(*accounts)
    prospect = _Prospect(outcome)
    consolidate = _Consolidate(targets)
    brief = _Brief(targets)
    uc = EcSalesIntel(
        _Ec(), targets, _People(people), prospect, consolidate, brief, AccountScoringPolicy()
    )
    return uc, targets, prospect, consolidate, brief


def test_existing_fresh_account_is_served_from_storage():
    acc = _account(researched_at=utcnow(), brief_generated_at=utcnow(), research_summary="x")
    uc, _, prospect, consolidate, brief = _uc(acc)

    intel = uc.execute("ws1", _RUC)

    assert prospect.calls == [] and consolidate.calls == [] and brief.calls == []
    assert intel.status == "ok" and intel.company_id == acc.id
    assert "guardada" in intel.message
    assert intel.account_band in {"A+", "A", "B", "C"}


def test_stale_or_refresh_reinvestigates_deeply():
    old = utcnow() - timedelta(days=30)
    acc = _account(researched_at=old, brief_generated_at=old)
    uc, _, _, consolidate, _ = _uc(acc)
    uc.execute("ws1", _RUC)
    assert consolidate.calls == [(acc.id, True)]

    uc.execute("ws1", _RUC)  # now fresh → cached
    assert len(consolidate.calls) == 1
    uc.execute("ws1", _RUC, refresh=True)
    assert len(consolidate.calls) == 2


def test_fresh_investigation_without_brief_only_runs_the_brief():
    acc = _account(signals_checked_at=utcnow())
    uc, _, _, consolidate, brief = _uc(acc)
    uc.execute("ws1", _RUC)
    assert consolidate.calls == [] and brief.calls == [acc.id]


def test_new_company_is_promoted_then_investigated():
    acc = _account(firmographics={})
    outcome = ProspectOutcome(
        company=acc, domain="acme.com.ec", needs_domain=False, employees_found=0,
        message="Agregué Acme como cuenta.", commercial_name="Acme",
    )
    uc, targets, prospect, consolidate, _ = _uc(outcome=outcome)
    targets.add(acc)
    acc.firmographics = {}  # not findable by RUC yet

    intel = uc.execute("ws1", _RUC)

    assert prospect.calls == [("ws1", _RUC, None)]
    assert consolidate.calls == [(acc.id, True)]
    assert intel.commercial_name == "Acme"
    assert intel.summary == "Retail con 40 tiendas."


def test_needs_domain_stops_before_investigating():
    outcome = ProspectOutcome(
        company=None, domain=None, needs_domain=True, employees_found=0,
        message="No pude confirmar el sitio web oficial.",
        commercial_name="Acme", suggested_domain="acme.com.ec",
    )
    uc, _, _, consolidate, _ = _uc(outcome=outcome)

    intel = uc.execute("ws1", _RUC)

    assert intel.status == "needs_domain"
    assert intel.suggested_domain == "acme.com.ec"
    assert intel.company_id is None and intel.researched_at is None
    assert consolidate.calls == []
    assert set(intel.as_dict()) >= {"status", "message", "suggested_domain", "ruc"}


def test_unknown_ruc_raises_not_found():
    uc, *_ = _uc()
    with pytest.raises(NotFoundError):
        uc.execute("ws1", "0000000000000")


def test_contacts_put_cx_ops_it_first_then_management_and_mock_last():
    def p(name, title, source="apollo"):
        return CompanyPerson(
            workspace_id="ws1", company_id="c1", name=name, title=title, source=source
        )

    ranked = rank_contacts(
        [
            p("Analista", "Analista contable"),
            p("Fake", "Gerente de Servicio al Cliente", source="mock"),
            p("Gerente", "Gerente General", source="supercias"),
            p("Asistente", "Asistente de atención al cliente"),
            p("Jefa TI", "Jefe de Sistemas"),
            p("CX", "Customer Experience Manager"),
        ]
    )
    assert [c["name"] for c in ranked] == [
        "Jefa TI", "CX", "Gerente", "Analista", "Asistente", "Fake",
    ]


def test_promotion_lookups_finish_after_the_investigation_not_before():
    """The account's provider lookups overlap the investigation; their writes
    land once it is done, and their message still reaches the ficha."""
    acc = _account()
    order: list[str] = []

    class _OverlappingProspect(_Prospect):
        def begin(self, ws, ruc, *, domain=None):
            targets.add(acc)
            order.append("begin")

            def pending():
                order.append("finish")
                acc.employee_count = 900  # the write the lookups bring back
                return ProspectOutcome(
                    company=acc, domain=acc.domain, needs_domain=False,
                    employees_found=3, message="Encontré 3 empleados.",
                )

            return ProspectOutcome(
                company=acc, domain=acc.domain, needs_domain=False,
                employees_found=0, message="", pending=pending,
            )

    targets = _Targets()
    consolidate = _Consolidate(targets)
    real = consolidate.execute
    consolidate.execute = lambda ws, cid, deep=False: (order.append("investigate"), real(ws, cid, deep=deep))[1]
    uc = EcSalesIntel(
        _Ec(), targets, _People(), _OverlappingProspect(None), consolidate,
        _Brief(targets), AccountScoringPolicy(),
    )

    intel = uc.execute("ws1", _RUC)

    assert order == ["begin", "investigate", "finish"]
    assert intel.status == "ok" and "Encontré 3 empleados." in intel.message
