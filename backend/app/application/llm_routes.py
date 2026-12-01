"""Formato de LLM_ROUTES / LLM_FALLBACK (puro: sin red ni SDKs).

Vive en la capa de aplicación porque lo usan tanto el enrutador de
infraestructura como la validación de lo que se guarda desde la vista.
"""
from __future__ import annotations

from dataclasses import dataclass

PROVIDERS = ("openai", "anthropic")
AGENTS = (
    "research", "signals", "brief", "outreach", "validator",
    "people", "orchestrator", "memory", "identity", "notes", "filters",
)


@dataclass(frozen=True)
class RouteSpec:
    provider: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}"


class RouteConfigError(ValueError):
    pass


def parse_chain(spec: str) -> list[RouteSpec]:
    """``"anthropic:claude-x|openai:gpt-y"`` → dos entradas, en orden."""
    out: list[RouteSpec] = []
    for part in (spec or "").split("|"):
        part = part.strip()
        if not part:
            continue
        provider, sep, model = part.partition(":")
        provider, model = provider.strip().lower(), model.strip()
        if not sep or provider not in PROVIDERS or not model:
            raise RouteConfigError(
                f"Entrada de modelo inválida «{part}»: usa proveedor:modelo "
                f"con proveedor en {', '.join(PROVIDERS)}"
            )
        out.append(RouteSpec(provider, model))
    return out


def parse_routes(spec: str) -> dict[str, list[RouteSpec]]:
    """``"research=a:x|b:y;validator=b:y"`` → {agente: cadena}."""
    routes: dict[str, list[RouteSpec]] = {}
    for item in (spec or "").replace("\n", ";").split(";"):
        item = item.strip()
        if not item:
            continue
        agent, sep, chain = item.partition("=")
        agent = agent.strip().lower()
        if not sep or agent not in AGENTS:
            raise RouteConfigError(
                f"Ruta inválida «{item}»: usa agente=proveedor:modelo; "
                f"agentes válidos: {', '.join(AGENTS)}"
            )
        routes[agent] = parse_chain(chain)
    return routes


