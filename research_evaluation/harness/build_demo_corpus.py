"""Amplía la base de conocimiento a un corpus de DEMOSTRACIÓN (por defecto 520 docs).

Suma fichas reales de SuperCías (`ec_companies`) a lo que ya esté indexado en el
workspace, por la misma ruta de ingesta que `build_corpus`. NO toca el corpus del
experimento ni su manifiesto: las fichas de demo llevan
`metadata.corpus_version = "demo"` y se pueden quitar con `--purge-demo`.

Uso:
    python -m harness.build_demo_corpus                 # completa hasta 520
    python -m harness.build_demo_corpus --target 800
    python -m harness.build_demo_corpus --purge-demo    # quita solo las de demo
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import text

from .build_corpus import _retrieval_agent
from .config import engine, resolve_workspace_id
from .corpus_dynamic import _CONTROL_CIIU_PREFIXES, _ICP_CIIU_PREFIXES, _registry_doc

DEMO_VERSION = "demo"


def _purge_demo(agent, eng, workspace_id: str) -> int:
    with eng.begin() as conn:
        ids = conn.execute(text("""
            SELECT id FROM knowledge_documents
            WHERE workspace_id = :w AND metadata->>'corpus_version' = :v
        """), {"w": workspace_id, "v": DEMO_VERSION}).scalars().all()
    for doc_id in ids:
        agent._vector_store.delete(document_id=doc_id)
    with eng.begin() as conn:
        conn.execute(text("""
            DELETE FROM knowledge_documents
            WHERE workspace_id = :w AND metadata->>'corpus_version' = :v
        """), {"w": workspace_id, "v": DEMO_VERSION})
    return len(ids)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=520,
                    help="total de documentos deseado en el workspace")
    ap.add_argument("--purge-demo", action="store_true",
                    help="elimina solo los documentos de demo y termina")
    args = ap.parse_args()

    from sqlalchemy.orm import sessionmaker

    from app.domain.entities.knowledge_document import KnowledgeDocument
    from app.domain.services.text import chunk_text
    from app.domain.value_objects.enums import KnowledgeType
    from app.infrastructure.repositories.knowledge_repo import SqlKnowledgeRepository

    workspace_id = resolve_workspace_id()
    eng = engine()
    agent = _retrieval_agent()

    if args.purge_demo:
        n = _purge_demo(agent, eng, workspace_id)
        print(f"Eliminados {n} documentos de demo.")
        return 0

    with eng.connect() as conn:
        existing = conn.execute(text(
            "SELECT count(*) FROM knowledge_documents WHERE workspace_id = :w"
        ), {"w": workspace_id}).scalar_one()
        # RUCs ya indexados (corpus del experimento o corridas previas de demo).
        sources = conn.execute(text(
            "SELECT source FROM knowledge_documents WHERE workspace_id = :w"
        ), {"w": workspace_id}).scalars().all()
    have_rucs = {s.rsplit("RUC ", 1)[1].strip() for s in sources if s and "RUC " in s}

    missing = args.target - existing
    print(f"Workspace {workspace_id}: {existing} documentos; objetivo {args.target}.")
    if missing <= 0:
        print("Nada que agregar.")
        return 0

    # Mayoría del ICP (para que el RAG tenga cuentas útiles) y ~10 % de control
    # fuera del ICP, igual que el corpus del experimento.
    n_ctl = max(1, missing // 10)
    n_icp = missing - n_ctl
    cols = """name, ruc, company_type, ciiu_code, activity, province, city,
              legal_status, incorporation_date, employees, last_balance_year,
              fiscal_year, revenue, total_income, assets, equity, net_profit,
              subscribed_capital, legal_rep_name, legal_rep_title, phone"""
    picked = []
    with eng.connect() as conn:
        for prefixes, n, grupo in (
            (_ICP_CIIU_PREFIXES, n_icp, "sector del ICP"),
            (_CONTROL_CIIU_PREFIXES, n_ctl, "control fuera del ICP"),
        ):
            like = " OR ".join(f"ciiu_code LIKE '{p}%'" for p in prefixes)
            rows = conn.execute(text(f"""
                SELECT {cols} FROM ec_companies
                WHERE legal_rep_name IS NOT NULL AND legal_status = 'ACTIVA'
                  AND revenue IS NOT NULL AND employees IS NOT NULL AND ({like})
                ORDER BY employees DESC
                LIMIT :n
            """), {"n": n + len(have_rucs)}).all()
            rows = [r for r in rows if r.ruc not in have_rucs][:n]
            picked += [(r, grupo) for r in rows]

    repo = SqlKnowledgeRepository(sessionmaker(bind=eng, expire_on_commit=False))
    total_chunks = 0
    for i, (row, grupo) in enumerate(picked, start=1):
        d = _registry_doc(row, i, grupo)
        document = KnowledgeDocument(
            workspace_id=workspace_id,
            title=d.title,
            content=d.content.replace("corpus experimental", "corpus de demostración"),
            doc_type=KnowledgeType(d.doc_type),
            source=d.source,
        )
        n = agent.index_document(document, chunk_text(document.content))
        document.chunk_count = n
        document.metadata = {"corpus_doc_id": f"DEMO-{i:03d}",
                             "knowledge_class": d.knowledge_class,
                             "corpus_version": DEMO_VERSION}
        repo.add(document)
        total_chunks += n
        if i % 50 == 0 or i == len(picked):
            print(f"  {i}/{len(picked)} indexados ({total_chunks} chunks)")

    print(f"\nAgregados {len(picked)} documentos de demo; total {existing + len(picked)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
