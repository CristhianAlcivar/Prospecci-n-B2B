"""Identifier helpers. IDs are opaque hex strings (UUID4)."""
from __future__ import annotations

import uuid


def new_id() -> str:
    """Generate a new opaque entity identifier."""
    return uuid.uuid4().hex
