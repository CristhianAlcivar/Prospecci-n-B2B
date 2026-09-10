"""bcrypt password hasher (prebuilt wheels on Windows — no compiler needed)."""
from __future__ import annotations

import bcrypt

from ...application.ports.security import PasswordHasher

# bcrypt only considers the first 72 bytes of the input; longer values raise
# in bcrypt>=4. Truncating keeps hashing robust for arbitrary-length input.
_MAX_BYTES = 72


class BcryptPasswordHasher(PasswordHasher):
    def __init__(self, rounds: int = 12) -> None:
        self._rounds = rounds

    def hash(self, plain: str) -> str:
        salt = bcrypt.gensalt(rounds=self._rounds)
        return bcrypt.hashpw(self._encode(plain), salt).decode("utf-8")

    def verify(self, plain: str, hashed: str | None) -> bool:
        if not hashed:
            return False
        try:
            return bcrypt.checkpw(self._encode(plain), hashed.encode("utf-8"))
        except (ValueError, TypeError):
            return False

    @staticmethod
    def _encode(plain: str) -> bytes:
        return plain.encode("utf-8")[:_MAX_BYTES]
