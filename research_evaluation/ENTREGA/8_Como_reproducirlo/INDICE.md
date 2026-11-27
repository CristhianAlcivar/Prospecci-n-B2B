# Índice — dónde está cada cosa

Todo el trabajo de evaluación vive bajo `research_evaluation/`. Las carpetas
están numeradas en el orden en que se producen los datos: cada una consume la
anterior.

```
research_evaluation/
├── ENTREGA/             ← PAQUETE PARA COMPARTIR (copia autoguiada)
├── INDICE.md            ← este archivo
├── README.md            cómo reproducir el experimento, comando a comando
├── report_results.md    EL REPORTE COMPLETO (17 secciones)  ★ empieza por aquí
├── requirements.txt     versiones exactas de las librerías
│
├── 01_queries/          ENTRADA: qué se le preguntó al sistema
├── 02_raw_results/      CRUDO: las 405 ejecuciones, sin agregar
├── 03_metrics/          MÉTRICAS: calidad, errores, rendimiento, priorización
├── 04_statistics/       ESTADÍSTICA: descriptivos y pruebas de hipótesis
├── 05_figures/          FIGURAS: 10 PNG a 300 dpi
├── 06_article_tables/   TABLAS: las 6 del manuscrito, listas para pegar
├── 07_validation/       VALIDACIÓN CON ESPECIALISTAS (ver su propio LEEME)
└── harness/             el código que produce todo lo anterior
```

## Qué abrir según lo que necesites

| Si buscas… | Abre |
|---|---|
| El resultado de todo, explicado | `report_results.md` |
| Las tablas para el artículo | `06_article_tables/tablas_articulo.md` |
| Las figuras | `05_figures/` |
| Las 45 preguntas del experimento | `01_queries/queries.csv` |
| Qué respondió el sistema en cada corrida | `02_raw_results/experiments_raw.csv` |
| Si una diferencia es significativa | `04_statistics/statistical_tests.csv` |
| Enviar el instrumento a un especialista | `07_validation/A_para_enviar/` |
| Un juego de datos de ejemplo | `07_validation/D_demostracion/` |
| Cómo repetir el experimento | `README.md` |
| **Entregar el trabajo a alguien** | **`ENTREGA/EMPIEZA_AQUI.md`** |

---

## Detalle por carpeta

### 01_queries — la entrada
| Archivo | Qué es |
|---|---|
| `queries.csv` / `.json` | Las 45 consultas con su ficha: tipo, entidad, fuentes esperadas, respuesta mínima aceptable, prioridad de referencia |
| `corpus_manifest.csv` / `.json` | Los 59 documentos indexados: clase, tipo, fuente, fragmentos |
| `corpus_docs/` | El texto íntegro de los 59 documentos, uno por archivo |

### 02_raw_results — el dato crudo
| Archivo | Qué es |
|---|---|
| `experiments_raw.csv` | Una fila por ejecución (405). Tokens, latencias, citas, errores, coste |
| `experiments_raw.jsonl` | Lo mismo **más el contexto íntegro** enviado al modelo en cada corrida |

Nada aquí se agrega ni se filtra. Es la evidencia de origen.

### 03_metrics — las métricas
| Archivo | Qué es |
|---|---|
| `rag_metrics.csv` | Faithfulness, Answer Relevancy, Context Precision y Recall por ejecución |
| `rag_metrics_journal.jsonl` | Diario incremental del juez; permite reanudar sin repetir |
| `metrics_summary.csv` | Resumen legible de las métricas principales |
| `performance_metrics.csv` | Latencia, tokens, caché y coste por configuración |
| `error_analysis.csv` | Las 12 categorías de error, conteo y porcentaje |
| `error_analysis_detail.csv` | El veredicto por ejecución, con la justificación del juez |
| `prioritization_scores.csv` | S = 100·Σwᵢ·dᵢ para las 40 empresas del corpus |
| `prioritization_metrics.csv` | Accuracy, macro F1 y Spearman por configuración |
| `prioritization_confusion.csv` | Matriz de confusión de las bandas |

### 04_statistics — la inferencia
| Archivo | Qué es |
|---|---|
| `descriptive_statistics.csv` | Media, mediana, DE, IQR, P95 y **n** por métrica y configuración |
| `statistical_tests.csv` | 62 pruebas: Friedman, Wilcoxon, Holm, tamaño del efecto y **la decisión de por qué se aplicó cada una** |

### 05_figures — las figuras (300 dpi)
`fig1` calidad · `fig2` contexto · `fig3` latencia · `fig4` tokens y coste ·
`fig5` coste · `fig6` errores · `fig7` relevancia por tipo ·
`fig8` tasa de recuperación.

### 06_article_tables — las tablas del manuscrito
`tabla1` desempeño · `tabla2` recuperación · `tabla3` latencia/tokens/coste ·
`tabla4` priorización · `tabla5` errores · `tabla6` pruebas estadísticas.
Cada una en `.csv`, y todas juntas en `tablas_articulo.md`.
También está aquí `reranker_mejora_posterior.md`.

### 07_validation — la validación con especialistas
Tiene su propio `LEEME.md`. Cuatro carpetas según el ciclo de vida:
`A_para_enviar` → `B_recibidos` → `C_resultados_reales`, y `D_demostracion`
aparte para el juego de ejemplo.

### harness — el código
23 módulos. `config.py` centraliza todos los parámetros; `run_all.py` ejecuta
el pipeline completo en orden. El resto se documenta en `README.md`.

---

## Estado actual

| Etapa | Estado |
|---|---|
| Corpus indexado | ✅ 59 documentos, 147 fragmentos |
| 405 ejecuciones | ✅ sin errores, 0,0877 USD |
| Métricas RAGAS | ⚠️ 317 de 405 completas (se agotó la cuota de la API) |
| Estadística, figuras, tablas | ✅ |
| Reporte y manuscrito | ✅ |
| Validación con especialistas | ⬜ pendiente: 0 instrumentos reales recibidos |

---

## ENTREGA — el paquete para compartir

`ENTREGA/` es una **copia** autoguiada, con carpetas de nombre descriptivo y un
`LEEME.md` en cada una, pensada para quien no conoce el proyecto. Se regenera con:

```
python -m harness.build_entrega
```

Las carpetas numeradas de arriba son las de trabajo y no se tocan: los scripts
dependen de esas rutas.
