# Plan — Apollo en el descubrimiento y mapa de decisores (iteración 2)

Motivo: el flujo de la competencia (Apollo → Apify LinkedIn → 8 agentes → Pipedrive)
saca ventaja en dos cosas que nos faltan: **datos de contacto de Apollo dentro del
descubrimiento** y un **"Org Chart Analyst"** que dice a quién hablar en cada cuenta.

## Punto de partida (lo que ya existe)

| Pieza | Dónde | Estado |
|---|---|---|
| Búsqueda de personas por filtros | `infrastructure/external/apollo_search.py` | Hecha, combinada con scraping en `CompositeProspectSearch` |
| Firmográficos + plantilla de empleados | `infrastructure/external/apollo_company.py` | Hecha; trae hasta 300 personas por dominio **sin filtrar por cargo** |
| Revelar correo verificado (`/people/match`) | `apollo_company.match_person`, `use_cases/enrich_person.py` | Hecha, gasta créditos |
| "Traer contactos" en un clic | `use_cases/bring_contacts.py` | Hecha; revela hasta 10 |
| Detección de decisor | `domain/services/company_qualification.is_decision_maker` | **Lista de palabras clave** (incluye "manager", "lead": demasiado amplio) |
| Cargos y áreas por producto | `config/products.yaml` (`titles`, `departments`, `excluded_titles`) | Existe, **no se usa para elegir contactos** |
| Chat `/buscar` (catálogo SuperCías) | `agents/search_orchestrator.py` | No usa Apollo |

Conclusión: no hay que "integrar Apollo"; hay que **llevarlo al descubrimiento con
criterio de producto** y construir encima el mapa de decisores.

## Comparación de agentes

| Agente de ellos | Nuestro equivalente | Hueco |
|---|---|---|
| Account Strategist | `CompanyResearchAgent` + `BuySignalAgent` | — |
| DISC Psychoanalyst | — | No lo copiamos (perfilado psicológico sin consentimiento, poco fiable) |
| Pain Strategist + Pitch Architect | `ConsultiveHypothesisAgent` (dolor, hipótesis, preguntas) | — (una sola llamada, más barato) |
| Personalization + Copywriter | `ConsultiveOutreachAgent` (correo, LinkedIn, llamada) | Personaliza por **industria**, no por **persona/rol** → lo resuelve la fase 3 |
| Quality Validator | — | Falta (fuera de este plan; candidato a la siguiente) |
| Org Chart Analyst | `is_decision_maker` | Falta → **fases 2 y 3** |

## Fase 0 — Medir cobertura de Apollo en Ecuador (antes de construir)

Apollo cubre mal a empresas medianas latinoamericanas y **exige dominio**
(`list_employees` se niega sin él). Script `scripts/apollo_cobertura.py`:
toma 30 empresas del catálogo con mejor puntuación y mide

- % con dominio confirmado,
- % que Apollo reconoce (`organizations/enrich`),
- personas devueltas y cuántas encajan con los `titles` del producto,
- créditos consumidos.

**Criterio de salida:** si < 40 % de las empresas tienen al menos un decisor en
Apollo, la fase 1 se queda en "Apollo bajo demanda" y el mapa se alimenta sobre
todo de SuperCías + web (`PeopleScrapeAgent`). El mapa de decisores no depende de
Apollo; Apollo solo lo llena mejor.

## Fase 1 — Apollo en el descubrimiento, guiado por producto

1. **Plantilla dirigida.** Nuevo método en `CompanyEnrichmentPort`:
   `find_people(domain, titles, seniorities, limit)` → `mixed_people/api_search` con
   `q_organization_domains_list` + `person_titles` tomados del producto activo en
   `products.yaml` (+ `c_suite`, `vp`, `director` en seniorities). Sustituye a
   "traer 300 empleados y filtrar después": menos páginas y menos ruido.
