"""Follow-up of an account: activities (what happened) and tasks (what has to
happen next).

Logging an activity can carry a ``next_step`` that becomes a pending task in
the same call — the "¿y ahora qué?" a seller answers right after a call. An
activity never moves the account's stage by itself: the seller decides that
(the note interpreter may only SUGGEST it).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from ...domain.clock import utcnow
from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.sales_task import SalesTask
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ...domain.repositories.sales_project_repository import SalesProjectRepository
from ...domain.repositories.sales_task_repository import (
    SalesTaskFilter,
    SalesTaskRepository,
)
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.sales_process import (
    OUTCOMES,
    TASK_STATUSES,
    USER_ACTIVITY_TYPES,
    as_utc,
    business_day_start,
    business_today,
)
from ...domain.value_objects.enums import TaskStatus
from ..errors import NotFoundError, ValidationError
from .sales_stage import require_company

_MAX_SUMMARY = 2000
_MAX_TITLE = 300
_MAX_NAME = 200
TASK_SCOPES = ("overdue", "today", "week", "all")


@dataclass
class NextStep:
    title: str
    due_at: datetime | None = None


def require_project_of(
    projects: SalesProjectRepository,
    workspace_id: str,
    company_id: str,
    project_id: str | None,
) -> str | None:
    """A project referenced by an activity/task must belong to the SAME
    account (422 otherwise — it is a bad reference, not a missing page)."""
    if not project_id:
        return None
    project = projects.get(project_id)
    if (
        project is None
        or project.workspace_id != workspace_id
        or project.company_id != company_id
    ):
        raise ValidationError("El proyecto indicado no pertenece a esta cuenta.")
    return project.id


def _clean_title(title: str | None) -> str:
    value = (title or "").strip()
    if not value:
        raise ValidationError("La tarea necesita un título.")
    if len(value) > _MAX_TITLE:
        raise ValidationError(f"El título admite como máximo {_MAX_TITLE} caracteres.")
    return value


def _clean_name(value: str | None) -> str:
    return (value or "").strip()[:_MAX_NAME]


def task_window(scope: str, now: datetime) -> tuple[datetime | None, datetime | None]:
    """``[start, end)`` of a scope on the business clock (``overdue`` = before
    now). ``week`` = the next 7 days, today included."""
    today_start = business_day_start(business_today(now))
    if scope == "overdue":
        return None, as_utc(now)
    if scope == "today":
        return today_start, today_start + timedelta(days=1)
    if scope == "week":
        return today_start, today_start + timedelta(days=7)
    return None, None


def in_window(task: SalesTask, start: datetime | None, end: datetime | None) -> bool:
    if start is None and end is None:
        return True
    if task.due_at is None:
        return False
    due = as_utc(task.due_at)
    return (start is None or due >= start) and (end is None or due < end)


class SalesActivities:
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

    def log(
        self,
        workspace_id: str,
        company_id: str,
        *,
        type: str,
        summary: str,
        outcome: str | None = None,
        contact_name: str | None = None,
        occurred_at: datetime | None = None,
        project_id: str | None = None,
        next_step: NextStep | None = None,
        actor: str = "",
    ) -> tuple[SalesActivity, SalesTask | None]:
        company = require_company(self._companies, workspace_id, company_id)
        kind = (type or "").strip().lower()
        if kind not in USER_ACTIVITY_TYPES:
            raise ValidationError(
                f"Tipo de actividad no válido: {type}. Usa uno de: "
                f"{', '.join(USER_ACTIVITY_TYPES)}."
            )
        text = (summary or "").strip()
        if not text:
            raise ValidationError("Describe brevemente la actividad.")
        if len(text) > _MAX_SUMMARY:
            raise ValidationError(f"El resumen admite como máximo {_MAX_SUMMARY} caracteres.")
        result = (outcome or "").strip().lower() or None
        if result is not None and result not in OUTCOMES:
            raise ValidationError(
                f"Resultado no válido: {outcome}. Usa uno de: {', '.join(OUTCOMES)}."
            )
        project = require_project_of(self._projects, workspace_id, company.id, project_id)
        # Validate the next step BEFORE writing anything: all or nothing.
        title = _clean_title(next_step.title) if next_step is not None else None

        activity = SalesActivity(
            workspace_id=workspace_id,
            company_id=company.id,
            project_id=project,
            type=kind,
            summary=text,
            outcome=result,
            contact_name=_clean_name(contact_name) or None,
            occurred_at=as_utc(occurred_at) or utcnow(),
            created_by=actor,
        )
        self._activities.add(activity)
        task = None
        if next_step is not None:
            task = SalesTask(
                workspace_id=workspace_id,
                company_id=company.id,
                project_id=project,
                title=title,
                due_at=as_utc(next_step.due_at),
                assigned_to=actor,
                created_by=actor,
            )
            self._tasks.add(task)
        return activity, task

    def delete(self, workspace_id: str, activity_id: str) -> None:
        activity = self._activities.get(activity_id)
        if activity is None or activity.workspace_id != workspace_id:
            raise NotFoundError(f"Activity {activity_id} not found")
        self._activities.delete(activity.id)

    def recent(self, workspace_id: str, limit: int = 50) -> list[SalesActivity]:
        return self._activities.list_recent(workspace_id, limit=max(1, min(limit, 500)))


class SalesTasks:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        tasks: SalesTaskRepository,
        projects: SalesProjectRepository,
    ) -> None:
        self._companies = companies
        self._tasks = tasks
        self._projects = projects

    def create(
        self,
        workspace_id: str,
        company_id: str,
        *,
        title: str,
        due_at: datetime | None = None,
        project_id: str | None = None,
        assigned_to: str | None = None,
        actor: str = "",
    ) -> SalesTask:
        company = require_company(self._companies, workspace_id, company_id)
        task = SalesTask(
            workspace_id=workspace_id,
            company_id=company.id,
            project_id=require_project_of(
                self._projects, workspace_id, company.id, project_id
            ),
            title=_clean_title(title),
            due_at=as_utc(due_at),
            assigned_to=_clean_name(assigned_to) or actor,
            created_by=actor,
        )
        return self._tasks.add(task)

    def update(self, workspace_id: str, task_id: str, changes: dict) -> SalesTask:
        """Partial update: only the keys present in ``changes`` are applied, so
        an explicit ``due_at: None`` clears the date."""
        task = self._require(workspace_id, task_id)
        if "title" in changes:
            task.title = _clean_title(changes["title"])
        if "due_at" in changes:
            task.due_at = as_utc(changes["due_at"])
        if "assigned_to" in changes:
            task.assigned_to = _clean_name(changes["assigned_to"])
        if "status" in changes:
            status = (changes["status"] or "").strip().lower()
            if status not in TASK_STATUSES:
                raise ValidationError(
                    f"Estado de tarea no válido: {changes['status']}. "
                    f"Usa uno de: {', '.join(TASK_STATUSES)}."
                )
            task.set_status(status)
        task.touch()
        return self._tasks.update(task)

    def delete(self, workspace_id: str, task_id: str) -> None:
        task = self._require(workspace_id, task_id)
        self._tasks.delete(task.id)

    def list(
        self,
        workspace_id: str,
        *,
        status: str = TaskStatus.PENDIENTE.value,
        scope: str = "all",
        company_id: str | None = None,
        now: datetime | None = None,
    ) -> list[SalesTask]:
        status = (status or TaskStatus.PENDIENTE.value).strip().lower()
        if status not in (*TASK_STATUSES, "all"):
            raise ValidationError(
                f"Estado no válido: {status}. Usa pendiente, hecha o all."
            )
        scope = (scope or "all").strip().lower()
        if scope not in TASK_SCOPES:
            raise ValidationError(
                f"Alcance no válido: {scope}. Usa {', '.join(TASK_SCOPES)}."
            )
        if company_id:
            require_company(self._companies, workspace_id, company_id)
        now = now or utcnow()
        tasks = self._tasks.list(
            SalesTaskFilter(
                workspace_id=workspace_id,
                status=None if status == "all" else status,
                company_id=company_id or None,
            )
        )
        if scope == "overdue":
            return [t for t in tasks if t.overdue(now)]
        start, end = task_window(scope, now)
        return [t for t in tasks if in_window(t, start, end)]

    def _require(self, workspace_id: str, task_id: str) -> SalesTask:
        task = self._tasks.get(task_id)
        if task is None or task.workspace_id != workspace_id:
            raise NotFoundError(f"Task {task_id} not found")
        return task
