# Estudio de ablación RAG-CAG

Generado por `python -m harness.ablation_stats`. Unidad de análisis: la consulta (media de las repeticiones). C0_LLM es solo referencia descriptiva y no entra en las pruebas.

## Completitud

| configuracion   |   ejecuciones |   consultas |   errores_ejecucion |   fallos_juez |   n_faithfulness |   n_answer_relevancy |   n_context_precision |   n_context_recall |   n_recall_fuentes_dinamicas |   n_citas_validas |   n_abstencion |
|:----------------|--------------:|------------:|--------------------:|--------------:|-----------------:|---------------------:|----------------------:|-------------------:|-----------------------------:|------------------:|---------------:|
| C0_LLM          |           135 |          45 |                   0 |             0 |                0 |                  135 |                     0 |                  0 |                           90 |                 0 |            135 |
| C1_RAG          |           135 |          45 |                   0 |             0 |              135 |                  135 |                   135 |                135 |                           90 |                93 |            135 |
| C2_RAG_COND     |           135 |          45 |                   0 |             0 |              135 |                  135 |                   135 |                135 |                           90 |               102 |            135 |
| C3_CAG          |           135 |          45 |                   0 |             0 |              135 |                  135 |                   135 |                135 |                           90 |                39 |            135 |
| C4_CAG_RAGDYN   |           135 |          45 |                   0 |             0 |              135 |                  135 |                   135 |                135 |                           90 |                99 |            135 |
| C5_RAG_CAG      |           135 |          45 |                   0 |             0 |              135 |                  135 |                   135 |                135 |                           90 |                95 |            135 |

## Medias por condición (calidad)

| metrica                  | C0_LLM   |   C1_RAG |   C2_RAG_COND |   C3_CAG |   C4_CAG_RAGDYN |   C5_RAG_CAG |
|:-------------------------|:---------|---------:|--------------:|---------:|----------------:|-------------:|
| abstencion               | 1.000    |    0.348 |         0.267 |    0.667 |           0.215 |        0.237 |
| answer_relevancy         | 0.000    |    0.47  |         0.562 |    0.258 |           0.588 |        0.579 |
| citas_validas            | —        |    1     |         1     |    1     |           1     |        1     |
| context_precision        | —        |    0.809 |         0.666 |    0.427 |           0.429 |        0.424 |
| context_recall           | —        |    0.746 |         0.803 |    0.756 |           0.889 |        0.891 |
| faithfulness             | —        |    0.81  |         0.82  |    0.836 |           0.863 |        0.867 |
| recall_fuentes_dinamicas | 0.000    |    0.85  |         0.85  |    0     |           0.95  |        0.85  |

## Medias por condición (eficiencia)

| metrica                  |     C0_LLM |      C1_RAG |   C2_RAG_COND |       C3_CAG |   C4_CAG_RAGDYN |   C5_RAG_CAG |
|:-------------------------|-----------:|------------:|--------------:|-------------:|----------------:|-------------:|
| contexto_chars           |  117.3     | 2964.4      |   4686        | 12148.3      |    14954.3      | 13975.6      |
| costo_usd                |    7.3e-05 |    0.000207 |      0.000307 |     0.000306 |        0.000437 |     0.000381 |
| latencia_recuperacion_ms |    0       |  372.8      |    648.8      |     0        |      374.9      |   288.2      |
| latencia_total_ms        | 1721.3     | 2607.4      |   3862.3      |  2013.3      |     2880.7      |  3688.9      |
| router_latency_ms        |    0       |    0        |    720.9      |     0        |        0        |   712.8      |
| total_tokens             |  297.5     | 1084.6      |   1687.9      |  3352        |     4114.4      |  4015.3      |

## Friedman (C1..C5, n idéntico por métrica)

