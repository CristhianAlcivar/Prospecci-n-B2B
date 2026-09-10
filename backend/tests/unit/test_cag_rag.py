"""Unit tests for the CAG+RAG layer: retrieval filtering, context assembly,
prompt rendering, CAG hot reload and the embedding-dimension guard."""
from __future__ import annotations

import pytest

from app.application.agents.consultive_agent import ConsultiveHypothesisAgent
from app.application.agents.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from app.application.dto.context import CommercialContext
from app.application.dto.external import VectorMatch
from app.application.dto.retrieval import RetrievedChunk, RetrievedKnowledge
from app.application.prompt_context import ContextAssembler, company_query
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.context.yaml_context import YamlCommercialContext


class _StubStore:
    """Vector store returning a fixed, already-ranked candidate list."""

    def __init__(self, matches: list[VectorMatch]) -> None:
        self._matches = matches
        self.last_top_k: int | None = None

    def upsert(self, records):  # pragma: no cover - unused here
        raise AssertionError("not expected")

    def query(self, embedding, top_k=5, *, workspace_id=None, filters=None):
        self.last_top_k = top_k
        return self._matches[:top_k]

    def delete(self, *, document_id=None, workspace_id=None):  # pragma: no cover
        raise AssertionError("not expected")


class _StubEmbedding:
    dimension = 3
    simulated = False

    def embed(self, texts):
        return [[1.0, 0.0, 0.0] for _ in texts]

    def embed_one(self, text):
        return [1.0, 0.0, 0.0]


class _SimulatedEmbedding(_StubEmbedding):
    simulated = True


def _match(score: float, *, doc: str = "d1", doc_type: str = "playbook", text: str = "x"):
    return VectorMatch(
        id=f"{doc}-{score}-{text}",
        content=text,
        score=score,
        metadata={"document_id": doc, "title": doc.upper(), "doc_type": doc_type},
    )


def _agent(matches: list[VectorMatch]) -> tuple[KnowledgeRetrievalAgent, _StubStore]:
    store = _StubStore(matches)
    return KnowledgeRetrievalAgent(_StubEmbedding(), store), store


# --- retrieval filtering ---------------------------------------------
def test_min_score_drops_weak_matches():
    agent, _ = _agent([_match(0.8), _match(0.4, doc="d2"), _match(0.05, doc="d3")])

    hits = agent.retrieve("ws1", "consulta", top_k=5, min_score=0.3)

    assert [h.score for h in hits] == [0.8, 0.4]


def test_min_score_can_empty_the_result():
    """The honest outcome when nothing relevant is indexed — not padding."""
    agent, _ = _agent([_match(0.1), _match(0.05, doc="d2")])

    assert agent.retrieve("ws1", "consulta", top_k=3, min_score=0.5) == []


def test_max_per_document_stops_one_doc_from_filling_every_slot():
    agent, _ = _agent(
        [
            _match(0.9, doc="long", text="a"),
            _match(0.8, doc="long", text="b"),
            _match(0.7, doc="long", text="c"),
            _match(0.6, doc="other", text="d"),
        ]
    )

    hits = agent.retrieve("ws1", "consulta", top_k=3, max_per_document=2)

    docs = [h.metadata["document_id"] for h in hits]
    assert docs == ["long", "long", "other"]


def test_doc_types_filter_excludes_crm_records():
    agent, _ = _agent(
        [
            _match(0.9, doc="lead1", doc_type="lead"),
            _match(0.8, doc="play1", doc_type="playbook"),
        ]
    )

    hits = agent.retrieve("ws1", "consulta", top_k=3, doc_types=("playbook", "offer"))

    assert [h.metadata["doc_type"] for h in hits] == ["playbook"]


def test_over_fetches_so_filtering_still_fills_top_k():
    """Filters prune AFTER ranking, so the store must be asked for more."""
    agent, store = _agent([_match(0.9 - i / 100, doc=f"d{i}") for i in range(20)])

    hits = agent.retrieve("ws1", "consulta", top_k=3)

    assert store.last_top_k == 12  # 3 * _FETCH_MULTIPLIER
    assert len(hits) == 3


def test_empty_query_never_hits_the_store():
    agent, store = _agent([_match(0.9)])

    assert agent.retrieve("ws1", "   ", top_k=3) == []
    assert store.last_top_k is None


# --- prompt rendering ------------------------------------------------
def test_prompt_block_is_empty_without_chunks():
    assert RetrievedKnowledge(query="q").as_prompt_block() == ""


def test_prompt_block_numbers_and_labels_each_chunk():
    knowledge = RetrievedKnowledge(
        query="q",
        chunks=[
            RetrievedChunk(content="Bajó el AHT", score=0.8, title="Caso banca", doc_type="company"),
            RetrievedChunk(content="Objeción precio", score=0.5, title="Objeciones"),
        ],
    )

    block = knowledge.as_prompt_block()

    assert "[1] (Caso banca · company) Bajó el AHT" in block
    assert "[2] (Objeciones) Objeción precio" in block
    assert knowledge.sources == ["Caso banca · company", "Objeciones"]


