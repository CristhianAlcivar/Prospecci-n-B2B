# Contrato de API — Descubrimiento comercial, iteración 1

Fuente única de verdad entre backend (datos, orquestador) y frontend durante la
iteración 1. Todo cambio es **aditivo**: los campos existentes se conservan y un
cliente antiguo sigue funcionando. Nombres en `snake_case` como el resto de la API.

## Decisiones de diseño

- **Identidad empresarial**: (`country`, `ruc`). `country` ∈ {`EC`, `PE`}. Los RUC de
  Ecuador tienen 13 dígitos y los de Perú 11, así que el índice único actual sobre
  `ruc` no colisiona; se añade además un índice único (`country`, `ruc`).
- **Situación societaria** (`legal_status`, SuperCías/SUNARP) y **situación tributaria**
  (`tax_status`, SRI/SUNAT) son campos distintos; nunca se copian entre sí.
- **Moneda**: cada importe conserva su `currency` original. La puntuación usa
  importes en USD; un importe en otra moneda sin tipo de cambio disponible cuenta
  como **desconocido**, nunca como 0 ni convertido a ojo.
- **Desconocido ≠ 0**: finanzas ausentes → `null` en la API y "desconocido" en la UI.
- **Perú en la iteración 1**: el esquema y los filtros lo admiten, pero no hay
  catálogo cargado. Una búsqueda en Perú responde `total: 0` con
  `coverage_note: "Aún no hay catálogo de empresas de Perú cargado."` y la UI lo
  muestra como "fuente no disponible", no como "sin resultados".
- **Puntuación**: determinística, por producto, con explicación y versión del
  modelo. Un 90/100 es **afinidad estimada**, no probabilidad de cierre.

## Catálogo de productos

`GET /products`

```json
{
  "version": "2026-11-27.1",
  "products": [
    {
      "key": "agentes_ia",
      "name": "Agentes de IA",
      "description": "…",
      "use_cases": [{ "key": "cobranzas", "name": "Cobranzas", "description": "…" }],
      "departments": ["Cobranzas", "Operaciones"],
      "titles": ["Gerente de cartera", "Jefe de cobranzas"]
    }
  ]
}
```

Claves de producto: `genesys_cloud_cx`, `agentes_ia`, `socialhub`, `smartnoc`,
`cx_video`, `cloud_code`, `consultoria_cx`, `contact_center_bpo`.

## Puntuación por producto (`ProductScore`)

```json
{
  "product_key": "genesys_cloud_cx",
  "product_name": "Genesys Cloud CX",
  "affinity": 78,
  "economic_capacity": 64,
  "contactability": 50,
  "data_quality": 80,
  "priority": 70,
  "tier": "alta",
  "confidence": "media",
  "factors": [{ "label": "Sector", "detail": "Banca (CIIU K6419)", "points": 58 }],
  "available": ["Sector CIIU", "Empleados", "Ventas 2024"],
  "missing": ["Correo corporativo"],
  "needs_validation": ["Plataforma de contact center actual"],
  "suggested_titles": ["Gerente de contact center", "Gerente de experiencia del cliente"],
  "model_version": "scoring-2026-11-27.1",
  "disclaimer": "Afinidad estimada a partir de datos del registro; no es probabilidad de cierre."
}
```

- `economic_capacity` es `null` cuando no hay ventas ni empleados conocidos.
- `priority` es la suma ponderada de los componentes **disponibles**, con los pesos
  renormalizados (pesos por defecto: afinidad 0,40 · capacidad 0,30 ·
  contactabilidad 0,15 · calidad 0,15; configurables y sujetos a validación comercial).
- `tier`: `alta` | `media` | `baja`. `confidence`: `alta` | `media` | `baja`.

Resumen compacto en filas de tabla (`ProductScoreBrief`):
`{ "product_key", "product_name", "affinity", "priority", "tier", "confidence" }`.

## Empresa (fila del catálogo) — campos añadidos

```json
{
  "country": "EC",
  "currency": "USD",
  "tax_status": null,
  "website": null,
  "best_product": { "…ProductScoreBrief" },
  "product_score": { "…ProductScoreBrief, solo si hay un producto activo" }
}
```

Los campos `genesys_*` actuales se mantienen por compatibilidad.

## Listado

`GET /ec-companies` — parámetros añadidos: `country` (`EC`, `PE` o `EC,PE`),
`product` (clave), `min_tier` (`alta` | `media`), `has_phone` (bool), `offset` (int),
`order_by` admite además `priority`.
Respuesta: `{ "items": [...], "total": n, "offset": n, "limit": n }`.

