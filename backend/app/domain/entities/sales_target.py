from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class SalesTarget:
    """Monthly sales goal (amount to win) of one seller.

    ``owner`` is the seller's name, the same free-text value projects carry in
    ``SalesProject.owner``; one row per (workspace, owner, year, month)."""

    workspace_id: str
    owner: str
    year: int
    month: int  # 1-12
    amount: float
    currency: str = "USD"
    updated_by: str = ""
    id: str = field(default_factory=new_id)
    updated_at: datetime = field(default_factory=utcnow)