def test_sources_are_deduplicated_keeping_best_match_first():
    knowledge = RetrievedKnowledge(
        chunks=[
            RetrievedChunk(content="a", score=0.9, title="Playbook"),
            RetrievedChunk(content="b", score=0.8, title="Playbook"),
            RetrievedChunk(content="c", score=0.7, title="Casos"),
        ]
    )

    assert knowledge.sources == ["Playbook", "Casos"]


# --- context assembly ------------------------------------------------
class _BoomContext:
    def get(self):
        raise RuntimeError("yaml on fire")


class _OkContext:
    def __init__(self, ctx: CommercialContext) -> None:
        self._ctx = ctx

    def get(self):
        return self._ctx


class _BoomKnowledge:
    def retrieve(self, *a, **kw):
        raise RuntimeError("vector store down")


def _company(**kw) -> TargetCompany:
    return TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme", **kw)


def test_broken_cag_does_not_break_the_prompt():
    assembler = ContextAssembler(_BoomContext(), None)

    ctx = assembler.build("ws1", "consulta")

    assert ctx.cag == ""
    assert ctx.blocks() == []


def test_broken_retrieval_degrades_to_cag_only():
    commercial = CommercialContext(icp="Bancos", offer="Genesys Cloud")
    assembler = ContextAssembler(_OkContext(commercial), _BoomKnowledge())

    ctx = assembler.build("ws1", "consulta")

    assert ctx.chunk_count == 0
    assert len(ctx.blocks()) == 1
    assert "Bancos" in ctx.cag


def test_blocks_are_ordered_stable_then_volatile():
    agent, _ = _agent([_match(0.9, text="fragmento util")])
    assembler = ContextAssembler(
        _OkContext(CommercialContext(icp="Bancos")), agent, min_score=0.1
    )

    blocks = assembler.build("ws1", "consulta").blocks()

    assert blocks[0].startswith("## CONTEXTO COMERCIAL")
    assert blocks[1].startswith("## CONOCIMIENTO INTERNO")


def test_retrieval_is_skipped_without_a_workspace():
    agent, store = _agent([_match(0.9)])
    assembler = ContextAssembler(None, agent)

    assert assembler.build(None, "consulta").chunk_count == 0
    assert store.last_top_k is None


def test_language_falls_back_when_no_context():
    assert ContextAssembler(None, None).build("ws1").language() == "es"


# --- simulated embeddings must not reach a prompt --------------------
def _simulated_agent(matches: list[VectorMatch]) -> tuple[KnowledgeRetrievalAgent, _StubStore]:
    store = _StubStore(matches)
    return KnowledgeRetrievalAgent(_SimulatedEmbedding(), store), store


def test_simulated_embeddings_are_kept_out_of_prompts():
    """Hashed vectors do not rank by meaning, so what they return is not
    evidence — and the prompt block presents it as the only valid source."""
    agent, store = _simulated_agent([_match(0.9, text="ruido con buena puntuación")])
    assembler = ContextAssembler(_OkContext(CommercialContext(icp="Bancos")), agent)

    ctx = assembler.build("ws1", "consulta")

    assert ctx.chunk_count == 0
    assert store.last_top_k is None  # never even queried
    assert ctx.cag  # the CAG half still works


def test_simulated_embeddings_can_be_allowed_explicitly():
    agent, _ = _simulated_agent([_match(0.9, text="fragmento")])
    assembler = ContextAssembler(None, agent, min_score=0.1, allow_simulated=True)

    assert assembler.build("ws1", "consulta").chunk_count == 1


def test_default_floor_separates_measured_relevant_from_measured_noise():
    """Pins the calibration behind RAG_MIN_SCORE.

    Scores measured with text-embedding-3-small (384 dims) over sales
    documents: an off-topic query peaked at 0.2262, an unrelated HR policy
    reached 0.2629 against an ON-topic query, and every genuine match scored
    at least 0.3579. The default floor must sit inside that gap — lowering it
    silently re-admits the HR policy as brief "evidence".
    """
    from app.application.prompt_context import _DEFAULT_MIN_SCORE

    measured_noise_ceiling = 0.2629
    measured_relevant_floor = 0.3579

    assert measured_noise_ceiling < _DEFAULT_MIN_SCORE < measured_relevant_floor


def test_human_facing_search_is_not_suppressed():
    """`/knowledge/search` keeps working with fake embeddings: a person can
    see that a hit is nonsense, which is exactly what a model cannot."""
    agent, _ = _simulated_agent([_match(0.9, text="fragmento")])

    assert len(agent.retrieve("ws1", "consulta", top_k=3)) == 1


# --- company retrieval query -----------------------------------------
def test_company_query_uses_discriminating_fields_not_the_name():
    company = _company(
        industry="Banca",
        technologies=["Avaya", "Genesys"],
        tech_verdict="Compite con Avaya",
        buy_signals=[{"category": "contratacion", "description": "Busca jefe de CX"}],
    )

    query = company_query(company, extra="dolor operativo")

    assert "Banca" in query
    assert "Avaya" in query
    assert "Busca jefe de CX" in query
    assert "dolor operativo" in query
    assert "Acme" not in query  # proper noun matches no generic playbook


