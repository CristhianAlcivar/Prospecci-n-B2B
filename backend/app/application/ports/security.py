"""Security ports: how the application hashes passwords and issues tokens.

Concrete implementations (bcrypt, PyJWT) live in infrastructure/security and
are wired in the composition root, keeping the use cases framework-agnostic.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class PasswordHasher(ABC):
    @abstractmethod
    def hash(self, plain: str) -> str:
        """Return a salted hash of the plaintext password."""

    @abstractmethod
    def verify(self, plain: str, hashed: str | None) -> bool:
        """Return True iff ``plain`` matches ``hashed``. Never raises."""


class TokenService(ABC):
    @abstractmethod
    def issue(self, subject: str, claims: dict | None = None) -> str:
        """Return a signed access token for ``subject`` (the user id)."""

    @abstractmethod
    def verify(self, token: str) -> dict:
        """Decode/validate a token and return its claims.

        Raises ``AuthenticationError`` if the token is invalid or expired.
        """
