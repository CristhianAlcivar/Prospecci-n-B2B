# Evaluación experimental de la arquitectura híbrida RAG-CAG para prospección comercial B2B

**Fecha de ejecución:** 11 de agosto de 2026
**Prototipo evaluado:** `prospección-B2B` (Seteinfo · Genesys Cloud)
**Modelo generador:** `gpt-4o-mini-2024-07-18`
**Modelo de embeddings:** `text-embedding-3-small` (384 dimensiones)

> Este reporte se redacta exclusivamente a partir de las mediciones registradas
> en `02_raw_results/`, `03_metrics/` y `04_statistics/`. Ningún valor fue
> estimado, redondeado a conveniencia ni sustituido por una simulación.

---

## 1. Estado del prototipo encontrado

La auditoría del repositorio encontró un sistema en funcionamiento, no un
esqueleto. Los componentes que el artículo describe existen y operan:

| Componente | Estado | Ubicación |
|---|---|---|
| Lenguaje / framework | Python 3.11 + FastAPI, arquitectura hexagonal | `backend/app/` |
| Orquestador | **LangGraph 1.2.9**, dos grafos con *fallback* secuencial | `infrastructure/graph/` |
| Agentes | 12 agentes de aplicación | `application/agents/` |
| LLM | OpenAI `gpt-4o-mini`, adaptador tras puerto `LLMPort` | `infrastructure/llm/openai_llm.py` |
| Embeddings | `text-embedding-3-small`, dimensión fijada a 384 | `infrastructure/llm/embeddings.py` |
| Almacén vectorial | **PostgreSQL 16 + pgvector**, distancia coseno | `infrastructure/vector_store/pgvector_store.py` |
| **CAG** | **Implementado**: contexto comercial estático en YAML, cacheado en proceso e inyectado verbatim | `config/commercial_context.yaml`, `dto/context.py` |
| **RAG** | **Implementado**: recuperación con umbral de similitud, filtro por tipo de documento y tope por documento | `agents/knowledge_retrieval_agent.py` |
| **Unificación CAG+RAG** | **Implementada**: `ContextAssembler` compone ambas mitades para todos los agentes | `application/prompt_context.py` |
| Priorización | Modelo explicable de **cuatro** dimensiones (ICP 40, tamaño 20, señales 30, tecnología 10) | `domain/services/account_scoring.py` |
| Trazabilidad | Cada fragmento recuperado arrastra su documento de origen y su puntuación | `dto/retrieval.py` |

**Hallazgo central de la auditoría:** la arquitectura estaba completa pero la
base de conocimiento estaba **vacía** (0 documentos, 0 vectores). El RAG del
prototipo no tenía nada que recuperar, de modo que la mitad dinámica de la
arquitectura nunca se había ejercitado.

Los datos que sí existían, y que sostienen el experimento, eran:

- **339.570** empresas de los datos abiertos oficiales de la Superintendencia de
  Compañías, Valores y Seguros del Ecuador (RUC, CIIU, provincia, empleados,
  ingresos, activos, patrimonio, utilidad, representante legal, estado legal).
- **139** cuentas objetivo, de las cuales **15** con investigación completa del
  agente de investigación y **6** con fichas de evidencia web trazadas por URL.
- **587** personas de empresa y 10 leads.

---

## 2. Cambios realizados para permitir la evaluación

Se evitó deliberadamente reescribir componentes en funcionamiento. Todo lo nuevo
vive en `research_evaluation/` y **consume** el código del prototipo en lugar de
duplicarlo: el arnés importa `KnowledgeRetrievalAgent`, `PgVectorStore`,
`YamlCommercialContext`, `chunk_text` y `AccountScoringPolicy` directamente del
backend.

1. **Corpus construido e indexado** (`harness/corpus_stable.py`,
   `harness/corpus_dynamic.py`, `harness/build_corpus.py`). Los 12 documentos de
   conocimiento estable **se generan desde los objetos reales del código** —la
   configuración YAML, `QualificationConfig`, `AccountScoringConfig`,
   `ScoringConfig`, las firmas de detección tecnológica y la heurística de fit—
   de modo que el corpus no puede desviarse de las reglas que el sistema aplica.
   Los 47 documentos dinámicos se generan desde la base de datos.
2. **Configuración experimental única** (`harness/config.py`): modelo,
   temperatura, `max_tokens`, semilla, embeddings y parámetros del recuperador
   en un solo lugar, compartidos por las tres configuraciones.
3. **Arnés de las tres configuraciones** (`harness/runner.py`). La configuración
   RAG-CAG requirió construir dos piezas que el prototipo no tenía: el **bloque
   CAG completo** (todo el conocimiento estable precargado verbatim) y un
   **enrutador** que decide si hace falta recuperación dinámica.
4. **Telemetría por llamada**: el prototipo registraba notas por nodo, no tokens
   ni latencias desglosadas. El arnés registra los 28 campos exigidos por
   ejecución, incluido el contexto íntegro enviado al modelo.
5. **Priorización de cinco dimensiones** (`harness/prioritization.py`):
   implementada **sin tocar** la política de cuatro dimensiones en producción.
