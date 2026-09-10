"""RAG payload: the chunks retrieved for ONE prompt, with their provenance.

Deliberately next to the CAG payload (`dto/context.py`): both render a prompt
block, and `ContextAssembler` stitches them together in a fixed order. The
difference is lifetime — the CAG block is stable across every call, this one
is recomputed per account.

Provenance is not decoration: a brief that claims "reducimos AHT 22% en banca"
is only trustworthy if the AE can trace it to the document that says so.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RetrievedChunk:
    """One knowledge chunk that survived retrieval, with where it came from."""

    content: str
    score: float
    document_id: str | None = None
    title: str | None = None
    doc_type: str | None = None

    @property
    def label(self) -> str:
        """Short source tag for the citation line ("Casos banca · playbook")."""
        title = (self.title or "").strip() or "Documento sin título"
        return f"{title} · {self.doc_type}" if self.doc_type else title


@dataclass
class RetrievedKnowledge:
    """The RAG half of a prompt: chunks + the query that found them."""

    query: str = ""
    chunks: list[RetrievedChunk] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.chunks)

    @property
    def sources(self) -> list[str]:
        """Unique source labels in retrieval order (best match first).

        Order is preserved rather than sorted: the caller shows these as
        "en qué se basó el brief", and the strongest match earning the top
        line is the useful reading.
        """
        seen: list[str] = []
        for chunk in self.chunks:
            if chunk.label not in seen:
                seen.append(chunk.label)
        return seen

    def as_prompt_block(self) -> str:
        """Render as a numbered, citable prompt section.

        Returns "" when nothing was retrieved so the assembler can drop the
        section entirely — an empty "## CONOCIMIENTO INTERNO" heading reads to
        the model as "the knowledge base says nothing about this account",
        which is a claim we have not verified (it may simply be unindexed).
        """
        if not self.chunks:
            return ""
        lines = [
            "## CONOCIMIENTO INTERNO (RAG)",
            "Fragmentos recuperados de la base de conocimiento del workspace. "
            "Son la ÚNICA fuente válida para afirmar casos de éxito, cifras, "
            "capacidades del producto o precios. Si un dato no está aquí ni en "
            "la evidencia de la cuenta, NO lo afirmes.",
        ]
        for idx, chunk in enumerate(self.chunks, start=1):
            lines.append(f"[{idx}] ({chunk.label}) {chunk.content}")
        return "\n".join(lines)
