# Tablas para el manuscrito

Todos los valores incluyen el número de observaciones (n) con el que se calcularon. "no definida" indica que la métrica no aplica a esa configuración, no un valor cero.


## Tabla 1. Desempeño de LLM, RAG y RAG-CAG

| Métrica                     | LLM                     | RAG                     | RAG-CAG                 |
|:----------------------------|:------------------------|:------------------------|:------------------------|
| Faithfulness (RAGAS)        | no definida             | 0.8508 ± 0.2397 (n=99)  | 0.8194 ± 0.2962 (n=89)  |
| Answer Relevancy (RAGAS)    | 0.0000 ± 0.0000 (n=135) | 0.5084 ± 0.4105 (n=102) | 0.5317 ± 0.3681 (n=90)  |
| Cobertura de citas          | no definida             | 0.6593 ± 0.4757 (n=135) | 0.6667 ± 0.4732 (n=135) |
| Citas válidas (proporción)  | no definida             | 1.0000 ± 0.0000 (n=89)  | 1.0000 ± 0.0000 (n=90)  |
| Recall de fuentes esperadas | 0.0000 ± 0.0000 (n=135) | 0.7926 ± 0.2975 (n=135) | 0.9333 ± 0.1593 (n=135) |


## Tabla 2. Métricas de recuperación

| Métrica de recuperación        | LLM                     | RAG                     | RAG-CAG                  |
|:-------------------------------|:------------------------|:------------------------|:-------------------------|
| Context Precision (RAGAS)      | no definida             | 0.7823 ± 0.3499 (n=92)  | 0.4183 ± 0.2659 (n=90)   |
| Context Recall (RAGAS)         | no definida             | 0.7548 ± 0.3533 (n=92)  | 0.8598 ± 0.2777 (n=90)   |
| Recall de fuentes esperadas    | 0.0000 ± 0.0000 (n=135) | 0.7926 ± 0.2975 (n=135) | 0.9333 ± 0.1593 (n=135)  |
| Fragmentos de contexto (media) | 0.0000 ± 0.0000 (n=135) | 4.0000 ± 0.0000 (n=135) | 14.0000 ± 1.8688 (n=135) |


## Tabla 3. Latencia, tokens y costo

| Indicador                         | LLM       | RAG       | RAG-CAG   |
|:----------------------------------|:----------|:----------|:----------|
| Latencia media (ms)               | 1,166     | 2,097     | 2,465     |
| Latencia mediana (ms)             | 1,078     | 1,908     | 2,131     |
| Desviación estándar (ms)          | 324       | 898       | 915       |
| Rango intercuartílico (ms)        | 246       | 775       | 1,159     |
| P95 de latencia (ms)              | 1,696     | 3,358     | 4,010     |
| Latencia de recuperación (ms)     | 0         | 444       | 257       |
| Latencia de generación (ms)       | 1,166     | 1,653     | 1,676     |
| Recuperaciones ejecutadas (%)     | 0.0%      | 100.0%    | 62.2%     |
| Tokens promedio por consulta      | 295       | 1,086     | 3,910     |
| Tokens de entrada (media)         | 234       | 986       | 3,803     |
| Tokens de salida (media)          | 61        | 100       | 107       |
| Entrada servida desde caché (%)   | 0.0%      | 18.0%     | 88.2%     |
| Tokens totales del experimento    | 39,821    | 146,570   | 527,874   |
| Costo promedio por consulta (USD) | $0.000072 | $0.000194 | $0.000383 |
| Costo total experimental (USD)    | $0.0097   | $0.0263   | $0.0517   |
| n (ejecuciones)                   | 135       | 135       | 135       |


## Tabla 4. Desempeño de priorización

| Indicador de priorización       | LLM         | RAG    | RAG-CAG   |
|:--------------------------------|:------------|:-------|:----------|
| Ejecuciones con referencia      | 33          | 33     | 33        |
| Ejecuciones que emitieron banda | 0           | 10     | 10        |
| Sin banda emitida (%)           | 100.0%      | 69.7%  | 69.7%     |
| Accuracy                        | no definida | 0.2000 | 0.0000    |
| Macro F1                        | no definida | 0.4000 | 0.0000    |
| Spearman ρ                      | no definida | 0.4372 | 1.0000    |
| Spearman p                      | no definida | 0.2064 | 0.0000    |
| Error ordinal medio (bandas)    | no definida | 1.4000 | 1.0000    |


## Tabla 5. Análisis de errores

