# Reranker como mejora posterior — texto para el artículo

Tres inserciones breves. Justificación: RAG-CAG mejoró Context Recall (0,755 → 0,860)
pero perdió Context Precision (0,782 → 0,418; p = 2,36·10⁻⁶, d = 1,00). El reranking
se plantea como línea de mejora **no verificada**, no como solución comprobada.

Referencias reutilizadas: [4] (Wu et al., survey de RAG para NLP) y [16] (Zhao et al.,
survey de RAG para AIGC). No hace falta añadir entradas nuevas a la bibliografía.

---

## 1) Sección 2.6 Discusión — párrafo nuevo

**Dónde:** inmediatamente después del párrafo que termina en
«En este experimento, esa penalización en Context Precision no produjo una diferencia
significativa en Faithfulness ni Answer Relevancy.»

> Una vía de mejora posterior para atenuar ese costo es incorporar una etapa de
> reordenamiento (*reranking*) antes de armar el contexto, componente habitual en los
> pipelines de recuperación descritos en la literatura [4], [16]. En la configuración
> evaluada los fragmentos se seleccionan únicamente por similitud vectorial con
> top_k = 4 y el bloque estable se precarga completo, sin ningún filtro adicional de
> pertinencia; un reranker permitiría recuperar un conjunto más amplio de candidatos y
> reducirlo a los fragmentos más pertinentes a la consulta concreta, lo que podría
> disminuir la proporción de contenido irrelevante que hoy penaliza Context Precision.
> Esta expectativa no está verificada en el presente estudio: el reordenamiento añade
> latencia y costo, y podría descartar fragmentos que sostienen la mayor cobertura
> observada en RAG-CAG. Su efecto real sobre el equilibrio entre Context Recall y
> Context Precision debe medirse en una réplica controlada antes de tratarlo como
> solución.

---

## 2) Sección 2.6 Discusión — párrafo de limitaciones (edición mínima)

**Dónde:** la frase «Tampoco se utilizó reranker.»

> Tampoco se utilizó reranker, cuya incorporación queda planteada como mejora posterior.

---

## 3) Sección 2.7 Conclusiones — frase nueva

**Dónde:** después de «El enrutador debe ajustarse para reducir casos de información
desactualizada.»

> Como mejora posterior se plantea incorporar una etapa de reordenamiento de fragmentos
> previa al armado del contexto, orientada a reducir el contenido irrelevante que penaliza
> Context Precision; su efecto debe verificarse experimentalmente y no se atribuye a este
> trabajo.

---

## Nota

La frase de 2.4.6 «El prototipo no implementó reranker.» no requiere cambios: describe
correctamente lo ejecutado y funciona como anclaje de la propuesta.
