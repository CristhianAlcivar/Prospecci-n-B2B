"""Forecast and goals of the commercial process.

A period is a month ("2026-12"), a quarter ("2026-Q4") or a year ("2026"),
always in business-local dates (Ecuador). For that period, per seller and for
the whole team:

- **meta**: the sum of the monthly targets that fall in the period;
- **ganado**: won projects whose close date falls in the period;
- **ponderado**: open projects whose *expected* close falls in the period,
  each weighted by its win probability (manual or the status default);
- **pronóstico** = ganado + ponderado; **mejor caso** = ganado + open at 100 %.

Projects carry their seller as free text (``SalesProject.owner``), so goals
are keyed by that same name. Amounts are summed as-is: the app works in one
currency (USD) and does no conversion.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from ...domain.clock import utcnow
from ...domain.entities.sales_project import SalesProject
from ...domain.entities.sales_target import SalesTarget
from ...domain.repositories.sales_project_repository import (
    SalesProjectFilter,
    SalesProjectRepository,
)
from ...domain.repositories.sales_target_repository import SalesTargetRepository
from ...domain.services.sales_process import BUSINESS_TZ, as_utc, business_today
from ...domain.value_objects.enums import ProjectStatus
from ..errors import ValidationError

_BULK_LIMIT = 10_000
_MAX_DEALS = 100
_MAX_OWNER = 200
_MAX_TARGET = 1_000_000_000_000  # sanity cap, not a business rule

_MONTH_RE = re.compile(r"^(\d{4})-(\d{1,2})$")
_QUARTER_RE = re.compile(r"^(\d{4})-[Qq]([1-4])$")
_YEAR_RE = re.compile(r"^(\d{4})$")


# --- period -----------------------------------------------------------
@dataclass(frozen=True)
class Period:
    key: str  # canonical: "2026-12" | "2026-Q4" | "2026"
    kind: str  # month | quarter | year
    year: int
    months: tuple[int, ...]  # 1-12, in order

    @property
    def start(self) -> date:
        return date(self.year, self.months[0], 1)

    @property
    def end(self) -> date:
        """Last day of the period (inclusive)."""
        last = self.months[-1]
        if last == 12:
            return date(self.year, 12, 31)
        return date.fromordinal(date(self.year, last + 1, 1).toordinal() - 1)

    def contains(self, day: date | None) -> bool:
        return day is not None and self.start <= day <= self.end

    def shift(self, step: int) -> "Period":
        """The previous (-1) / next (+1) period of the same kind."""
        if self.kind == "year":
            return parse_period(str(self.year + step))
        size = len(self.months)
        index = self.year * 12 + self.months[0] - 1 + step * size
        year, month0 = divmod(index, 12)
        if self.kind == "quarter":
            return parse_period(f"{year}-Q{month0 // 3 + 1}")
        return parse_period(f"{year}-{month0 + 1:02d}")


def parse_period(raw: str | None, *, today: date | None = None) -> Period:
    """``None``/empty = the current month."""
    value = (raw or "").strip()
    if not value:
        today = today or date.today()
        value = f"{today.year}-{today.month:02d}"
    if m := _MONTH_RE.match(value):
        year, month = int(m.group(1)), int(m.group(2))
        if not 1 <= month <= 12:
            raise ValidationError(f"Mes no válido: {value}.")
        return Period(f"{year}-{month:02d}", "month", _year(year), (month,))
    if m := _QUARTER_RE.match(value):
        year, q = int(m.group(1)), int(m.group(2))
        first = (q - 1) * 3 + 1
        return Period(f"{year}-Q{q}", "quarter", _year(year), (first, first + 1, first + 2))
    if m := _YEAR_RE.match(value):
        year = int(m.group(1))
        return Period(str(year), "year", _year(year), tuple(range(1, 13)))
    raise ValidationError(
        f"Período no válido: {value}. Usa AAAA-MM (mes), AAAA-Qn (trimestre) o AAAA (año)."
    )


def _year(year: int) -> int:
    if not 2000 <= year <= 2100:
        raise ValidationError(f"Año fuera de rango: {year}.")
    return year


def _local_day(value: datetime | None) -> date | None:
    value = as_utc(value)
    return value.astimezone(BUSINESS_TZ).date() if value else None


def close_day(project: SalesProject) -> date | None:
    """The day a CLOSED project counts in: when it was closed; else (a
    project created straight as "en ejecución") its expected close, else
    its creation day."""
    return (
        _local_day(project.closed_at)
        or project.expected_close_date
        or _local_day(project.created_at)
    )


# --- result -----------------------------------------------------------
@dataclass
class ForecastLine:
    """Totals of one seller (or of the team) over the period."""

    owner: str
    target: float = 0.0
    won: float = 0.0
    weighted: float = 0.0
    open_amount: float = 0.0
    won_count: int = 0
    lost_count: int = 0
    open_count: int = 0

    @property
    def forecast(self) -> float:
        return self.won + self.weighted

    @property
    def best_case(self) -> float:
        return self.won + self.open_amount

    @property
    def gap(self) -> float:
        """What is left to win to reach the goal (never negative)."""
        return max(0.0, self.target - self.won)

    @property
    def attainment(self) -> float | None:
        """Won / goal, as a ratio (1.0 = 100 %). None without a goal."""
        return self.won / self.target if self.target > 0 else None

    @property
    def forecast_attainment(self) -> float | None:
        return self.forecast / self.target if self.target > 0 else None

    @property
    def win_rate(self) -> float | None:
        closed = self.won_count + self.lost_count
        return self.won_count / closed if closed else None


@dataclass
class MonthLine:
    year: int
    month: int
    target: float = 0.0
    won: float = 0.0
    weighted: float = 0.0


@dataclass
class Forecast:
    period: Period
    previous: str
    next: str
    today: date
    team: ForecastLine
    owners: list[ForecastLine]
    months: list[MonthLine]
    deals: list[SalesProject]  # open, expected to close in the period
    slipped: list[SalesProject]  # open, expected close already past
    undated_count: int = 0
    undated_amount: float = 0.0
    avg_won_deal: float | None = None
    avg_cycle_days: float | None = None
    sellers: list[str] = field(default_factory=list)  # who can own a goal


# --- use case ---------------------------------------------------------
class SalesForecast:
    def __init__(
        self,
        projects: SalesProjectRepository,
        targets: SalesTargetRepository,
        users=None,  # UserRepository-like: list_by_workspace(ws) -> [User]
    ) -> None:
        self._projects = projects
        self._targets = targets
        self._users = users

    def forecast(
        self, workspace_id: str, period: str | None = None, *, now: datetime | None = None
    ) -> Forecast:
        now = now or utcnow()
        today = business_today(now)
        p = parse_period(period, today=today)
        projects = self._projects.list(
            SalesProjectFilter(workspace_id=workspace_id, limit=_BULK_LIMIT)
        )
        targets = [
            t for t in self._targets.list(workspace_id, year=p.year) if t.month in p.months
        ]

        lines: dict[str, ForecastLine] = {}

        def line(owner: str) -> ForecastLine:
            if owner not in lines:
                lines[owner] = ForecastLine(owner=owner)
            return lines[owner]

        months = {m: MonthLine(year=p.year, month=m) for m in p.months}
        for t in targets:
            line(t.owner).target += t.amount
            months[t.month].target += t.amount

        deals: list[SalesProject] = []
        slipped: list[SalesProject] = []
        undated_count, undated_amount = 0, 0.0
        won_amounts: list[float] = []
        cycles: list[int] = []
        for proj in projects:
            owner = proj.owner or ""
            amount = proj.amount or 0.0
            if proj.is_open:
                due = proj.expected_close_date
                if due is None:
                    undated_count += 1
                    undated_amount += amount
                    continue
                if due < today:
                    slipped.append(proj)
                if p.contains(due):
                    ln = line(owner)
                    ln.open_count += 1
                    ln.open_amount += amount
                    ln.weighted += proj.weighted_amount
                    months[due.month].weighted += proj.weighted_amount
                    deals.append(proj)
                continue
            day = close_day(proj)
            if not p.contains(day):
                continue
            if proj.is_won:
                ln = line(owner)
                ln.won_count += 1
                ln.won += amount
                months[day.month].won += amount
                if proj.amount:
                    won_amounts.append(proj.amount)
                created = _local_day(proj.created_at)
                if created and day >= created:
                    cycles.append((day - created).days)
            elif proj.status == ProjectStatus.PERDIDO.value:
                line(owner).lost_count += 1

        team = ForecastLine(owner="")
        for ln in lines.values():
            for attr in (
                "target",
                "won",
                "weighted",
                "open_amount",
                "won_count",
                "lost_count",
                "open_count",
            ):
                setattr(team, attr, getattr(team, attr) + getattr(ln, attr))

        sellers = self._sellers(workspace_id)
        for name in sellers:
            line(name)  # every seller shows up, even with nothing yet
        owners = sorted(
            lines.values(),
            key=lambda ln: (ln.owner == "", -ln.target, -ln.forecast, ln.owner.lower()),
        )
        # "Sin responsable" only when it carries something.
        owners = [
            ln
            for ln in owners
            if ln.owner or ln.target or ln.won or ln.open_count or ln.lost_count
        ]

        deals.sort(key=lambda d: (-d.weighted_amount, d.expected_close_date or today))
        slipped.sort(key=lambda d: (d.expected_close_date or today, -(d.amount or 0.0)))
        return Forecast(
            period=p,
            previous=p.shift(-1).key,
            next=p.shift(1).key,
            today=today,
            team=team,
            owners=owners,
            months=list(months.values()),
            deals=deals[:_MAX_DEALS],
            slipped=slipped[:_MAX_DEALS],
            undated_count=undated_count,
            undated_amount=undated_amount,
            avg_won_deal=(sum(won_amounts) / len(won_amounts)) if won_amounts else None,
            avg_cycle_days=(sum(cycles) / len(cycles)) if cycles else None,
            sellers=sellers,
        )

    # --- goals ------------------------------------------------------
    def list_targets(self, workspace_id: str, year: int) -> list[SalesTarget]:
        return self._targets.list(workspace_id, year=_year(year))

    def set_target(
        self,
        workspace_id: str,
        *,
        owner: str,
        year: int,
        month: int,
        amount: float | None,
        currency: str | None = None,
        actor: str = "",
    ) -> SalesTarget | None:
        """Upsert the goal of ``owner`` for that month; ``amount`` None or 0
        removes it (returns None)."""
        owner = (owner or "").strip()
        if not owner:
            raise ValidationError("La meta necesita un responsable.")
        if len(owner) > _MAX_OWNER:
            raise ValidationError(f"El responsable admite como máximo {_MAX_OWNER} caracteres.")
        year = _year(year)
        if not 1 <= month <= 12:
            raise ValidationError(f"Mes no válido: {month}.")
        if amount is None or amount == 0:
            self._targets.delete(workspace_id, owner, year, month)
            return None
        if amount < 0:
            raise ValidationError("La meta no puede ser negativa.")
        if amount > _MAX_TARGET:
            raise ValidationError("La meta es demasiado grande.")
        cur = (currency or "USD").strip().upper()
        if len(cur) != 3 or not cur.isalpha():
            raise ValidationError("La moneda debe ser un código de 3 letras (p. ej. USD).")
        return self._targets.upsert(
            SalesTarget(
                workspace_id=workspace_id,
                owner=owner,
                year=year,
                month=month,
                amount=float(amount),
                currency=cur,
                updated_by=actor,
                updated_at=utcnow(),
            )
        )

    def _sellers(self, workspace_id: str) -> list[str]:
        if self._users is None:
            return []
        names = [
            (u.full_name or "").strip()
            for u in self._users.list_by_workspace(workspace_id)
            if getattr(u, "is_active", True)
        ]
        return sorted({n for n in names if n}, key=str.lower)


def group_targets(targets: list[SalesTarget]) -> dict[str, dict[int, float]]:
    """{owner: {month: amount}} — the shape the goals grid edits."""
    grid: dict[str, dict[int, float]] = defaultdict(dict)
    for t in targets:
        grid[t.owner][t.month] = t.amount
    return dict(grid)
