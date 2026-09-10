"""Construye e indexa el corpus del experimento en el prototipo real.

Usa exactamente la misma ruta de ingesta que la aplicación (`chunk_text` del
dominio + `KnowledgeRetrievalAgent.index_document` + `PgVectorStore`), de modo
que la recuperación evaluada es la del sistema, no una reimplementación.

Uso:
    python -m harness.build_corpus              # construye e indexa
    python -m harness.build_corpus --dry-run    # solo escribe el manifiesto
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from sqlalchemy import text

from .config import CONFIG, DIR_QUERIES, engine, openai_client, resolve_workspace_id
from .corpus_dynamic import build_dynamic_docs
from .corpus_stable import CorpusDoc, build_stable_docs

CORPUS_JSON = DIR_QUERIES / "corpus_manifest.json"
CORPUS_CSV = DIR_QUERIES / "corpus_manifest.csv"


def _retrieval_agent():
    """El agente RAG real del proyecto, con embeddings OpenAI y pgvector."""
    from app.application.agents.knowledge_retrieval_agent import KnowledgeRetrievalAgent
    from app.infrastructure.llm.embeddings import OpenAIEmbedding
    from app.infrastructure.vector_store.pgvector_store import PgVectorStore

    import os

    embeddings = OpenAIEmbedding(
        os.environ["OPENAI_API_KEY"], CONFIG.embedding_model, CONFIG.embedding_dim
    )
    store = PgVectorStore(engine(), CONFIG.embedding_dim, recreate_on_dim_change=False)
    return KnowledgeRetrievalAgent(embeddings, store)


def build_all() -> list[CorpusDoc]:
    docs = build_stable_docs() + build_dynamic_docs()
    ids = [d.doc_id for d in docs]
    if len(ids) != len(set(ids)):
        raise RuntimeError("doc_id duplicado en el corpus")
    return docs


def write_manifest(docs: list[CorpusDoc], indexed: dict[str, tuple[str, int]]) -> None:
    payload = []
    for d in docs:
        db_id, chunks = indexed.get(d.doc_id, ("", 0))
        payload.append({
            "doc_id": d.doc_id,
            "document_id_db": db_id,
            "title": d.title,
            "doc_type": d.doc_type,
            "knowledge_class": d.knowledge_class,
            "source": d.source,
            "chars": len(d.content),
            "chunks": chunks,
            "corpus_version": CONFIG.corpus_version,
        })
    CORPUS_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with CORPUS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(payload[0].keys()))
        w.writeheader()
        w.writerows(payload)
    # El texto completo, para reproducibilidad y auditoría.
    corpus_dir = DIR_QUERIES / "corpus_docs"
    corpus_dir.mkdir(exist_ok=True)
    for d in docs:
        (corpus_dir / f"{d.doc_id}.txt").write_text(
            f"# {d.title}\n# doc_type={d.doc_type} clase={d.knowledge_class}\n"
            f"# fuente={d.source}\n\n{d.content}\n",
            encoding="utf-8",
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--purge", action="store_true",
                    help="borra los vectores del workspace antes de indexar")
    args = ap.parse_args()

    docs = build_all()
    stable = [d for d in docs if d.knowledge_class == "estable"]
    dynamic = [d for d in docs if d.knowledge_class == "dinamico"]
    print(f"Corpus: {len(docs)} documentos ({len(stable)} estables, {len(dynamic)} dinámicos)")
    print(f"Caracteres totales: {sum(len(d.content) for d in docs):,}")

    if args.dry_run:
        write_manifest(docs, {})
        print(f"Manifiesto (dry-run) en {CORPUS_JSON}")
        return 0

    from sqlalchemy.orm import sessionmaker

    from app.domain.entities.knowledge_document import KnowledgeDocument
    from app.domain.services.text import chunk_text
    from app.domain.value_objects.enums import KnowledgeType
    from app.infrastructure.repositories.knowledge_repo import SqlKnowledgeRepository

    workspace_id = resolve_workspace_id()
    print(f"Workspace destino: {workspace_id}")
    agent = _retrieval_agent()
    eng = engine()
    # El repositorio real del proyecto, para que la fila se escriba igual que
    # cuando un usuario sube un documento desde la aplicación.
    repo = SqlKnowledgeRepository(sessionmaker(bind=eng, expire_on_commit=False))

    if args.purge:
        agent.purge(workspace_id)
        with eng.begin() as conn:
            conn.execute(
                text("DELETE FROM knowledge_documents WHERE workspace_id = :w"),
                {"w": workspace_id},
            )
        print("Vectores y documentos previos del workspace eliminados.")

    indexed: dict[str, tuple[str, int]] = {}
    total_chunks = 0
    for d in docs:
        document = KnowledgeDocument(
            workspace_id=workspace_id,
            title=d.title,
            content=d.content,
            doc_type=KnowledgeType(d.doc_type),
            source=d.source,
        )
        chunks = chunk_text(d.content)
        n = agent.index_document(document, chunks)
        document.chunk_count = n
        total_chunks += n
        # Misma fila que escribiría la app al subir un documento; el id coincide
        # con el `document_id` que llevan los vectores en su metadata.
        document.metadata = {
            "corpus_doc_id": d.doc_id,
            "knowledge_class": d.knowledge_class,
            "corpus_version": CONFIG.corpus_version,
        }
        repo.add(document)
        indexed[d.doc_id] = (document.id, n)
        print(f"  {d.doc_id:10s} {n:3d} chunks  {d.title[:60]}")

    write_manifest(docs, indexed)
    print(f"\nTotal: {len(docs)} documentos, {total_chunks} chunks indexados en pgvector.")
    print(f"Manifiesto: {CORPUS_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
