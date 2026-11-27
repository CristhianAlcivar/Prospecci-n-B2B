# 10_ablation — Estudio de ablación RAG-CAG

Respuesta a la decisión editorial de *International Journal of Data Science and
Analytics*: «el diseño experimental actual no permite aislar la contribución del
mecanismo híbrido propuesto».

Las 405 corridas de la v1 (`02_raw_results/`, `03_metrics/`) **no se tocan**. Este
estudio vive aparte y usa el mismo corpus (59 documentos / 147 fragmentos), las
mismas 45 consultas, el mismo modelo (gpt-4o-mini, T=0, seed 20260811) y el mismo
retriever (top-k 4, min_score 0,30, máx. 2 por documento).

## Condiciones

| | Precarga estable (CAG) | Enrutador | Recuperación | Uso |
|---|---|---|---|---|
| **C0_LLM** | — | — | — | referencia descriptiva, **fuera de la inferencia** |
| **C1_RAG** | — | — | top-k sobre todo el corpus | condición de referencia |
| **C2_RAG_COND** | — | sí | estable filtrada siempre + dinámica filtrada si el enrutador dice SÍ | RAG condicional sin CAG (lo que pidió el editor) |
| **C3_CAG** | sí | — | ninguna | solo precarga |
| **C4_CAG_RAGDYN** | sí | — | dinámica filtrada siempre | precarga sin enrutador |
| **C5_RAG_CAG** | sí | sí | dinámica filtrada si el enrutador dice SÍ | sistema completo |

## Contrastes planificados (cada uno cambia un solo componente)

| Contraste | Qué aísla |
|---|---|
| C5 − C2 | la precarga CAG: lo único que cambia es si lo estable llega precargado o recuperado |
| C5 − C4 | el enrutador |
| C5 − C3 | la recuperación dinámica |
| C2 − C1 | enrutador + filtros por metadata, sin CAG |
| C5 − C1 | efecto total del mecanismo híbrido |

## Correcciones respecto a la v1

1. **Filtro por metadata real.** En la v1, RAG-CAG pedía el top-4 del corpus
   completo y luego descartaba lo estable, así que a veces se quedaba con menos
   fragmentos. Además, el `doc_types` de `KnowledgeRetrievalAgent` filtra después de
   traer los 16 vecinos más cercanos. En preguntas sobre una empresa, el primer
   fragmento estable sale en el puesto ~30 (score 0,54) y el filtro devolvía cero.
   Ahora el filtro va dentro de la consulta a pgvector (`runner._prefiltered`), con
   las mismas reglas de umbral, tope por documento y top-k.
2. **Recall de fuentes sin sesgo.** `recall_fuentes_gold` contaba como acierto los
   documentos precargados. Se añaden `recall_fuentes_dinamicas` (solo fuentes gold
   dinámicas recuperadas, comparable entre todas las condiciones) y
   `recall_fuentes_estables` (vale 1 por construcción con CAG, se reporta aparte).
3. **n idéntico.** `ablation_stats` usa, por métrica, solo las consultas con dato en
   las cinco condiciones C1–C5, y no corre si queda alguna fila con el juez fallido.
   `metrics_rag` devuelve código 2 mientras queden filas fallidas.
4. **Juez sin truncar.** `judge_max_tokens = 4096`. En la v1, tres Faithfulness
   fallaron con `IncompleteOutputException` por contextos largos.
5. **Sin control degenerado en la inferencia.** C0 solo aparece en las tablas
   descriptivas.
6. **Tamaños de efecto.** d_z, correlación rango-biserial e IC bootstrap al 95 %
   (10 000 remuestreos) de la diferencia media. Permiten hablar de equivalencia
   práctica en Faithfulness y Answer Relevancy, no solo de «no significativo».

## Reproducir

```bash
./.venv/Scripts/python.exe -m harness.run_experiment --estudio ablacion
```

```bash
./.venv/Scripts/python.exe -m harness.metrics_rag --estudio ablacion
```

Si el comando anterior avisa de filas fallidas (cuota agotada), repítelo hasta que
quede en 0:

```bash
./.venv/Scripts/python.exe -m harness.metrics_rag --estudio ablacion --reintentar-fallidas
```

```bash
./.venv/Scripts/python.exe -m harness.ablation_stats
```

## Salidas

- `02_raw_results/experiments_raw.{csv,jsonl}`: las 810 corridas (el JSONL lleva
  el contexto íntegro).
- `03_metrics/rag_metrics.csv`: RAGAS + trazabilidad por corrida.
- `04_statistics/`: `completitud.csv`, `descriptivos.csv`,
  `descriptivos_por_tipo.csv`, `friedman.csv`, `contrastes.csv`,
  `coincidencia_enrutador.csv`.
- `REPORTE_ABLACION.md`: todas las tablas juntas.