6. **Evaluación y análisis**: RAGAS 0.4.3, análisis de errores híbrido,
   estadística inferencial, figuras, tablas e instrumento de validación.

---

## 3. Entorno experimental

| Parámetro | Valor |
|---|---|
| Modelo generador | `gpt-4o-mini`, versión devuelta por la API: `gpt-4o-mini-2024-07-18` |
| Temperatura | 0,0 |
| `max_tokens` | 700 |
| Semilla | 20260811 |
| Modelo de embeddings | `text-embedding-3-small`, 384 dimensiones |
| Almacén vectorial | PostgreSQL 16 + pgvector, distancia coseno |
| `top_k` | 4 |
| Umbral de similitud | 0,30 |
| Máximo de fragmentos por documento | 2 |
| Reordenador (reranker) | ninguno — el prototipo no implementa reordenamiento |
| Juez de las métricas | `gpt-4o-mini` |
| Repeticiones | 3 por par consulta-configuración |
| Orquestación del prototipo | LangGraph 1.2.9 |

**Lo que se mantuvo idéntico entre configuraciones:** modelo y versión,
temperatura, `max_tokens`, semilla, prompt base del sistema, modelo y dimensión
de embeddings, parámetros del recuperador, conjunto de consultas y fecha de
ejecución. **Lo único que varía es el mecanismo de acceso al conocimiento.**

### Las tres configuraciones

- **A. LLM** — sin acceso a conocimiento externo. Solo el prompt base y la pregunta.
- **B. RAG** — recuperación por similitud sobre el corpus **completo** (estable +
  dinámico), en todas las consultas.
- **C. RAG-CAG** — los 12 documentos de conocimiento estable precargados
  íntegros en el prompt (CAG, sin selección ni recuperación) y recuperación
  restringida al corpus **dinámico**, ejecutada solo cuando el enrutador la
  considera necesaria.

---

## 4. Dataset y corpus utilizado

Corpus indexado en pgvector mediante la ruta de ingesta real del prototipo:

| Clase | Documentos | Fragmentos | Caracteres |
|---|---|---|---|
| Estable | 12 | 24 | 11.187 |
| Dinámico | 47 | 123 | 62.152 |
| **Total** | **59** | **147** | **73.339** |

**Conocimiento estable (12 documentos).** Generados automáticamente desde el
código: perfil de cliente ideal, oferta y diferenciadores, descalificadores,
políticas de uso de datos y contacto, tono de marca, reglas de calificación de
empresa, modelo de puntuación de cuenta y bandas, modelo de puntuación de lead,
criterios de decisor, detección de tecnología CX, heurística de fit por sector
del registro y guion de apertura consultiva.

**Conocimiento dinámico (47 documentos).**

- 15 fichas de cuentas investigadas por el propio prototipo.
- 6 fichas de evidencia web con URL de origen.
- 26 fichas del registro mercantil oficial: 22 de sectores del ICP y 4 de
  control fuera del ICP, estas últimas incluidas deliberadamente para poder
  medir la descalificación correcta.

**Procedencia y ética.** No se incorporó ninguna empresa, cifra, cargo ni fuente
ficticia. Los datos del registro son públicos y oficiales, lo que permite
verificar las respuestas contra una referencia comprobable. No se contactó a
ningún prospecto ni se envió ningún mensaje durante el experimento.

**Limitación que debe declararse:** los resúmenes de investigación de las 15
cuentas fueron generados en su momento por `gpt-4o-mini` leyendo páginas web
reales. Son datos reales *del sistema*, pero no son fuentes primarias
verificadas de forma independiente.

---

## 5. Construcción de las 45 consultas

15 de conocimiento estable, 15 de conocimiento dinámico y 15 mixtas. Cada
consulta lleva una ficha con `query_id`, tipo, pregunta, entidad, fuentes
esperadas (identificadores de documento del corpus), respuesta mínima aceptable,
prioridad de referencia y su justificación.

La **respuesta mínima aceptable** es la referencia que consumen Context Recall y
Context Precision de RAGAS, y contra la que se verifican los errores de entidad
y de desactualización. Se redactó a partir del contenido exacto de los
documentos del corpus, verificando cada cifra contra la ficha correspondiente.

La **prioridad de referencia** (11 de las 15 consultas mixtas) no es una
opinión: se calcula ejecutando la política de puntuación real del prototipo
sobre los datos de la empresa, y la ficha registra las entradas exactas usadas.

Archivos: `01_queries/queries.csv`, `01_queries/queries.json`,
`01_queries/corpus_manifest.csv` y el texto íntegro de los 59 documentos en
`01_queries/corpus_docs/`.

---

## 6. Resultados de la configuración LLM (sin recuperación)

n = 135 ejecuciones (45 consultas × 3 repeticiones).

