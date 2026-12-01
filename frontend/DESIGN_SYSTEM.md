# Design System · SETEINFO Prospección B2B

Plataforma de inteligencia comercial asistida por agentes de IA. Light mode futurista y minimalista:
superficies blancas, degradados ambientales tenues, glassmorphism ligero y color con intención.

- **Fuente de verdad:** `src/styles.scss` (tokens en `:root`, sección 1; componentes en las secciones 2–16).
- **Parciales:** `src/styles/_agent-pipeline.scss` (ejecución de agentes) y `src/styles/_discovery-results.scss` (tabla de resultados).
- **Significado del color en TypeScript:** `src/app/core/tones.ts` (etapas, bandas, tonos). `STAGE_COLORS` es espejo de los tokens `--stage-*`.
- **Regla:** los componentes no usan hex sueltos ni `style="…"` estáticos. Todo consume tokens o clases globales.

---

## 1. Color

### Paleta base

| Token | Valor | Uso |
|---|---|---|
| `--bg` | `#F8F9FC` | Fondo de la app |
| `--surface` | `#FFFFFF` | Cards, sidebar, tablas, modales |
| `--surface-3` | `#F1F3F8` | Superficie secundaria: pistas de barras, segmented, chips neutros |
| `--surface-2` | `#F8F9FC` | Cabecera de tabla, pie de card, hover suave |
| `--brand` | `#C4F82A` | **Lima SETEINFO**: acción principal, navegación activa, métrica destacada |
| `--brand-hover` | `#B3E821` | Hover de la acción principal |
| `--brand-soft` | `#F0FBCB` | Fondo de la navegación activa, selección |
| `--brand-ink` | `#1A2600` | Texto sobre lima (14,9:1) |
| `--brand-strong` | `#4A6B00` | Lima oscurecido para texto o línea sobre blanco (5,9:1) |
| `--ai` | `#635BFF` | **Violeta IA**: agentes, análisis, recomendaciones |
| `--ai-ink` | `#4F46E5` | Texto violeta sobre blanco o lavanda (6,3:1) |
| `--ai-soft` | `#EEECFF` | Lavanda: fondos de IA |
| `--ai-border` / `--ai-hover` / `--ai-light` | `#D4D0FF` / `#E3E0FF` / `#8B85FF` | Borde, hover y extremo claro de barras |
| `--ai-grad` | `135° #7B74FF → #635BFF → #5048E5` | Burbuja del usuario, orbe del asistente |
| `--text` | `#101828` | Texto principal |
| `--text-2` | `#475467` | Texto secundario |
| `--muted` | `#667085` | Texto auxiliar (4,8:1) |
| `--border` | `#E2E6EF` | Bordes de 1 px |
| `--pos-solid` / `--warn-solid` / `--neg-solid` / `--info-solid` | `#16A34A` / `#D97706`→`#F59E0B` / `#DC2626` / `#2563EB` | Estados |

### Reglas

1. **La lima nunca es texto ni línea fina sobre blanco** (contraste 1,3:1). Se usa siempre de relleno con `--brand-ink` encima. Para un verde legible, usa `--brand-strong`.
2. **El violeta identifica la IA.** Úsalo en acciones que lanzan agentes (`.btn.ai`), en bloques generados (`.card.ai`, `.box.ai`), en badges `IA` (`.badge.ai`) y en trazas de agentes. También es la tinta de acento para enlaces y foco: `--primary` es un alias de `--ai-ink`.
3. **El rojo es solo para error, vencido o destructivo.** Una afinidad alta nunca es roja.
4. **No hay neón en superficies grandes.** La lima ocupa botones, la nav activa, los indicadores y halos difusos de baja opacidad (≤ 0,35).
5. **Semánticos:** cada tono tiene texto, fondo, borde y sólido (`--pos*`, `--warn*`, `--neg*`, `--info*`, `--neu*`). Las clases `.tone-*` (`tone-ai`, `tone-pos`, `tone-warn`…) solo definen `--tone`, `--tone-bg`, `--tone-border` y `--tone-solid`. Las consumen `.badge`, `.dot`, `.kpi`, `.avatar`, `.meter`, `.tone-chip` y `.tone-stripe`.
6. **Etapas del proceso comercial:** `--stage-<clave>` (texto, `-bg`, `-solid`), con estas claves: descubrimiento, calificación, contacto, reunión, propuesta, negociación, ganada y perdida. Ganada usa la lima oscurecida.
7. **Gráficos:** serie categórica `--chart-1…6` (violeta, lima oscura, azul, teal, ámbar, púrpura) y rejilla `--chart-grid`. Sin 3D ni colores arbitrarios.

