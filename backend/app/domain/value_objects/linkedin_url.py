"""LinkedIn URL value object — normalizes and validates profile/post URLs."""
from __future__ import annotations

import re
from dataclasses import dataclass

_PROFILE_RE = re.compile(r"linkedin\.com/in/([^/?#]+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class LinkedInUrl:
    value: str

    def __post_init__(self) -> None:
        if "linkedin.com" not in self.value.lower():
            raise ValueError(f"Not a LinkedIn URL: {self.value!r}")

    @property
    def normalized(self) -> str:
        """Lowercased, without query string / fragment / trailing slash."""
        v = re.split(r"[?#]", self.value.strip())[0].rstrip("/")
        return v.lower()

    @property
    def public_identifier(self) -> str | None:
        """The /in/<slug> part for profiles, if present."""
        m = _PROFILE_RE.search(self.value)
        return m.group(1).lower() if m else None

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.normalized
