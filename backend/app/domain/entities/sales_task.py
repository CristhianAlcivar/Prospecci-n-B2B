from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..services.sales_process import is_overdue
from ..value_objects.enums import TaskStatus
from ..value_objects.identifiers import new_id


@dataclass
class SalesTask:
    """A follow-up commitment on an account ("Enviar propuesta el viernes")."""

    workspace_id: str
    company_id: str
    title: str
    due_at: datetime | None = None
    project_id: str | None = None
    status: str = TaskStatus.PENDIENTE.value  # pendiente | hecha
    done_at: datetime | None = None
    assigned_to: str = ""
    created_by: str = ""
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def touch(self) -> None:
        self.updated_at = utcnow()

    @property
    def is_pending(self) -> bool:
        return self.status == TaskStatus.PENDIENTE.value

    def overdue(self, now: datetime | None = None) -> bool:
        return is_overdue(status=self.status, due_at=self.due_at, now=now or utcnow())

    def set_status(self, status: str, *, when: datetime | None = None) -> None:
        """``hecha`` stamps ``done_at`` (keeping the first one); back to
        ``pendiente`` clears it."""
        if status not in (TaskStatus.PENDIENTE.value, TaskStatus.HECHA.value):
            raise ValueError(f"Estado de tarea no válido: {status}")
        if status == TaskStatus.HECHA.value:
            self.done_at = self.done_at or when or utcnow()
        else:
            self.done_at = None
        self.status = status
        self.touch()