## 2. Tipografía

| Familia | Token | Uso |
|---|---|---|
| Geist | `--font` | Texto general, navegación, formularios |
| Space Grotesk | `--font-display` | `h1`/`h2`, títulos de card destacados, métricas |
| JetBrains Mono | `--font-mono` | RUC/IDs, porcentajes técnicos, etiquetas de sección (MAYÚSCULAS con tracking), `kbd` |

| Nivel | Tamaño / peso |
|---|---|
| Título de página (`.topbar h1`) | 30 px / 700 (24 px en móvil) |
| Título de sección (`h2`) | 22 px / 600 |
| Título de card (`.card .hd h3`) | 16 px / 600 |
| Texto | 14 px / 400 |
| Navegación | 13,5 px / 500 (600 si está activa) |
| Etiquetas (`.field label`, cabeceras de tabla) | 12 px / 500 |
| Auxiliar (`.small`, `.help`) | 12–13 px |
| Métricas (`.kpi .value`, `.indic .n`) | 32–36 px / 700, `tabular-nums` |

Escala: `--fs-xs` 12 · `--fs-sm` 13 · `--fs-base` 14 · `--fs-md` 16 · `--fs-lg` 18 · `--fs-xl` 22 · `--fs-2xl` 30 · `--fs-metric` 36.
Cifras, montos y tablas llevan `font-variant-numeric: tabular-nums` (`.tabular`; las tablas `.tbl` lo traen por defecto).
Fuentes cargadas en `src/index.html` (Google Fonts).

## 3. Espaciado, forma y elevación

- **Espaciado** en múltiplos de 4: `--sp-1` 4 · `--sp-2` 8 · `--sp-3` 12 · `--sp-4` 16 · `--sp-5` 24 · `--sp-6` 32 · `--sp-7` 48 · `--sp-8` 64. Margen lateral de página: `--page-x` (32 px; 16 px en móvil).
- **Radios:** `--radius-md` 10 px (inputs, botones) · `--radius` 16 px (cards) · `--radius-lg` 20 px (contenedores principales, modales, drawer) · `--radius-sm` 8 px (chips y tags) · `--radius-pill` (pills y badges).
- **Sombras** de baja opacidad: `--shadow-xs` · `--shadow` · `--shadow-md` · `--shadow-lg`. Hay dos sombras de color, `--shadow-brand` (lima) y `--shadow-ai` (violeta), solo para elementos de acento.
- **Bordes** de 1 px `--border`, y `--border-strong` / `--border-hover` en hover.
- **Glass:** `--glass` (blanco al 72 %) + `backdrop-filter: saturate(1.6) blur(14–16px)`. Lo usan la sidebar, el panel de búsqueda, el redactor, la paleta ⌘K y la barra móvil (`.card.glass`).
- **Atmósfera:** `body::before` pinta tres halos radiales fijos muy tenues (lima, lavanda y azul).

## 4. Movimiento