| metrica                  |   n_consultas |   k | chi2     | p      | kendall_w   | nota                           |
|:-------------------------|--------------:|----:|:---------|:-------|:------------|:-------------------------------|
| faithfulness             |            45 |   5 | 2.1278   | 0.7123 | 0.0118      | —                              |
| answer_relevancy         |            45 |   5 | 25.0776  | 0.0000 | 0.1393      | —                              |
| context_precision        |            45 |   5 | 91.0306  | 0.0000 | 0.5057      | —                              |
| context_recall           |            45 |   5 | 23.3556  | 0.0001 | 0.1298      | —                              |
| recall_fuentes_dinamicas |            30 |   5 | 93.4194  | 0.0000 | 0.7785      | —                              |
| citas_validas            |            11 |   5 | —        | —      | —           | sin variación o n insuficiente |
| abstencion               |            45 |   5 | 54.5072  | 0.0000 | 0.3028      | —                              |
| latencia_total_ms        |            45 |   5 | 143.4133 | 0.0000 | 0.7967      | —                              |
| router_latency_ms        |            45 |   5 | 168.8000 | 0.0000 | 0.9378      | —                              |
| latencia_recuperacion_ms |            45 |   5 | 105.7984 | 0.0000 | 0.5878      | —                              |
| total_tokens             |            45 |   5 | 171.5378 | 0.0000 | 0.9530      | —                              |
| contexto_chars           |            45 |   5 | 168.3415 | 0.0000 | 0.9352      | —                              |
| costo_usd                |            45 |   5 | 164.7742 | 0.0000 | 0.9154      | —                              |

## Contrastes planificados (Wilcoxon pareado, Holm por métrica)

