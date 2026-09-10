from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..controllers.leads_controller import LeadsController
from ..schemas.drafts import DraftOut, GenerateDraftRequest
from ..schemas.leads import (
    LeadDetailOut,
    LeadImportRequest,
    LeadImportResultOut,
    LeadOut,
    LeadUpdateRequest,
)
from .deps import get_leads_controller

router = APIRouter(tags=["leads"])


@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    status: str | None = None,
    stage: str | None = None,
    relevant: bool | None = None,
    min_score: int | None = None,
    search: str | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
    ctrl: LeadsController = Depends(get_leads_controller),
):
    return ctrl.list(
        status=status,
        stage=stage,
        relevant=relevant,
        min_score=min_score,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post("/leads/import", response_model=LeadImportResultOut)
def import_leads(
    body: LeadImportRequest,
    ctrl: LeadsController = Depends(get_leads_controller),
):
    return ctrl.import_leads(body)


@router.get("/leads/{lead_id}", response_model=LeadDetailOut)
def get_lead(lead_id: str, ctrl: LeadsController = Depends(get_leads_controller)):
    return ctrl.get(lead_id)


@router.patch("/leads/{lead_id}", response_model=LeadDetailOut)
def update_lead(
    lead_id: str,
    body: LeadUpdateRequest,
    ctrl: LeadsController = Depends(get_leads_controller),
):
    return ctrl.update(lead_id, body)


@router.post("/leads/{lead_id}/enrich", response_model=LeadDetailOut)
def enrich_lead(lead_id: str, ctrl: LeadsController = Depends(get_leads_controller)):
    return ctrl.enrich(lead_id)


@router.post("/leads/{lead_id}/draft-message", response_model=DraftOut)
def draft_message(
    lead_id: str,
    body: GenerateDraftRequest,
    ctrl: LeadsController = Depends(get_leads_controller),
):
    return ctrl.generate_draft(lead_id, body)


@router.get("/drafts", response_model=list[DraftOut])
def list_drafts(
    status: str | None = None,
    ctrl: LeadsController = Depends(get_leads_controller),
):
    return ctrl.list_drafts(status)


@router.post("/drafts/{draft_id}/approve", response_model=DraftOut)
def approve_draft(draft_id: str, ctrl: LeadsController = Depends(get_leads_controller)):
    return ctrl.approve_draft(draft_id)


@router.post("/drafts/{draft_id}/reject", response_model=DraftOut)
def reject_draft(draft_id: str, ctrl: LeadsController = Depends(get_leads_controller)):
    return ctrl.reject_draft(draft_id)