- Duraciones: `--dur-fast` 150 ms (hover, pulsación) · `--dur-in` 220 ms (entrada de modal, drawer o menú) · `--dur-out` 160 ms · `--dur-count` 500 ms (barras que crecen).
- Curvas: `--ease` (general) y `--ease-out` (entradas).
- Patrones: entrada escalonada `rise` de los bloques de `.page`, burbujas y paneles. `translateY(-1px)` + `--shadow-md` en cards interactivas. `modalin` en modales y `slidein` en drawers. Las barras crecen con `grow-x`. `.dot.pulse` marca un estado en ejecución.
- `prefers-reduced-motion: reduce` anula animaciones y transiciones globalmente (styles.scss §15).

## 5. Breakpoints

1440 · 1280 · 1200 (grids de 4 → 2) · 1100 (historial apilado) · 900 (la sidebar pasa a panel deslizante con barra móvil) · 720 (tabla → tarjetas en resultados) · 640 (formularios a 1 columna) · 390 (validado sin scroll horizontal en todas las rutas).

## 6. Componentes (clases globales)

| Componente | Clase / selector | Notas |
|---|---|---|
| Button | `.btn` + `.primary` (lima) · `.ai` (lavanda, acción de IA) · `.ai.solid` · `.ghost` · `.danger` · `.success` · `.sm` / `.lg` / `.block` | Estados hover, active, focus, disabled y loading (`.spinner` dentro) |
| IconButton | `.btn.icon` (`.sm`) | `aria-label` obligatorio |
| Input / Select / Textarea | `.input`, `.select`, `textarea.input` (`.sm`) | Foco con anillo violeta de 4 px. Error `.ng-invalid.ng-touched` |
| SearchInput | `.input.search` en `.toolbar` | |
| Checkbox / Radio | nativos con `accent-color: --ai`; `.check` para la fila | |
| SegmentedControl | `.segmented > button.on` | El activo es lima con tinta oscura |
| Card | `.card` (`.hd` / `.bd` / `.ft`) + `.accent` · `.ai` · `.glass` · `.tint` · `.flat` · `.clickable` · `.interactive` | |
| MetricCard | `<app-kpi-card>` o `.kpi` (+ `.tone-*`, `.accent`) | Halo del tono en la esquina, valor en Space Grotesk |
| DataTable | `.table-wrap > table.tbl` (`.compact`, `.static`) | Cabecera fija, filas con hover e indicador lima, `td.num` en display tabular |
| StatusBadge | `.badge` + `.tone-*` / `.stage-*` / `.band-*` / `.ai` / `.brand` / `.pos` / `.warn` / `.neg` / `.gray` | Canónicos: `.pos`, `.warn`, `.neg`, `.info`, `.ai`. `.green` y `.blue` son alias heredados |
| ScoreIndicator | `.score` (`.num` + `.bar > i`), `.meter > i` | Afinidad estimada: **no es probabilidad de cierre** |
| Tabs | `.tabs > .tab.on` | Subrayado lima/verde y contador lima |
| Chip / Filtro | `.chip` (`.on`), `.filter-group`, `.filter-label` | |
| Modal | `.modal-scrim` + `.modal` (`.mhd` / `.mbd` / `.mft`) | Radio 20 px, entrada `modalin` |
| Drawer | `.drawer-scrim` + `.drawer` (`.dhd` / `.dbd` / `.dft`, `.wide`) | |
| Alert | `.alert` + `.error` · `.success` · `.warning` · `.info` · `.sm` | |
| EmptyState | `<app-state-block>` / `.state` (`.sm`, `.boxed`) | |
| Skeleton | `.skeleton` (`.line`, `.title`, `.block`, `.circle`, `.kpi-sk`), `.skel-card`, `.skel-kpis`, `.skel-rows` | |
| Toast | `<app-toast-host>` | |
| CommandPalette | `<app-command-palette>` (⌘K / Ctrl+K) | |
| Timeline | `.timeline > .ti`, `<app-interaction-timeline>` | |
| Kanban | `.kanban > .col[.stage-*] > .kcard` | |
| Etiqueta IA | `.ai-label` | Mono violeta con icono `sparkles` |
| Recomendación IA | `.ai-callout` (con `.ai-label` + `h4` + cuerpo) | |
| Iconos | `<app-icon name="…">` | Trazo de 1,75 tipo Lucide, `currentColor` |