| Indicador | Valor |
|---|---|
| Tasa de abstención | **1,000** (135/135) |
| Tasa de abstención correcta | 1,000 |
| Answer Relevancy (RAGAS) | **0,000 ± 0,000** (n=135) |
| Faithfulness / Context Precision / Context Recall | **no definidas** (sin contexto recuperado) |
| Recall de fuentes esperadas | 0,000 |
| Respuesta útil | **0,000** |
| Ejecuciones con algún fallo | 0,0 % |
| Latencia media | 1.166,43 ms (mediana 1.078,40; DE 323,90; P95 1.696,46) |
| Tokens promedio | 294,97 |
| Costo promedio por consulta | 0,000072 USD |

El modelo sin acceso al conocimiento **se abstuvo en las 135 ejecuciones**,
declarando explícitamente que le faltaba información. Su Answer Relevancy es
0,000 porque RAGAS puntúa con cero las respuestas evasivas por definición: una
abstención no responde a la pregunta.

Su 0 % de errores **no debe leerse como buen desempeño**. Es la consecuencia
aritmética de no responder nunca: quien no afirma nada no puede alucinar. Por
eso se añadió la métrica *respuesta útil* (responde de forma sustantiva **y** sin
fallo detectado), en la que esta configuración obtiene **0,000**.

## 7. Resultados de la configuración RAG

n = 135 ejecuciones.

| Indicador | Valor |
|---|---|
| Faithfulness | 0,851 ± 0,240 (n=99) |
| Answer Relevancy | 0,508 ± 0,410 (n=102) |
| Context Precision | **0,782 ± 0,350** (n=92) |
| Context Recall | 0,755 ± 0,353 (n=92) |
| Cobertura de citas | 0,659 (n=135) |
| Citas válidas | **1,000** (n=89) |
| Recall de fuentes esperadas | 0,793 ± 0,297 |
| Respuesta útil | 0,526 |
| Tasa de abstención | 0,348 |
| Ejecuciones con algún fallo | 47,41 % |
| Latencia media | 2.097,10 ms (mediana 1.908,21; DE 898,20; P95 3.358,30) |
| Latencia de recuperación | 443,65 ms |
| Recuperaciones ejecutadas | **135/135 (100 %)** |
| Tokens promedio | 1.085,70 |
| Costo promedio | 0,000194 USD |

Por tipo de consulta, Answer Relevancy fue 0,787 en estables, 0,494 en dinámicas
y **0,132 en mixtas**: las consultas que exigen combinar una regla comercial con
un dato de empresa son las que peor resuelve.

## 8. Resultados de la configuración RAG-CAG

n = 135 ejecuciones.

| Indicador | Valor |
|---|---|
| Faithfulness | 0,819 ± 0,296 (n=89) |
| Answer Relevancy | 0,532 ± 0,368 (n=90) |
| Context Precision | **0,418 ± 0,266** (n=90) |
| Context Recall | **0,860 ± 0,278** (n=90) |
| Cobertura de citas | 0,667 (n=135) |
| Citas válidas | **1,000** (n=90) |
| Recall de fuentes esperadas | **0,933 ± 0,159** |
| Respuesta útil | **0,630** |
| Tasa de abstención | 0,296 |
| Ejecuciones con algún fallo | **37,04 %** |
| Latencia media | 2.464,81 ms (mediana 2.130,70; DE 915,31; P95 4.010,22) |
| Latencia de recuperación | **256,63 ms** |
| Recuperaciones ejecutadas | **84/135 (62,2 %)** |
| Tokens promedio | 3.910,18 |
| Entrada servida desde caché | **88,16 %** |
| Costo promedio | 0,000383 USD |

**Comportamiento del enrutador** (la pieza que decide si hace falta recuperar):

| Tipo de consulta | Decidió recuperar | No recuperó | Decisión correcta |
|---|---|---|---|
| Conocimiento estable | 3/45 (6,7 %) | 42/45 | No recuperar → **93,3 %** |
| Conocimiento dinámico | 45/45 (100 %) | 0/45 | Recuperar → **100 %** |
| Mixtas | 36/45 (80 %) | 9/45 | Recuperar → **80 %** |

Answer Relevancy por tipo: 0,765 en estables, 0,546 en dinámicas y **0,284 en
mixtas** (frente a 0,132 de RAG en el mismo tipo).

## 9. Comparación de métricas

| Métrica | LLM | RAG | RAG-CAG | Mejor |
|---|---|---|---|---|
| Faithfulness | no definida | **0,851** (99) | 0,819 (89) | RAG (n.s.) |
| Answer Relevancy | 0,000 (135) | 0,508 (102) | **0,532** (90) | RAG-CAG (n.s.) |
| Context Precision | no definida | **0,782** (92) | 0,418 (90) | **RAG (sig.)** |
| Context Recall | no definida | 0,755 (92) | **0,860** (90) | **RAG-CAG (sig.)** |
| Recall de fuentes esperadas | 0,000 | 0,793 | **0,933** | **RAG-CAG (sig.)** |
| Cobertura de citas | no definida | 0,659 | **0,667** | RAG-CAG (n.s.) |
| Citas válidas | no definida | **1,000** | **1,000** | empate |
| Respuesta útil | 0,000 | 0,526 | **0,630** | RAG-CAG (n.s.) |
| Respuestas sin respaldo | 0,000 | **0,015** | 0,067 | RAG (n.s.) |
| Ejecuciones con algún fallo | 0,0 % | 47,4 % | **37,0 %** | RAG-CAG |

