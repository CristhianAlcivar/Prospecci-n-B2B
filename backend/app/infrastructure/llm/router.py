"""Orquestación multimodelo: un modelo (y su cadena de respaldo) por agente.

``LLM_ROUTES`` asigna a cada agente una cadena ``proveedor:modelo|...``. La
cadena se envuelve en ``ChainLLM``: si el primer modelo falla (red, cuota,
error del proveedor), contesta el siguiente, y el nombre del que respondió
queda registrado. Así el validador puede ser un modelo distinto del redactor
(uno revisa al otro) y una caída de un proveedor no detiene a los agentes.

Reglas de honestidad, iguales a las de ``resolve_llm``:

* Una entrada sin API key se descarta con un aviso, nunca se sustituye en
  silencio por otro proveedor que nadie configuró para ese agente.
* Si a un agente no le queda ninguna entrada válida, usa el modelo por
  defecto (que ya es ruidoso si es simulado).
* Las claves nunca salen en el estado: solo proveedor y modelo.
"""
from __future__ import annotations

import logging
import threading

from ...application.llm_routes import (  # re-exported for callers of this module
    AGENTS,
    PROVIDERS,
    RouteConfigError,
    RouteSpec,
    parse_chain,
    parse_routes,
)
from ...application.ports.llm import LLMPort

logger = logging.getLogger("prospeccion.llm.router")

__all__ = [
    "AGENTS", "PROVIDERS", "RouteConfigError", "RouteSpec", "parse_chain", "parse_routes",
    "ChainLLM", "LLMRouter", "build_provider_llm",
]


class ChainLLM(LLMPort):
    """Prueba cada modelo en orden y devuelve la primera respuesta.

    ``last_used`` dice qué modelo contestó la última llamada (por hilo), para
    trazas y para que una UI muestre quién escribió qué."""

    def __init__(self, members: list[LLMPort]) -> None:
        if not members:
            raise ValueError("ChainLLM necesita al menos un modelo")
        self._members = members
        self._local = threading.local()

    @property
    def members(self) -> list[LLMPort]:
        return list(self._members)

    @property
    def name(self) -> str:
        return " → ".join(m.name for m in self._members)

    @property
    def is_simulated(self) -> bool:
        # Real if the first member is real: fallbacks only run on failure.
        return bool(getattr(self._members[0], "is_simulated", False))

    @property
    def last_used(self) -> str | None:
        return getattr(self._local, "last", None)

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str:
        errors: list[str] = []
        for member in self._members:
            try:
                text = member.complete(
                    prompt, system=system, temperature=temperature, max_tokens=max_tokens
                )
            except Exception as exc:  # proveedor caído / cuota / red
                logger.warning("LLM %s falló (%s); probando el siguiente", member.name, type(exc).__name__)
                errors.append(f"{member.name}: {type(exc).__name__}")
                continue
            self._local.last = member.name
            return text
        raise RuntimeError("Todos los modelos de la cadena fallaron: " + "; ".join(errors))


def build_provider_llm(spec: RouteSpec, settings) -> LLMPort | None:
    """Adaptador real para una entrada, o None si falta su API key."""
    if spec.provider == "openai":
        key, base = settings.openai_api_key, settings.openai_base_url
    else:
        key, base = settings.anthropic_api_key, settings.anthropic_base_url
    if not (key or "").strip():
        logger.warning("Ruta %s descartada: falta la API key de %s", spec.label, spec.provider)
        return None
    if spec.provider == "openai":
        from .openai_llm import OpenAILLM

        return OpenAILLM(key.strip(), spec.model, base_url=base)
    from .anthropic_llm import AnthropicLLM

    return AnthropicLLM(key.strip(), spec.model, base_url=base)


class LLMRouter:
    """Entrega el LLM de cada agente según ``LLM_ROUTES``."""

    def __init__(self, settings, default: LLMPort) -> None:
        self._default = self._with_fallback(default, settings)
        self._by_agent: dict[str, LLMPort] = {}
        for agent, chain in parse_routes(settings.llm_routes).items():
            members = [m for m in (build_provider_llm(s, settings) for s in chain) if m is not None]
            if members:
                self._by_agent[agent] = members[0] if len(members) == 1 else ChainLLM(members)
            else:
                logger.warning("Agente %s sin modelos válidos: usa el modelo por defecto", agent)

    @staticmethod
    def _with_fallback(default: LLMPort, settings) -> LLMPort:
        if getattr(default, "is_simulated", False):
            return default  # un simulado no se "respalda": es la señal de que falta configuración
        chain = parse_chain(settings.llm_fallback)
        extra = [m for m in (build_provider_llm(s, settings) for s in chain) if m is not None]
        return ChainLLM([default, *extra]) if extra else default

    @property
    def default(self) -> LLMPort:
        return self._default

    def for_agent(self, agent: str) -> LLMPort:
        return self._by_agent.get(agent, self._default)

    def status(self) -> dict[str, str]:
        """Qué modelo (o cadena) usa cada agente. Sin secretos."""
        return {agent: self.for_agent(agent).name for agent in AGENTS}
