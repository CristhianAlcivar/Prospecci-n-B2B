from __future__ import annotations

from ...container import Container
from ...domain.entities.user import User
from ..schemas.auth import (
    CreateUserRequest,
    LoginRequest,
    TokenOut,
    UpdateUserRequest,
    UserOut,
)


class AuthController:
    def __init__(self, container: Container) -> None:
        self._c = container

    def login(self, body: LoginRequest) -> TokenOut:
        user = self._c.authenticate_user_uc.execute(body.email, body.password)
        token = self._c.token_service.issue(
            user.id, {"ws": user.workspace_id, "role": user.role}
        )
        return TokenOut(access_token=token, user=UserOut.from_entity(user))

    def me(self, user: User) -> UserOut:
        return UserOut.from_entity(user)

    def create_user(self, admin: User, body: CreateUserRequest) -> UserOut:
        created = self._c.create_user_uc.execute(
            workspace_id=admin.workspace_id,
            email=body.email,
            full_name=body.full_name,
            password=body.password,
            role=body.role,
        )
        return UserOut.from_entity(created)

    def list_users(self, admin: User) -> list[UserOut]:
        users = self._c.user_repo.list_by_workspace(admin.workspace_id)
        return [UserOut.from_entity(u) for u in users]

    def update_user(self, admin: User, user_id: str, body: UpdateUserRequest) -> UserOut:
        updated = self._c.update_user_uc.execute(
            actor=admin,
            user_id=user_id,
            full_name=body.full_name,
            email=body.email,
            role=body.role,
            is_active=body.is_active,
            password=body.password,
        )
        return UserOut.from_entity(updated)
