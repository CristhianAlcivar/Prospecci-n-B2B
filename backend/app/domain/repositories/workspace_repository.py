from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.user import User
from ..entities.workspace import Workspace


class WorkspaceRepository(ABC):
    @abstractmethod
    def get(self, workspace_id: str) -> Workspace | None: ...

    @abstractmethod
    def ensure_default(self, name: str | None = None) -> Workspace:
        """Return the default workspace, creating it (or renaming it to
        ``name``) when needed."""


class UserRepository(ABC):
    @abstractmethod
    def get(self, user_id: str) -> User | None: ...

    @abstractmethod
    def get_by_email(self, email: str) -> User | None:
        """Return the user with this email (case-insensitive) or None."""

    @abstractmethod
    def add(self, user: User) -> User:
        """Persist a new user and return it."""

    @abstractmethod
    def list_by_workspace(self, workspace_id: str) -> list[User]:
        """List users belonging to a company (workspace)."""

    @abstractmethod
    def update(self, user: User) -> User:
        """Persist changes to an existing user."""
