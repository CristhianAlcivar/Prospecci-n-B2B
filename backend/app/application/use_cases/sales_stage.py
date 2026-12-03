"""Move an account through the commercial funnel (descubrimiento → … →
ganada/perdida).

Every real move leaves an automatic ``cambio_etapa`` activity in the account's
timeline ("Descubrimiento → Contacto · nota"), so the follow-up history tells
the whole story without the seller writing it twice. Moving to the SAME stage
is a no-op (no duplicate activity).
"""
from __future__ import annotations

import logging
from datetime import datetime

from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.sales_process import STAGES
from ...domain.value_objects.enums import SalesStage
from ..errors import NotFoundError, ValidationError

logger = logging.getLogger("prospeccion.sales")


def require_company(
    companies: TargetCompanyRepository, workspace_id: str, company_id: str
) -> TargetCompany:
    company = companies.get(company_id)
    # Another workspace's account must 404, never leak by id.
    if company is None or company.workspace_id != workspace_id:
        raise NotFoundError(f"Company {company_id} not found")
    return company


def clean_stage(stage: str | None) -> str:
    value = (stage or "").strip().lower()
    if value not in STAGES:
        raise ValidationError(
            f"Etapa no válida: {stage}. Usa una de: {', '.join(STAGES)}."
        )
    return value


def apply_stage_change(
    company: TargetCompany,
    stage: str,
    activities: SalesActivityRepository,
    *,
    note: str = "",
    lost_reason: str = "",
    actor: str = "",
    when: datetime | None = None,
) -> SalesActivity | None:
    """Move ``company`` (in memory) and record the ``cambio_etapa`` activity.

    The caller persists the company. Returns the activity, or None when the
    stage did not change. Shared with "ya la contacté", which promotes an
    untouched account to "contacto" through this same path.
    """
    previous = company.change_stage(stage, lost_reason=lost_reason, when=when)
    if previous is None:
        return None
    if stage == SalesStage.GANADA.value:
        # A won account is a client: it leaves every prospect search.
        company.mark_client(when=company.stage_changed_at)
    activity = SalesActivity.stage_change(
        workspace_id=company.workspace_id,
        company_id=company.id,
        previous=previous,
        new=stage,
        note=(note or "").strip()[:1000],
        lost_reason=company.lost_reason,
        created_by=actor,
        when=company.stage_changed_at,
    )
    activities.add(activity)
    return activity


class ChangeSalesStage:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        activities: SalesActivityRepository,
    ) -> None:
        self._companies = companies
        self._activities = activities

    def execute(
        self,
        workspace_id: str,
        company_id: str,
        stage: str,
        *,
        note: str = "",
        lost_reason: str = "",
        actor: str = "",
    ) -> TargetCompany:
        company = require_company(self._companies, workspace_id, company_id)
        stage = clean_stage(stage)
        before = (company.stage, company.lost_reason, company.contacted_at)
        activity = apply_stage_change(
            company,
            stage,
            self._activities,
            note=note,
            lost_reason=lost_reason,
            actor=actor,
        )
        if activity is not None or before != (
            company.stage,
            company.lost_reason,
            company.contacted_at,
        ):
            self._companies.update(company)
        if activity is not None:
            logger.info("account %s moved to stage %s", company.id, stage)
        return company