**Resultado que NO favorece a RAG-CAG y debe reportarse:** su Context Precision
es **la mitad** que la de RAG (0,418 frente a 0,782), con diferencia
estadísticamente significativa y tamaño de efecto grande (d = 1,00). El
mecanismo es transparente y esperable: la métrica mide qué proporción del
contexto entregado es relevante, y RAG-CAG entrega **14 fragmentos de media**
(los 12 documentos estables precargados más los recuperados) frente a los 4
exactos de RAG. Precargar conocimiento estable implica, por construcción,
arrastrar material irrelevante para la consulta concreta.

**Faithfulness también favorece a RAG** (0,851 frente a 0,819), aunque la
diferencia no es significativa (p = 0,511).

## 10. Comparación de latencia, tokens y costo

| Indicador | LLM | RAG | RAG-CAG |
|---|---|---|---|
| Latencia media (ms) | 1.166,43 | 2.097,10 | 2.464,81 |
| Latencia mediana (ms) | 1.078,40 | 1.908,21 | 2.130,70 |
| Desviación estándar (ms) | 323,90 | 898,20 | 915,31 |
| Rango intercuartílico (ms) | 245,53 | 774,86 | 1.159,49 |
| P95 (ms) | 1.696,46 | 3.358,30 | 4.010,22 |
| Latencia de recuperación (ms) | 0,00 | 443,65 | **256,63** |
| Latencia de generación (ms) | 1.166,33 | 1.653,11 | 1.675,81 |
| Recuperaciones ejecutadas | 0 % | 100 % | **62,2 %** |
| Tokens promedio | 294,97 | 1.085,70 | 3.910,18 |
| Tokens totales | 39.821 | 146.570 | 527.874 |
| Entrada desde caché | 0 % | 18,0 % | **88,2 %** |
| Costo promedio (USD) | 0,000072 | 0,000194 | 0,000383 |
| Costo total (USD) | 0,009684 | 0,026257 | 0,051742 |

**Costo total del experimento: 0,0877 USD** por 405 ejecuciones.

Sobre las dos preguntas que el estudio quería responder:

1. **¿CAG reduce la recuperación innecesaria?** Sí, de forma medible. RAG-CAG
   ejecutó 84 recuperaciones frente a las 135 de RAG (−37,8 %), y en las
   consultas de conocimiento estable la evitó en 42 de 45 casos. Su latencia
   media de recuperación bajó de 443,65 a 256,63 ms (p = 3,21·10⁻⁵).
2. **¿Hay diferencia medible entre RAG-CAG y RAG puro?** Sí, pero asimétrica:
   RAG-CAG gana significativamente en Context Recall y recall de fuentes, pierde
   significativamente en Context Precision, y no se distingue en Faithfulness ni
   Answer Relevancy. En consumo, RAG-CAG cuesta 3,6× más tokens y 1,97× más
   dinero por consulta.

## 11. Análisis de priorización

Se implementaron las cinco dimensiones del artículo (ICP, INT, MAD, EVI, REC) en
`harness/prioritization.py` con la expresión S = 100 × (w1·ICP + … + w5·REC).

**Pesos utilizados — PROVISIONALES, no validados por especialistas:**
ICP 0,30 · INT 0,25 · MAD 0,15 · EVI 0,15 · REC 0,15 (suman 1,00). Están
declarados como provisionales en `config.py` y son parametrizables.

Se calculó S para las 40 empresas del corpus. Las cinco primeras:

| Empresa | ICP | INT | MAD | EVI | REC | S | Banda |
|---|---|---|---|---|---|---|---|
| Incontact | 0,80 | 0,99 | 0,87 | 0,50 | 0,77 | 80,88 | A |
| PRODUCTOS METALURGICOS (PROMESA) | 0,58 | 0,97 | 0,87 | 0,50 | 0,86 | 75,03 | A |
| CORPORACION FAVORITA C.A. | 1,00 | 0,43 | 0,40 | 1,00 | 0,68 | 71,92 | A |
| CORPSERVIPLUS | 1,00 | 0,43 | 0,40 | 0,45 | 0,99 | 68,33 | B |
| CRESIO CIA. LTDA. | 1,00 | 0,30 | 0,15 | 0,50 | 0,67 | 57,25 | B |

**Desempeño de clasificación frente a la referencia** (11 consultas × 3
repeticiones = 33 ejecuciones por configuración):

| Indicador | LLM | RAG | RAG-CAG |
|---|---|---|---|
| Ejecuciones que emitieron banda | 0/33 | 10/33 | 10/33 |
| Sin banda emitida | 100 % | 69,7 % | 69,7 % |
| Accuracy | — | 0,200 | 0,000 |
| Macro F1 | — | 0,400 | 0,000 |
| Spearman ρ | — | 0,437 (p = 0,206) | 1,000 (p ≈ 0) |
| Error ordinal medio (bandas) | — | 1,40 | 1,00 |

