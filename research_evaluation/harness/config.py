"""Configuración única del experimento RAG / CAG / RAG-CAG.

Un solo lugar define modelo, temperatura, max_tokens, embeddings y parámetros
del retriever, para que las TRES configuraciones (LLM, RAG, RAG-CAG) sean
comparables: lo único que cambia entre ellas es el mecanismo de acceso al
conocimiento.

Los valores de LLM/embeddings/retriever NO se inventan aquí: se leen del
proyecto real (`backend/app/config/settings.py` y `.env`), de modo que el
experimento mide el sistema tal como está desplegado.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- rutas ---------------------------------------------------------------
HARNESS_DIR = Path(__file__).resolve().parent
EVAL_DIR = HARNESS_DIR.parent
PROJECT_ROOT = EVAL_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"

DIR_QUERIES = EVAL_DIR / "01_queries"
DIR_RAW = EVAL_DIR / "02_raw_results"
DIR_METRICS = EVAL_DIR / "03_metrics"
DIR_STATS = EVAL_DIR / "04_statistics"
DIR_FIGURES = EVAL_DIR / "05_figures"
DIR_TABLES = EVAL_DIR / "06_article_tables"
DIR_VALIDATION = EVAL_DIR / "07_validation"

# La etapa de validación mezcla cuatro cosas con ciclos de vida distintos, así
# que cada una tiene su carpeta: lo que se envía, lo que vuelve, lo que se
# calcula con datos reales y el juego de demostración. Separarlas evita que un
# dato sintético acabe donde se leen los resultados del artículo.
DIR_VAL_ENVIAR = DIR_VALIDATION / "A_para_enviar"
DIR_VAL_RECIBIDOS = DIR_VALIDATION / "B_recibidos"
DIR_VAL_REALES = DIR_VALIDATION / "C_resultados_reales"
DIR_VAL_DEMO = DIR_VALIDATION / "D_demostracion"

# Estudio de ablación (respuesta al editor de IJDSA). Vive aparte para que sus
# corridas nunca se mezclen con las 405 de la v1 que reporta el artículo.
DIR_ABLATION = EVAL_DIR / "10_ablation"
DIR_ABL_RAW = DIR_ABLATION / "02_raw_results"
DIR_ABL_METRICS = DIR_ABLATION / "03_metrics"
DIR_ABL_STATS = DIR_ABLATION / "04_statistics"

for _d in (DIR_QUERIES, DIR_RAW, DIR_METRICS, DIR_STATS, DIR_FIGURES, DIR_TABLES,
           DIR_VALIDATION, DIR_VAL_ENVIAR, DIR_VAL_RECIBIDOS, DIR_VAL_REALES,
           DIR_VAL_DEMO, DIR_ABLATION, DIR_ABL_RAW, DIR_ABL_METRICS, DIR_ABL_STATS):
    _d.mkdir(parents=True, exist_ok=True)

# El harness importa el CÓDIGO REAL del backend (ContextAssembler,
# KnowledgeRetrievalAgent, PgVectorStore, YamlCommercialContext...).
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def load_env() -> None:
    """Carga .env del proyecto sin pisar variables ya presentes en el entorno."""
    for path in (PROJECT_ROOT / ".env", BACKEND_DIR / ".env"):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line.strip())
            if m and m.group(2).strip() and not os.environ.get(m.group(1)):
                os.environ[m.group(1)] = m.group(2).strip()


load_env()

# --- conexión a la base de datos del prototipo ---------------------------
# El stack de docker-compose publica Postgres+pgvector en 5544 del host.
DATABASE_URL = os.environ.get(
    "EVAL_DATABASE_URL",
    "postgresql+psycopg://prospeccion:prospeccion@localhost:5544/prospeccion",
)


@dataclass(frozen=True)
class ExperimentConfig:
    """Parámetros idénticos para las tres configuraciones."""

    # --- generación (igual en A, B y C) ---
    llm_model: str = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    temperature: float = 0.0
    max_tokens: int = 700
    seed: int = 20260811  # determinismo best-effort del proveedor

    # --- embeddings (igual en B y C; A no usa) ---
    embedding_model: str = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
    embedding_dim: int = int(os.environ.get("EMBEDDING_DIM", "384"))

    # --- retriever (igual en B y C; valores del proyecto real) ---
    top_k: int = int(os.environ.get("RAG_TOP_K", "4"))
    min_score: float = float(os.environ.get("RAG_MIN_SCORE", "0.30"))
    max_per_document: int = int(os.environ.get("RAG_MAX_PER_DOCUMENT", "2"))
    reranker: str = "none"  # el prototipo no implementa reranking

    # --- router de RAG-CAG ---
    router_model: str = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    router_temperature: float = 0.0
    router_max_tokens: int = 8

    # --- juez RAGAS ---
    judge_model: str = "gpt-4o-mini"
    # En la v1 tres Faithfulness fallaron con IncompleteOutputException: con el
    # bloque CAG el juez enumera muchas afirmaciones y el límite por defecto se
    # quedaba corto. Se fija explícitamente para que no vuelva a pasar.
    judge_max_tokens: int = 4096

    # --- ejecución ---
    repetitions: int = 3
    configurations: tuple[str, ...] = ("LLM", "RAG", "RAG-CAG")

    # --- versionado del conocimiento ---
    cag_version: str = "cag-v1-2026-08-11"
    corpus_version: str = "corpus-v1-2026-08-11"

    # --- precios USD por 1M tokens (OpenAI, gpt-4o-mini / embeddings) ---
    # Fuente: tarifas públicas de OpenAI vigentes al ejecutar el experimento.
    # Se documentan aquí para que el coste sea recalculable si cambian.
    price_input_per_1m: float = 0.15
    price_cached_input_per_1m: float = 0.075
    price_output_per_1m: float = 0.60
    price_embedding_per_1m: float = 0.02

    # --- workspace del prototipo sobre el que se indexa el corpus ---
    workspace_id: str = os.environ.get("EVAL_WORKSPACE_ID", "")

    # --- pesos provisionales de priorización (S = 100·Σ wi·di) ---
    # PROVISIONALES: no validados por especialistas todavía. Suman 1.0.
    prioritization_weights: dict = field(
        default_factory=lambda: {
            "ICP": 0.30,
            "INT": 0.25,
            "MAD": 0.15,
            "EVI": 0.15,
            "REC": 0.15,
        }
    )
    prioritization_weights_status: str = "PROVISIONAL — no validados por especialistas"


CONFIG = ExperimentConfig()


def openai_client():
    from openai import OpenAI

    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "Falta OPENAI_API_KEY. Configúrala en el .env del proyecto "
            "(C:/.../prospección-B2B/.env) o exportándola en el entorno."
        )
    return OpenAI(api_key=key, timeout=120.0, max_retries=3)


def engine():
    from sqlalchemy import create_engine

    return create_engine(DATABASE_URL, pool_pre_ping=True)


def resolve_workspace_id() -> str:
    """El workspace real del prototipo (hay uno solo)."""
    if CONFIG.workspace_id:
        return CONFIG.workspace_id
    from sqlalchemy import text

    with engine().connect() as conn:
        row = conn.execute(
            text("SELECT id FROM workspaces ORDER BY created_at LIMIT 1")
        ).first()
    if row is None:
        raise RuntimeError("No hay workspaces en la base de datos del prototipo.")
    return row[0]
