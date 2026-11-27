from __future__ import annotations

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ...application.errors import AuthenticationError, AuthorizationError
from ...container import Container
from ...domain.entities.user import User
from ..controllers.auth_controller import AuthController
from ..controllers.companies_controller import CompaniesController
from ..controllers.dashboard_controller import DashboardController
from ..controllers.ec_companies_controller import (
    EcChatController,
    EcCompaniesController,
    EcSalesIntelController,
)
from ..controllers.knowledge_controller import KnowledgeController
from ..controllers.leads_controller import LeadsController
from ..controllers.profiles_controller import ProfilesController
from ..controllers.prospects_controller import ProspectsController
from ..controllers.runs_controller import RunsController
from ..controllers.sales_controller import SalesController
from ..controllers.tech_controller import TechController

# auto_error=False so a missing/blank header yields our own 401 (with a
# WWW-Authenticate header) instead of HTTPBearer's default 403.
_bearer = HTTPBearer(auto_error=False)


def get_container(request: Request) -> Container:
    return request.app.state.container


# --- authentication -------------------------------------------------
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    c: Container = Depends(get_container),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Falta el token de autenticación")
    claims = c.token_service.verify(credentials.credentials)  # raises -> 401
    user_id = claims.get("sub")
    user = c.user_repo.get(user_id) if user_id else None
    if user is None or not user.is_active:
        raise AuthenticationError("Usuario no válido")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise AuthorizationError("Se requiere rol de administrador")
    return user


# --- controllers ----------------------------------------------------
def get_auth_controller(c: Container = Depends(get_container)) -> AuthController:
    return AuthController(c)


def get_profiles_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> ProfilesController:
    return ProfilesController(c, user.workspace_id)


def get_leads_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> LeadsController:
    return LeadsController(c, user.workspace_id)


def get_runs_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> RunsController:
    return RunsController(c, user.workspace_id)


def get_knowledge_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> KnowledgeController:
    return KnowledgeController(c, user.workspace_id)


def get_dashboard_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> DashboardController:
    return DashboardController(c, user.workspace_id)


def get_tech_controller(c: Container = Depends(get_container)) -> TechController:
    return TechController(c)


def get_prospects_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> ProspectsController:
    return ProspectsController(c, user.workspace_id)


def get_companies_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> CompaniesController:
    return CompaniesController(c, user.workspace_id, user.full_name)


def get_ec_companies_controller(
    c: Container = Depends(get_container),
) -> EcCompaniesController:
    # Shared catalogue (Ecuador's whole registry) — not workspace-scoped.
    # Auth is still enforced by the router's get_current_user dependency.
    return EcCompaniesController(c)


def get_ec_chat_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> EcChatController:
    # The catalogue is shared, but each conversation thread belongs to the
    # caller's workspace, so this one DOES carry identity.
    return EcChatController(c, user.workspace_id, user.id)


def get_ec_sales_intel_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> EcSalesIntelController:
    # Promotes the registry company into an account of the caller's workspace.
    return EcSalesIntelController(c, user.workspace_id)


def get_sales_controller(
    c: Container = Depends(get_container),
    user: User = Depends(get_current_user),
) -> SalesController:
    # Carries the user's name: default author/owner/assignee of what it creates.
    return SalesController(c, user.workspace_id, user.full_name)
