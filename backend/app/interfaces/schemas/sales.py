"""API models of the commercial process (stages, follow-up, projects).

Catalogue values travel as plain strings and are validated by the use cases,
so an off-catalogue value answers 422 with a readable Spanish message.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from ...application.use_cases.sales_board import AccountCard
from ...application.use_cases.sales_note import NoteInterpretation
from ...domain.clock import utcnow
from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.sales_project import SalesProject
from ...domain.entities.sales_task import SalesTask


# --- objects --------------------------------------------------------
class ActivityOut(BaseModel):
    id: str
    company_id: str
    company_name: str
    project_id: str | None
    type: str
    summary: str
    outcome: str | None
    contact_name: str | None
    occurred_at: datetime
    created_by: str
    created_at: datetime

    @classmethod
    def from_entity(cls, a: SalesActivity, *, company_name: str = "") -> "ActivityOut":
        return cls(
            id=a.id,
            company_id=a.company_id,
            company_name=company_name,
            project_id=a.project_id,
            type=a.type,
            summary=a.summary,
            outcome=a.outcome,
            contact_name=a.contact_name,
            occurred_at=a.occurred_at,
            created_by=a.created_by,
            created_at=a.created_at,
        )


class TaskOut(BaseModel):
    id: str
    company_id: str
    company_name: str
    project_id: str | None
    title: str
    due_at: datetime | None
    status: str
    overdue: bool
    done_at: datetime | None
    assigned_to: str
    created_by: str
    created_at: datetime

    @classmethod
    def from_entity(
        cls, t: SalesTask, *, company_name: str = "", now: datetime | None = None
    ) -> "TaskOut":
        return cls(
            id=t.id,
            company_id=t.company_id,
            company_name=company_name,
            project_id=t.project_id,
            title=t.title,
            due_at=t.due_at,
            status=t.status,
            overdue=t.overdue(now or utcnow()),
            done_at=t.done_at,
            assigned_to=t.assigned_to,
            created_by=t.created_by,
            created_at=t.created_at,
        )


class ProjectOut(BaseModel):
    id: str
    company_id: str
    company_name: str
    name: str
    description: str
    status: str
    amount: float | None
    currency: str
    expected_close_date: date | None
    start_date: date | None
    end_date: date | None
    owner: str
    probability: int | None  # manual override; None = status default
    win_probability: int  # effective value used by the forecast
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None

    @classmethod
    def from_entity(cls, p: SalesProject, *, company_name: str = "") -> "ProjectOut":
        return cls(
            id=p.id,
            company_id=p.company_id,
            company_name=company_name,
            name=p.name,
            description=p.description,
            status=p.status,
            amount=p.amount,
            currency=p.currency,
            expected_close_date=p.expected_close_date,
            start_date=p.start_date,
            end_date=p.end_date,
            owner=p.owner,
            probability=p.probability,
            win_probability=p.win_probability,
            created_at=p.created_at,
            updated_at=p.updated_at,
            closed_at=p.closed_at,
        )


class NextTaskOut(BaseModel):
    id: str
    title: str
    due_at: datetime | None
    overdue: bool


class AccountCardOut(BaseModel):
    company_id: str
    name: str
    domain: str
    industry: str | None
    sales_stage: str
    stage_changed_at: datetime | None
    days_in_stage: int
    lost_reason: str
    fit_score: int | None
    contacted_at: datetime | None
    last_activity_at: datetime | None
    last_activity_summary: str
    next_task: NextTaskOut | None
    pending_tasks: int
    overdue_tasks: int
    open_projects: int
    pipeline_amount: float

    @classmethod
    def from_card(cls, c: AccountCard, *, now: datetime | None = None) -> "AccountCardOut":
        task = c.next_task
        return cls(
            company_id=c.company_id,
            name=c.name,
            domain=c.domain,
            industry=c.industry,
            sales_stage=c.sales_stage,
            stage_changed_at=c.stage_changed_at,
            days_in_stage=c.days_in_stage,
            lost_reason=c.lost_reason,
            fit_score=c.fit_score,
            contacted_at=c.contacted_at,
            last_activity_at=c.last_activity_at,
            last_activity_summary=c.last_activity_summary,
            next_task=(
                NextTaskOut(
                    id=task.id,
                    title=task.title,
                    due_at=task.due_at,
                    overdue=task.overdue(now or utcnow()),
                )
                if task
                else None
            ),
            pending_tasks=c.pending_tasks,
            overdue_tasks=c.overdue_tasks,
            open_projects=c.open_projects,
            pipeline_amount=c.pipeline_amount,
        )


# --- board / summary / account ------------------------------------------
class StageColumnOut(BaseModel):
    key: str
    count: int
    pipeline_amount: float


class SalesBoardOut(BaseModel):
    stages: list[StageColumnOut]
    accounts: list[AccountCardOut]


class SalesSummaryOut(BaseModel):
    accounts_by_stage: dict[str, int]
    open_accounts: int
    won_accounts: int
    lost_accounts: int
    tasks_overdue: int
    tasks_today: int
    tasks_week: int
    tasks_pending: int
    activities_7d: int
    pipeline_amount: float
    won_amount: float
    open_projects: int
    active_projects: int


class AccountSalesOut(BaseModel):
    account: AccountCardOut
    activities: list[ActivityOut]
    tasks: list[TaskOut]
    projects: list[ProjectOut]


# --- requests -------------------------------------------------------
class StageChangeRequest(BaseModel):
    stage: str
    note: str = Field(default="", max_length=1000)
    lost_reason: str = Field(default="", max_length=500)


class NextStepIn(BaseModel):
    title: str = Field(max_length=300)
    due_at: datetime | None = None


class ActivityCreateRequest(BaseModel):
    type: str
    summary: str = Field(min_length=1, max_length=2000)
    outcome: str | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    occurred_at: datetime | None = None
    project_id: str | None = None
    next_step: NextStepIn | None = None


class ActivityCreatedOut(BaseModel):
    activity: ActivityOut
    task: TaskOut | None


class TaskCreateRequest(BaseModel):
    title: str = Field(max_length=300)
    due_at: datetime | None = None
    project_id: str | None = None
    assigned_to: str | None = Field(default=None, max_length=200)


class TaskUpdateRequest(BaseModel):
    """Partial: only the fields SENT are applied (``model_fields_set``), so
    ``"due_at": null`` clears the date while omitting it keeps it."""

    title: str | None = Field(default=None, max_length=300)
    due_at: datetime | None = None
    status: str | None = None
    assigned_to: str | None = Field(default=None, max_length=200)


class ProjectCreateRequest(BaseModel):
    name: str = Field(max_length=300)
    description: str = ""
    status: str = "oportunidad"
    amount: float | None = None
    currency: str | None = None
    expected_close_date: date | None = None
    start_date: date | None = None
    end_date: date | None = None
    owner: str | None = Field(default=None, max_length=200)
    probability: int | None = None


class ProjectUpdateRequest(BaseModel):
    """Partial, like ``TaskUpdateRequest``."""

    name: str | None = Field(default=None, max_length=300)
    description: str | None = None
    status: str | None = None
    amount: float | None = None
    currency: str | None = None
    expected_close_date: date | None = None
    start_date: date | None = None
    end_date: date | None = None
    owner: str | None = Field(default=None, max_length=200)
    probability: int | None = None


class InterpretRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class InterpretOut(BaseModel):
    type: str
    summary: str
    outcome: str | None
    contact_name: str | None
    suggested_stage: str | None
    next_step: NextStepIn | None
    source: str  # llm | heuristic

    @classmethod
    def from_result(cls, r: NoteInterpretation) -> "InterpretOut":
        return cls(
            type=r.type,
            summary=r.summary,
            outcome=r.outcome,
            contact_name=r.contact_name,
            suggested_stage=r.suggested_stage,
            next_step=(
                NextStepIn(title=r.next_step_title, due_at=r.next_step_due)
                if r.next_step_title
                else None
            ),
            source=r.source,
        )


# --- forecast and goals ---------------------------------------------
class ForecastLineOut(BaseModel):
    owner: str  # "" = sin responsable (in ``owners``) / the team (in ``team``)
    target: float
    won: float
    weighted: float
    forecast: float
    best_case: float
    open_amount: float
    gap: float
    attainment: float | None  # ratio, 1.0 = 100 %
    forecast_attainment: float | None
    won_count: int
    lost_count: int
    open_count: int
    win_rate: float | None

    @classmethod
    def from_line(cls, ln) -> "ForecastLineOut":
        return cls(
            owner=ln.owner,
            target=ln.target,
            won=ln.won,
            weighted=ln.weighted,
            forecast=ln.forecast,
            best_case=ln.best_case,
            open_amount=ln.open_amount,
            gap=ln.gap,
            attainment=ln.attainment,
            forecast_attainment=ln.forecast_attainment,
            won_count=ln.won_count,
            lost_count=ln.lost_count,
            open_count=ln.open_count,
            win_rate=ln.win_rate,
        )


class ForecastMonthOut(BaseModel):
    year: int
    month: int
    target: float
    won: float
    weighted: float


class ForecastPeriodOut(BaseModel):
    key: str
    kind: str
    start: date
    end: date
    previous: str
    next: str


class ForecastOut(BaseModel):
    period: ForecastPeriodOut
    today: date
    team: ForecastLineOut
    owners: list[ForecastLineOut]
    months: list[ForecastMonthOut]
    deals: list[ProjectOut]
    slipped: list[ProjectOut]
    undated_count: int
    undated_amount: float
    avg_won_deal: float | None
    avg_cycle_days: float | None
    sellers: list[str]
    default_probabilities: dict[str, int]


class TargetOut(BaseModel):
    owner: str
    year: int
    month: int
    amount: float
    currency: str
    updated_by: str
    updated_at: datetime


class TargetUpsertRequest(BaseModel):
    """``amount`` null or 0 removes the goal of that month."""

    owner: str = Field(min_length=1, max_length=200)
    year: int
    month: int
    amount: float | None = None
    currency: str | None = None
