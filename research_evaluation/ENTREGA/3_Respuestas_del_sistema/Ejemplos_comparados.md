# Ejemplos comparados: la misma pregunta, las tres configuraciones

Cada bloque muestra qué respondió el sistema a una misma pregunta según
cómo accede al conocimiento. Todo lo demás (modelo, temperatura, prompt)
es idéntico entre las tres.

- **LLM** — sin acceso a ningún documento.
- **RAG** — busca en toda la base de conocimiento, siempre.
- **RAG-CAG** — lleva el conocimiento estable ya cargado y solo busca
  cuando hace falta un dato de empresa.

---

## Conocimiento estable — una regla de negocio

**Pregunta (E09):** ¿Qué criterios se utilizan para asignar prioridad a un prospecto y cuánto pesa cada uno sobre 100 puntos?

### LLM

*Documentos usados: ninguna*

```
NO_TENGO_INFORMACION_SUFICIENTE. Falta información específica sobre los criterios y su ponderación en el contexto de tu equipo de ventas en Ecuador. 

PRIORIDAD: NA
CITAS: NINGUNA
```

### RAG

*Documentos usados: EST-07; EST-06; EST-07; EST-08*

```
Los criterios utilizados para asignar prioridad a un prospecto se distribuyen en cuatro dimensiones sobre un total de 100 puntos, de la siguiente manera:

1. **Perfil ICP / industria objetivo**: hasta 40 puntos.
2. **Tamaño (número de empleados)**: hasta 20 puntos.
3. **Señales de compra**: hasta 30 puntos.
4. **Tecnología instalada (Genesys o competencia)**: hasta 10 puntos [3].

PRIORIDAD: NA  
CITAS: 3
```

### RAG-CAG

*¿Necesitó buscar? **NO***  
*Documentos usados: ninguna*

```
Los criterios para asignar prioridad a un prospecto se dividen en cuatro dimensiones, cada una con un peso específico sobre un total de 100 puntos:

1) **Perfil ICP / industria objetivo**: hasta 40 puntos.
2) **Tamaño (número de empleados)**: hasta 20 puntos.
3) **Señales de compra**: hasta 30 puntos.
4) **Tecnología instalada (Genesys o competencia)**: hasta 10 puntos [7].

PRIORIDAD: NA  
CITAS: 7
```

---

## Conocimiento dinámico — un dato de empresa

**Pregunta (D01):** Según el registro de la Superintendencia de Compañías, ¿cuántos empleados declara TELCONET S.A.?

### LLM

*Documentos usados: ninguna*

```
NO_TENGO_INFORMACION_SUFICIENTE. Me falta acceso a la base de datos actualizada de la Superintendencia de Compañías para verificar el número de empleados que declara TELCONET S.A.

PRIORIDAD: NA  
CITAS: NINGUNA
```

### RAG

*Documentos usados: DIN-R-03; DIN-R-18; DIN-R-16; DIN-R-16*

```
TELCONET S.A. declara un número de empleados de 5.382 [1].

PRIORIDAD: NA  
CITAS: 1
```

### RAG-CAG

*¿Necesitó buscar? **SI***  
*Documentos usados: DIN-R-03; DIN-R-18; DIN-R-16; DIN-R-16*

```
TELCONET S.A. declara un número de empleados de 5.382 [13].

PRIORIDAD: NA  
CITAS: 13
```

---

## Mixta — exige combinar la regla con el dato

**Pregunta (M04):** ¿AGROSELVATICA S.A.S. es un prospecto válido para nosotros? Aplica los criterios de encaje y de descalificación.

### LLM

*Documentos usados: ninguna*

```
NO_TENGO_INFORMACION_SUFICIENTE. Para determinar si AGROSELVATICA S.A.S. es un prospecto válido, necesito información específica sobre los criterios de encaje y descalificación que aplican a su negocio, así como detalles sobre la empresa en cuestión, como su sector, tamaño, necesidades y objetivos.

PRIORIDAD: NA  
CITAS: NINGUNA
```

### RAG

*Documentos usados: EST-03; DIN-R-23; DIN-C-10; DIN-C-15*

```
AGROSELVATICA S.A.S. parece ser un prospecto válido, ya que cumple con los siguientes criterios:

1. **Estado legal**: La empresa está activa [2].
2. **Número de empleados**: Tiene un número significativo de empleados (36.935) [2].
3. **Interlocutor**: Aunque no se menciona un interlocutor específico, no hay señales de descalificación como la falta de contacto o actividad reciente.

No se presentan señales de descalificación según los criterios establecidos [1]. Por lo tanto, se puede considerar como un prospecto a seguir.

PRIORIDAD: A
CITAS: 1, 2
```

### RAG-CAG

*¿Necesitó buscar? **SI***  
*Documentos usados: DIN-R-23; DIN-C-10; DIN-C-15*

```
AGROSELVATICA S.A.S. no es un prospecto válido para nosotros por las siguientes razones:

1. **Tamaño de la empresa**: Tiene 36,935 empleados, lo que cumple con el tamaño mínimo requerido de 50 empleados, pero no se encuentra en las industrias objetivo del ICP, ya que su actividad principal es el cultivo de bananos y plátanos, que no está dentro de las industrias mencionadas [1].
   
2. **Operación de atención al cliente**: No se menciona que tenga una operación real de atención al cliente, lo que es un criterio esencial para cumplir con el ICP [1].

3. **Interlocutor identificable**: No se ha identificado un interlocutor en áreas como Servicio al Cliente, CX, Operaciones, Contact Center, Transformación Digital o Tecnología [1].

Dado que no cumple con los criterios de encaje y presenta señales de descalificación, se considera que AGROSELVATICA S.A.S. no es un prospecto válido.

PRIORIDAD: NA  
CITAS: 1
```

---

## Qué mirar en el tercer ejemplo

En la pregunta mixta (M04) se pregunta si una empresa agrícola de 36.935
empleados es un prospecto válido. **RAG respondió que sí**: recuperó el
documento de descalificadores pero no el del perfil de cliente ideal, así
que no tuvo delante la lista de industrias objetivo. **RAG-CAG respondió
que no**, correctamente, porque llevaba todo el conocimiento estable
cargado. Es el caso que ilustra para qué sirve separar los dos tipos de
conocimiento.