from __future__ import annotations

from pydantic import BaseModel, Field

from ...domain.entities.user import User


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    workspace_id: str
    is_active: bool

    @classmethod
    def from_entity(cls, u: User) -> "UserOut":
        return cls(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            workspace_id=u.workspace_id,
            is_active=u.is_active,
        )


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CreateUserRequest(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=8)
    role: str = "sales"


class UpdateUserRequest(BaseModel):
    full_name: str | None = None
    email: str | None = None
    role: str | None = None
    is_active: bool | None = None
    # Empty/omitted = keep current password.
    password: str | None = None
