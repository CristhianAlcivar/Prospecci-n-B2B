from __future__ import annotations

from fastapi import APIRouter, Depends

from . import (
    auth,
    clients,
    companies,
    dashboard,
    ec_companies,
    integrations,
    knowledge,
    leads,
    profiles,
    progress,
    prospects,
    sales,
    tech,
    workflows,
)
from .deps import get_current_user

api_router = APIRouter()

# Public: login. /auth/me and /auth/users enforce auth themselves.
api_router.include_router(auth.router)

# Everything else requires a valid access token. The root "/" liveness
# endpoint (see main.py) stays public for health checks.
_auth = [Depends(get_current_user)]
api_router.include_router(dashboard.router, dependencies=_auth)
api_router.include_router(profiles.router, dependencies=_auth)
api_router.include_router(workflows.router, dependencies=_auth)
api_router.include_router(leads.router, dependencies=_auth)
api_router.include_router(knowledge.router, dependencies=_auth)
api_router.include_router(tech.router, dependencies=_auth)
api_router.include_router(prospects.router, dependencies=_auth)
api_router.include_router(companies.router, dependencies=_auth)
api_router.include_router(sales.router, dependencies=_auth)
api_router.include_router(clients.router, dependencies=_auth)
api_router.include_router(ec_companies.router, dependencies=_auth)
api_router.include_router(progress.router, dependencies=_auth)
api_router.include_router(integrations.router, dependencies=_auth)
