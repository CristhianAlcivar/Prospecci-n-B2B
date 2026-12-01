"""Commercial process: stage board, follow-up (activities + tasks), projects
and the quick-note assistant.

The per-account routes live under ``/companies/{company_id}/...``; they are
all deeper than the companies router's dynamic ``/companies/{company_id}``,
so nothing shadows anything.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from ..controllers.sales_controller import SalesController
from ..schemas.sales import (
    AccountCardOut,
    AccountSalesOut,
    ActivityCreatedOut,
    ActivityCreateRequest,
    ActivityOut,
    ForecastOut,
    InterpretOut,
    InterpretRequest,
    ProjectCreateRequest,
    ProjectOut,
    ProjectUpdateRequest,
    SalesBoardOut,
    SalesSummaryOut,
    StageChangeRequest,
    TaskCreateRequest,
    TaskOut,
    TargetOut,
    TargetUpsertRequest,
    TaskUpdateRequest,
)
from .deps import get_sales_controller, require_admin

router = APIRouter(tags=["sales"])


# --- board / summary ------------------------------------------------
@router.get("/sales/board", response_model=SalesBoardOut)
def sales_board(
    search: str | None = Query(default=None, max_length=200),
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Todas las cuentas por etapa: primero las que tienen tareas vencidas,
    luego por última actividad."""
    return ctrl.board(search)


@router.get("/sales/summary", response_model=SalesSummaryOut)
def sales_summary(ctrl: SalesController = Depends(get_sales_controller)):
    return ctrl.summary()


# --- forecast / goals -----------------------------------------------
@router.get("/sales/forecast", response_model=ForecastOut)
def sales_forecast(
    period: str | None = Query(
        default=None,
        max_length=10,
        description="AAAA-MM (mes), AAAA-Qn (trimestre) o AAAA (año); vacío = mes actual",
    ),
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Meta, ganado y pronóstico ponderado del período, por responsable y por mes."""
    return ctrl.forecast(period)


@router.get("/sales/targets", response_model=list[TargetOut])
def list_targets(
    year: int = Query(ge=2000, le=2100),
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.list_targets(year)


@router.put(
    "/sales/targets",
    response_model=TargetOut | None,
    dependencies=[Depends(require_admin)],
)
def set_target(
    body: TargetUpsertRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Fija la meta mensual de un responsable (solo administradores). Un monto
    vacío o 0 la elimina y responde ``null``."""
    return ctrl.set_target(body)


# --- activities -----------------------------------------------------
@router.get("/sales/activities", response_model=list[ActivityOut])
def recent_activities(
    limit: int = Query(default=50, ge=1, le=500),
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.recent_activities(limit)


@router.delete("/sales/activities/{activity_id}", status_code=204)
def delete_activity(
    activity_id: str,
    ctrl: SalesController = Depends(get_sales_controller),
):
    ctrl.delete_activity(activity_id)
    return Response(status_code=204)


# --- tasks ----------------------------------------------------------
@router.get("/sales/tasks", response_model=list[TaskOut])
def list_tasks(
    status: str = Query(default="pendiente", description="pendiente | hecha | all"),
    scope: str = Query(default="all", description="overdue | today | week | all"),
    company_id: str | None = None,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.list_tasks(status=status, scope=scope, company_id=company_id)


@router.patch("/sales/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: str,
    body: TaskUpdateRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.update_task(task_id, body)


@router.delete("/sales/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: str,
    ctrl: SalesController = Depends(get_sales_controller),
):
    ctrl.delete_task(task_id)
    return Response(status_code=204)


# --- projects -------------------------------------------------------
@router.get("/sales/projects", response_model=list[ProjectOut])
def list_projects(
    status: str | None = None,
    company_id: str | None = None,
    search: str | None = Query(default=None, max_length=200),
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.list_projects(status=status, company_id=company_id, search=search)


@router.patch("/sales/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    body: ProjectUpdateRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.update_project(project_id, body)


@router.delete("/sales/projects/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Las actividades y tareas del proyecto se conservan (sin proyecto)."""
    ctrl.delete_project(project_id)
    return Response(status_code=204)


# --- one account ----------------------------------------------------
@router.get("/companies/{company_id}/sales", response_model=AccountSalesOut)
def account_sales(
    company_id: str,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.account(company_id)


@router.put("/companies/{company_id}/stage", response_model=AccountCardOut)
def change_stage(
    company_id: str,
    body: StageChangeRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Mueve la cuenta de etapa y deja la actividad automática del cambio."""
    return ctrl.change_stage(company_id, body)


@router.post(
    "/companies/{company_id}/activities",
    response_model=ActivityCreatedOut,
    status_code=201,
)
def log_activity(
    company_id: str,
    body: ActivityCreateRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.log_activity(company_id, body)


@router.post("/companies/{company_id}/tasks", response_model=TaskOut, status_code=201)
def create_task(
    company_id: str,
    body: TaskCreateRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.create_task(company_id, body)


@router.post("/companies/{company_id}/projects", response_model=ProjectOut, status_code=201)
def create_project(
    company_id: str,
    body: ProjectCreateRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    return ctrl.create_project(company_id, body)


@router.post("/companies/{company_id}/sales/interpret", response_model=InterpretOut)
def interpret_note(
    company_id: str,
    body: InterpretRequest,
    ctrl: SalesController = Depends(get_sales_controller),
):
    """Borrador de actividad a partir de una nota libre. No guarda nada."""
    return ctrl.interpret(company_id, body.text)