**Estos resultados son débiles y así deben reportarse.** Tres advertencias:

1. **El instrumento falló, no solo el sistema.** El 69,7 % de las ejecuciones
   emitió «NA» en lugar de una banda. La instrucción del prompt indicaba usar NA
   cuando la pregunta no fuera sobre priorizar, y la mayoría de las consultas
   mixtas están formuladas como «¿cumple el ICP?» o «¿qué solución ofrecer?», no
   como «¿qué prioridad asignar?». Es un defecto de diseño del banco de
   consultas, no evidencia de que el sistema no sepa priorizar.
2. **n = 10 por configuración** es demasiado pequeño para conclusiones firmes.
3. **La ρ = 1,000 de RAG-CAG es un artefacto**, no un logro: solo aparecieron dos
   niveles distintos en la referencia y dos en lo generado, con lo que la
   correlación de rangos se satura. El CSV lo marca explícitamente en la columna
   `aviso_interpretacion`. Su accuracy real es 0,000: acertó el orden, nunca la
   banda exacta (referencia B → generó C; referencia A → generó A+).

## 12. Pruebas estadísticas

**Diseño.** Las tres configuraciones responden a las mismas 45 consultas, luego
las observaciones son relacionadas. Se promediaron las 3 repeticiones de cada
par (consulta, configuración) para obtener una observación por celda, como exige
un diseño de bloques completos. α = 0,05.

**Comprobación de supuestos.** Se verificó la normalidad de las diferencias por
pares con Shapiro-Wilk antes de elegir el contraste; los resultados por par se
registran en la columna `normalidad_shapiro` de `statistical_tests.csv`. Al no
garantizarse normalidad y tratarse de medidas repetidas, se optó por pruebas no
paramétricas.

**Decisión sobre Friedman.** Se aplicó **solo** a las métricas definidas en las
tres configuraciones. Faithfulness, Context Precision y Context Recall exigen
contexto recuperado, que LLM nunca tiene; en ellas Friedman con k = 3 es
inaplicable y se comparó únicamente RAG frente a RAG-CAG con Wilcoxon, sin
corrección múltiple por tratarse de una sola comparación. Cada decisión queda
escrita en la columna `decision`.

### Resultados principales

| Métrica | Prueba | Comparación | n | Estadístico | p | p ajustada | Sig. | Efecto |
|---|---|---|---|---|---|---|---|---|
| Answer Relevancy | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 40,063 | < 10⁻⁸ | — | **Sí** | W = 0,445 |
| Answer Relevancy | Wilcoxon | LLM vs RAG | 45 | 0,0 | 8,3·10⁻⁶ | 1,66·10⁻⁵ | **Sí** | d = 1,134 |
| Answer Relevancy | Wilcoxon | LLM vs RAG-CAG | 45 | 0,0 | 8,0·10⁻⁷ | 2,39·10⁻⁶ | **Sí** | d = 1,440 |
| Answer Relevancy | Wilcoxon | RAG vs RAG-CAG | 45 | 280,0 | 0,765 | 0,765 | No | d = 0,181 |
| Faithfulness | Wilcoxon | RAG vs RAG-CAG | 45 | 127,0 | 0,511 | — | No | d = 0,089 |
| Context Precision | Wilcoxon | RAG vs RAG-CAG | 45 | 74,0 | 2,36·10⁻⁶ | — | **Sí (a favor de RAG)** | d = 1,002 |
| Context Recall | Wilcoxon | RAG vs RAG-CAG | 45 | 34,0 | 0,0247 | — | **Sí (a favor de RAG-CAG)** | d = 0,363 |
| Recall de fuentes | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 82,247 | < 10⁻⁸ | — | **Sí** | W = 0,914 |
| Recall de fuentes | Wilcoxon | RAG vs RAG-CAG | 45 | 0,0 | 1,35·10⁻³ | 1,35·10⁻³ | **Sí (a favor de RAG-CAG)** | d = 0,566 |
| Respuesta útil | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 46,412 | < 10⁻⁸ | — | **Sí** | W = 0,516 |
| Respuesta útil | Wilcoxon | RAG vs RAG-CAG | 45 | 16,0 | 0,107 | 0,107 | No | d = 0,228 |
| Latencia total | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 73,244 | < 10⁻⁸ | — | **Sí** | W = 0,814 |
| Latencia total | Wilcoxon | RAG vs RAG-CAG | 45 | 192,0 | 1,32·10⁻⁴ | 1,32·10⁻⁴ | **Sí** | d = 0,544 |
| Latencia de recuperación | Wilcoxon | RAG vs RAG-CAG | 45 | 167,0 | 3,21·10⁻⁵ | 3,21·10⁻⁵ | **Sí (menor en RAG-CAG)** | d = 0,511 |
| Latencia de generación | Wilcoxon | RAG vs RAG-CAG | 45 | 410,0 | 0,230 | 0,230 | No | d = 0,040 |
| Tokens totales | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 90,000 | < 10⁻⁸ | — | **Sí** | W = 1,000 |
| Tokens totales | Wilcoxon | RAG vs RAG-CAG | 45 | 0,0 | 10⁻⁸ | 10⁻⁸ | **Sí** | d = 8,045 |
| Costo | Wilcoxon | RAG vs RAG-CAG | 45 | 0,0 | < 10⁻⁸ | < 10⁻⁸ | **Sí** | d = 3,359 |
| Respuestas sin respaldo | Friedman | LLM/RAG/RAG-CAG | 45 | χ² = 5,200 | 0,0743 | — | **No** | W = 0,058 |

