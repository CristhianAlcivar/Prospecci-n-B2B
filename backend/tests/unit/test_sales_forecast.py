"""Forecast rules: periods, win probability and the per-seller math."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app.application.errors import ValidationError
from app.application.use_cases.sales_forecast import SalesForecast, parse_period
from app.domain.entities.sales_project import SalesProject
from app.domain.entities.sales_target import SalesTarget
from app.domain.services.sales_process import win_probability


# --- periods ------------------------------------------------------------
def test_parse_period_kinds_and_bounds():
    m = parse_period("2026-2")
    assert (m.key, m.kind, m.start, m.end) == ("2026-02", "month", date(2026, 2, 1), date(2026, 2, 28))
    q = parse_period("2026-q4")
    assert (q.key, q.months, q.end) == ("2026-Q4", (10, 11, 12), date(2026, 12, 31))
    y = parse_period("2026")
    assert (y.start, y.end) == (date(2026, 1, 1), date(2026, 12, 31))
    assert parse_period(None, today=date(2026, 12, 1)).key == "2026-12"


def test_period_shift_crosses_years():
    assert parse_period("2026-12").shift(1).key == "2027-01"
    assert parse_period("2026-01").shift(-1).key == "2025-12"
    assert parse_period("2026-Q1").shift(-1).key == "2025-Q4"
    assert parse_period("2026").shift(1).key == "2027"


@pytest.mark.parametrize("raw", ["2026-13", "2026-Q5", "26", "1999", "dic"])
def test_parse_period_rejects_garbage(raw):
    with pytest.raises(ValidationError):
        parse_period(raw)


# --- probability --------------------------------------------------------
def test_win_probability_defaults_override_and_closed():
    assert win_probability("oportunidad") == 10
    assert win_probability("negociacion") == 70
    assert win_probability("propuesta", 55) == 55
    assert win_probability("ganado", 5) == 100  # closed statuses ignore the override
    assert win_probability("perdido", 90) == 0


# --- math ---------------------------------------------------------------
class _Projects:
    def __init__(self, items):
        self.items = items

    def list(self, flt):
        return self.items


class _Targets:
    def __init__(self, items):
        self.items = items

    def list(self, workspace_id, *, year=None):
        return [t for t in self.items if year is None or t.year == year]


def _p(**kw) -> SalesProject:
    base = dict(workspace_id="ws", company_id="c", name="x", owner="Ana")
    base.update(kw)
    return SalesProject(**base)


NOW = datetime(2026, 11, 15, 15, tzinfo=timezone.utc)


def test_forecast_per_owner_and_team():
    projects = [
        # won in Nov (closed_at), counts as won
        _p(status="ganado", amount=10_000, created_at=datetime(2026, 10, 1, 15, tzinfo=timezone.utc),
           closed_at=datetime(2026, 11, 3, 15, tzinfo=timezone.utc)),
        # open, closes in Nov: 70 % of 20k
        _p(status="negociacion", amount=20_000, expected_close_date=date(2026, 11, 28)),
        # open with manual probability: 50 % of 4k, Luis
        _p(status="propuesta", amount=4_000, probability=50, owner="Luis",
           expected_close_date=date(2026, 11, 20)),
        # lost in Nov
        _p(status="perdido", amount=8_000, closed_at=datetime(2026, 11, 5, 15, tzinfo=timezone.utc)),
        # slipped: past expected close, outside the period
        _p(status="oportunidad", amount=1_000, expected_close_date=date(2026, 10, 1)),
        # undated
        _p(status="oportunidad", amount=3_000),
        # won in another month: ignored
        _p(status="ganado", amount=99_000, closed_at=datetime(2026, 9, 1, tzinfo=timezone.utc)),
    ]
    targets = [
        SalesTarget(workspace_id="ws", owner="Ana", year=2026, month=11, amount=40_000),
        SalesTarget(workspace_id="ws", owner="Luis", year=2026, month=11, amount=10_000),
        SalesTarget(workspace_id="ws", owner="Ana", year=2026, month=12, amount=50_000),
    ]
    f = SalesForecast(_Projects(projects), _Targets(targets)).forecast("ws", "2026-11", now=NOW)

    ana = next(o for o in f.owners if o.owner == "Ana")
    assert (ana.target, ana.won, ana.weighted) == (40_000, 10_000, 14_000)
    assert ana.forecast == 24_000 and ana.best_case == 30_000 and ana.gap == 30_000
    assert ana.attainment == 0.25 and ana.win_rate == 0.5
    luis = next(o for o in f.owners if o.owner == "Luis")
    assert (luis.target, luis.won, luis.weighted) == (10_000, 0, 2_000)

    assert f.team.target == 50_000 and f.team.won == 10_000 and f.team.weighted == 16_000
    assert [d.amount for d in f.deals] == [20_000, 4_000]  # by weighted amount
    assert [d.amount for d in f.slipped] == [1_000]
    assert (f.undated_count, f.undated_amount) == (1, 3_000)
    assert f.avg_won_deal == 10_000 and f.avg_cycle_days == 33
    assert (f.previous, f.next) == ("2026-10", "2026-12")


def test_quarter_sums_months():
    targets = [
        SalesTarget(workspace_id="ws", owner="Ana", year=2026, month=m, amount=1_000)
        for m in (9, 10, 11, 12)
    ]
    f = SalesForecast(_Projects([]), _Targets(targets)).forecast("ws", "2026-Q4", now=NOW)
    assert f.team.target == 3_000
    assert [m.target for m in f.months] == [1_000, 1_000, 1_000]