| Categoría de error          | Método       | LLM      | RAG        | RAG-CAG    |
|:----------------------------|:-------------|:---------|:-----------|:-----------|
| abstencion incorrecta       | determinista | 0 (0.0%) | 41 (30.4%) | 40 (29.6%) |
| contexto insuficiente       | juez LLM     | 0 (0.0%) | 29 (21.5%) | 16 (11.8%) |
| recomendacion sin evidencia | juez LLM     | 0 (0.0%) | 17 (12.6%) | 8 (5.9%)   |
| alucinacion                 | juez LLM     | 0 (0.0%) | 8 (5.9%)   | 2 (1.5%)   |
| recuperacion incorrecta     | determinista | 0 (0.0%) | 6 (4.4%)   | 0 (0.0%)   |
| informacion desactualizada  | juez LLM     | 0 (0.0%) | 0 (0.0%)   | 4 (3.0%)   |
| fuente no confiable         | juez LLM     | 0 (0.0%) | 1 (0.7%)   | 0 (0.0%)   |
| mezcla entidades            | juez LLM     | 0 (0.0%) | 1 (0.7%)   | 0 (0.0%)   |
| cita incorrecta             | determinista | 0 (0.0%) | 0 (0.0%)   | 0 (0.0%)   |
| error orquestador           | determinista | 0 (0.0%) | 0 (0.0%)   | 0 (0.0%)   |
| error tool                  | determinista | 0 (0.0%) | 0 (0.0%)   | 0 (0.0%)   |
| timeout                     | determinista | 0 (0.0%) | 0 (0.0%)   | 0 (0.0%)   |
| TOTAL con algun fallo       | agregado     | 0 (0.0%) | 64 (47.4%) | 50 (37.0%) |
| n (ejecuciones)             |              | 135      | 135        | 135        |


## Tabla 6. Pruebas estadísticas

