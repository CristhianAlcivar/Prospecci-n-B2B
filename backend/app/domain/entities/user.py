from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class User:
    """A commercial (sales rep) operating inside a workspace (a company).

    ``role`` is "admin" or "sales"; only admins may create other users.
    ``password_hash`` holds a bcrypt hash — never the plaintext password.
    """

    email: str
    full_name: str
    workspace_id: str
    role: str = "sales"
    password_hash: str | None = None
    is_active: bool = True
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"
