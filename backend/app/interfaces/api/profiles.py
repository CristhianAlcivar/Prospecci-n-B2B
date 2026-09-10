from __future__ import annotations

from fastapi import APIRouter, Depends

from ..controllers.profiles_controller import ProfilesController
from ..schemas.profiles import (
    ProfileImportRequest,
    ProfileImportResult,
    SalesProfileCreate,
    SalesProfileOut,
)
from .deps import get_profiles_controller

router = APIRouter(prefix="/sales-profiles", tags=["sales-profiles"])


@router.get("", response_model=list[SalesProfileOut])
def list_sales_profiles(ctrl: ProfilesController = Depends(get_profiles_controller)):
    return ctrl.list()


@router.post("", response_model=SalesProfileOut, status_code=201)
def create_sales_profile(
    body: SalesProfileCreate,
    ctrl: ProfilesController = Depends(get_profiles_controller),
):
    return ctrl.create(body)


@router.post("/import", response_model=ProfileImportResult)
def import_sales_profiles(
    body: ProfileImportRequest,
    ctrl: ProfilesController = Depends(get_profiles_controller),
):
    return ctrl.import_profiles(body)
