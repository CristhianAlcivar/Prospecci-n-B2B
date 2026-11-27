"""Deterministic offline LLM. Lets the whole app run with no API key,
and keeps tests reproducible. Swap for OpenAI/Anthropic via env."""
from __future__ import annotations

import re

from ...application.ports.llm import SIMULATED_PREFIX, LLMPort


class FakeLLM(LLMPort):
    @property
    def name(self) -> str:
        return "fake"

    @property
    def is_simulated(self) -> bool:
        return True

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str:
        low = prompt.lower()
        if "redacta un mensaje" in low:
            return self._outreach(prompt)
        if "resume" in low:
            return "Conversación inicial registrada; a la espera de respuesta del lead."
        return f"{SIMULATED_PREFIX} del proveedor LLM 'fake']"

    def _outreach(self, prompt: str) -> str:
        name = self._field(prompt, "nombre")
        headline = self._field(prompt, "titular")
        first = name.split()[0] if name else "Hola"
        if headline and headline.lower() not in ("", "n/d"):
            hook = f"me llamó la atención tu perfil ({headline})"
        else:
            hook = "vi tu interacción reciente en LinkedIn"
        return (
            f"Hola {first}, {hook}. "
            "Estamos ayudando a equipos comerciales B2B a conseguir más reuniones "
            "cualificadas a partir de señales reales de interés, sin spam. "
            "¿Te vendría bien una charla breve esta semana para ver si encaja en tu caso? "
            "Si no es el momento, sin problema."
        )

    @staticmethod
    def _field(prompt: str, label: str) -> str | None:
        m = re.search(rf"{label}\s*:\s*(.+)", prompt, re.IGNORECASE)
        return m.group(1).strip() if m else None
