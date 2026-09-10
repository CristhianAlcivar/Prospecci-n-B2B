# Valoración por correo — 2 minutos, sin Word, sin firma

Esta vía sustituye al instrumento `.docx` cuando el especialista no quiere
descargar, editar ni firmar un documento.

**Por qué es válida:** la respuesta llega desde la cuenta de correo del
especialista, con fecha y remitente. Ese mensaje *es* el registro: acredita
autoría igual que una firma, y se archiva como anexo. El especialista no escribe
nada salvo siete números.

**Qué se conserva como evidencia:** el correo de respuesta completo, exportado a
PDF con encabezados visibles (remitente, fecha, asunto). Uno por especialista.

---

## Correo a enviar

> **Asunto:** Validación de propuesta de maestría — 7 números, 2 minutos
>
> Estimado/a [nombre]:
>
> Le escribo para pedirle un favor breve en el marco de mi trabajo de
> titulación de maestría. Necesito el criterio de siete especialistas y su
> perfil encaja con el que exige el protocolo.
>
> **No tiene que descargar ni firmar nada.** Basta con que responda a este
> correo con siete números del 1 al 5, en el mismo orden de la lista.
>
> **La propuesta, en cinco líneas:** una arquitectura para chatbots de
> prospección comercial B2B que separa el conocimiento por su frecuencia de
> cambio. Lo estable (perfil de cliente ideal, oferta, políticas, reglas de
> calificación) se precarga completo en el contexto del modelo mediante CAG. Lo
> dinámico (fichas de empresa, cifras del registro mercantil, evidencia web) se
> recupera por similitud mediante RAG, y solo cuando hace falta. Cada afirmación
> conserva el documento que la respalda. El prototipo está implementado (Python,
> LangGraph, PostgreSQL con pgvector) y se evaluó con 405 ejecuciones
> controladas frente a un modelo sin recuperación y frente a RAG puro.
>
> **Escala:** 1 = muy bajo · 2 = bajo · 3 = medio · 4 = alto · 5 = muy alto
>
> 1. **Pertinencia** — la propuesta responde a un problema real de la
>    prospección comercial B2B.
> 2. **Claridad** — la arquitectura y sus componentes están descritos de forma
>    comprensible.
> 3. **Utilidad operativa** — los resultados serían accionables para un
>    ejecutivo de cuentas.
> 4. **Trazabilidad** — las afirmaciones pueden rastrearse hasta una fuente
>    verificable.
> 5. **Viabilidad técnica** — es implementable con la tecnología y los datos
>    disponibles.
> 6. **Escalabilidad** — puede crecer en volumen de cuentas y de conocimiento.
> 7. **Tratamiento ético de los datos** — el uso de datos respeta la privacidad
>    y la normativa aplicable.
>
> Responda simplemente así, y añada un comentario solo si alguna nota es 3 o
> menor:
>
>     1. _
>     2. _
>     3. _
>     4. _
>     5. _
>     6. _
>     7. _
>
> Si adjunta también su hoja de vida o el enlace a su perfil institucional, me
> ayuda a acreditar el panel. Sus valoraciones se reportarán de forma
> anonimizada.
>
> Le agradezco mucho el tiempo.
>
> [Nombre del autor]
> [Programa] — [Universidad]

---

## Qué hacer con las respuestas

1. Guarde cada correo de respuesta como PDF en `07_validation/recibidos/`.
2. Transcriba los números a `07_validation/specialist_validation_template.xlsx`
   (hoja **Valoraciones**), una fila por criterio y especialista, y complete la
   hoja **Especialistas** con el perfil de cada uno.
3. Calcule:

   ```
   python -m harness.specialist_validation --calcular
   ```

El cálculo produce media, mediana, desviación y V de Aiken con intervalo de
confianza al 95 % por criterio.

---

## Si aun así no consigue cinco

La salida honesta existe y no arruina la tesis: se reporta la sección como no
completada, se declara en Limitaciones cuántos especialistas se obtuvieron y por
qué, y se deja la validación como trabajo futuro. Un tribunal acepta una
limitación declarada. Lo que no acepta es una validación que no ocurrió.
