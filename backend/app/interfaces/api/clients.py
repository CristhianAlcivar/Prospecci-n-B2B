"""Clientes actuales: accounts we already work with (never prospects)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Response, UploadFile

from ...container import Container
from ...domain.entities.user import User
from ..schemas.clients import (
    ClientAddOut,
    ClientCreateRequest,
    ClientImportOut,
    ClientImportTextRequest,
    ClientOut,
)
from .deps import get_container, get_current_user

router = APIRouter(tags=["clients"])

_MAX_UPLOAD = 5 * 1024 * 1024


@router.get("/clients", response_model=list[ClientOut])
def list_clients(
    search: str | None = None,
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    return [ClientOut.from_view(v) for v in c.clients_uc.list(user.workspace_id, search=search)]


@router.post("/clients", response_model=ClientAddOut, status_code=201)
def add_client(
    body: ClientCreateRequest,
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    company, status = c.clients_uc.add(
        user.workspace_id, name=body.name, ruc=body.ruc, domain=body.domain
    )
    return ClientAddOut(client=ClientOut.from_company(company), status=status)


@router.post("/clients/import", response_model=ClientImportOut)
async def import_clients(
    file: UploadFile = File(...),
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    from ...application.errors import ValidationError

    content = await file.read(_MAX_UPLOAD + 1)
    if len(content) > _MAX_UPLOAD:
        raise ValidationError("El archivo supera 5 MB.")
    summary = c.clients_uc.import_file(user.workspace_id, file.filename or "", content)
    return ClientImportOut.from_summary(summary)


@router.post("/clients/import-text", response_model=ClientImportOut)
def import_clients_text(
    body: ClientImportTextRequest,
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    return ClientImportOut.from_summary(c.clients_uc.import_text(user.workspace_id, body.text))


@router.put("/companies/{company_id}/client", response_model=ClientOut)
def mark_client(
    company_id: str,
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    return ClientOut.from_company(c.clients_uc.mark(user.workspace_id, company_id))


@router.delete("/companies/{company_id}/client", status_code=204)
def unmark_client(
    company_id: str,
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
):
    c.clients_uc.unmark(user.workspace_id, company_id)
    return Response(status_code=204)