| Métrica                               | Prueba                           | Comparación           |   n (pares) |   Estadístico |          p |   p ajustada (Holm) | Significativo (α=0,05)   |   Tamaño del efecto | Tipo                 |
|:--------------------------------------|:---------------------------------|:----------------------|------------:|--------------:|-----------:|--------------------:|:-------------------------|--------------------:|:---------------------|
| Faithfulness                          | Wilcoxon signed-rank (par único) | RAG vs RAG-CAG        |          45 |      127      | 0.511024   |        nan          | False                    |            0.088935 | d de Cohen (pareada) |
| Answer Relevancy                      | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       40.0635 | 0          |        nan          | True                     |            0.44515  | Kendall W            |
| Answer Relevancy                      | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 8.3e-06    |          1.66e-05   | True                     |            1.13377  | d de Cohen (pareada) |
| Answer Relevancy                      | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 8e-07      |          2.39e-06   | True                     |            1.43997  | d de Cohen (pareada) |
| Answer Relevancy                      | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |      280      | 0.764796   |          0.764796   | False                    |            0.181285 | d de Cohen (pareada) |
| Context Precision                     | Wilcoxon signed-rank (par único) | RAG vs RAG-CAG        |          45 |       74      | 2.36e-06   |        nan          | True                     |            1.00233  | d de Cohen (pareada) |
| Context Recall                        | Wilcoxon signed-rank (par único) | RAG vs RAG-CAG        |          45 |       34      | 0.0246501  |        nan          | True                     |            0.362773 | d de Cohen (pareada) |
| Cobertura de citas                    | Wilcoxon signed-rank (par único) | RAG vs RAG-CAG        |          45 |       51.5    | 0.947724   |        nan          | False                    |            0.014968 | d de Cohen (pareada) |
| Citas válidas                         | Wilcoxon signed-rank (par único) | RAG vs RAG-CAG        |          25 |      nan      | 1          |        nan          | False                    |          nan        | d de Cohen (pareada) |
| Recall de fuentes esperadas           | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       82.2466 | 0          |        nan          | True                     |            0.913851 | Kendall W            |
| Recall de fuentes esperadas           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          1e-08      | True                     |            2.64428  | d de Cohen (pareada) |
| Recall de fuentes esperadas           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |            5.81546  | d de Cohen (pareada) |
| Recall de fuentes esperadas           | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 0.00134904 |          0.00134904 | True                     |            0.566085 | d de Cohen (pareada) |
| Respuesta útil (responde y sin fallo) | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       46.4124 | 0          |        nan          | True                     |            0.515693 | Kendall W            |
| Respuesta útil (responde y sin fallo) | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 1.5e-06    |          3e-06      | True                     |            1.05197  | d de Cohen (pareada) |
| Respuesta útil (responde y sin fallo) | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 1.4e-07    |          4.3e-07    | True                     |            1.33229  | d de Cohen (pareada) |
| Respuesta útil (responde y sin fallo) | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |       16      | 0.10741    |          0.10741    | False                    |            0.228391 | d de Cohen (pareada) |
| Tasa de abstención                    | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       54.3551 | 0          |        nan          | True                     |            0.603946 | Kendall W            |
| Tasa de abstención                    | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 1e-07      |          2e-07      | True                     |            1.38349  | d de Cohen (pareada) |
| Tasa de abstención                    | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 2e-08      |          7e-08      | True                     |            1.54226  | d de Cohen (pareada) |
| Tasa de abstención                    | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |       21      | 0.491128   |          0.491128   | False                    |            0.125211 | d de Cohen (pareada) |
| Tasa de abstención correcta           | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       86.1778 | 0          |        nan          | True                     |            0.957531 | Kendall W            |
| Tasa de abstención correcta           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          0          | True                     |            4.585    | d de Cohen (pareada) |
| Tasa de abstención correcta           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |          nan        | d de Cohen (pareada) |
| Tasa de abstención correcta           | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 0.157299   |          0.157299   | False                    |            0.213256 | d de Cohen (pareada) |
| Respuestas sin respaldo (sin cita)    | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |        5.2    | 0.0742736  |        nan          | False                    |            0.057778 | Kendall W            |
| Fragmentos de contexto                | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       90      | 0          |        nan          | True                     |            1        | Kendall W            |
| Fragmentos de contexto                | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          0          | True                     |          nan        | d de Cohen (pareada) |
| Fragmentos de contexto                | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          1e-08      | True                     |            7.43519  | d de Cohen (pareada) |
| Fragmentos de contexto                | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 0          |          1e-08      | True                     |            5.31085  | d de Cohen (pareada) |
| Documentos recuperados                | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       71.0423 | 0          |        nan          | True                     |            0.789358 | Kendall W            |
| Documentos recuperados                | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          0          | True                     |          nan        | d de Cohen (pareada) |
| Documentos recuperados                | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 4.63e-06   |          4.63e-06   | True                     |            1.06217  | d de Cohen (pareada) |
| Documentos recuperados                | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 1.77e-06   |          3.54e-06   | True                     |            1.06217  | d de Cohen (pareada) |
| Latencia total (ms)                   | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       73.2444 | 0          |        nan          | True                     |            0.813827 | Kendall W            |
| Latencia total (ms)                   | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        1      | 0          |          0          | True                     |            1.3986   | d de Cohen (pareada) |
| Latencia total (ms)                   | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |            1.79247  | d de Cohen (pareada) |
| Latencia total (ms)                   | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |      192      | 0.00013221 |          0.00013221 | True                     |            0.544375 | d de Cohen (pareada) |
| Latencia de recuperación (ms)         | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       70.1718 | 0          |        nan          | True                     |            0.779686 | Kendall W            |
| Latencia de recuperación (ms)         | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          0          | True                     |            2.34216  | d de Cohen (pareada) |
| Latencia de recuperación (ms)         | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 3.79e-06   |          7.58e-06   | True                     |            0.809393 | d de Cohen (pareada) |
| Latencia de recuperación (ms)         | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |      167      | 3.207e-05  |          3.207e-05  | True                     |            0.510907 | d de Cohen (pareada) |
| Latencia de generación (ms)           | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       26.5333 | 1.73e-06   |        nan          | True                     |            0.294815 | Kendall W            |
| Latencia de generación (ms)           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |      103      | 3.5e-07    |          7.1e-07    | True                     |            0.755716 | d de Cohen (pareada) |
| Latencia de generación (ms)           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |       94      | 1.6e-07    |          4.9e-07    | True                     |            0.872822 | d de Cohen (pareada) |
| Latencia de generación (ms)           | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |      410      | 0.229563   |          0.229563   | False                    |            0.040449 | d de Cohen (pareada) |
| Tokens totales                        | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       90      | 0          |        nan          | True                     |            1        | Kendall W            |
| Tokens totales                        | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 0          |          0          | True                     |            6.98281  | d de Cohen (pareada) |
| Tokens totales                        | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |            9.07169  | d de Cohen (pareada) |
| Tokens totales                        | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 1e-08      |          1e-08      | True                     |            8.04452  | d de Cohen (pareada) |
| Tokens de entrada                     | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       90      | 0          |        nan          | True                     |            1        | Kendall W            |
| Tokens de entrada                     | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 1e-08      |          2e-08      | True                     |            6.71334  | d de Cohen (pareada) |
| Tokens de entrada                     | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 1e-08      |          2e-08      | True                     |            9.15779  | d de Cohen (pareada) |
| Tokens de entrada                     | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 1e-08      |          2e-08      | True                     |            8.26269  | d de Cohen (pareada) |
| Tokens de salida                      | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       25.1732 | 3.42e-06   |        nan          | True                     |            0.279702 | Kendall W            |
| Tokens de salida                      | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |       90.5    | 1.44e-06   |          3.96e-06   | True                     |            0.904159 | d de Cohen (pareada) |
| Tokens de salida                      | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |       89      | 1.32e-06   |          3.96e-06   | True                     |            0.880523 | d de Cohen (pareada) |
| Tokens de salida                      | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |      328.5    | 0.0519597  |          0.0519597  | False                    |            0.239609 | d de Cohen (pareada) |
| Costo (USD)                           | Friedman                         | LLM vs RAG vs RAG-CAG |          45 |       90      | 0          |        nan          | True                     |            1        | Kendall W            |
| Costo (USD)                           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG            |          45 |        0      | 1e-08      |          1e-08      | True                     |            4.07573  | d de Cohen (pareada) |
| Costo (USD)                           | Wilcoxon signed-rank (post-hoc)  | LLM vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |            5.81721  | d de Cohen (pareada) |
| Costo (USD)                           | Wilcoxon signed-rank (post-hoc)  | RAG vs RAG-CAG        |          45 |        0      | 0          |          0          | True                     |            3.35898  | d de Cohen (pareada) |
