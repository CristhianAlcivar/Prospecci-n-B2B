"""Application-level errors. The API layer maps these to HTTP codes."""
from __future__ import annotations


class ApplicationError(Exception):
    """Base class for expected application errors."""


class NotFoundError(ApplicationError):
    pass


class ValidationError(ApplicationError):
    pass


class ConflictError(ApplicationError):
    pass


class ConnectorDisabledError(ApplicationError):
    """Raised when an opt-in connector (e.g. WhatsApp) is used while off."""


class AuthenticationError(ApplicationError):
    """Bad/missing credentials or an invalid/expired token (-> HTTP 401)."""


class AuthorizationError(ApplicationError):
    """Authenticated but lacking permission for the action (-> HTTP 403)."""
