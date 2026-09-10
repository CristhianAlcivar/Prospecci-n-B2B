from __future__ import annotations

from fastapi import APIRouter, Depends

from ...domain.entities.user import User
from ..controllers.auth_controller import AuthController
from ..schemas.auth import (
    CreateUserRequest,
    LoginRequest,
    TokenOut,
    UpdateUserRequest,
    UserOut,
)
from .deps import get_auth_controller, get_current_user, require_admin

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginRequest, ctrl: AuthController = Depends(get_auth_controller)):
    return ctrl.login(body)


@router.get("/me", response_model=UserOut)
def me(
    user: User = Depends(get_current_user),
    ctrl: AuthController = Depends(get_auth_controller),
):
    return ctrl.me(user)


@router.get("/users", response_model=list[UserOut])
def list_users(
    admin: User = Depends(require_admin),
    ctrl: AuthController = Depends(get_auth_controller),
):
    return ctrl.list_users(admin)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: CreateUserRequest,
    admin: User = Depends(require_admin),
    ctrl: AuthController = Depends(get_auth_controller),
):
    return ctrl.create_user(admin, body)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UpdateUserRequest,
    admin: User = Depends(require_admin),
    ctrl: AuthController = Depends(get_auth_controller),
):
    return ctrl.update_user(admin, user_id, body)
