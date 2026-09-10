# Prospección B2B — Plataforma para comerciales

Plataforma que reemplaza un flujo de prospección hecho en n8n por una app
propia: descubre leads a partir de interacciones en LinkedIn, los normaliza,
enriquece, clasifica y puntúa, y sugiere mensajes de outreach **con aprobación
humana**. Construida con **Clean Architecture**, **FastAPI**, **PostgreSQL +
pgvector**, **LangGraph** y un **CRM en Angular**.

> Funciona *out-of-the-box* sin claves ni scraping real: usa un proveedor LLM
> `fake` determinista, un crawler `mock` con datos de ejemplo y un vector store
> en memoria. Cambiar a OpenAI/Anthropic, Crawl4AI o pgvector es solo
> configuración (adapters reemplazables).

---

## Arquitectura (Clean Architecture)

El backend separa estrictamente las capas; las dependencias apuntan **hacia
adentro** (dominio no conoce a nadie):

```
interfaces (FastAPI, schemas, controllers)
        │  depende de
        ▼
application (use cases, agents, ports, dto, workflows)
        │  depende de
        ▼
domain (entities, value objects, services, repositories[interfaces], events)
        ▲
        │  implementa puertos/repositorios
infrastructure (DB SQLAlchemy, repos, crawlers, llm, vector_store, external, whatsapp, LangGraph)
```

- **La lógica de negocio NO se mezcla** con FastAPI, la base de datos, el
  scraping ni los LLMs. Todo lo externo entra por **ports** (interfaces) con
  **adapters** reemplazables.
- El **composition root** ([`backend/app/container.py`](backend/app/container.py))
  es el único lugar que conoce los adapters concretos y los cablea según `.env`.

### Orquestación de agentes — `ProspectingGraph` (LangGraph)

Nodos: `load_profiles → discover_posts → filter_posts_by_topic →
extract_engagers → normalize_leads → enrich_leads → score_leads →
generate_recommendations → persist_results`.
Si LangGraph no estuviera disponible, degrada a un runner secuencial equivalente.

Agentes (servicios de aplicación que usa el grafo): `ResearchAgent`,
`LeadScoringAgent`, `OutreachAgent`, `KnowledgeRetrievalAgent`,
`ConversationMemoryAgent`.

### RAG + CAG

Los dos se combinan en un único punto,
[`ContextAssembler`](backend/app/application/prompt_context.py), que arma cada
prompt en orden **estable → volátil**: CAG, luego RAG, luego la evidencia de la
cuenta, luego la tarea. Todos los agentes LLM reciben ese ensamblador, así que
comparten el mismo contexto y las mismas reglas de relevancia.

- **CAG**: contexto comercial pequeño y estable (tono de marca, ICP, oferta,
  diferenciadores, señales de NO encaje, restricciones, reglas de scoring)
  cacheado desde
  [`backend/app/config/commercial_context.yaml`](backend/app/config/commercial_context.yaml)
  e inyectado verbatim. Se recarga al guardar el archivo (sin reiniciar).
- **RAG**: documentos/playbooks/casos se trocean, se embeben y se indexan en el
  vector store (pgvector en Postgres, en memoria con SQLite). Alimenta el brief
  consultivo, el primer contacto, las señales de compra y el outreach de leads,
  además de la búsqueda en `POST /api/knowledge/search`. Cada fragmento llega al
  prompt numerado y con su documento de origen, para que la hipótesis de valor
  pueda citarlo.

Qué va en cada uno es una decisión de **tamaño y rotación**, no de tema: el CAG
se paga en cada llamada, así que solo lleva lo que es cierto para toda cuenta.
Cifras, casos de éxito y manejo de objeciones son largos y específicos → van a
la base de conocimiento, donde el RAG paga solo por el fragmento que aplica.

> **Los embeddings `fake` no sirven para fundamentar.** Son un vectorizador por
> hashing: emparejan palabras compartidas, no significado. Medido sobre los
> documentos de ejemplo de este repo, colocan la política de vacaciones por
> encima del playbook de retail en una consulta de retail. Por eso, con
> `EMBEDDING_PROVIDER=fake` el RAG queda **desactivado en los prompts** (el
> arranque lo avisa) y los briefs corren solo con el CAG. Para activarlo:
> `EMBEDDING_PROVIDER=openai`, `EMBEDDING_DIM=1536`,
> `VECTOR_STORE_RECREATE_ON_DIM_CHANGE=true`, reiniciar,
> `POST /api/knowledge/reindex` y devolver el flag a `false`.

---

## Stack

| Capa        | Tecnología |
|-------------|------------|
| Frontend    | Angular 20 (standalone, routing, formularios reactivos) |
| Backend     | Python 3.11 + FastAPI, Clean Architecture |
| ORM / Migr. | SQLAlchemy 2.x + Alembic |
| DB          | PostgreSQL + pgvector (SQLite en local) |
| Agentes     | LangGraph |
| Scraping    | Crawl4AI / Crawlee + Playwright (mock por defecto) |

---

## Estructura