La tabla completa, con las 62 filas y las pruebas no significativas, está en
`04_statistics/statistical_tests.csv`.

## 13. Análisis de errores

Doce categorías; seis decididas de forma determinista sobre los registros crudos
y seis por un juez automático (`gpt-4o-mini`) con acceso a pregunta, referencia,
contexto y respuesta. Porcentaje sobre las 135 ejecuciones de cada configuración.

| Categoría | Método | LLM | RAG | RAG-CAG |
|---|---|---|---|---|
| **Total con algún fallo** | agregado | **0,00 %** | 47,41 % | **37,04 %** |
| Abstención incorrecta | determinista | 0,00 % | 30,37 % | 29,63 % |
| Contexto insuficiente | juez | 0,00 % | 21,48 % | **11,85 %** |
| Recomendación sin evidencia | juez | 0,00 % | 12,59 % | **5,93 %** |
| Alucinación | juez | 0,00 % | 5,93 % | **1,48 %** |
| Recuperación incorrecta | determinista | 0,00 % | 4,44 % | **0,00 %** |
| Información desactualizada | juez | 0,00 % | **0,00 %** | 2,96 % |
| Fuente no confiable | juez | 0,00 % | 0,74 % | 0,00 % |
| Mezcla de entidades | juez | 0,00 % | 0,74 % | 0,00 % |
| Cita incorrecta | determinista | 0,00 % | 0,00 % | 0,00 % |
| Error del orquestador | determinista | 0,00 % | 0,00 % | 0,00 % |
| Error de tool | determinista | 0,00 % | 0,00 % | 0,00 % |
| Timeout | determinista | 0,00 % | 0,00 % | 0,00 % |

Cuatro lecturas:

- **Ninguna configuración inventó una cita.** Las 179 respuestas que citaron
  fragmentos citaron siempre números existentes (citas válidas = 1,000).
- **La abstención incorrecta es el fallo dominante** en ambas arquitecturas
  (≈30 %): el modelo dice no tener información suficiente **teniendo delante el
  documento que la contiene**. Es el problema más rentable de atacar.
- **RAG-CAG reduce a la cuarta parte la alucinación** (1,48 % frente a 5,93 %) y
  a la mitad la recomendación sin evidencia, y elimina la recuperación
  incorrecta.
- **RAG-CAG es peor en un aspecto:** información desactualizada (2,96 % frente a
  0,00 %). Es coherente con su diseño: al no recuperar en 51 de 135 consultas,
  responde con el bloque estable en casos donde un dato dinámico más reciente
  habría corregido la respuesta.

**Ejemplo cualitativo (consulta M04).** Se pregunta si AGROSELVATICA S.A.S.
—36.935 empleados, actividad «cultivo de bananos y plátanos»— es prospecto
válido. **RAG respondió que sí**, con banda A: recuperó el documento de
descalificadores pero no el del ICP, de modo que no tuvo delante la lista de
industrias objetivo. **RAG-CAG respondió que no**, señalando correctamente que
su actividad no pertenece a ninguna industria del ICP. Es el caso que ilustra el
mecanismo por el que precargar el conocimiento estable evita un error de
recuperación parcial.

## 14. Limitaciones

1. **Cobertura incompleta de las métricas RAGAS.** La cuota de la API de OpenAI
   se agotó durante la evaluación del juez, dejando **88 ejecuciones (43 de RAG y
   45 de RAG-CAG) sin métricas RAGAS**. Las medias de Faithfulness, Context
   Precision y Context Recall se calcularon con n = 89–102 en lugar de 135, y
   cada tabla declara su n. Las métricas deterministas (citas, recall de fuentes,
   abstención, errores, latencia, tokens, costo) están completas con n = 135.
   El fallo está registrado, no imputado. Ver §17 para completarlas.
2. **Conjunto de 45 consultas, un dominio, un país.** No permite generalizar.
3. **Corpus dinámico pequeño:** 15 cuentas con investigación completa y 6 con
   evidencia web trazable. La mitad dinámica de la arquitectura se evalúa sobre
   una base estrecha.
4. **Referencia de priorización basada en reglas**, no en etiquetado humano
   independiente: mide consistencia con la regla documentada, no acierto
   comercial.
5. **Defecto del instrumento de priorización:** el 69,7 % de las ejecuciones no
   emitió banda porque el prompt permitía «NA» y la mayoría de consultas mixtas
   no están formuladas como preguntas de priorización. Debe rediseñarse.
6. **Juez automático del mismo modelo que genera** (`gpt-4o-mini`), tanto en
   RAGAS como en seis de las doce categorías de error. Riesgo de sesgo de
   evaluación que solo la valoración humana puede acotar.