### Componentes de IA

- **ChatMessage (en `pages/company-search.ts`):**
  - Usuario: `.bubble-row.user`, burbuja con `--ai-grad` y texto blanco, alineada a la derecha.
  - Asistente: `.bubble-row.assistant`, con avatar `.ai-avatar` (✦) y una tarjeta blanca encabezada por "Asistente SETEINFO".
  - El contenido estructurado de la respuesta cuelga de `.ai-block`: filtros, métricas, panorama, tabla, ficha de venta y sugerencias.
- **ChatComposer:** `.composer` (fijo abajo con degradado de salida) > `.composer-box` (glass, radio 20 px, anillo violeta al enfocar) con el botón `Enviar` en lima.
- **AgentExecutionPanel:** `<app-agent-trace>` (`.ap`). Muestra etapas por agente con estado pendiente, ejecutando (anillo giratorio), completado o fallido, más duración, línea de tiempo y fuentes consultadas. En una respuesta terminada va **colapsado** dentro de `details.trace-done`, y solo muestra lo que el backend reporta.
- **Filtros aplicados:** `<app-active-filters>`. Relleno lavanda = lo pediste; borde punteado = heredado; gris = aplicado por defecto.
- **Métricas del resultado:** `.indicators > .indic[data-key]` (`found` en lima con textura de puntos, `high` en violeta, `phone` en azul). Son accionables cuando aplican un filtro.

## 7. Shell y navegación

- Sidebar blanca glass de `--sidebar-w` (248 px). Se contrae a `--sidebar-w-collapsed` (72 px) con transición de 220 ms y el estado se guarda en `localStorage['nav-collapsed']`.
- Ítem activo: fondo `--brand-soft`, texto `--brand-ink`, icono `--brand-strong` y un indicador lateral lima de 4 px con brillo.
- Contraída: los nombres se ocultan, aparece un tooltip (`data-tip`) al pasar el ratón o enfocar, `aria-label` en cada enlace, y los contadores pasan a un punto.
- El buscador global (⌘K / Ctrl+K) va arriba y el perfil queda en una tarjeta al pie.
- Por debajo de 900 px: barra superior glass con hamburguesa y la sidebar como panel deslizante.
- Cabecera de página: `.topbar` con `h1` (marca de dos trazos lima cuando el título es simple), `.sub` y `.actions`.

## 8. Datos comerciales

- **Afinidad ≠ probabilidad de cierre.** El redactor de `/buscar` lo recuerda bajo el campo de texto.
- **Datos verificados / estimados / pendientes:** `.badge.pos` (verificado), `.badge.warn` (estimado, p. ej. "organigrama estimado") y `.badge.gray` (pendiente). Lo que viene de fuentes externas lleva "no verificadas".
- **Ausente ≠ cero:** un dato que falta se muestra como "—" o "No disponible" en `.muted`, nunca como 0.
- Montos, cantidades y porcentajes en `tabular-nums`; RUC e IDs en mono.

## 9. Accesibilidad

- Foco visible en todo: anillo `--focus` violeta de 3–4 px.
- Contraste AA verificado en los pares de tokens: texto ≥ 4,5:1 y controles ≥ 3:1 en hover y foco.
- Los controles icónicos llevan `aria-label`, y el color nunca va solo (siempre con etiqueta o icono).
- `prefers-reduced-motion` está respetado.

## 10. Convenciones

- Patrones nuevos y repetidos → `styles.scss`, en su sección. Lo específico de un componente → su `styles` inline, consumiendo tokens.
- Sin hex en componentes. La excepción son los espejos documentados de `core/tones.ts` para gráficos inline.
- Las acciones que lanzan agentes o LLM usan `.btn.ai`. La acción principal de cada pantalla usa `.btn.primary` (una por pantalla).
- No se inventan datos ni razonamientos de agentes: los paneles de IA solo pintan lo que entrega el backend.
