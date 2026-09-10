from __future__ import annotations

from fastapi import APIRouter, Depends

from ..controllers.prospects_controller import ProspectsController
from ..schemas.prospects import (
    CompanyDiscoverRequest,
    CompanyDiscoverResultOut,
    ProspectSearchRequest,
    ProspectSearchResultOut,
)
from .deps import get_prospects_controller

router = APIRouter(tags=["prospects"])


@router.post("/prospects/search", response_model=ProspectSearchResultOut)
def search_prospects(
    body: ProspectSearchRequest,
    ctrl: ProspectsController = Depends(get_prospects_controller),
):
    return ctrl.search(body)


@router.post("/companies/discover", response_model=CompanyDiscoverResultOut)
def discover_company(
    body: CompanyDiscoverRequest,
    ctrl: ProspectsController = Depends(get_prospects_controller),
):
    """Find a company's employees by domain and save them as leads."""
    return ctrl.discover_company(body)