7. **Los resúmenes de investigación** de las 15 cuentas fueron generados en su
   momento por el propio sistema leyendo webs reales; son datos reales del
   sistema, pero no fuentes primarias verificadas de forma independiente.
8. **Sin reordenador (reranker).** El prototipo no lo implementa, de modo que
   las cifras de Context Precision reflejan recuperación por similitud pura.
9. **Una sola semilla y temperatura 0.** Las 3 repeticiones controlan la
   variabilidad residual del proveedor, no la sensibilidad a hiperparámetros.

## 15. Resultados que pueden incorporarse al artículo

Todos los valores de las secciones 6 a 13, con su n. En particular:

- Tabla 1 (§9), Tabla 2 (§9), Tabla 3 (§10), Tabla 4 (§11), Tabla 5 (§13) y
  Tabla 6 (§12), disponibles en `06_article_tables/` en CSV y Markdown.
- Las 10 figuras de `05_figures/` a 300 dpi.
- La caracterización del enrutador (§8), que es evidencia directa de que la
  separación estable/dinámico funciona como mecanismo.
- El ejemplo cualitativo M04 (§13), útil para la discusión.

**No pueden incorporarse todavía:** los resultados de la validación con
especialistas (§ 2.5.4 del manuscrito), porque requieren personas reales. La
plantilla está lista y vacía en `07_validation/`.

## 16. Archivos generados

```
01_queries/       queries.csv · queries.json · corpus_manifest.csv/.json · corpus_docs/ (59 .txt)
02_raw_results/   experiments_raw.csv (405 filas) · experiments_raw.jsonl (contexto íntegro)
03_metrics/       rag_metrics.csv · rag_metrics_journal.jsonl · metrics_summary.csv
                  performance_metrics.csv · prioritization_metrics.csv · prioritization_scores.csv
                  prioritization_confusion.csv · error_analysis.csv · error_analysis_detail.csv
04_statistics/    descriptive_statistics.csv · statistical_tests.csv (62 pruebas)
05_figures/       fig1..fig8 (10 PNG a 300 dpi)
06_article_tables/ tabla1..tabla6 (.csv) · tablas_articulo.md
07_validation/    specialist_validation_template.xlsx/.csv (VACÍAS a propósito)
harness/          19 módulos de Python
README.md · requirements.txt · report_results.md
```

## 17. Comandos exactos para reproducir

Requisitos: stack del proyecto levantado y `OPENAI_API_KEY` con saldo en el
`.env` de la raíz.

```bash
docker compose up -d
```

```bash
cd research_evaluation && ./.venv/Scripts/python.exe -m harness.run_all
```

Para **completar las 88 ejecuciones cuyas métricas RAGAS quedaron pendientes**
por el agotamiento de la cuota (recalcula solo esas, no las 317 ya resueltas):

```bash
cd research_evaluation && ./.venv/Scripts/python.exe -m harness.metrics_rag --reintentar-fallidas
```

Y después, para rehacer estadística, figuras y tablas con la cobertura completa:

```bash
cd research_evaluation && ./.venv/Scripts/python.exe -m harness.run_all --desde-metricas
```

Cuando los especialistas completen la rúbrica:

```bash
cd research_evaluation && ./.venv/Scripts/python.exe -m harness.specialist_validation --calcular
```

---

# RESULTADOS LISTOS PARA EL ARTÍCULO

Sobre 405 ejecuciones (45 consultas × 3 configuraciones × 3 repeticiones)
realizadas el 11 de agosto de 2026 con `gpt-4o-mini-2024-07-18` a temperatura 0,
embeddings `text-embedding-3-small` de 384 dimensiones y recuperación sobre
PostgreSQL con pgvector:

El modelo sin recuperación se abstuvo en las 135 ejecuciones (100 %) y obtuvo
una Answer Relevancy de 0,000, frente a 0,508 ± 0,410 (n = 102) de RAG y
0,532 ± 0,368 (n = 90) de RAG-CAG. La prueba de Friedman sobre las 45 consultas
pareadas detectó diferencias entre las tres configuraciones (χ² = 40,06;
p < 10⁻⁸; W de Kendall = 0,445); las comparaciones post-hoc de Wilcoxon con
corrección de Holm-Bonferroni confirmaron la diferencia frente a la línea base
(LLM vs RAG: p = 1,66·10⁻⁵, d = 1,13; LLM vs RAG-CAG: p = 2,39·10⁻⁶, d = 1,44)
pero **no entre RAG y RAG-CAG** (p = 0,765; d = 0,18).

En calidad del contexto, RAG obtuvo una Context Precision de 0,782 ± 0,350
(n = 92) frente a 0,418 ± 0,266 (n = 90) de RAG-CAG, diferencia significativa
con tamaño de efecto grande (Wilcoxon, p = 2,36·10⁻⁶; d = 1,00). En sentido
inverso, RAG-CAG superó a RAG en Context Recall (0,860 ± 0,278 frente a
0,755 ± 0,353; p = 0,0247; d = 0,36) y en recall de fuentes esperadas
(0,933 ± 0,159 frente a 0,793 ± 0,297; p = 1,35·10⁻³; d = 0,57). En Faithfulness
no se detectó diferencia (0,851 ± 0,240 frente a 0,819 ± 0,296; p = 0,511).

