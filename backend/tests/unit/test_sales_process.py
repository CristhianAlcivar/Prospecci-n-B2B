"""Unit tests for the commercial-process rules: stage derivation and moves,
task/project status side effects, and the quick-note interpreter (keyword
heuristic + LLM answer validation)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.application.errors import ValidationError
from app.application.use_cases.sales_note import InterpretSalesNote
from app.application.use_cases.sales_followup import task_window
from app.domain.entities.sales_activity import SalesActivity
from app.domain.entities.sales_project import SalesProject
from app.domain.entities.sales_task import SalesTask
from app.domain.entities.target_company import TargetCompany
from app.domain.services.sales_note import (
    detect_due_date,
    forward_only,
    fold,
    interpret_note,
)
from app.domain.services.sales_process import derive_stage

# Tuesday 2026-11-17 10:00 in Ecuador.
NOW = datetime(2026, 11, 17, 15, 0, tzinfo=timezone.utc)


def _company(**kw) -> TargetCompany:
    return TargetCompany(workspace_id="ws", domain="acme.com", name="ACME", **kw)


# --- stage derivation ---------------------------------------------------
def test_derived_stage_follows_contact_then_qualification():
    assert derive_stage(contacted_at=NOW, status="review") == "contacto"
    assert derive_stage(contacted_at=None, status="qualified") == "calificacion"
    assert derive_stage(contacted_at=None, status="review") == "descubrimiento"
    assert _company(status="qualified").stage == "calificacion"


def test_explicit_stage_wins_over_derivation():
    c = _company(status="qualified", sales_stage="propuesta")
    assert c.stage == "propuesta"


# --- stage moves --------------------------------------------------------
def test_change_stage_returns_previous_and_stamps_date():
    c = _company()
    assert c.change_stage("calificacion", when=NOW) == "descubrimiento"
    assert c.sales_stage == "calificacion"
    assert c.stage_changed_at == NOW
    assert not c.is_contacted  # calificacion is still pre-contact


def test_same_stage_is_a_noop():
    c = _company(sales_stage="reunion", stage_changed_at=NOW - timedelta(days=3))
    assert c.change_stage("reunion") is None
    assert c.stage_changed_at == NOW - timedelta(days=3)


@pytest.mark.parametrize("stage", ["contacto", "reunion", "propuesta", "ganada", "perdida"])
def test_reaching_contact_or_beyond_marks_contacted(stage):
    c = _company()
    c.change_stage(stage, when=NOW)
    assert c.contacted_at == NOW


def test_moving_keeps_an_earlier_contact_date():
    earlier = NOW - timedelta(days=10)
    c = _company(contacted_at=earlier, sales_stage="contacto")
    c.change_stage("propuesta", when=NOW)
    assert c.contacted_at == earlier


def test_lost_reason_only_lives_in_perdida():
    c = _company(sales_stage="negociacion")
    c.change_stage("perdida", lost_reason="  Eligieron a otro proveedor  ")
    assert c.lost_reason == "Eligieron a otro proveedor"
    c.change_stage("negociacion", lost_reason="ignored")
    assert c.lost_reason == ""


def test_invalid_stage_raises():
    with pytest.raises(ValueError):
        _company().change_stage("cerrada")


def test_clear_contact_does_not_demote_a_derived_stage():
    c = _company(contacted_at=NOW)
    assert c.stage == "contacto"  # derived
    c.clear_contact()
    assert c.stage == "contacto"
    assert c.contacted_at is None


def test_stage_change_activity_summary():
    a = SalesActivity.stage_change(
        workspace_id="ws",
        company_id="c1",
        previous="descubrimiento",
        new="perdida",
        note="Sin presupuesto este año",
        lost_reason="Presupuesto",
    )
    assert a.type == "cambio_etapa"
    assert a.summary == "Descubrimiento → Perdida · Motivo: Presupuesto · Sin presupuesto este año"


# --- tasks / projects ---------------------------------------------------
def test_task_done_and_back_to_pending():
    t = SalesTask(workspace_id="ws", company_id="c1", title="x", due_at=NOW - timedelta(hours=1))
    assert t.overdue(NOW)
    t.set_status("hecha", when=NOW)
    assert t.done_at == NOW and not t.overdue(NOW)
    t.set_status("pendiente")
    assert t.done_at is None and t.overdue(NOW)


def test_task_without_date_is_never_overdue():
    assert not SalesTask(workspace_id="ws", company_id="c1", title="x").overdue(NOW)


def test_naive_due_date_is_read_as_utc():
    naive = (NOW - timedelta(minutes=5)).replace(tzinfo=None)
    t = SalesTask(workspace_id="ws", company_id="c1", title="x", due_at=naive)
    assert t.overdue(NOW)


def test_project_closed_at_follows_status():
    p = SalesProject(workspace_id="ws", company_id="c1", name="P")
    p.set_status("ganado", when=NOW)
    assert p.closed_at == NOW and p.is_won
    p.set_status("en_ejecucion")
    assert p.closed_at == NOW  # still closed (after ganado)
    p.set_status("entregado", when=NOW + timedelta(days=30))
    assert p.closed_at == NOW  # first closing date kept
    p.set_status("negociacion")
    assert p.closed_at is None and p.is_open


def test_task_windows_use_the_business_day():
    # 2026-11-18 03:00 UTC is still the 17th in Ecuador (22:00).
    late = datetime(2026, 11, 18, 3, 0, tzinfo=timezone.utc)
    start, end = task_window("today", late)
    assert start == datetime(2026, 11, 17, 5, 0, tzinfo=timezone.utc)
    assert end - start == timedelta(days=1)
    start, end = task_window("week", late)
    assert end - start == timedelta(days=7)


# --- heuristic interpreter ---------------------------------------------
def test_heuristic_reads_the_contract_example():
    d = interpret_note(
        "Llamé a Ana, le interesó, quiere propuesta el viernes",
        now=NOW,
        current_stage="contacto",
    )
    assert d.type == "llamada"
    assert d.outcome == "positivo"
    assert d.contact_name == "Ana"
    assert d.suggested_stage == "propuesta"
    assert d.next_step_title == "Enviar propuesta"
    # Friday 2026-11-20 at 10:00 Ecuador time.
    assert d.next_step_due == datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Le mandé un correo con la info", "email"),
        ("Tuvimos reunión por Zoom con TI", "reunion"),
        ("Le escribí por WhatsApp", "whatsapp"),
        ("Le envié un InMail por LinkedIn", "linkedin"),
        ("Envié la cotización actualizada", "propuesta"),
        ("Recordar que cambian de gerente en enero", "nota"),
    ],
)
def test_heuristic_activity_types(text, expected):
    assert interpret_note(text, now=NOW).type == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Llamé y no contestó", "sin_respuesta"),
        ("No le interesa por ahora", "negativo"),
        ("Lo va a pensar con su jefe", "neutral"),
        ("Le encantó la demo", "positivo"),
        ("Llamé a recepción", None),
    ],
)
def test_heuristic_outcomes(text, expected):
    assert interpret_note(text, now=NOW).outcome == expected


@pytest.mark.parametrize(
    "text, days",
    [
        ("hoy", 0),
        ("mañana", 1),
        ("pasado mañana", 2),
        ("en 3 días", 3),
        ("en dos semanas", 14),
        ("el viernes", 3),  # NOW is a Tuesday
        ("el martes", 7),  # same weekday = next week
        ("la próxima semana", 7),
    ],
)
def test_relative_due_dates(text, days):
    today = date(2026, 11, 17)
    assert detect_due_date(fold(text), today) == today + timedelta(days=days)


def test_morning_is_not_tomorrow():
    assert detect_due_date(fold("lo llamo por la mañana"), date(2026, 11, 17)) is None


def test_outreach_on_untouched_account_suggests_contacto():
    d = interpret_note("Llamé a recepción", now=NOW, current_stage="descubrimiento")
    assert d.suggested_stage == "contacto"


def test_suggestions_only_move_forward():
    assert forward_only("reunion", "propuesta") is None
    assert forward_only("propuesta", "reunion") == "propuesta"
    assert forward_only("propuesta", "ganada") is None  # closed: reopened by hand
    assert forward_only("inventada", "contacto") is None


# --- interpreter use case (LLM + fallback) ------------------------------
class _Repo:
    def __init__(self, company: TargetCompany) -> None:
        self._c = company

    def get(self, company_id):
        return self._c if company_id == self._c.id else None


class _LLM:
    name = "stub"

    def __init__(self, reply=None, error: Exception | None = None) -> None:
        self.reply, self.error, self.calls = reply, error, 0

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply


def _uc(llm, *, simulated=False, stage="contacto"):
    company = _company(sales_stage=stage)
    return InterpretSalesNote(_Repo(company), llm, llm_is_simulated=simulated), company


def test_llm_answer_is_used_and_validated():
    llm = _LLM(
        '```json\n{"type": "reunion", "summary": "Reunión con Ana", "outcome": "genial",'
        ' "contact_name": "Ana Pérez", "suggested_stage": "propuesta",'
        ' "next_step": {"title": "Enviar propuesta", "due_at": "2026-11-20T10:00:00-05:00"}}\n```'
    )
    uc, company = _uc(llm)
    r = uc.execute("ws", company.id, "Me reuní con Ana", now=NOW)
    assert r.source == "llm"
    assert r.type == "reunion"
    assert r.outcome is None  # off-catalogue value dropped
    assert r.contact_name == "Ana Pérez"
    assert r.suggested_stage == "propuesta"
    assert r.next_step_due == datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc)


def test_llm_off_catalogue_type_and_stage_are_dropped():
    llm = _LLM('{"type": "cambio_etapa", "summary": "x", "suggested_stage": "cerrada"}')
    uc, company = _uc(llm)
    r = uc.execute("ws", company.id, "Llamé a Ana", now=NOW)
    assert r.source == "llm"
    assert r.type == "llamada"  # system-only type rejected -> heuristic
    assert r.suggested_stage is None


@pytest.mark.parametrize(
    "llm",
    [_LLM("no tengo JSON para ti"), _LLM(error=RuntimeError("timeout"))],
)
def test_llm_failure_falls_back_to_heuristic(llm):
    uc, company = _uc(llm)
    r = uc.execute("ws", company.id, "Llamé a Ana, quiere propuesta", now=NOW)
    assert r.source == "heuristic"
    assert r.type == "llamada"


def test_simulated_llm_is_not_called():
    llm = _LLM('{"type": "email", "summary": "x"}')
    uc, company = _uc(llm, simulated=True)
    r = uc.execute("ws", company.id, "Llamé a Ana", now=NOW)
    assert llm.calls == 0 and r.source == "heuristic"


def test_empty_note_is_rejected():
    uc, company = _uc(_LLM("{}"))
    with pytest.raises(ValidationError):
        uc.execute("ws", company.id, "   ", now=NOW)