2. **Resolución de dominio** antes de llamar a Apollo para empresas de SuperCías
   (web oficial ya detectada → `organizations/enrich`), reutilizando
   `resolve_ec_identity`. Sin dominio → no se llama (regla ya vigente).
3. **Presupuesto de créditos por espacio de trabajo**: `APOLLO_MONTHLY_CREDITS` y un
   contador en `agent_runs` (cuántas llamadas y créditos por ejecución). La UI
   muestra "créditos usados / disponibles", como su panel de tokens.
4. **Chat `/buscar`**: acción nueva del orquestador `contactos` ("¿a quién llamo en
   X?") que dispara la plantilla dirigida para las empresas seleccionadas — solo
   con confirmación del usuario, porque gasta créditos.
5. **Contactabilidad** en `ProductScore`: sube con decisores del producto con correo
   verificado (`email_status == verified`); "guessed" no cuenta.

## Fase 2 — Mapa de decisores (comité de compra), determinista

Servicio de dominio puro `domain/services/buying_committee.py`:

```
build_committee(people: list[CompanyPerson], product: Product) -> BuyingCommittee
```

Cada persona recibe **un rol** por producto, con motivo y confianza:

| Rol | Regla (título/seniority/área) | Ángulo de venta |
|---|---|---|
| Decisor económico | Gerente general, CEO, CFO, presidente | Retorno, riesgo |
| Dueño del problema | Cargos de `product.titles` / área en `product.departments` | Dolor operativo |
| Decisor técnico | CIO, CTO, gerente de TI/tecnología | Integración, seguridad |
| Influenciador | Jefes/coordinadores del área del producto | Uso diario |
| Compras / legal | Compras, adquisiciones, legal | Proceso, contrato |

Reglas:

- **Nunca se inventa a nadie**: el mapa solo ordena personas que existen en
  `CompanyPerson` (pipeline, SuperCías, Apollo, web), con su fuente visible.
- `excluded_titles` ("Representante legal") no cuenta como cargo; se usa el cargo real si otro canal lo conoce (ya lo hace `merge_duplicate`).
- **Jerarquía estimada**, no organigrama: Apollo no da líneas de reporte. Se
  agrupa por área y se ordena por seniority, y la UI lo rotula "estimado".
- **Huecos**: el resultado lista los roles vacíos ("falta decisor técnico") y
  ofrece "buscar en Apollo" solo para esos cargos (fase 1, punto 1).
- Se calcula al vuelo (barato y sin migración); se guarda una foto en
  `TargetCompany.firmographics["committee"]` solo para el informe.
- Un LLM **solo** normaliza cargos ambiguos a una lista cerrada de roles
  (p. ej. "Jefe Nacional de Recaudación" → dueño del problema en cobranzas); si
  falla, gana la regla. Nunca añade personas ni datos de contacto.

Se sustituye `is_decision_maker` por el rol del comité en `bring_contacts`
(revelar correos primero al dueño del problema y al decisor económico).

## Fase 3 — Que los agentes usen el mapa

- `ConsultiveHypothesisAgent` recibe el comité y devuelve, además del dolor, **a
  quién abrir primero y por qué** (normalmente el dueño del problema).
- `ConsultiveOutreachAgent` genera mensajes **por destinatario**: mismo dolor,
  distinto ángulo según el rol (tabla de la fase 2). Sigue en borrador con
  aprobación humana.
- Brief de cuenta (`account_brief`) incluye el mapa y los huecos.

## API y frontend

- `GET /companies/{id}/buying-committee?product=agentes_ia` → roles, personas,
  huecos, fuente y confianza por persona.
- `POST /companies/{id}/buying-committee/fill-gaps` → búsqueda Apollo dirigida a
  los roles vacíos (confirmación + créditos estimados).
- `company-detail`: pestaña **"Mapa de decisores"** con dos vistas:
  - **Organigrama estimado** (árbol): gerente general arriba, debajo un nodo por
    área (`department`) y dentro las personas ordenadas por seniority. Color por
    rol de compra, insignia de fuente, línea punteada en las relaciones inferidas
    y nodo vacío "falta decisor técnico" en los huecos.
  - **Comité de compra** (columnas por rol), con "revelar correo" por persona y
    "buscar lo que falta".
  El árbol se dibuja en el frontend a partir de `area`, `seniority_rank` y `role`
  que devuelve la API; el backend no inventa líneas de reporte.
- Contrato en `docs/descubrimiento/contrato-api-iteracion2.md` (aditivo).

## Pruebas

- Unitarias de `buying_committee` con cargos reales en español (Ecuador) y
  casos frontera: solo representante legal, sin cargos, duplicados entre fuentes.
- Adaptador Apollo con respuestas grabadas (sin red): filtros por producto,
  sin dominio → no llama, error de cuota → mensaje claro.
- Presupuesto: al agotarse, ninguna llamada sale.
- e2e Playwright de la pestaña (como las de `/buscar`), con proveedor `mock`.

## Orden y tamaño

| Fase | Tamaño | Depende de |
|---|---|---|
| 0. Cobertura Apollo EC | 0,5 día | API key con créditos |
| 2. Mapa de decisores (dominio + API + pestaña) | 2–3 días | nada (funciona con SuperCías/web/mock) |
| 1. Apollo dirigido + créditos + chat | 2 días | fase 0 |
| 3. Agentes usan el mapa | 1–2 días | fase 2 |
| 4. Clientes actuales para CSM | 3–4 días | fase 2 (mapa de decisores) |

La fase 2 va antes que la 1: no necesita Apollo y da valor con los datos que ya hay.

## Fase 4 — Clientes actuales para los CSM

Motivo: los CSM necesitan trabajar la cartera existente (retención, upsell y
cross-sell) con las mismas herramientas que hoy solo sirven para prospectar, y
el descubrimiento no debe volver a proponer como prospecto a quien ya es cliente.

### Modelo

Un cliente **no es una entidad nueva**: es una `TargetCompany` con relación
comercial. Campos nuevos (migración aditiva):

| Campo | Tipo | Uso |
|---|---|---|
| `relationship` | `prospect` \| `customer` \| `former_customer` | Por defecto `prospect` |
| `ruc` | str \| None | Clave de cruce con SuperCías y con el CSV (hoy el RUC no vive en `TargetCompany`) |
| `csm_user_id` | str \| None | `User` responsable de la cuenta |
| `contracted_products` | list[{product, since, until, amount, source}] | Claves de `products.yaml`; `source` = `manual` \| `csv` \| `project:<id>` |
| `customer_since` | date \| None | Primer contrato conocido |
| `relationship_source` | `manual` \| `csv` \| `won_project` | Trazabilidad de por qué es cliente |

Rol de usuario: se añade `csm` a `User.role` (`admin` \| `sales` \| `csm`).
Un `sales` puede ver clientes, pero solo admin y CSM pueden editar la cartera.

Unicidad: un cliente se identifica por `ruc` y, si no hay RUC, por `domain`
dentro del espacio de trabajo. Si la empresa ya existe como prospecto, **se
promueve** (no se duplica) y conserva su investigación, señales y contactos.

### Tres formas de dar de alta un cliente

1. **Ingreso manual.** Formulario "Nuevo cliente" con RUC, nombre, dominio, CSM,
   productos contratados (selector cerrado de `products.yaml`) y fecha desde.
   Si se escribe el RUC, se autocompleta desde SuperCías (`EcCompanyRepository.get_by_ruc`).
   También se ofrece la acción **"Marcar como cliente"** en la ficha de cualquier empresa existente.
2. **Importación CSV/Excel.** `POST /customers/import`, con el mismo patrón que
   `import_leads`. Columnas: `ruc`, `nombre`, `dominio`, `csm_email`,
   `productos` (separados por `;`), `cliente_desde`, `monto`. Primero se hace un
   **ensayo**: se devuelve por fila si se va a crear, promover o actualizar, o si
   tiene un error (RUC inválido, producto desconocido, CSM inexistente), y solo
   se escribe tras la confirmación del usuario. Volver a importar el mismo
   archivo no duplica nada (idempotente).
3. **Proyectos ganados.** Cuando un `SalesProject` pasa a `ganado` /
   `en_ejecucion` / `entregado` (`WON_PROJECT_STATUSES`), su empresa se promueve
   a `customer` y el proyecto se añade a `contracted_products` con
   `source = project:<id>`. El producto se toma de un campo nuevo, opcional,
   `SalesProject.product`; si falta, el proyecto cuenta solo como relación.
   El cliente asume como CSM al `owner` del proyecto hasta que se reasigne. Hay
   además un script único que recorre los proyectos ganados ya existentes.

Un proyecto que vuelve de `ganado` a un estado abierto no quita la condición de
cliente si la empresa tiene otros contratos o se dio de alta por manual/CSV; la
baja (`former_customer`) siempre es manual.

### Qué hace el CSM con ellos

1. **Exclusión del descubrimiento.** `/buscar` (`search_orchestrator`) y el
   pipeline de empresas descartan los RUC/dominios con `relationship = customer`
   de los resultados de prospección, y lo indican ("3 resultados ocultos: ya son
   clientes"). En las respuestas de consulta siguen apareciendo, con una insignia.
2. **Cartera por CSM.** Página nueva `/clientes` con la lista "Mis clientes"
   (filtro por CSM; el admin ve todos). Columnas: productos contratados,
   antigüedad, última actividad (`sales_activity`), señales recientes
   (`buy_signals`) y huecos en el comité. Se puede reasignar el CSM en lote.
3. **Mapa de decisores sobre la cuenta.** Se reutiliza la fase 2 tal cual: la
   pestaña "Mapa de decisores" en `company-detail` funciona igual con clientes.
   Para un cliente, el comité se calcula **por producto no contratado**, para
   encontrar al dueño del problema de lo que todavía no compra.
4. **Oportunidades de expansión.** Servicio de dominio puro
   `domain/services/expansion.py`:
   `suggest_expansion(company, contracted, catalog) -> list[ExpansionOpportunity]`.
   Reutiliza la puntuación por producto (`ProductScore`) sobre los productos **no**
   contratados y suma afinidad entre productos (p. ej. `genesys_cloud_cx` →
   `agentes_ia`, `consultoria_cx`), definida en `products.yaml` como `cross_sell`.
   Devuelve producto, motivo y huecos del comité. Es determinista; el LLM solo
   redacta el argumento si el CSM lo pide.

### API

- `GET /customers?csm=me|<id>|all` → cartera.
- `POST /customers` → alta manual (o promoción si existe la empresa).
- `PATCH /customers/{company_id}` → CSM, productos, baja.
- `POST /customers/import?dry_run=true|false` → importación CSV con ensayo.
- `GET /customers/{company_id}/expansion` → oportunidades por producto.
- Contrato en `docs/descubrimiento/contrato-api-clientes.md` (aditivo).

### Pruebas

- Unitarias: promoción sin duplicar (por RUC y por dominio), proyecto ganado →
  cliente, reversión de un proyecto que no borra al cliente, `suggest_expansion`
  sin productos contratados y con todos contratados.
- Importación: ensayo sin escritura, filas con errores mezcladas con filas
  válidas, idempotencia al reimportar.
- Integración: `/buscar` oculta clientes; un `sales` no puede editar la cartera.
- e2e de `/clientes` y del formulario de alta con proveedor `mock`.

## Fuera de alcance

DISC/perfilado psicológico, scraping de LinkedIn, envío automático, Pipedrive y
el agente validador de calidad (siguiente iteración).
