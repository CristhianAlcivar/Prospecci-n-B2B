from __future__ import annotations

from ...application.use_cases.sales_followup import NextStep
from ...application.use_cases.sales_stage import require_company
from ...container import Container
from ...domain.clock import utcnow
from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.sales_project import SalesProject
from ...domain.entities.sales_target import SalesTarget
from ...domain.entities.sales_task import SalesTask
from ...domain.services.sales_process import DEFAULT_PROJECT_PROBABILITY
from ..schemas.sales import (
    AccountCardOut,
    AccountSalesOut,
    ActivityCreatedOut,
    ForecastLineOut,
    ForecastMonthOut,
    ForecastOut,
    ForecastPeriodOut,
    TargetOut,
    TargetUpsertRequest,
    ActivityCreateRequest,
    ActivityOut,
    InterpretOut,
    ProjectCreateRequest,
    ProjectOut,
    ProjectUpdateRequest,
    SalesBoardOut,
    SalesSummaryOut,
    StageChangeRequest,
    StageColumnOut,
    TaskCreateRequest,
    TaskOut,
    TaskUpdateRequest,
)


class SalesController:
    """Commercial process of the caller's workspace. ``actor`` (the user's
    full name) is the default author/owner/assignee of what gets created."""

    def __init__(self, container: Container, workspace_id: str, actor: str = "") -> None:
        self._c = container
        self._ws = workspace_id
        self._actor = actor

    # --- board / summary / account ----------------------------------
    def board(self, search: str | None = None) -> SalesBoardOut:
        now = utcnow()
        columns, cards = self._c.sales_board_uc.board(self._ws, search=search, now=now)
        return SalesBoardOut(
            stages=[
                StageColumnOut(key=c.key, count=c.count, pipeline_amount=c.pipeline_amount)
                for c in columns
            ],
            accounts=[AccountCardOut.from_card(card, now=now) for card in cards],
        )

    def summary(self) -> SalesSummaryOut:
        return SalesSummaryOut(**self._c.sales_board_uc.summary(self._ws))

    def account(self, company_id: str) -> AccountSalesOut:
        now = utcnow()
        view = self._c.sales_board_uc.account(self._ws, company_id, now=now)
        name = view.card.name
        return AccountSalesOut(
            account=AccountCardOut.from_card(view.card, now=now),
            activities=[ActivityOut.from_entity(a, company_name=name) for a in view.activities],
            tasks=[TaskOut.from_entity(t, company_name=name, now=now) for t in view.tasks],
            projects=[ProjectOut.from_entity(p, company_name=name) for p in view.projects],
        )

    def change_stage(self, company_id: str, body: StageChangeRequest) -> AccountCardOut:
        company = self._c.change_sales_stage_uc.execute(
            self._ws,
            company_id,
            body.stage,
            note=body.note,
            lost_reason=body.lost_reason,
            actor=self._actor,
        )
        return AccountCardOut.from_card(self._c.sales_board_uc.card(self._ws, company))

    # --- activities -------------------------------------------------
    def log_activity(self, company_id: str, body: ActivityCreateRequest) -> ActivityCreatedOut:
        activity, task = self._c.sales_activities_uc.log(
            self._ws,
            company_id,
            type=body.type,
            summary=body.summary,
            outcome=body.outcome,
            contact_name=body.contact_name,
            occurred_at=body.occurred_at,
            project_id=body.project_id,
            next_step=(
                NextStep(title=body.next_step.title, due_at=body.next_step.due_at)
                if body.next_step
                else None
            ),
            actor=self._actor,
        )
        name = self._company_name(company_id)
        return ActivityCreatedOut(
            activity=ActivityOut.from_entity(activity, company_name=name),
            task=TaskOut.from_entity(task, company_name=name) if task else None,
        )

    def delete_activity(self, activity_id: str) -> None:
        self._c.sales_activities_uc.delete(self._ws, activity_id)

    def recent_activities(self, limit: int = 50) -> list[ActivityOut]:
        items = self._c.sales_activities_uc.recent(self._ws, limit=limit)
        names = self._names(items)
        return [
            ActivityOut.from_entity(a, company_name=names.get(a.company_id, "")) for a in items
        ]

    # --- tasks ------------------------------------------------------
    def create_task(self, company_id: str, body: TaskCreateRequest) -> TaskOut:
        task = self._c.sales_tasks_uc.create(
            self._ws,
            company_id,
            title=body.title,
            due_at=body.due_at,
            project_id=body.project_id,
            assigned_to=body.assigned_to,
            actor=self._actor,
        )
        return TaskOut.from_entity(task, company_name=self._company_name(company_id))

    def update_task(self, task_id: str, body: TaskUpdateRequest) -> TaskOut:
        changes = body.model_dump(include=body.model_fields_set)
        task = self._c.sales_tasks_uc.update(self._ws, task_id, changes)
        return TaskOut.from_entity(task, company_name=self._company_name(task.company_id))

    def delete_task(self, task_id: str) -> None:
        self._c.sales_tasks_uc.delete(self._ws, task_id)

    def list_tasks(
        self, *, status: str = "pendiente", scope: str = "all", company_id: str | None = None
    ) -> list[TaskOut]:
        now = utcnow()
        items = self._c.sales_tasks_uc.list(
            self._ws, status=status, scope=scope, company_id=company_id, now=now
        )
        names = self._names(items)
        return [
            TaskOut.from_entity(t, company_name=names.get(t.company_id, ""), now=now)
            for t in items
        ]

    # --- projects ---------------------------------------------------
    def create_project(self, company_id: str, body: ProjectCreateRequest) -> ProjectOut:
        project = self._c.sales_projects_uc.create(
            self._ws,
            company_id,
            name=body.name,
            description=body.description,
            status=body.status,
            amount=body.amount,
            currency=body.currency,
            expected_close_date=body.expected_close_date,
            start_date=body.start_date,
            end_date=body.end_date,
            owner=body.owner,
            probability=body.probability,
            actor=self._actor,
        )
        return ProjectOut.from_entity(project, company_name=self._company_name(company_id))

    def update_project(self, project_id: str, body: ProjectUpdateRequest) -> ProjectOut:
        changes = body.model_dump(include=body.model_fields_set)
        project = self._c.sales_projects_uc.update(self._ws, project_id, changes)
        return ProjectOut.from_entity(
            project, company_name=self._company_name(project.company_id)
        )

    def delete_project(self, project_id: str) -> None:
        self._c.sales_projects_uc.delete(self._ws, project_id)

    def list_projects(
        self,
        *,
        status: str | None = None,
        company_id: str | None = None,
        search: str | None = None,
    ) -> list[ProjectOut]:
        items = self._c.sales_projects_uc.list(
            self._ws, status=status, company_id=company_id, search=search
        )
        names = self._names(items)
        return [
            ProjectOut.from_entity(p, company_name=names.get(p.company_id, "")) for p in items
        ]

    # --- forecast and goals -----------------------------------------
    def forecast(self, period: str | None = None) -> ForecastOut:
        f = self._c.sales_forecast_uc.forecast(self._ws, period)
        names = self._names(f.deals + f.slipped)

        def out(p: SalesProject) -> ProjectOut:
            return ProjectOut.from_entity(p, company_name=names.get(p.company_id, ""))

        return ForecastOut(
            period=ForecastPeriodOut(
                key=f.period.key,
                kind=f.period.kind,
                start=f.period.start,
                end=f.period.end,
                previous=f.previous,
                next=f.next,
            ),
            today=f.today,
            team=ForecastLineOut.from_line(f.team),
            owners=[ForecastLineOut.from_line(ln) for ln in f.owners],
            months=[
                ForecastMonthOut(
                    year=m.year, month=m.month, target=m.target, won=m.won, weighted=m.weighted
                )
                for m in f.months
            ],
            deals=[out(p) for p in f.deals],
            slipped=[out(p) for p in f.slipped],
            undated_count=f.undated_count,
            undated_amount=f.undated_amount,
            avg_won_deal=f.avg_won_deal,
            avg_cycle_days=f.avg_cycle_days,
            sellers=f.sellers,
            default_probabilities=dict(DEFAULT_PROJECT_PROBABILITY),
        )

    def list_targets(self, year: int) -> list[TargetOut]:
        return [_target_out(t) for t in self._c.sales_forecast_uc.list_targets(self._ws, year)]

    def set_target(self, body: TargetUpsertRequest) -> TargetOut | None:
        target = self._c.sales_forecast_uc.set_target(
            self._ws,
            owner=body.owner,
            year=body.year,
            month=body.month,
            amount=body.amount,
            currency=body.currency,
            actor=self._actor,
        )
        return _target_out(target) if target else None

    # --- assistant --------------------------------------------------
    def interpret(self, company_id: str, text: str) -> InterpretOut:
        result = self._c.interpret_sales_note_uc.execute(self._ws, company_id, text)
        return InterpretOut.from_result(result)

    # --- helpers ----------------------------------------------------
    def _company_name(self, company_id: str) -> str:
        return require_company(self._c.target_companies_repo, self._ws, company_id).name

    def _names(self, items: list[SalesActivity | SalesTask | SalesProject]) -> dict[str, str]:
        """Account names for a cross-account list, in ONE query."""
        return self._c.target_companies_repo.names(
            self._ws, [item.company_id for item in items]
        )


def _target_out(t: SalesTarget) -> TargetOut:
    return TargetOut(
        owner=t.owner,
        year=t.year,
        month=t.month,
        amount=t.amount,
        currency=t.currency,
        updated_by=t.updated_by,
        updated_at=t.updated_at,
    )
