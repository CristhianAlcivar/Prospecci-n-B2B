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
        if self.constraints:
            lines.append("- Restricciones:")
            lines.extend(f"    * {c}" for c in self.constraints)
        return "\n".join(lines)
