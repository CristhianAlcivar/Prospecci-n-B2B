from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ...application.errors import NotFoundError
from ...domain.entities.user import User
from ...domain.entities.workspace import Workspace
from ...domain.repositories.workspace_repository import (
    UserRepository,
    WorkspaceRepository,
)
from ..database.models import UserModel, WorkspaceModel

DEFAULT_WORKSPACE_ID = "default"


class SqlWorkspaceRepository(WorkspaceRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get(self, workspace_id: str) -> Workspace | None:
        with self._sf() as s:
            row = s.get(WorkspaceModel, workspace_id)
            return Workspace(id=row.id, name=row.name, created_at=row.created_at) if row else None

    def ensure_default(self, name: str | None = None) -> Workspace:
        with self._sf() as s:
            row = s.get(WorkspaceModel, DEFAULT_WORKSPACE_ID)
            if row is None:
                ws = Workspace(name=name or "Equipo comercial")
                ws.id = DEFAULT_WORKSPACE_ID
                s.add(WorkspaceModel(id=ws.id, name=ws.name, created_at=ws.created_at))
                s.commit()
                return ws
            if name and row.name != name:
                row.name = name
                s.commit()
            return Workspace(id=row.id, name=row.name, created_at=row.created_at)


class SqlUserRepository(UserRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get(self, user_id: str) -> User | None:
        with self._sf() as s:
            row = s.get(UserModel, user_id)
            return self._to_entity(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        with self._sf() as s:
            row = s.execute(
                select(UserModel).where(func.lower(UserModel.email) == normalized)
            ).scalar_one_or_none()
            return self._to_entity(row) if row else None

    def add(self, user: User) -> User:
        with self._sf() as s:
            s.add(
                UserModel(
                    id=user.id,
                    workspace_id=user.workspace_id,
                    email=user.email,
                    full_name=user.full_name,
                    role=user.role,
                    password_hash=user.password_hash,
                    is_active=user.is_active,
                    created_at=user.created_at,
                )
            )
            s.commit()
            return user

    def list_by_workspace(self, workspace_id: str) -> list[User]:
        with self._sf() as s:
            rows = (
                s.execute(
                    select(UserModel)
                    .where(UserModel.workspace_id == workspace_id)
                    .order_by(UserModel.created_at)
                )
                .scalars()
                .all()
            )
            return [self._to_entity(r) for r in rows]

    def update(self, user: User) -> User:
        with self._sf() as s:
            row = s.get(UserModel, user.id)
            if row is None:
                raise NotFoundError("Usuario no encontrado")
            row.email = user.email
            row.full_name = user.full_name
            row.role = user.role
            row.is_active = user.is_active
            row.password_hash = user.password_hash
            s.commit()
            return user

    @staticmethod
    def _to_entity(row: UserModel) -> User:
        return User(
            id=row.id,
            workspace_id=row.workspace_id,
            email=row.email,
            full_name=row.full_name,
            role=row.role,
            password_hash=row.password_hash,
            is_active=row.is_active,
            created_at=row.created_at,
        )
