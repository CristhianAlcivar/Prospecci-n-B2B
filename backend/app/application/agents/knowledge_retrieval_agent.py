"""KnowledgeRetrievalAgent — the RAG core.

Embeds knowledge chunks into the vector store and retrieves the most
relevant ones for a query, scoped to a workspace.

Retrieval is not just "top_k by cosine": a vector store ALWAYS returns its k
nearest neighbours, even when the nearest one is unrelated. Feeding those to a
brief-writing prompt is how an LLM ends up citing the WhatsApp playbook as
evidence about a bank. Hence the three filters below (`min_score`,
`doc_types`, `max_per_document`).
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from ...domain.entities.knowledge_document import KnowledgeDocument
from ...domain.value_objects.identifiers import new_id
from ..dto.external import VectorMatch, VectorRecord
from ..ports.embeddings import EmbeddingPort
from ..ports.vector_store import VectorStorePort

# Every filter below prunes AFTER the store has ranked, so asking it for
# exactly top_k would return fewer than top_k whenever anything is pruned.
# Over-fetch, then cut. The cap keeps a large top_k from pulling the whole
# index into memory.
_FETCH_MULTIPLIER = 4
_MAX_FETCH = 40


class KnowledgeRetrievalAgent:
    def __init__(self, embeddings: EmbeddingPort, vector_store: VectorStorePort) -> None:
        self._embeddings = embeddings
        self._vector_store = vector_store

    @property
    def simulated(self) -> bool:
        """Whether the underlying vectors are a hashing stand-in.

        Surfaced so `ContextAssembler` can decline to hand simulated results
        to a prompt. Search-by-a-human (`/knowledge/search`) is fine either
        way — a person can see that a hit is nonsense; a model cannot.
        """
        return getattr(self._embeddings, "simulated", False)

    def index_document(self, document: KnowledgeDocument, chunks: list[str]) -> int:
        if not chunks:
            return 0
        vectors = self._embeddings.embed(chunks)
        records = [
            VectorRecord(
                id=new_id(),
                embedding=vector,
                content=chunk,
                workspace_id=document.workspace_id,
                metadata={
                    "document_id": document.id,
                    "title": document.title,
                    "doc_type": document.doc_type.value,
                    "chunk_index": idx,
                },
            )
            for idx, (chunk, vector) in enumerate(zip(chunks, vectors))
        ]
        self._vector_store.upsert(records)
        return len(records)

    def purge(self, workspace_id: str) -> None:
        """Drop every indexed chunk of a workspace (precedes a full reindex).

        Goes through the agent rather than handing the store to the use case
        so the vector index stays behind one collaborator.
        """
        self._vector_store.delete(workspace_id=workspace_id)

    def retrieve(
        self,
        workspace_id: str,
        query: str,
        top_k: int = 5,
        *,
        min_score: float = 0.0,
        doc_types: Sequence[str] | None = None,
        max_per_document: int | None = None,
    ) -> list[VectorMatch]:
        """Best `top_k` chunks for `query`, after quality filtering.

        - `min_score`: cosine floor. Both stores return cosine similarity, so
          0.0 means "no correlation" and negatives mean actively dissimilar;
          anything below the floor is dropped rather than padded in.
        - `doc_types`: restrict to certain `KnowledgeType` values (e.g. only
          case studies when grounding a value hypothesis). Applied here and
          not via the store's `filters`, which can only match ONE exact value.
        - `max_per_document`: cap chunks per source document so one long PDF
          cannot occupy every slot and crowd out the other sources.
        """
        if not query.strip() or top_k <= 0:
            return []
        embedding = self._embeddings.embed_one(query)
        fetch = min(_MAX_FETCH, max(top_k, top_k * _FETCH_MULTIPLIER))
        candidates = self._vector_store.query(
            embedding, top_k=fetch, workspace_id=workspace_id
        )
        wanted = {str(d) for d in doc_types} if doc_types else None

        selected: list[VectorMatch] = []
        per_doc: Counter[str] = Counter()
        for match in candidates:
            if match.score < min_score:
                # Both stores return candidates sorted by score descending,
                # so the first one under the floor ends the scan.
                break
            if wanted is not None and str(match.metadata.get("doc_type")) not in wanted:
                continue
            if max_per_document is not None:
                # Chunks of an un-indexed document fall back to their own id,
                # which keeps them individually counted instead of collapsing
                # every metadata-less chunk into one bucket.
                doc = str(match.metadata.get("document_id") or match.id)
                if per_doc[doc] >= max_per_document:
                    continue
                per_doc[doc] += 1
            selected.append(match)
            if len(selected) >= top_k:
                break
        return selected
