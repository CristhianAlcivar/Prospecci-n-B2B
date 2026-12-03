"""CAG payload: the small, stable commercial context that is cached and
injected verbatim into prompts (brand tone, ICP, offer, constraints,
scoring rules).

What belongs here vs. in the RAG knowledge base is a size-and-churn call, not a
topic one: this block is paid for on EVERY LLM call, so it holds only what is
true for every account and fits in a few lines — who we sell to, how we sound,
what we must never do. Case studies, metrics, objection handling and product
detail are long and account-specific: they belong in the knowledge base, where
retrieval pays only for the fragments that match. See `prompt_context.py`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# The block travels on every LLM call: past this many names the list costs more
# tokens than it is worth (the deterministic filter still drops all of them).
_MAX_CLIENTS_IN_PROMPT = 60


@dataclass(frozen=True)
class ExistingClient:
    """A company we ALREADY work with: never a prospect.

    ``name`` is matched as a fragment of the registry/web name (accents,
    case, punctuation and legal suffixes ignored); ``ruc`` and ``domain`` are
    exact and therefore the safest way to identify one.
    """

    name: str = ""
    ruc: str | None = None
    domain: str | None = None

    @property
    def label(self) -> str:
        return self.name or self.domain or self.ruc or ""


@dataclass
class CommercialContext:
    brand_tone: str = ""
    icp: str = ""
    icp_keywords: list[str] = field(default_factory=list)
    offer: str = ""
    constraints: list[str] = field(default_factory=list)
    scoring_rules: dict = field(default_factory=dict)
    languages: list[str] = field(default_factory=lambda: ["es"])
    # Why us instead of the alternative — short claims only, no metrics. A
    # number without a source in the knowledge base is a number the model will
    # happily reuse in a brief as if it were verified.
    differentiators: list[str] = field(default_factory=list)
    # Who is NOT a fit. Stated explicitly because a model asked to find a pain
    # will always find one, including for accounts we should walk away from.
    disqualifiers: list[str] = field(default_factory=list)
    # Current clients (clientes_actuales): every search drops them and every
    # agent is told not to propose them as prospects.
    existing_clients: list[ExistingClient] = field(default_factory=list)

    def as_prompt_block(self) -> str:
        """Render the context as a compact prompt section."""
        lines = [
            "## CONTEXTO COMERCIAL (no inventar fuera de esto)",
            f"- Tono de marca: {self.brand_tone}",
            f"- ICP (cliente ideal): {self.icp}",
            f"- Oferta: {self.offer}",
        ]
        if self.icp_keywords:
            lines.append(f"- Palabras clave ICP: {', '.join(self.icp_keywords)}")
        if self.differentiators:
            lines.append("- Diferenciadores:")
            lines.extend(f"    * {d}" for d in self.differentiators)
        if self.disqualifiers:
            lines.append("- Señales de NO encaje (dilo si aplica, no fuerces el encaje):")
            lines.extend(f"    * {d}" for d in self.disqualifiers)
        if self.existing_clients:
            names = [c.label for c in self.existing_clients if c.label]
            shown = ", ".join(names[:_MAX_CLIENTS_IN_PROMPT])
            if len(names) > _MAX_CLIENTS_IN_PROMPT:
                shown += f" (y {len(names) - _MAX_CLIENTS_IN_PROMPT} más)"
            lines.append(
                "- Clientes actuales (YA trabajamos con ellos): NO los propongas como "
                "prospectos, no los incluyas en búsquedas ni recomendaciones de a quién "
                f"contactar: {shown}"
            )
        if self.constraints:
            lines.append("- Restricciones:")
            lines.extend(f"    * {c}" for c in self.constraints)
        return "\n".join(lines)