```
backend/
  app/
    domain/          # entities, value_objects, repositories(interfaces), services, events
    application/     # use_cases, agents, ports, dto, workflows
    infrastructure/  # database, repositories, crawlers, llm, vector_store, external, whatsapp, graph
    interfaces/      # api (routers), schemas, controllers
    config/          # settings + commercial_context.yaml (CAG)
    container.py     # composition root (DI)
    main.py          # FastAPI app
  alembic/           # migraciones
  tests/             # unit + integration
frontend/            # Angular CRM
docker-compose.yml
```

---

## Requisitos

- Python **3.11**, Node **≥ 20.19 / 24**, npm.
- (Opcional) Docker + Docker Compose para el stack completo con Postgres+pgvector.

---

## Quickstart LOCAL (sin Docker)

### 1) Backend (FastAPI, SQLite, proveedores fake)

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env            # opcional: los defaults ya funcionan
uvicorn app.main:app --reload --port 8000
```

- API:        http://localhost:8000
- Swagger UI:  http://localhost:8000/docs
- Health:      http://localhost:8000/api/health

Al arrancar, **se siembran datos demo** (2 perfiles + base de conocimiento) y se
ejecuta el workflow una vez, así el CRM ya tiene leads para explorar.

### 2) Frontend (Angular CRM)

```powershell
cd frontend
npm install
npm start            # ng serve --port 4300
```

- CRM: **http://localhost:4300**

> El frontend espera la API en `http://localhost:8000/api` (configurable en
> `frontend/src/environments/environment.ts`).

---

## Quickstart con DOCKER COMPOSE (Postgres + pgvector)

```bash
cp .env.example .env     # opcional
docker compose up --build
```

- Frontend: http://localhost:4300
- Backend:  http://localhost:8000/docs
- Postgres: localhost:5544 (usuario/clave/db: `prospeccion`)

---

## Variables de entorno (backend)

Ver [`backend/.env.example`](backend/.env.example). Las más relevantes:

| Variable | Valores | Default |
|----------|---------|---------|
| `DATABASE_URL` | sqlite / postgresql+psycopg | SQLite local |
| `LLM_PROVIDER` | `fake` `openai` `anthropic` | `fake` |
| `EMBEDDING_PROVIDER` | `fake` `openai` | `fake` |
| `EMBEDDING_DIM` | 384 (fake) / 1536 (openai) | `384` |
| `VECTOR_STORE` | `auto` `pgvector` `memory` | `auto` |
| `VECTOR_STORE_RECREATE_ON_DIM_CHANGE` | `true`/`false` | `false` |
| `RAG_TOP_K` · `RAG_MIN_SCORE` · `RAG_MAX_PER_DOCUMENT` | fragmentos por prompt y piso de relevancia | `4` · `0.30` · `2` |
| `RAG_ALLOW_SIMULATED_EMBEDDINGS` | `true`/`false` | `false` |
| `CRAWLER_PROVIDER` | `mock` `crawl4ai` | `mock` |
| `WHATSAPP_ENABLED` | `true`/`false` | `false` |

Para proveedores reales: `pip install -r requirements-optional.txt` y exporta
`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`. Para Crawl4AI: `playwright install chromium`.

---

## API (prefijo `/api`)

| Método | Ruta | Descripción |
|--------|------|-------------|
| POST | `/sales-profiles` | Crear perfil objetivo |
| GET  | `/sales-profiles` | Listar perfiles |
| POST | `/sales-profiles/import` | Importar perfiles en lote |
| POST | `/workflows/prospecting/run` | Ejecutar `ProspectingGraph` |
| GET  | `/agent-runs` | Historial de ejecuciones |
| GET  | `/leads` | Listar leads (filtros: status, stage, relevant, min_score, search) |
| GET  | `/leads/{id}` | Detalle de lead (enrichment, score, drafts, timeline) |
| PATCH| `/leads/{id}` | Actualizar estado/etapa/tags/relevancia |
| POST | `/leads/{id}/draft-message` | Generar mensaje sugerido |
| POST | `/drafts/{id}/approve` · `/reject` | Aprobar/rechazar (human-in-the-loop) |
| GET  | `/knowledge` · POST `/knowledge/upload` · POST `/knowledge/search` · POST `/knowledge/reindex` | RAG |
| GET  | `/dashboard/stats` | KPIs |
| GET  | `/whatsapp/status` · POST `/whatsapp/pair` | Conector experimental |

---

## Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest                # unit (dominio + casos de uso) + integración (API)
```

## Migraciones (Postgres)

```bash
cd backend
alembic upgrade head
```
En local el esquema se crea automáticamente (`create_all`) al arrancar.

---

## WhatsApp (experimental, opt-in)

Deshabilitado por defecto. Cuando se active (`WHATSAPP_ENABLED=true`) es
**opt-in**, usa la **sesión/QR propios del usuario** y exige **aprobación
humana**: el agente solo *sugiere* mensajes; nadie envía nada automáticamente ni
en masa. El stub actual nunca envía; es el punto de extensión para un adapter
OpenWA.

## Puertos

| Servicio | Puerto |
|----------|--------|
| Backend  | 8000 |
| Frontend | 4300 |
| Postgres (Docker) | 5544 → 5432 |

(Elegidos para no chocar con otros proyectos locales que usan 4200/5433/5435.)
