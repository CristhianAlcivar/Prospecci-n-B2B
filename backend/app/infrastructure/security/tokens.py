"""PyJWT-based access tokens (HS256 by default)."""
from __future__ import annotations

from datetime import timedelta

import jwt

from ...application.errors import AuthenticationError
from ...application.ports.security import TokenService
from ...domain.clock import utcnow


class JwtTokenService(TokenService):
    def __init__(
        self, secret: str, algorithm: str = "HS256", expire_minutes: int = 480
    ) -> None:
        self._secret = secret
        self._alg = algorithm
        self._ttl = timedelta(minutes=expire_minutes)

    def issue(self, subject: str, claims: dict | None = None) -> str:
        now = utcnow()
        payload: dict = {"sub": subject, "iat": now, "exp": now + self._ttl}
        if claims:
            payload.update(claims)
        return jwt.encode(payload, self._secret, algorithm=self._alg)

    def verify(self, token: str) -> dict:
        try:
            return jwt.decode(token, self._secret, algorithms=[self._alg])
        except jwt.PyJWTError as exc:
            raise AuthenticationError("Token inválido o expirado") from exc
