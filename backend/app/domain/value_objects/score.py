"""Lead score value object — a 0..100 integer with a qualitative band."""
from __future__ import annotations

from dataclasses import dataclass

from .enums import ScoreBand

WARM_THRESHOLD = 40
HOT_THRESHOLD = 70


@dataclass(frozen=True, slots=True)
class Score:
    value: int

    def __post_init__(self) -> None:
        if not 0 <= self.value <= 100:
            raise ValueError("Score must be between 0 and 100")

    @property
    def band(self) -> ScoreBand:
        if self.value >= HOT_THRESHOLD:
            return ScoreBand.HOT
        if self.value >= WARM_THRESHOLD:
            return ScoreBand.WARM
        return ScoreBand.COLD

    @classmethod
    def clamped(cls, raw: float) -> "Score":
        """Build a Score from any number, clamping into [0, 100]."""
        return cls(int(max(0, min(100, round(raw)))))
