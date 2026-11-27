# Empieza aquí

Este paquete contiene la evaluación completa de una arquitectura de chatbot para
prospección comercial B2B. Está pensado para leerse sin conocer el proyecto.

## En una frase

Se comparó un modelo de lenguaje **sin acceso a documentos**, uno que **busca en
una base de conocimiento** (RAG), y uno que **lleva el conocimiento estable ya
cargado y solo busca lo que cambia** (RAG-CAG), sobre las mismas 45 preguntas de
prospección, con 405 ejecuciones controladas.

## Qué se encontró

| | Resultado |
|---|---|
| Sin acceso a documentos | Se abstuvo en el **100 %** de las preguntas: no puede responder |
| RAG frente a RAG-CAG | RAG-CAG buscó un **37,8 % menos de veces**, con mejor cobertura del contexto y **menos alucinaciones** (1,5 % frente a 5,9 %) |
| El coste de eso | RAG-CAG consume **3,6 veces más tokens** y tiene menor precisión del contexto |
| Fiabilidad de las citas | Ninguna de las dos inventó una cita: **1,000** de citas válidas |

La conclusión honesta: recuperar conocimiento es imprescindible, y separar lo
estable de lo dinámico cambia el **comportamiento** del sistema de forma medible,
pero no mejora por sí solo la calidad de la respuesta.

## Recorrido sugerido

1. **`1_Resumen_y_hallazgos/`** — el informe completo. Empieza por aquí.
2. **`3_Respuestas_del_sistema/Ejemplos_comparados.md`** — la misma pregunta
   respondida por las tres configuraciones. Es la forma más rápida de entender
   qué cambia entre ellas.
3. **`5_Graficos/`** — las figuras.
4. **`6_Tablas_para_el_articulo/`** — los números listos para citar.
5. El resto, si necesitas el detalle.

## Las carpetas

| Carpeta | Qué contiene |
|---|---|
| `1_Resumen_y_hallazgos` | El informe completo del estudio |
| `2_Preguntas_y_conocimiento` | Las 45 consultas y los 59 documentos de la base |
| `3_Respuestas_del_sistema` | Las 405 respuestas + ejemplos comparados |
| `4_Metricas_y_estadistica` | Calidad, errores, rendimiento y pruebas de hipótesis |
| `5_Graficos` | Diez figuras a 300 dpi |
| `6_Tablas_para_el_articulo` | Las seis tablas del manuscrito |
| `7_Validacion_de_especialistas` | Instrumento para enviar + escenarios de demostración |
| `8_Como_reproducirlo` | Comandos y versiones para repetir el experimento |

Cada carpeta tiene su propio `LEEME.md`.

## Una advertencia sobre la carpeta 7

Los cinco escenarios de `Escenarios_de_demostracion/` llevan **valoraciones
sintéticas**, generadas para mostrar cómo funciona la etapa. Están marcados como
tales en cada documento y en cada archivo de datos. **No son opiniones de
personas reales** y no deben citarse como validación. La validación con
especialistas reales está pendiente.