## Detalle

`GET /ec-companies/{ruc}?country=EC` — añade
`opportunities: ProductScore[]`, ordenadas por `priority` descendente.

## Chat de descubrimiento

`POST /ec-companies/chat`

Petición (campos añadidos, todos opcionales):

```json
{
  "message": "",
  "conversation_id": "…",
  "context": { "countries": ["EC"], "product": "agentes_ia" },
  "patch": {
    "set": { "province": "PICHINCHA" },
    "remove": ["min_revenue"],
    "select": ["1790012345001"],
    "deselect": [],
    "offset": 20
  }
}
```

- Con `patch` (y `message` vacío) el backend aplica el cambio **de forma
  determinística** al estado de la última búsqueda del hilo, vuelve a consultar sin
  pasar por el planificador, añade el turno al hilo y lo devuelve. Así los filtros
  visuales y el chat quedan sincronizados.
- Campos admitidos en `set` / `remove`: `q`, `sector`, `country`, `province`, `city`,
  `legal_status`, `has_phone`, `min_revenue`, `max_revenue`, `min_employees`,
  `max_employees`, `product`, `min_tier`, `order_by`. Cualquier otro se rechaza (422).

Respuesta (campos añadidos):

```json
{
  "state": {
    "objective": "Vender agentes de IA de cobranzas",
    "product": "agentes_ia",
    "use_case": "cobranzas",
    "countries": ["EC"],
    "filters": [
      { "field": "province", "label": "Provincia: PICHINCHA", "value": "PICHINCHA",
        "origin": "user", "removable": true },
      { "field": "exclude_defunct", "label": "Sin empresas en liquidación", "value": true,
        "origin": "default", "removable": true }
    ],
    "order_by": "priority",
    "result_set_id": "…",
    "selected": ["1790012345001"],
    "excluded": []
  },
  "tasks": [
    {
      "offset": 0, "limit": 20, "has_more": true,
      "insight": {
        "by_country": [["EC", 1240]],
        "high_affinity": 312,
        "with_people": null
      }
    }
  ]
}
```

- `origin`: `user` (lo pidió en este turno), `inherited` (viene de un turno anterior),
  `default` (lo aplicó el sistema).
- `insight.high_affinity`: empresas con `tier = alta` para el producto activo (o
  Genesys si no hay producto), calculado sobre **todo** el universo de coincidencias.
- `insight.with_people`: `null` en la iteración 1 (aún no disponible); la UI no lo
  muestra como 0.

### Notas de implementación del chat (backend)

Adiciones **compatibles** al contrato, ya implementadas:

- Petición: `limit` (1–100, por defecto 20). `message` puede ir vacío solo con
  `patch`; `message` + `patch` juntos, o ninguno de los dos, es 422.
  `context` solo admite `countries` (`EC`/`PE`) y `product` (clave del catálogo);
  cualquier otro valor o clave es 422.
- `patch.set`/`patch.remove` admiten además `exclude_defunct` (la etiqueta
  «Sin empresas en liquidación» que el propio `state` publica como eliminable).
  Un campo desconocido o un valor inválido (provincia fuera de las 24, `min_tier`
  distinto de alta/media, importe negativo…) responde 422.
- Respuesta: `intent_type`, `notes` (restricciones del plan que el validador
  descartó) y, por tarea, `offset`, `limit`, `has_more`, `notes` y
  `score_explanation` (solo en «explicar puntuación»).
- `insight` se calcula en **cada** búsqueda (no solo en las de análisis) para que
  los indicadores de la tabla salgan de él.
- `applied_filter` añade `countries`, `product` y `min_tier`; `coverage_note`
  también lleva el aviso de país sin catálogo (Perú).
- El payload guardado de cada turno del asistente añade `state` (forma del
  contrato) y `memory` (`previous_queries`, `preferences`); el estado de la
  siguiente petición se reconstruye desde el último turno del hilo.
- Empresas similares y responsables/contactos de nivel 2 no están disponibles:
  la respuesta lo dice y ofrece acciones reales, sin `tasks`.

## Trazabilidad

Los pasos de progreso conservan su clave `agent` (`planificador`, `catalogo`, `sri`,
`puntuacion`, `redactor`, …). La UI los traduce a frases simples ("Interpretando
búsqueda", "Consultando empresas", "Evaluando oportunidades", "Validando
información", "Preparando resultados").