Ninguna de las dos arquitecturas produjo citas inexistentes: las 179 respuestas
que citaron fragmentos alcanzaron una proporción de citas válidas de 1,000.

La proporción de ejecuciones con al menos un fallo fue de 47,41 % en RAG y
37,04 % en RAG-CAG. RAG-CAG registró menos alucinaciones (1,48 % frente a
5,93 %), menos recomendaciones sin evidencia (5,93 % frente a 12,59 %) y ninguna
recuperación incorrecta (0,00 % frente a 4,44 %), pero más casos de información
desactualizada (2,96 % frente a 0,00 %).

El enrutador de RAG-CAG evitó la recuperación en 42 de las 45 consultas de
conocimiento estable (93,3 %) y la ejecutó en las 45 de conocimiento dinámico
(100 %). En conjunto, RAG-CAG realizó 84 recuperaciones frente a las 135 de RAG,
con una latencia media de recuperación de 256,63 ms frente a 443,65 ms
(p = 3,21·10⁻⁵; d = 0,51).

El costo de esa reducción es un mayor consumo de contexto: 3.910,18 tokens por
consulta en RAG-CAG frente a 1.085,70 en RAG (p = 10⁻⁸; d = 8,04) y un costo
medio de 0,000383 USD frente a 0,000194 USD (p < 10⁻⁸; d = 3,36). El 88,16 % de
los tokens de entrada de RAG-CAG se sirvió desde la caché de prefijo del
proveedor. La latencia total media fue de 1.166,43 ms (LLM), 2.097,10 ms (RAG) y
2.464,81 ms (RAG-CAG), con diferencia significativa entre RAG y RAG-CAG
(p = 1,32·10⁻⁴; d = 0,54) atribuible a la recuperación y a la llamada adicional
del enrutador, no a la generación (p = 0,230).

En priorización comercial, ninguna configuración alcanzó un desempeño
interpretable: el 69,7 % de las ejecuciones no emitió banda y las métricas se
calcularon sobre n = 10 (accuracy 0,200 en RAG y 0,000 en RAG-CAG).

# DATOS PARA LA DISCUSIÓN

**Qué favorece a RAG-CAG.** Recupera un 37,8 % menos de veces sin perder
capacidad de respuesta; su recall de fuentes esperadas es significativamente
mayor (0,933 frente a 0,793), lo que indica que el conocimiento necesario está
más a menudo disponible; comete menos alucinaciones y menos recomendaciones sin
evidencia; y su tasa de respuesta útil es mayor (0,630 frente a 0,526), aunque
esta última diferencia no alcanza significación (p = 0,107). El caso M04
muestra el mecanismo con claridad: la recuperación parcial de reglas de negocio
puede llevar a una conclusión comercial equivocada que la precarga evita.

**Qué no favorece a RAG-CAG.** Su Context Precision es la mitad, con efecto
grande y significativo. Conviene discutir si Context Precision es la métrica
adecuada para una arquitectura de precarga: penaliza por diseño el contexto no
utilizado, que es precisamente lo que CAG introduce a propósito. Además consume
3,6× más tokens, cuesta 1,97× más por consulta y es un 17,5 % más lenta. Y
presenta el único modo de fallo en el que es estrictamente peor: información
desactualizada, consecuencia directa de no recuperar cuando el enrutador lo
considera innecesario.

**Trade-offs a discutir.** (i) *Menos recuperaciones a cambio de más contexto*:
su conveniencia depende de la economía relativa entre una búsqueda vectorial y
un token de entrada cacheado; con corpus dinámicos grandes o almacenes remotos
de alta latencia el balance mejora para RAG-CAG, con conocimiento estable muy
extenso empeora. (ii) *Precisión frente a cobertura del contexto*: RAG-CAG
sacrifica precisión del contexto para ganar cobertura, y las métricas de
respuesta (Faithfulness, Answer Relevancy) no distinguen entre ambas
arquitecturas, lo que sugiere que el modelo tolera el contexto irrelevante mejor
de lo que Context Precision penaliza. (iii) *Riesgo de desactualización*: el
enrutador es el punto crítico; sus 3 falsos negativos en consultas estables y su
80 % de acierto en mixtas se traducen directamente en el 2,96 % de información
desactualizada.

**Qué contrastar con la literatura.** El resultado de que la recuperación mejora
drásticamente sobre la línea base sin recuperación, pero que la variante híbrida
no mejora la fidelidad de la respuesta, conviene contrastarse con los trabajos de
RAG en contextos empresariales y con los estudios que reportan ganancias de CAG
en escenarios de conocimiento acotado. También merece contraste la adecuación de
las métricas de RAGAS para arquitecturas de precarga, dado el comportamiento
observado de Context Precision, y la literatura sobre enrutamiento adaptativo de
recuperación, que es donde este experimento localiza el margen de mejora
principal.
