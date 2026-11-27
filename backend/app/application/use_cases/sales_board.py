"""Read side of the commercial process: the stage board, the KPI summary and
one account's full follow-up view.

Everything is loaded IN BULK per workspace (accounts, latest activity per
account, pending tasks, projects) and grouped in memory — never one query per
account card.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ...domain.clock import utcnow
from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.sales_project import SalesProject
from ...domain.entities.sales_task import SalesTask
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ...domain.repositories.sales_project_repository import (
    SalesProjectFilter,
    SalesProjectRepository,
)
from ...domain.repositories.sales_task_repository import (
    SalesTaskFilter,
    SalesTaskRepository,
)
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.services.sales_process import (
    OPEN_STAGES,
    STAGES,
    activity_label,
    as_utc,
)
from ...domain.value_objects.enums import ProjectStatus, SalesStage, TaskStatus
from .sales_followup import in_window, task_window
from .sales_stage import require_company

BOARD_LIMIT = 1000  # hard cap: the board is a working view, not an export
_BULK_LIMIT = 10_000
_SUMMARY_SNIPPET = 140


@dataclass
class AccountCard:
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
    next_task: SalesTask | None
    pending_tasks: int
    overdue_tasks: int
    open_projects: int
    pipeline_amount: float


@dataclass
class AccountSales:
    card: AccountCard
    activities: list[SalesActivity] = field(default_factory=list)
    tasks: list[SalesTask] = field(default_factory=list)
    projects: list[SalesProject] = field(default_factory=list)


@dataclass
class StageColumn:
    key: str
    count: int = 0
    pipeline_amount: float = 0.0


def _stage_since(company: TargetCompany) -> datetime:
    """When the account entered its current stage. A derived stage has no
    explicit date: "contacto" dates from the contact mark, the rest from
    discovery."""
    if company.stage_changed_at:
        return company.stage_changed_at
    if company.stage == SalesStage.CONTACTO.value and company.contacted_at:
        return company.contacted_at
    return company.discovered_at


def _snippet(activity: SalesActivity) -> str:
    text = " ".join(activity.summary.split())
    if len(text) > _SUMMARY_SNIPPET:
        text = text[: _SUMMARY_SNIPPET - 1].rstrip() + "…"
    return f"{activity_label(activity.type)}: {text}"


def build_card(
    company: TargetCompany,
    *,
    last_activity: SalesActivity | None,
    pending_tasks: list[SalesTask],
    projects: list[SalesProject],
    now: datetime,
) -> AccountCard:
    """``pending_tasks`` must come ordered by due date (undated last)."""
    since = as_utc(_stage_since(company))
    open_projects = [p for p in projects if p.is_open]
    return AccountCard(
        company_id=company.id,
        name=company.name,
        domain=company.domain,
        industry=company.industry,
        sales_stage=company.stage,
        stage_changed_at=company.stage_changed_at,
        days_in_stage=max(0, (as_utc(now) - since).days) if since else 0,
        lost_reason=company.lost_reason,
        fit_score=company.fit_score,
        contacted_at=company.contacted_at,
        last_activity_at=last_activity.occurred_at if last_activity else None,
        last_activity_summary=_snippet(last_activity) if last_activity else "",
        next_task=pending_tasks[0] if pending_tasks else None,
        pending_tasks=len(pending_tasks),
        overdue_tasks=sum(1 for t in pending_tasks if t.overdue(now)),
        open_projects=len(open_projects),
        pipeline_amount=float(sum(p.amount or 0.0 for p in open_projects)),
    )


def _board_order(card: AccountCard) -> tuple:
    """Overdue follow-ups first, then most recent activity, untouched last."""
    last = card.last_activity_at
    return (
        card.overdue_tasks == 0,
        last is None,
        -(as_utc(last).timestamp()) if last else 0.0,
        card.name.lower(),
    )


def _task_order(task: SalesTask) -> tuple:
    """Pending first by due date (undated last); then done, latest first."""
    if task.is_pending:
        due = as_utc(task.due_at)
        return (0, due is None, due.timestamp() if due else 0.0)
    done = as_utc(task.done_at)
    return (1, done is None, -(done.timestamp()) if done else 0.0)


class SalesBoard:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        activities: SalesActivityRepository,
        tasks: SalesTaskRepository,
        projects: SalesProjectRepository,
    ) -> None:
        self._companies = companies
        self._activities = activities
        self._tasks = tasks
        self._projects = projects

    def board(
        self, workspace_id: str, *, search: str | None = None, now: datetime | None = None
    ) -> tuple[list[StageColumn], list[AccountCard]]:
        now = now or utcnow()
        companies = self._companies.list(
            TargetCompanyFilter(
                workspace_id=workspace_id,
                search=(search or "").strip() or None,
                limit=BOARD_LIMIT,
            )
        )
        latest = self._activities.latest_by_company(workspace_id)
        pending = self._pending_by_company(workspace_id)
        projects = self._projects_by_company(workspace_id)
        cards = [
            build_card(
                c,
                last_activity=latest.get(c.id),
                pending_tasks=pending.get(c.id, []),
                projects=projects.get(c.id, []),
                now=now,
            )
            for c in companies
        ]
        cards.sort(key=_board_order)
        columns = {key: StageColumn(key=key) for key in STAGES}
        for card in cards:
            column = columns[card.sales_stage]
            column.count += 1
            column.pipeline_amount += card.pipeline_amount
        return list(columns.values()), cards

    def summary(self, workspace_id: str, *, now: datetime | None = None) -> dict:
        now = now or utcnow()
        by_stage = self._companies.stage_counts(workspace_id)
        pending = self._tasks.list(
            SalesTaskFilter(
                workspace_id=workspace_id,
                status=TaskStatus.PENDIENTE.value,
                limit=_BULK_LIMIT,
            )
        )
        today = task_window("today", now)
        week = task_window("week", now)
        projects = self._projects.list(
            SalesProjectFilter(workspace_id=workspace_id, limit=_BULK_LIMIT)
        )
        return {
            "accounts_by_stage": by_stage,
            "open_accounts": sum(by_stage.get(s, 0) for s in OPEN_STAGES),
            "won_accounts": by_stage.get(SalesStage.GANADA.value, 0),
            "lost_accounts": by_stage.get(SalesStage.PERDIDA.value, 0),
            "tasks_overdue": sum(1 for t in pending if t.overdue(now)),
            "tasks_today": sum(1 for t in pending if in_window(t, *today)),
            "tasks_week": sum(1 for t in pending if in_window(t, *week)),
            "tasks_pending": len(pending),
            "activities_7d": self._activities.count_since(
                workspace_id, as_utc(now) - timedelta(days=7)
            ),
            "pipeline_amount": float(sum(p.amount or 0.0 for p in projects if p.is_open)),
            "won_amount": float(sum(p.amount or 0.0 for p in projects if p.is_won)),
            "open_projects": sum(1 for p in projects if p.is_open),
            "active_projects": sum(
                1 for p in projects if p.status == ProjectStatus.EN_EJECUCION.value
            ),
        }

    def card(
        self, workspace_id: str, company: TargetCompany, *, now: datetime | None = None
    ) -> AccountCard:
        return self.account(workspace_id, company.id, now=now, company=company).card

    def account(
        self,
        workspace_id: str,
        company_id: str,
        *,
        now: datetime | None = None,
        company: TargetCompany | None = None,
    ) -> AccountSales:
        now = now or utcnow()
        company = company or require_company(self._companies, workspace_id, company_id)
        activities = self._activities.list_by_company(company.id)
        tasks = self._tasks.list(
            SalesTaskFilter(workspace_id=workspace_id, company_id=company.id)
        )
        projects = self._projects.list(
            SalesProjectFilter(workspace_id=workspace_id, company_id=company.id)
        )
        card = build_card(
            company,
            last_activity=activities[0] if activities else None,
            pending_tasks=[t for t in tasks if t.is_pending],
            projects=projects,
            now=now,
        )
        return AccountSales(
            card=card,
            activities=activities,
            tasks=sorted(tasks, key=_task_order),
            projects=projects,
        )

    # --- bulk loaders -----------------------------------------------
    def _pending_by_company(self, workspace_id: str) -> dict[str, list[SalesTask]]:
        grouped: dict[str, list[SalesTask]] = defaultdict(list)
        for task in self._tasks.list(
            SalesTaskFilter(
                workspace_id=workspace_id,
                status=TaskStatus.PENDIENTE.value,
                limit=_BULK_LIMIT,
            )
        ):
            grouped[task.company_id].append(task)  # stays ordered by due date
        return grouped

    def _projects_by_company(self, workspace_id: str) -> dict[str, list[SalesProject]]:
        grouped: dict[str, list[SalesProject]] = defaultdict(list)
        for project in self._projects.list(
            SalesProjectFilter(workspace_id=workspace_id, limit=_BULK_LIMIT)
        ):
            grouped[project.company_id].append(project)
        return grouped
