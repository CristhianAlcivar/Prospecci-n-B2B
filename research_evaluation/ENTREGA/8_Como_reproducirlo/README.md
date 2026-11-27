# research_evaluation — Evaluación experimental RAG / CAG / RAG-CAG

Protocolo experimental del artículo *"Arquitectura híbrida RAG-CAG para chatbots
de prospección comercial B2B"*, ejecutado **sobre el prototipo real** de este
repositorio.

El harness no reimplementa la recuperación: importa y usa los componentes del
backend (`KnowledgeRetrievalAgent`, `PgVectorStore`, `YamlCommercialContext`,
`chunk_text`, `AccountScoringPolicy`). Lo que se mide es el sistema, no una
maqueta.

## Estructura

```
01_queries/          banco de 45 consultas + corpus indexado (manifiesto y texto íntegro)
02_raw_results/      TODAS las ejecuciones individuales (CSV + JSONL con el contexto entero)
03_metrics/          métricas RAGAS, trazabilidad, rendimiento, priorización, errores
04_statistics/       descriptivos y pruebas de hipótesis
05_figures/          figuras PNG a 300 dpi
06_article_tables/   Tablas 1-6 en CSV y Markdown
07_validation/       plantilla de rúbrica para especialistas (VACÍA a propósito) + V de Aiken
harness/             el código del experimento
report_results.md    el reporte completo
```

## Las tres configuraciones

| | Conocimiento estable | Conocimiento dinámico |
|---|---|---|
| **A. LLM** | — | — |
| **B. RAG** | recuperado (top-k sobre el corpus completo) | recuperado (top-k sobre el corpus completo) |
| **C. RAG-CAG** | precargado íntegro en el prompt (CAG) | recuperado solo si el enrutador lo pide |

Comparación justa: modelo, versión, temperatura, `max_tokens`, semilla, prompt
base del sistema, modelo de embeddings y parámetros del retriever son idénticos
en las tres. Solo cambia el mecanismo de acceso al conocimiento.

## Reproducir el experimento

Requiere el stack del proyecto levantado (Postgres+pgvector en el puerto 5544) y
`OPENAI_API_KEY` en el `.env` de la raíz.

```bash
cd research_evaluation
python -m venv .venv && ./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

```bash
docker compose up -d
```

Después, en orden:

```bash
./.venv/Scripts/python.exe -m harness.build_corpus --purge
```

```bash
./.venv/Scripts/python.exe -m harness.queries
```

```bash
./.venv/Scripts/python.exe -m harness.run_experiment
```

```bash
./.venv/Scripts/python.exe -m harness.metrics_rag
```

```bash
./.venv/Scripts/python.exe -m harness.error_analysis
```

```bash
./.venv/Scripts/python.exe -m harness.prioritization
```

```bash
./.venv/Scripts/python.exe -m harness.prioritization_eval
```

```bash
./.venv/Scripts/python.exe -m harness.statistics_tests
```

```bash
./.venv/Scripts/python.exe -m harness.figures
```

```bash
./.venv/Scripts/python.exe -m harness.tables
```

O todo de una vez:

```bash
./.venv/Scripts/python.exe -m harness.run_all
```

## Reglas que sigue este experimento

- No se inventan resultados. Si una prueba falla, se reporta el fallo.
- No se sustituye una medición fallida por datos simulados.
- Los datos crudos de las 405 ejecuciones se conservan íntegros, incluido el
  contexto exacto enviado al modelo en cada una.
- No se eliminan valores atípicos.
- Una métrica que no está definida para una configuración se reporta como *no
  definida*, nunca como cero.
- La validación con especialistas **no se simula**: la plantilla se entrega
  vacía para que la completen personas reales.
- No se envía ningún mensaje ni se contacta ningún prospecto.

## Validación con especialistas

Generar los instrumentos en blanco (7 por defecto) y sus documentos de apoyo:

```bash
./.venv/Scripts/python.exe -m harness.build_specialist_docx --nombres "Nombre Uno,Nombre Dos"
```

```bash
./.venv/Scripts/python.exe -m harness.build_specialist_guide
```

Cuando devuelvan los instrumentos firmados, verificarlos e incorporarlos:

```bash
./.venv/Scripts/python.exe -m harness.ingest_specialist_docx 07_validation/B_recibidos/*.docx
```

```bash
./.venv/Scripts/python.exe -m harness.specialist_validation --calcular
```

```bash
./.venv/Scripts/python.exe -m harness.build_demo_validation
```

Genera cinco escenarios de demostración en `07_validation/D_demostracion/`,
marcados como sintéticos; no tocan los resultados reales.

El verificador rechaza borradores, ejemplos, correos de dominio reservado e
instrumentos sin firma. Con menos de 5 válidos avisa de que el resultado no es
reportable.

