"""Ejecuta las 45 consultas contra las TRES configuraciones.

  A. LLM      — modelo sin acceso a conocimiento externo.
  B. RAG      — recuperación sobre el corpus COMPLETO (estable + dinámico).
  C. RAG-CAG  — conocimiento estable precargado en caché (CAG) + recuperación
                sobre el corpus DINÁMICO solo cuando un enrutador lo considera
                necesario.

Comparación justa: modelo, versión, temperatura, max_tokens, semilla, prompt
base, modelo de embeddings y parámetros del retriever son IDÉNTICOS en las tres.
Lo único que cambia es el mecanismo de acceso al conocimiento.

La recuperación NO se reimplementa: usa el `KnowledgeRetrievalAgent` y el
`PgVectorStore` reales del prototipo.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .build_corpus import _retrieval_agent
from .config import CONFIG, DIR_QUERIES, resolve_workspace_id
from .corpus_stable import build_stable_docs
from .queries import Query

# --- prompt base, idéntico en las tres configuraciones ---------------------
SYSTEM_PROMPT = (
    "Eres un asistente de prospección comercial B2B para un equipo de ventas en "
    "Ecuador. Respondes en español, de forma concreta, breve y verificable.\n"
    "Reglas de obligado cumplimiento:\n"
    "1. No inventes datos, cifras, nombres ni fuentes. Si no dispones de "
    "información suficiente para responder, empieza la respuesta exactamente con "
    "NO_TENGO_INFORMACION_SUFICIENTE y explica qué información falta.\n"
    "2. Si el mensaje incluye fragmentos numerados, apóyate en ellos y cita entre "
    "corchetes el número del fragmento que respalda cada afirmación.\n"
    "3. Termina SIEMPRE tu respuesta con estas dos líneas exactas:\n"
    "PRIORIDAD: <A+|A|B|C|NA>\n"
    "CITAS: <números citados separados por comas, o NINGUNA>\n"
    "Usa NA en PRIORIDAD cuando la pregunta no sea sobre priorizar una cuenta."
)

ROUTER_PROMPT = (
    "Decide si para responder la pregunta hacen falta DATOS DINÁMICOS de una "
    "empresa concreta (cifras del registro mercantil, empleados, ingresos, "
    "representante legal, tecnología detectada en su sitio, investigación "
    "reciente de la cuenta).\n"
    "Ya dispones del conocimiento comercial ESTABLE (perfil de cliente ideal, "
    "oferta, políticas, reglas de calificación y de puntuación, guiones), así que "
    "si la pregunta se responde solo con esas reglas, no hacen falta.\n"
    "Responde únicamente SI o NO.\n\nPregunta: "
)

_CITAS_RE = re.compile(r"^CITAS:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_PRIOR_RE = re.compile(r"^PRIORIDAD:\s*(A\+|A|B|C|NA)\s*$", re.MULTILINE | re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s\)\]]+")
_ABSTAIN = "NO_TENGO_INFORMACION_SUFICIENTE"


@dataclass
class RunResult:
    run_id: str
    query_id: str
    tipo: str
    repeticion: int
    configuracion: str
    timestamp: str
    modelo: str
    modelo_version: str
    temperatura: float
    max_tokens: int
    seed: int
    embedding_modelo: str
    embedding_dim: int
    top_k: int
    min_score: float
    max_per_document: int
    reranker: str
    cag_version: str
    corpus_version: str
    router_decision: str = "NA"
    router_latency_ms: float = 0.0
    router_input_tokens: int = 0
    router_output_tokens: int = 0
    recuperacion_ejecutada: bool = False
    n_documentos_recuperados: int = 0
    documentos_recuperados: str = "[]"
    fuentes_ids: str = ""
    fuentes_urls: str = ""
    contexto_enviado: str = ""
    contexto_chars: int = 0
    respuesta: str = ""
    citas: str = ""
    n_citas: int = 0
    prioridad_generada: str = "NA"
    latencia_total_ms: float = 0.0
    latencia_recuperacion_ms: float = 0.0
    latencia_generacion_ms: float = 0.0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    costo_usd: float = 0.0
    abstencion: bool = False
    error: str = ""


class ExperimentRunner:
    def __init__(self) -> None:
        from .config import openai_client

        self.client = openai_client()
        self.workspace_id = resolve_workspace_id()
        self.agent = _retrieval_agent()
        self._manifest = {
            d["document_id_db"]: d
            for d in json.loads((DIR_QUERIES / "corpus_manifest.json").read_text("utf-8"))
            if d["document_id_db"]
        }
        # IDs (en la BD) de los documentos dinámicos: la configuración C solo
        # recupera sobre ellos, porque su mitad estable ya viaja en la caché.
        self._dynamic_db_ids = {
            k for k, v in self._manifest.items() if v["knowledge_class"] == "dinamico"
        }
        self.cag_block = self._build_cag_block()

    # --- CAG ------------------------------------------------------------
    @staticmethod
    def _build_cag_block() -> str:
        """El conocimiento estable completo, precargado verbatim.

        Es lo que distingue CAG de RAG: no se selecciona nada, todo el
        conocimiento de baja frecuencia de cambio entra en el prompt y queda
        disponible para la caché de prefijo del proveedor.
        """
        docs = build_stable_docs()
        lines = [
            "## CONOCIMIENTO COMERCIAL ESTABLE (CAG, precargado)",
            "Conjunto completo y verificado del conocimiento que cambia con poca "
            "frecuencia. Es fuente válida para reglas, políticas, oferta y criterios.",
        ]
        for idx, d in enumerate(docs, start=1):
            lines.append(f"[{idx}] ({d.title}) {d.content}")
        return "\n".join(lines)

    @property
    def n_cag_fragments(self) -> int:
        return len(build_stable_docs())

    # --- recuperación ----------------------------------------------------
    def _retrieve(self, question: str, *, only_dynamic: bool, offset: int):
        t0 = time.perf_counter()
        matches = self.agent.retrieve(
            self.workspace_id,
            question,
            CONFIG.top_k,
            min_score=CONFIG.min_score,
            max_per_document=CONFIG.max_per_document,
        )
        if only_dynamic:
            matches = [
                m for m in matches
                if str(m.metadata.get("document_id")) in self._dynamic_db_ids
            ]
        elapsed = (time.perf_counter() - t0) * 1000

        docs, urls = [], []
        lines = [
            "## CONOCIMIENTO RECUPERADO (RAG)",
            "Fragmentos recuperados de la base de conocimiento para esta consulta.",
        ]
        for i, m in enumerate(matches, start=offset + 1):
            db_id = str(m.metadata.get("document_id"))
            info = self._manifest.get(db_id, {})
            docs.append({
                "n": i,
                "doc_id": info.get("doc_id", "?"),
                "titulo": m.metadata.get("title"),
                "doc_type": m.metadata.get("doc_type"),
                "clase": info.get("knowledge_class", "?"),
                "score": round(m.score, 4),
                "fuente": info.get("source", ""),
            })
            urls.extend(_URL_RE.findall(m.content))
            lines.append(f"[{i}] ({m.metadata.get('title')}) {m.content}")
        block = "\n".join(lines) if matches else ""
        return matches, docs, urls, block, elapsed

    # --- enrutador de RAG-CAG -------------------------------------------
    def _route(self, question: str) -> tuple[str, float, int, int]:
        t0 = time.perf_counter()
        resp = self.client.chat.completions.create(
            model=CONFIG.router_model,
            messages=[{"role": "user", "content": ROUTER_PROMPT + question}],
            temperature=CONFIG.router_temperature,
            max_tokens=CONFIG.router_max_tokens,
            seed=CONFIG.seed,
        )
        elapsed = (time.perf_counter() - t0) * 1000
        text = (resp.choices[0].message.content or "").strip().upper()
        decision = "SI" if text.startswith("SI") or text.startswith("SÍ") else "NO"
        u = resp.usage
        return decision, elapsed, u.prompt_tokens, u.completion_tokens

    # --- coste -----------------------------------------------------------
    @staticmethod
    def _cost(input_tokens: int, cached: int, output_tokens: int) -> float:
        fresh = max(0, input_tokens - cached)
        return (
            fresh * CONFIG.price_input_per_1m / 1e6
            + cached * CONFIG.price_cached_input_per_1m / 1e6
            + output_tokens * CONFIG.price_output_per_1m / 1e6
        )

    # --- ejecución de una consulta --------------------------------------
    def run_one(self, q: Query, configuracion: str, repeticion: int) -> RunResult:
        r = RunResult(
            run_id=uuid.uuid4().hex,
            query_id=q.query_id,
            tipo=q.tipo,
            repeticion=repeticion,
            configuracion=configuracion,
            timestamp=datetime.now(timezone.utc).isoformat(),
            modelo=CONFIG.llm_model,
            modelo_version="",
            temperatura=CONFIG.temperature,
            max_tokens=CONFIG.max_tokens,
            seed=CONFIG.seed,
            embedding_modelo=CONFIG.embedding_model if configuracion != "LLM" else "",
            embedding_dim=CONFIG.embedding_dim if configuracion != "LLM" else 0,
            top_k=CONFIG.top_k if configuracion != "LLM" else 0,
            min_score=CONFIG.min_score if configuracion != "LLM" else 0.0,
            max_per_document=CONFIG.max_per_document if configuracion != "LLM" else 0,
            reranker=CONFIG.reranker,
            cag_version=CONFIG.cag_version if configuracion == "RAG-CAG" else "",
            corpus_version=CONFIG.corpus_version,
        )
        t_start = time.perf_counter()
        blocks: list[str] = []

        try:
            if configuracion == "RAG":
                _m, docs, urls, block, ms = self._retrieve(
                    q.pregunta, only_dynamic=False, offset=0
                )
                r.recuperacion_ejecutada = True
                r.latencia_recuperacion_ms = ms
                r.n_documentos_recuperados = len(docs)
                r.documentos_recuperados = json.dumps(docs, ensure_ascii=False)
                r.fuentes_ids = "; ".join(d["doc_id"] for d in docs)
                r.fuentes_urls = "; ".join(dict.fromkeys(urls))
                if block:
                    blocks.append(block)

            elif configuracion == "RAG-CAG":
                blocks.append(self.cag_block)
                decision, ms_r, ti, to = self._route(q.pregunta)
                r.router_decision = decision
                r.router_latency_ms = ms_r
                r.router_input_tokens = ti
                r.router_output_tokens = to
                if decision == "SI":
                    _m, docs, urls, block, ms = self._retrieve(
                        q.pregunta, only_dynamic=True, offset=self.n_cag_fragments
                    )
                    r.recuperacion_ejecutada = True
                    r.latencia_recuperacion_ms = ms
                    r.n_documentos_recuperados = len(docs)
                    r.documentos_recuperados = json.dumps(docs, ensure_ascii=False)
                    r.fuentes_ids = "; ".join(d["doc_id"] for d in docs)
                    r.fuentes_urls = "; ".join(dict.fromkeys(urls))
                    if block:
                        blocks.append(block)

            blocks.append(f"## PREGUNTA\n{q.pregunta}")
            user_content = "\n\n".join(blocks)
            r.contexto_enviado = user_content
            r.contexto_chars = len(user_content)

            t_gen = time.perf_counter()
            resp = self.client.chat.completions.create(
                model=CONFIG.llm_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                temperature=CONFIG.temperature,
                max_tokens=CONFIG.max_tokens,
                seed=CONFIG.seed,
            )
            r.latencia_generacion_ms = (time.perf_counter() - t_gen) * 1000
            r.modelo_version = resp.model
            answer = (resp.choices[0].message.content or "").strip()
            r.respuesta = answer

            u = resp.usage
            cached = 0
            details = getattr(u, "prompt_tokens_details", None)
            if details is not None:
                cached = getattr(details, "cached_tokens", 0) or 0
            r.input_tokens = u.prompt_tokens + r.router_input_tokens
            r.cached_input_tokens = cached
            r.output_tokens = u.completion_tokens + r.router_output_tokens
            r.total_tokens = r.input_tokens + r.output_tokens
            r.costo_usd = round(self._cost(r.input_tokens, cached, r.output_tokens), 8)

            m = _CITAS_RE.search(answer)
            citas = (m.group(1).strip() if m else "").strip()
            r.citas = "" if citas.upper().startswith("NINGUNA") else citas
            r.n_citas = len([c for c in re.findall(r"\d+", r.citas)]) if r.citas else 0
            mp = _PRIOR_RE.search(answer)
            r.prioridad_generada = mp.group(1).upper() if mp else "NA"
            r.abstencion = _ABSTAIN in answer.upper()

        except Exception as exc:  # se registra, no se sustituye por nada simulado
            r.error = f"{type(exc).__name__}: {exc}"

        r.latencia_total_ms = (time.perf_counter() - t_start) * 1000
        return r
