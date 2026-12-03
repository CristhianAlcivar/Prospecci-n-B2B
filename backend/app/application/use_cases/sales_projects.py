"""Projects of an account: the concrete deals/engagements (an account may have
several), with amount, expected close and delivery dates.

Open projects (oportunidad/propuesta/negociacion) feed the "monto en
pipeline"; won ones (ganado/en_ejecucion/entregado) the "monto ganado".
"""
from __future__ import annotations

from datetime import date

from ...domain.entities.sales_project import SalesProject
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ...domain.repositories.sales_project_repository import (
    SalesProjectFilter,
    SalesProjectRepository,
)
from ...domain.repositories.sales_task_repository import SalesTaskRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.sales_process import PROJECT_STATUSES, WON_PROJECT_STATUSES
from ...domain.value_objects.enums import ProjectStatus
from ..errors import NotFoundError, ValidationError
from .sales_stage import require_company

_MAX_NAME = 300
_MAX_DESCRIPTION = 5000


def _clean_name(name: str | None) -> str:
    value = (name or "").strip()
    if not value:
        raise ValidationError("El proyecto necesita un nombre.")
    if len(value) > _MAX_NAME:
        raise ValidationError(f"El nombre admite como máximo {_MAX_NAME} caracteres.")
    return value


def _clean_status(status: str | None) -> str:
    value = (status or "").strip().lower()
    if value not in PROJECT_STATUSES:
        raise ValidationError(
            f"Estado de proyecto no válido: {status}. Usa uno de: "
            f"{', '.join(PROJECT_STATUSES)}."
        )
    return value


def _clean_amount(amount: float | None) -> float | None:
    if amount is None:
        return None
    if amount < 0:
        raise ValidationError("El monto no puede ser negativo.")
    return float(amount)


def _clean_currency(currency: str | None) -> str:
    value = (currency or "USD").strip().upper()
    if len(value) != 3 or not value.isalpha():
        raise ValidationError("La moneda debe ser un código de 3 letras (p. ej. USD).")
    return value


def _clean_probability(probability: int | float | None) -> int | None:
    if probability is None:
        return None
    if not 0 <= probability <= 100:
        raise ValidationError("La probabilidad debe estar entre 0 y 100.")
    return int(round(probability))


def _check_dates(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise ValidationError("La fecha de fin no puede ser anterior a la de inicio.")


class SalesProjects:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        projects: SalesProjectRepository,
        activities: SalesActivityRepository,
        tasks: SalesTaskRepository,
    ) -> None:
        self._companies = companies
        self._projects = projects
        self._activities = activities
        self._tasks = tasks

    def create(
        self,
        workspace_id: str,
        company_id: str,
        *,
        name: str,
        description: str = "",
        status: str = ProjectStatus.OPORTUNIDAD.value,
        amount: float | None = None,
        currency: str | None = None,
        expected_close_date: date | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        owner: str | None = None,
        probability: int | None = None,
        actor: str = "",
    ) -> SalesProject:
        company = require_company(self._companies, workspace_id, company_id)
        _check_dates(start_date, end_date)
        project = SalesProject(
            workspace_id=workspace_id,
            company_id=company.id,
            name=_clean_name(name),
            description=(description or "").strip()[:_MAX_DESCRIPTION],
            amount=_clean_amount(amount),
            currency=_clean_currency(currency),
            expected_close_date=expected_close_date,
            start_date=start_date,
            end_date=end_date,
            owner=(owner or "").strip()[:200] or actor,
            probability=_clean_probability(probability),
        )
        # Through set_status so a project born "ganado" gets its closed_at.
        project.set_status(_clean_status(status or ProjectStatus.OPORTUNIDAD.value))
        saved = self._projects.add(project)
        self._client_if_won(company, saved.status)
        return saved

    def update(self, workspace_id: str, project_id: str, changes: dict) -> SalesProject:
        """Partial update: only the keys present in ``changes`` are applied
        (an explicit ``None`` clears a date or the amount)."""
        project = self._require(workspace_id, project_id)
        if "name" in changes:
            project.name = _clean_name(changes["name"])
        if "description" in changes:
            project.description = (changes["description"] or "").strip()[:_MAX_DESCRIPTION]
        if "amount" in changes:
            project.amount = _clean_amount(changes["amount"])
        if "currency" in changes:
            project.currency = _clean_currency(changes["currency"])
        for key in ("expected_close_date", "start_date", "end_date"):
            if key in changes:
                setattr(project, key, changes[key])
        if "owner" in changes:
            project.owner = (changes["owner"] or "").strip()[:200]
        if "probability" in changes:
            project.probability = _clean_probability(changes["probability"])
        _check_dates(project.start_date, project.end_date)
        if "status" in changes:
            project.set_status(_clean_status(changes["status"]))
        project.touch()
        saved = self._projects.update(project)
        if "status" in changes and saved.status in WON_PROJECT_STATUSES:
            company = self._companies.get(saved.company_id)
            if company is not None:
                self._client_if_won(company, saved.status)
        return saved

    def _client_if_won(self, company, status: str) -> None:
        """A won project makes its account a client (it stops being a
        prospect). Never un-marks: a lost later project does not end the
        relationship."""
        if status in WON_PROJECT_STATUSES and company.mark_client():
            self._companies.update(company)

    def delete(self, workspace_id: str, project_id: str) -> None:
        project = self._require(workspace_id, project_id)
        # The follow-up history outlives the project: detach, then delete.
        self._activities.detach_project(project.id)
        self._tasks.detach_project(project.id)
        self._projects.delete(project.id)

    def list(
        self,
        workspace_id: str,
        *,
        status: str | None = None,
        company_id: str | None = None,
        search: str | None = None,
    ) -> list[SalesProject]:
        if status:
            status = _clean_status(status)
        if company_id:
            require_company(self._companies, workspace_id, company_id)
        return self._projects.list(
            SalesProjectFilter(
                workspace_id=workspace_id,
                status=status or None,
                company_id=company_id or None,
                search=(search or "").strip() or None,
            )
        )

    def _require(self, workspace_id: str, project_id: str) -> SalesProject:
        project = self._projects.get(project_id)
        if project is None or project.workspace_id != workspace_id:
            raise NotFoundError(f"Project {project_id} not found")
        return project
