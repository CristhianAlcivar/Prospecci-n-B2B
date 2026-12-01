"""Cifrado simétrico de las claves de proveedores guardadas en la base.

Fernet (AES-128-CBC + HMAC-SHA256) con una clave derivada por SHA-256 del
material configurado (``SECRETS_ENCRYPTION_KEY`` o, si falta, ``JWT_SECRET``).
Un valor que no se puede descifrar (se cambió la clave) devuelve ``None``: la
app arranca igual y esa integración vuelve a su valor del ``.env``.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, key_material: str) -> None:
        if not (key_material or "").strip():
            raise ValueError("SecretBox necesita material de clave")
        digest = hashlib.sha256(key_material.encode("utf-8")).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str | None:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return None

