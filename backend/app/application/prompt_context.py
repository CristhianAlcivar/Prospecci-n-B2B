"""ContextAssembler — the ONE place that composes CAG + RAG into a prompt.

Before this module each agent hand-rolled its own context: some pasted the CAG
block, only one ever called the retriever, and every one of them wrapped
`context.get()` in its own try/except. The result was that the agents producing
the actual sales value (brief, outreach, buy signals) wrote from the model's
priors instead of from the workspace's knowledge base.

Two halves, different lifetimes:

- **CAG** (cache-augmented): small, stable, identical on every call — brand
  tone, ICP, offer, constraints. Cached in process and injected verbatim.
- **RAG** (retrieval-augmented): recomputed per account, only the chunks that
  clear the relevance floor, each carrying its source label.

They are rendered in that order — stable first, volatile last — for two
reasons. The prompt reads better (rules, then evidence, then task, with the
account's specifics nearest the instruction), and an unchanging prefix is what
provider-side prompt caching can actually reuse across the weekly pipeline.

Failure is contained here on purpose: a missing YAML or a vector store that is
down degrades the prompt to whatever survived. Never raises — a brief with less
context beats no brief at all, and the agents already fall back to templates
when the LLM itself fails.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..domain.entities.target_company import TargetCompany
from ..domain.value_objects.enums import KnowledgeType
from .agents.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from .dto.context import CommercialContext
from .dto.retrieval import RetrievedChunk, RetrievedKnowledge
from .ports.context import CommercialContextPort

logger = logging.getLogger("prospeccion.context")

# What may ground a sales argument. LEAD / PROFILE / CONVERSATION are indexed
# in the same store but they are per-person CRM records: pulling one into a
# brief lets another account's notes read as evidence about this one.
SALES_DOC_TYPES: tuple[str, ...] = (
    KnowledgeType.PLAYBOOK.value,
    KnowledgeType.COMPANY.value,
    KnowledgeType.OFFER.value,
    KnowledgeType.OTHER.value,
)

# Retrieval defaults, tuned for a brief-sized prompt. Overridable per call and
# from settings — see `Settings.rag_top_k` / `rag_min_score`.
_DEFAULT_TOP_K = 4
# Measured, not guessed. With text-embedding-3-small over a sample of sales
# documents, an off-topic query peaked at 0.226 and an unrelated document (an
# HR policy) scored 0.263 against an on-topic query, while every genuinely
# relevant chunk landed above 0.358. 0.30 sits in that gap. Holds at both 384
# and 1536 dimensions. Re-measure once the real knowledge base is loaded.
_DEFAULT_MIN_SCORE = 0.30
_DEFAULT_MAX_PER_DOC = 2

# An embedding query is not a prompt: past a couple of sentences the extra
# words dilute the vector instead of sharpening it.
_MAX_QUERY_CHARS = 400


@dataclass(frozen=True)
class PromptContext:
    """The assembled context for one LLM call."""

    # The raw CAG object, not just its rendered block: agents also read single
    # fields off it (`languages[0]` to pick the reply language, `icp` to seed a
    # retrieval query), and re-parsing them out of the text would be absurd.
    commercial: CommercialContext | None = None
    rag: RetrievedKnowledge = field(default_factory=RetrievedKnowledge)

    @property
    def cag(self) -> str:
        return self.commercial.as_prompt_block() if self.commercial else ""

    def blocks(self) -> list[str]:
        """Prompt sections, stable first. Empty sections are dropped."""
        return [block for block in (self.cag, self.rag.as_prompt_block()) if block]

    def language(self, default: str = "es") -> str:
        if self.commercial and self.commercial.languages:
            return self.commercial.languages[0]
        return default

    @property
    def sources(self) -> list[str]:
        """Source labels behind the retrieved half (for the audit trail)."""
        return self.rag.sources

    @property
    def chunk_count(self) -> int:
        return len(self.rag.chunks)


class ContextAssembler:
    """Builds a `PromptContext` from the workspace's CAG + knowledge base.

    Both collaborators are optional so the assembler can be wired in tests and
    offline runs with neither: it then yields an empty context and every agent
    keeps working exactly as it did before RAG existed.
    """

    def __init__(
        self,
        context: CommercialContextPort | None = None,
        knowledge: KnowledgeRetrievalAgent | None = None,
        *,
        top_k: int = _DEFAULT_TOP_K,
        min_score: float = _DEFAULT_MIN_SCORE,
        max_per_document: int = _DEFAULT_MAX_PER_DOC,
        allow_simulated: bool = False,
    ) -> None:
        self._context = context
        self._knowledge = knowledge
        self._top_k = top_k
        self._min_score = min_score
        self._max_per_document = max_per_document
        # Simulated embeddings are not "slightly worse retrieval": measured on
        # this repo's own seed documents they rank an HR policy above the
        # matching playbook and score an unrelated query in the same band as a
        # relevant one. Text picked that way is noise, and pasting it under a
        # heading that tells the model it is the only valid source of facts is
        # worse than sending no knowledge at all. So retrieval-for-prompts is
        # OFF unless the embeddings are real. Same reasoning as `resolve_llm`.
        # getattr, not attribute access: this class promises never to raise,
        # and that promise has to hold in its constructor too. The port's own
        # default is False, so an object that does not answer is taken at its
        # word and treated as real.
        self._suppressed = (
            knowledge is not None
            and getattr(knowledge, "simulated", False)
            and not allow_simulated
        )
        if self._suppressed:
            logger.warning(
                "RAG DESACTIVADO en los prompts: EMBEDDING_PROVIDER produce vectores "
                "simulados (hashing), que no ordenan por significado. Los briefs y "
                "mensajes se generarán solo con el contexto comercial (CAG). Configura "
                "EMBEDDING_PROVIDER=openai y reindexa (POST /knowledge/reindex) para "
                "que la base de conocimiento fundamente las hipótesis."
            )

    def build(
        self,
        workspace_id: str | None,
        query: str = "",
        *,
        doc_types: Sequence[str] | None = None,
        top_k: int | None = None,
    ) -> PromptContext:
        return PromptContext(
            commercial=self.commercial(),
            rag=self._retrieve(workspace_id, query, doc_types=doc_types, top_k=top_k),
        )

    def for_company(
        self,
        company: TargetCompany,
        *,
        extra: str = "",
        doc_types: Sequence[str] | None = None,
        top_k: int | None = None,
    ) -> PromptContext:
        """Context for an account, with the retrieval query derived from it."""
        return self.build(
            company.workspace_id,
            company_query(company, extra=extra),
            doc_types=doc_types,
            top_k=top_k,
        )

    # --- halves -----------------------------------------------------
    def commercial(self) -> CommercialContext | None:
        """The cached CAG payload, or None if it cannot be loaded.

        Public because a caller sometimes needs it BEFORE `build()`: the lead
        outreach agent seeds its retrieval query with the ICP, so it has to read
        the context to know what to search for.
        """
        if self._context is None:
            return None
        try:
            return self._context.get()
        except Exception:  # pragma: no cover - CAG is best-effort
            logger.exception("commercial context unavailable")
            return None

    def _retrieve(
        self,
        workspace_id: str | None,
        query: str,
        *,
        doc_types: Sequence[str] | None,
        top_k: int | None,
    ) -> RetrievedKnowledge:
        if (
            self._knowledge is None
            or self._suppressed
            or not workspace_id
            or not query.strip()
        ):
            return RetrievedKnowledge(query=query)
        try:
            matches = self._knowledge.retrieve(
                workspace_id,
                query,
                top_k if top_k is not None else self._top_k,
                min_score=self._min_score,
                doc_types=doc_types,
                max_per_document=self._max_per_document,
            )
        except Exception:  # pragma: no cover - store/embeddings down
            logger.exception("knowledge retrieval failed for %s", workspace_id)
            return RetrievedKnowledge(query=query)
        return RetrievedKnowledge(
            query=query,
            chunks=[
                RetrievedChunk(
                    content=m.content,
                    score=round(m.score, 4),
                    document_id=m.metadata.get("document_id"),
                    title=m.metadata.get("title"),
                    doc_type=m.metadata.get("doc_type"),
                )
                for m in matches
            ],
        )


def company_query(company: TargetCompany, *, extra: str = "") -> str:
    """The text we embed to find knowledge relevant to ONE account.

    Built from what actually discriminates between documents — industry, the
    CX stack we detected, the buy signals — rather than the whole account
    record. The company's own name is left out on purpose: it is a proper noun
    that matches nothing in a generic playbook and only adds noise to the
    vector.
    """
    parts: list[str] = []
    if company.industry:
        parts.append(company.industry)
    if company.technologies:
        parts.append(" ".join(company.technologies[:4]))
    if company.tech_verdict:
        parts.append(company.tech_verdict)
    # Shape written by BuySignalAgent.as_dict: category/description/strength.
    for signal in company.buy_signals[:3]:
        if not isinstance(signal, dict):
            continue
        description = str(signal.get("description") or "").strip()
        if description:
            parts.append(description[:120])
    if company.research_summary:
        parts.append(company.research_summary[:200])
    if extra:
        parts.append(extra)
    return " ".join(" ".join(parts).split())[:_MAX_QUERY_CHARS]