| metrica                  | contraste                  | aisla                                        |   n_consultas |   dif_media |    ic95_lo |    ic95_hi |     d_z |    r_rb |      p |   p_holm | significativo   |
|:-------------------------|:---------------------------|:---------------------------------------------|--------------:|------------:|-----------:|-----------:|--------:|--------:|-------:|---------:|:----------------|
| faithfulness             | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |      0.0467 |    -0.0034 |     0.1004 |  0.2599 |  0.31   | 0.184  |   0.9198 | False           |
| faithfulness             | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |      0.0042 |    -0.0425 |     0.0525 |  0.0252 | -0.1169 | 0.6389 |   1      | False           |
| faithfulness             | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |      0.0309 |    -0.0574 |     0.1217 |  0.1007 |  0.1937 | 0.3878 |   1      | False           |
| faithfulness             | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |      0.0099 |    -0.0534 |     0.0762 |  0.0439 |  0.0106 | 0.9617 |   1      | False           |
| faithfulness             | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |      0.0567 |    -0.0187 |     0.1322 |  0.2155 |  0.2685 | 0.2146 |   0.9198 | False           |
| answer_relevancy         | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |      0.0168 |    -0.0252 |     0.0713 |  0.1005 | -0.2571 | 0.1909 |   0.7637 | False           |
| answer_relevancy         | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |     -0.0088 |    -0.0316 |     0.0075 | -0.1285 | -0.1866 | 0.3427 |   0.9064 | False           |
| answer_relevancy         | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |      0.3208 |     0.213  |     0.4322 |  0.8395 |  0.8454 | 0      |   0.0001 | True            |
| answer_relevancy         | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |      0.0928 |     0.0056 |     0.1869 |  0.2951 |  0.1337 | 0.5028 |   0.9064 | False           |
| answer_relevancy         | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |      0.1096 |     0.0198 |     0.2064 |  0.3359 |  0.2    | 0.3021 |   0.9064 | False           |
| context_precision        | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |     -0.2414 |    -0.3258 |    -0.154  | -0.8124 | -0.7896 | 0      |   0      | True            |
| context_precision        | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |     -0.0049 |    -0.0204 |     0.0106 | -0.0925 | -0.1551 | 0.437  |   0.874  | False           |
| context_precision        | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |     -0.0031 |    -0.0212 |     0.0152 | -0.049  | -0.0904 | 0.6271 |   0.874  | False           |
| context_precision        | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |     -0.1429 |    -0.2348 |    -0.0588 | -0.4767 | -0.4359 | 0.0192 |   0.0575 | False           |
| context_precision        | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |     -0.3843 |    -0.4786 |    -0.2854 | -1.1529 | -0.9003 | 0      |   0      | True            |
| context_recall           | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |      0.0875 |     0.0268 |     0.1616 |  0.3713 |  0.7905 | 0.0092 |   0.0275 | True            |
| context_recall           | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |      0.0017 |    -0.0163 |     0.0193 |  0.0283 |  0.0357 | 0.9325 |   0.9325 | False           |
| context_recall           | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |      0.1343 |     0.0499 |     0.233  |  0.4247 |  0.8    | 0.0063 |   0.0252 | True            |
| context_recall           | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |      0.0573 |     0.0095 |     0.1138 |  0.3114 |  0.7455 | 0.0365 |   0.0731 | False           |
| context_recall           | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |      0.1448 |     0.0664 |     0.2333 |  0.5044 |  0.9085 | 0.001  |   0.005  | True            |
| recall_fuentes_dinamicas | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            30 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| recall_fuentes_dinamicas | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            30 |     -0.1    |    -0.2333 |     0      | -0.3277 | -1      | 0.0833 |   0.3331 | False           |
| recall_fuentes_dinamicas | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            30 |      0.85   |     0.7167 |     0.9667 |  2.4209 |  1      | 0      |   0      | True            |
| recall_fuentes_dinamicas | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            30 |      0      |    -0.1333 |     0.1333 |  0      |  0      | 1      |   1      | False           |
| recall_fuentes_dinamicas | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            30 |      0      |    -0.1333 |     0.1333 |  0      |  0      | 1      |   1      | False           |
| citas_validas            | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            11 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| citas_validas            | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            11 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| citas_validas            | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            11 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| citas_validas            | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            11 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| citas_validas            | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            11 |      0      |     0      |     0      |  0      |  0      | 1      |   1      | False           |
| abstencion               | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |     -0.0296 |    -0.0815 |     0      | -0.1899 | -1      | 0.1797 |   0.5391 | False           |
| abstencion               | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |      0.0222 |     0      |     0.0667 |  0.1491 |  1      | 0.3173 |   0.5391 | False           |
| abstencion               | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |     -0.4296 |    -0.5778 |    -0.2889 | -0.867  | -1      | 0      |   0.0001 | True            |
| abstencion               | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |     -0.0815 |    -0.2    |     0.037  | -0.2022 | -0.4444 | 0.2278 |   0.5391 | False           |
| abstencion               | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |     -0.1111 |    -0.237  |     0.0074 | -0.2606 | -0.5273 | 0.1174 |   0.4695 | False           |
| latencia_total_ms        | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |   -173.351  |  -336.557  |   -13.6246 | -0.3098 | -0.3836 | 0.0244 |   0.0244 | True            |
| latencia_total_ms        | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |    808.289  |   661.123  |   958.03   |  1.5794 |  0.9807 | 0      |   0      | True            |
| latencia_total_ms        | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |   1675.62   |  1348.08   |  2043.64   |  1.387  |  1      | 0      |   0      | True            |
| latencia_total_ms        | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |   1254.9    |   953.107  |  1605.29   |  1.1289 |  0.9923 | 0      |   0      | True            |
| latencia_total_ms        | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |   1081.55   |   809.945  |  1400.23   |  1.0578 |  0.9903 | 0      |   0      | True            |
| router_latency_ms        | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |     -8.1272 |   -70.5285 |    42.4746 | -0.042  |  0.1053 | 0.5457 |   0.5457 | False           |
| router_latency_ms        | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |    712.753  |   680.545  |   747.639  |  6.1766 |  1      | 0      |   0      | True            |
| router_latency_ms        | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |    712.753  |   681.038  |   747.361  |  6.1766 |  1      | 0      |   0      | True            |
| router_latency_ms        | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |    720.881  |   669.424  |   782.932  |  3.6092 |  1      | 0      |   0      | True            |
| router_latency_ms        | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |    712.753  |   681.315  |   747.429  |  6.1766 |  1      | 0      |   0      | True            |
| latencia_recuperacion_ms | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |   -360.588  |  -410.425  |  -313.466  | -2.1217 | -0.9923 | 0      |   0      | True            |
| latencia_recuperacion_ms | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |    -86.6768 |  -160.022  |   -11.4571 | -0.3385 | -0.2754 | 0.1095 |   0.219  | False           |
| latencia_recuperacion_ms | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |    288.249  |   214.28   |   363.985  |  1.1247 |  1      | 0      |   0      | True            |
| latencia_recuperacion_ms | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |    275.994  |   184.784  |   363.468  |  0.8974 |  0.7894 | 0      |   0      | True            |
| latencia_recuperacion_ms | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |    -84.5939 |  -172.024  |     0.7313 | -0.2817 | -0.2367 | 0.1701 |   0.219  | False           |
| total_tokens             | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |   2327.36   |  2295.64   |  2360.17   | 20.5081 |  1      | 0      |   0      | True            |
| total_tokens             | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |    -99.1704 |  -193.319  |   -10.2367 | -0.3081 | -0.2155 | 0.2082 |   0.2082 | False           |
| total_tokens             | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |    663.282  |   535.984  |   786.48   |  1.5406 |  1      | 0      |   0      | True            |
| total_tokens             | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |    603.311  |   490.088  |   711.597  |  1.5724 |  1      | 0      |   0      | True            |
| total_tokens             | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |   2930.67   |  2822.7    |  3033.93   |  7.9367 |  1      | 0      |   0      | True            |
| contexto_chars           | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |   9289.56   |  9199.07   |  9390.14   | 27.9515 |  1      | 0      |   0      | True            |
| contexto_chars           | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |   -978.785  | -1362.62   |  -613.944  | -0.7492 | -1      | 0.0003 |   0.0003 | True            |
| contexto_chars           | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |   1827.27   |  1403.61   |  2237.76   |  1.2519 |  1      | 0      |   0      | True            |
| contexto_chars           | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |   1721.64   |  1310.01   |  2126.55   |  1.212  |  0.8454 | 0      |   0      | True            |
| contexto_chars           | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |  11011.2    | 10593.4    | 11402.8    |  7.9171 |  1      | 0      |   0      | True            |
| costo_usd                | C5_RAG_CAG − C2_RAG_COND   | precarga CAG (frente a recuperar lo estable) |            45 |      0.0001 |     0.0001 |     0.0001 |  1.8503 |  0.9884 | 0      |   0      | True            |
| costo_usd                | C5_RAG_CAG − C4_CAG_RAGDYN | enrutador                                    |            45 |     -0.0001 |    -0.0001 |    -0      | -2.0853 | -1      | 0      |   0      | True            |
| costo_usd                | C5_RAG_CAG − C3_CAG        | recuperación dinámica                        |            45 |      0.0001 |     0.0001 |     0.0001 |  1.21   |  0.9614 | 0      |   0      | True            |
| costo_usd                | C2_RAG_COND − C1_RAG       | enrutador + filtros por metadata, sin CAG    |            45 |      0.0001 |     0.0001 |     0.0001 |  1.3119 |  0.9778 | 0      |   0      | True            |
| costo_usd                | C5_RAG_CAG − C1_RAG        | efecto total del mecanismo híbrido           |            45 |      0.0002 |     0.0002 |     0.0002 |  3.7562 |  1      | 0      |   0      | True            |

## Coincidencia del enrutador entre C2 y C5

|   pares |   coinciden |   proporcion |
|--------:|------------:|-------------:|
|     135 |         135 |            1 |

Si la coincidencia no es 1,0, parte de la diferencia C2–C5 se debe a decisiones de enrutado distintas y no solo a la precarga.