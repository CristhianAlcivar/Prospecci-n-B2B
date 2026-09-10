"""Authentication use cases: login and admin-driven user creation."""
from __future__ import annotations

from ...domain.entities.user import User
from ...domain.repositories.workspace_repository import UserRepository
from ..errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from ..ports.security import PasswordHasher

MIN_PASSWORD_LEN = 8
VALID_ROLES = ("admin", "sales")


class AuthenticateUser:
    """Verify email + password and return the user (login)."""

    def __init__(self, users: UserRepository, hasher: PasswordHasher) -> None:
        self._users = users
        self._hasher = hasher

    def execute(self, email: str, password: str) -> User:
        user = self._users.get_by_email(email)
        # Always run verify (even when the user is missing) so a wrong email
        # and a wrong password take the same time and yield the same error.
        hashed = user.password_hash if user else None
        if not self._hasher.verify(password, hashed) or user is None or not user.is_active:
            raise AuthenticationError("Email o contraseña incorrectos")
        return user


class CreateUser:
    """Admin-only: create a user inside a given company (workspace)."""

    def __init__(self, users: UserRepository, hasher: PasswordHasher) -> None:
        self._users = users
        self._hasher = hasher

    def execute(
        self,
        *,
        workspace_id: str,
        email: str,
        full_name: str,
        password: str,
        role: str = "sales",
    ) -> User:
        email = email.strip().lower()
        if "@" not in email:
            raise ValidationError("Email inválido")
        if len(password) < MIN_PASSWORD_LEN:
            raise ValidationError(
                f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres"
            )
        if role not in VALID_ROLES:
            raise ValidationError("Rol inválido (usa 'admin' o 'sales')")
        if self._users.get_by_email(email) is not None:
            raise ConflictError("Ya existe un usuario con ese email")
        user = User(
            email=email,
            full_name=full_name.strip() or email,
            workspace_id=workspace_id,
            role=role,
            password_hash=self._hasher.hash(password),
        )
        return self._users.add(user)


class UpdateUser:
    """Admin-only: update a user within the admin's own company."""

    def __init__(self, users: UserRepository, hasher: PasswordHasher) -> None:
        self._users = users
        self._hasher = hasher

    def execute(
        self,
        *,
        actor: User,
        user_id: str,
        full_name: str | None = None,
        email: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        password: str | None = None,
    ) -> User:
        target = self._users.get(user_id)
        if target is None or target.workspace_id != actor.workspace_id:
            # Don't reveal users from other companies.
            raise NotFoundError("Usuario no encontrado")

        new_role = role if role is not None else target.role
        new_active = is_active if is_active is not None else target.is_active
        if new_role not in VALID_ROLES:
            raise ValidationError("Rol inválido (usa 'admin' o 'sales')")

        # Self-protection: an admin cannot lock themselves out. Since only
        # admins can edit and they stay admin+active, the company always
        # keeps at least one active admin.
        if target.id == actor.id:
            if new_active is False:
                raise ValidationError("No puedes desactivar tu propia cuenta")
            if new_role != "admin":
                raise ValidationError("No puedes quitarte el rol de administrador")

        if full_name is not None and full_name.strip():
            target.full_name = full_name.strip()

        if email is not None:
            new_email = email.strip().lower()
            if "@" not in new_email:
                raise ValidationError("Email inválido")
            if new_email != target.email:
                existing = self._users.get_by_email(new_email)
                if existing is not None and existing.id != target.id:
                    raise ConflictError("Ya existe un usuario con ese email")
                target.email = new_email

        if password:
            if len(password) < MIN_PASSWORD_LEN:
                raise ValidationError(
                    f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres"
                )
            target.password_hash = self._hasher.hash(password)

        target.role = new_role
        target.is_active = new_active
        return self._users.update(target)
