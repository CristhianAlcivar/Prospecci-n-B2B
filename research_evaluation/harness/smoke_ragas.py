"""Smoke test: confirm RAGAS 0.4.x actually computes the four metrics
against the real OpenAI API before the experiment is built on top of it."""
from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
    for name in (ROOT / ".env", ROOT / "backend" / ".env"):
        if not name.exists():
            continue
        for line in name.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
            if m and m.group(2).strip() and not os.environ.get(m.group(1)):
                os.environ[m.group(1)] = m.group(2).strip()


async def main() -> int:
    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        print("FALTA OPENAI_API_KEY")
        return 1

    from openai import AsyncOpenAI
    from ragas.embeddings import embedding_factory
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        AnswerRelevancy,
        ContextPrecisionWithReference,
        ContextRecall,
        Faithfulness,
    )

    client = AsyncOpenAI()
    judge = llm_factory("gpt-4o-mini", client=client)
    emb = embedding_factory("openai", model="text-embedding-3-small", client=client)

    question = "¿Cuántos empleados reporta CORPORACION FAVORITA C.A.?"
    contexts = [
        "CORPORACION FAVORITA C.A. (RUC 1790016919001), provincia PICHINCHA, "
        "reporta 13000 empleados en su último balance registrado."
    ]
    answer = "Corporación Favorita reporta 13.000 empleados en su último balance."
    reference = "CORPORACION FAVORITA C.A. reporta 13000 empleados."

    faith = await Faithfulness(llm=judge).ascore(
        user_input=question, response=answer, retrieved_contexts=contexts
    )
    rel = await AnswerRelevancy(llm=judge, embeddings=emb).ascore(
        user_input=question, response=answer
    )
    prec = await ContextPrecisionWithReference(llm=judge).ascore(
        user_input=question, reference=reference, retrieved_contexts=contexts
    )
    rec = await ContextRecall(llm=judge).ascore(
        user_input=question, retrieved_contexts=contexts, reference=reference
    )
    print("faithfulness      =", faith.value)
    print("answer_relevancy  =", rel.value)
    print("context_precision =", prec.value)
    print("context_recall    =", rec.value)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