def test_company_query_survives_malformed_buy_signals():
    company = _company(industry="Retail", buy_signals=["no soy un dict", {}])

    assert company_query(company) == "Retail"


# --- the brief agent actually reads the retrieved knowledge ----------
class _CapturingLLM:
    name = "capturing"

    def __init__(self, reply: str) -> None:
        self._reply = reply
        self.prompt = ""

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.prompt = prompt
        return self._reply


_VALID_REPLY = (
    '{"dolor":"Atención fragmentada.","hipotesis_valor":"Genesys unifica [1].",'
    '"preguntas":["¿a?","¿b?","¿c?"]}'
)


def test_brief_prompt_carries_retrieved_knowledge_and_reports_sources():
    agent, _ = _agent([_match(0.9, doc="casos", text="Un banco bajó su AHT")])
    assembler = ContextAssembler(
        _OkContext(CommercialContext(icp="Bancos")), agent, min_score=0.1
    )
    llm = _CapturingLLM(_VALID_REPLY)

    hyp = ConsultiveHypothesisAgent(llm, assembler).generate(_company(industry="Banca"))

    assert "Un banco bajó su AHT" in llm.prompt
    assert "cita entre corchetes" in llm.prompt
    assert hyp.sources == ["CASOS · playbook"]


def test_brief_without_retrieval_is_told_not_to_cite_cases():
    agent, _ = _agent([_match(0.02, doc="casos", text="irrelevante")])
    assembler = ContextAssembler(
        _OkContext(CommercialContext(icp="Bancos")), agent, min_score=0.5
    )
    llm = _CapturingLLM(_VALID_REPLY)

    hyp = ConsultiveHypothesisAgent(llm, assembler).generate(_company(industry="Banca"))

    assert "no cites casos ni cifras" in llm.prompt
    assert hyp.sources == []


def test_brief_agent_still_works_with_no_context_at_all():
    """The pre-RAG behaviour must survive: agents are constructed bare in tests."""
    llm = _CapturingLLM(_VALID_REPLY)

    hyp = ConsultiveHypothesisAgent(llm).generate(_company())

    assert hyp.pain and hyp.value
    assert hyp.sources == []


# --- CAG hot reload --------------------------------------------------
def test_yaml_context_reloads_when_the_file_changes(tmp_path):
    path = tmp_path / "cag.yaml"
    path.write_text("icp: Bancos\nlanguages: [es]\n", encoding="utf-8")
    context = YamlCommercialContext(str(path))
    assert context.get().icp == "Bancos"

    path.write_text("icp: Retail\nlanguages: [es]\n", encoding="utf-8")
    # Same-second writes can share an mtime on coarse filesystems; nudge it so
    # the test asserts the reload rule, not the clock's resolution.
    import os

    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 10))

    assert context.get().icp == "Retail"


def test_yaml_context_missing_file_is_empty_and_not_retried_per_call(tmp_path):
    context = YamlCommercialContext(str(tmp_path / "nope.yaml"))

    assert context.get().icp == ""
    assert context.get().icp == ""  # cached, no repeated parse


def test_yaml_context_parses_new_cag_fields(tmp_path):
    path = tmp_path / "cag.yaml"
    path.write_text(
        "icp: Bancos\ndifferentiators:\n  - Plataforma unica\n"
        "disqualifiers:\n  - Operacion muy pequena\n",
        encoding="utf-8",
    )

    block = YamlCommercialContext(str(path)).get().as_prompt_block()

    assert "Plataforma unica" in block
    assert "Operacion muy pequena" in block


def test_malformed_yaml_degrades_instead_of_raising(tmp_path):
    path = tmp_path / "cag.yaml"
    path.write_text("icp: [unclosed\n", encoding="utf-8")

    assert YamlCommercialContext(str(path)).get().icp == ""


# --- embedding dimension guard ---------------------------------------
class _StubConn:
    def __init__(self, rendered: str | None) -> None:
        self._rendered = rendered

    def execute(self, *_a, **_kw):
        return self

    def scalar(self):
        return self._rendered


@pytest.mark.parametrize(
    ("rendered", "expected"),
    [("vector(384)", 384), ("vector(1536)", 1536), (None, None), ("vector", None)],
)
def test_existing_dimension_is_read_from_the_column_type(rendered, expected):
    pgvector_store = pytest.importorskip("app.infrastructure.vector_store.pgvector_store")
    store = pgvector_store.PgVectorStore.__new__(pgvector_store.PgVectorStore)

    assert store._existing_dim(_StubConn(rendered)) == expected


def test_dimension_mismatch_names_the_escape_hatch():
    pgvector_store = pytest.importorskip("app.infrastructure.vector_store.pgvector_store")

    error = pgvector_store.VectorDimensionMismatch(384, 1536)

    assert "384" in str(error) and "1536" in str(error)
    assert "VECTOR_STORE_RECREATE_ON_DIM_CHANGE" in str(error)
    assert "/knowledge/reindex" in str(error)
