"""Email value object — light validation, exposes the domain part."""
from __future__ import annotations

import re
from dataclasses import dataclass

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True, slots=True)
class Email:
    value: str

    def __post_init__(self) -> None:
        if not _EMAIL_RE.match(self.value):
            raise ValueError(f"Invalid email: {self.value!r}")

    @property
    def domain(self) -> str:
        return self.value.split("@", 1)[1].lower()

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value
