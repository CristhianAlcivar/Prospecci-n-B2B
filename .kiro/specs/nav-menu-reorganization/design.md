# Design: nav-menu-reorganization

## Overview

This feature reorganizes the left-sidebar navigation of the Angular frontend into a
clearer, task-oriented information architecture. It is a **pure frontend data change**:
the only production code that changes is the content of the `groups` array in
`frontend/src/app/app.ts`. No routes are added or removed, no components are created,
no template markup changes, and no styling is overhauled.

Today the 14 navigable destinations are spread across four groups (`Mi trabajo`,
`Herramientas`, `Inteligencia`, `Sistema`) with an uneven distribution — the first group
holds six items while the last holds one. The reorganization redistributes the same 14
destinations into **five task-oriented groups**, each holding at most four items, so the
menu reads as a workflow rather than a flat dump.

The change is intentionally minimal. Every path, label, and icon that exists today is
preserved verbatim; only the grouping (which group a path belongs to) and ordering change.

> **Amendment (commercial process):** after this reorganization shipped, the "Proceso
> comercial" feature added a sixth group, "Proceso comercial" (`/proceso`, `/seguimiento`,
> `/proyectos`), between "Mi pipeline" and "Inteligencia", and `/analyze` was removed from
> the routes and the menu. The menu therefore has **16 destinations in six groups**. The data
> model, tables and properties below are updated to that current state; the overview, goals
> and architecture notes describe the original reorganization as it was designed.

### Goals

- Regroup the existing 14 nav destinations into 5 named groups.
- Keep every path, label, and icon exactly as it is today.
- Leave rendering markup, routing, and `RouterLinkActive` behavior untouched.

### Non-goals

- Adding, removing, or renaming routes.
- Creating new components or a new navigation abstraction.
- Restyling the sidebar or changing icons/labels.
- Changing authentication gating of the shell.

## Architecture

The navigation shell is rendered by the root `App` component
(`frontend/src/app/app.ts` + `app.html`). The relevant architecture is unchanged by
this feature; it is described here only to make the blast radius explicit.

```mermaid
flowchart LR
  routes["app.routes.ts<br/>(14 nav routes declared)"]
  data["app.ts<br/>groups: {title, items}[]"]
  tmpl["app.html<br/>@for group / @for item"]
  router["Angular Router<br/>+ RouterLinkActive"]

  data -->|"iterated by"| tmpl
  tmpl -->|"routerLink=item.path"| router
  routes -->|"resolves item.path"| router
```

- `groups` is a plain component field: an array of `{ title, items }` where each item is a
  `NavItem = { path, label, icon }`.
- `app.html` iterates `groups` with `@for (group of groups; track group.title)` and, inside
  each, `@for (item of group.items; track item.path)`, rendering an `<a>` with
  `[routerLink]="item.path"` and `routerLinkActive="active"`. The whole shell is wrapped in
  `@if (user(); as u)`.
- `app.routes.ts` declares all 14 destinations (plus `login`, redirects, parameterized
  detail routes `buscar/:ruc` and `companies/:id`, and a wildcard). The nav references only
  the 14 top-level destinations.

**Design decision:** the change is confined to the `groups` field because it is the single
source of truth the template already consumes. Because `track group.title` and
`track item.path` are stable and the same paths remain present, Angular re-renders the list
without any change to link behavior or active-state highlighting.

## Components and Interfaces

No new components or interfaces. The existing shape is reused unchanged:

```ts
interface NavItem {
  path: string;
  label: string;
  icon: string;
}

// component field
groups: { title: string; items: NavItem[] }[];
```

The template contract (in `app.html`) that this data must satisfy is also unchanged:

- Each group contributes a `<div class="section">{{ group.title }}</div>` header.
- Each item contributes `<a [routerLink]="item.path" routerLinkActive="active">` with an
  icon span and the label text.

Since the template already renders whatever `groups` contains, the only "interface" to
honor is: every `item.path` must correspond to a declared route in `app.routes.ts`, and
each group must have a non-empty `title` and `items` array.

## Data Models

The reorganization replaced the four-group `groups` value with a five-group value; with the
commercial-process amendment the current value has six groups. Paths, labels, and icons of
the pre-existing items were carried over verbatim (see mapping table below).

| Path            | Label (preserved)          | Icon (preserved) |
| --------------- | -------------------------- | ---------------- |
| `/buscar`       | Buscar empresas            | 🔍               |
| `/profiles`     | Buscar empleados           | 👥               |
| `/prioridades`  | Prioridades de la semana   | ★                |
| `/companies`    | Empresas calificadas       | 🏢               |
| `/leads`        | Contactos (leads)          | 👤               |
| `/messages`     | Mensajes sugeridos         | ✉                |
| `/proceso`      | Proceso comercial *(new)*  | ◫                |
| `/seguimiento`  | Seguimiento *(new)*        | ☑                |
| `/proyectos`    | Proyectos *(new)*          | ▣                |
| `/investigacion`| Panel de investigación     | 🔬               |
| `/knowledge`    | Base de conocimiento       | ◰                |
| `/import`       | Importar contactos         | ↥                |
| `/pipeline`     | Ejecutar pipeline          | ▦                |
| `/agent-runs`   | Ejecuciones del agente     | ⟳                |
| `/dashboard`    | Métricas                   | ▤                |
| `/settings`     | Configuración              | ⚙                |

### New `groups` value

```ts
groups: { title: string; items: NavItem[] }[] = [
  {
    title: 'Prospectar',
    items: [
      { path: '/buscar', label: 'Buscar empresas', icon: '🔍' },
      { path: '/profiles', label: 'Buscar empleados', icon: '👥' },
    ],
  },
  {
    title: 'Mi pipeline',
    items: [
      { path: '/prioridades', label: 'Prioridades de la semana', icon: '★' },
      { path: '/companies', label: 'Empresas calificadas', icon: '🏢' },
      { path: '/leads', label: 'Contactos (leads)', icon: '👤' },
      { path: '/messages', label: 'Mensajes sugeridos', icon: '✉' },
    ],
  },
  {
    title: 'Proceso comercial',
    items: [
      { path: '/proceso', label: 'Proceso comercial', icon: '◫' },
      { path: '/seguimiento', label: 'Seguimiento', icon: '☑' },
      { path: '/proyectos', label: 'Proyectos', icon: '▣' },
    ],
  },
  {
    title: 'Inteligencia',
    items: [
      { path: '/investigacion', label: 'Panel de investigación', icon: '🔬' },
      { path: '/knowledge', label: 'Base de conocimiento', icon: '◰' },
    ],
  },
  {
    title: 'Operación',
    items: [
      { path: '/import', label: 'Importar contactos', icon: '↥' },
      { path: '/pipeline', label: 'Ejecutar pipeline', icon: '▦' },
      { path: '/agent-runs', label: 'Ejecuciones del agente', icon: '⟳' },
    ],
  },
  {
    title: 'Análisis y sistema',
    items: [
      { path: '/dashboard', label: 'Métricas', icon: '▤' },
      { path: '/settings', label: 'Configuración', icon: '⚙' },
    ],
  },
];
```

### Group size distribution

| Group               | Items | Count |
| ------------------- | ----- | ----- |
| Prospectar          | /buscar, /profiles | 2 |
| Mi pipeline         | /prioridades, /companies, /leads, /messages | 4 |
| Proceso comercial   | /proceso, /seguimiento, /proyectos | 3 |
| Inteligencia        | /investigacion, /knowledge | 2 |
| Operación           | /import, /pipeline, /agent-runs | 3 |
| Análisis y sistema  | /dashboard, /settings | 2 |

Total: 16 items across 6 groups, each group ≤ 4 items and ≥ 1 item.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid
executions of a system — essentially, a formal statement about what the system should do.
Properties serve as the bridge between human-readable specifications and machine-verifiable
correctness guarantees.*

Because this feature is a pure data change, the "system under test" is the `groups` array
itself. The properties below are universally quantified over the groups and their items, and
over the relationship between nav paths and the routes declared in `app.routes.ts`. They are
derived from the prework analysis (R1–R5); R6 (fixed group titles/order) is covered by an
example-based unit test and R7 (unchanged markup / framework behavior) by an optional render
check, since neither is a universally-quantified property of the data.

### Property 1: Every navigable destination is present exactly once

*For all* paths obtained by flattening `groups` into its items, the resulting collection of
paths equals exactly the 16 expected destination paths, with no path missing and no path
appearing more than once.

**Validates: Requirements 2.1, 2.2, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7**

### Property 2: Every group holds between one and four items

*For all* groups `g` in `groups`, `1 <= g.items.length <= 4` (no empty group, and no group
exceeds the four-item cap).

**Validates: Requirements 4.1, 4.2**

### Property 3: Every navigation path is a declared route

*For all* items `i` across all groups, the normalized path of `i.path` (leading slash
removed) is a top-level route path declared in `app.routes.ts`.

**Validates: Requirements 2.3**

### Property 4: Labels and icons are preserved for every path

*For all* items `i` across all groups, `i.label` and `i.icon` equal the label and icon that
the pre-reorganization menu associated with `i.path` (per the expected path → {label, icon}
mapping).

**Validates: Requirements 2.4**

## Error Handling

This feature introduces no runtime error paths. `groups` is a statically-defined literal
compiled with the component, so any malformed data (a mistyped path, a wrong-shaped item) is
caught at TypeScript compile time by the `NavItem` / `{ title, items }[]` types, not at
runtime.

The failure modes the design guards against are authoring mistakes, and they surface as
**test failures** rather than user-facing errors:

- A path typo or a path that no longer maps to a declared route → caught by Property 3.
- Dropping, duplicating, or accidentally adding a destination → caught by Property 1.
- An empty group or a group that grows past four items → caught by Property 2.
- An altered label or icon → caught by Property 4.
- A wrong group title or reordered groups → caught by the group-order example test.

There is no user-facing error handling to add; the template already only renders whatever
`groups` contains, and unauthenticated users continue to see the login outlet via the
existing `@if (user())` gate (unchanged).

## Testing Strategy

The change is a pure, in-memory data structure, so tests run against the `groups` array of
the `App` component with no network, no backend, and no AWS/external dependencies. This is a
fast, cheap unit-level suite — exactly the case where running many structural assertions is
worthwhile.

### Dual approach

- **Property-based tests** verify the universal invariants (Properties 1–4) over the whole
  `groups` array. Even though the array is a fixed literal today, expressing these as
  properties keeps them robust to future edits: any later change that violates an invariant
  fails immediately.
- **Example-based unit tests** verify the concrete, non-universal facts: the exact six group
  titles in the agreed order (R6).
- **Optional shallow render test** (integration-flavored) confirms the template still emits
  one `<a>` per item with `routerLink` and `routerLinkActive="active"` bound (R7). Angular's
  `RouterLinkActive` behavior itself is framework code and is not re-tested here.

### Framework and library

- Test runner: the frontend's existing Angular unit-test setup (Karma/Jasmine or Vitest,
  whichever the project already configures under `frontend/`). Use the configured runner —
  do not introduce a new one.
- Property-based testing library: **fast-check** (the standard PBT library for the
  TypeScript/JS ecosystem). Do not implement property generation from scratch. Since the
  data under test is a fixed array, the "generator" iterates the array's groups/items
  (`fc.constantFrom` over items, or plain `forEach` inside a `fc.assert` scaffold); each
  property still runs the minimum 100 iterations.

### Property test configuration

- Minimum **100 iterations** per property test.
- Each property test is tagged with a comment referencing its design property, using the
  format: **Feature: nav-menu-reorganization, Property {number}: {property_text}**.
- One property-based test implements each of Properties 1–4 (four property tests total).

### Test outline

Location: a new spec beside the component, e.g. `frontend/src/app/app.nav.spec.ts` (or added
to the existing `app.spec.ts`).

- **Property 1** — flatten `groups` to paths; assert the set equals the 16 expected paths and
  that the flattened length is exactly 16 (set equality + length ⇒ exactly-once).
- **Property 2** — for every group, assert `items.length` is within `[1, 4]`.
- **Property 3** — build the expected set of declared top-level route paths (derived from
  `app.routes.ts`); for every item, assert its normalized path is in that set.
- **Property 4** — define the expected `path → { label, icon }` map; for every item, assert
  its `label` and `icon` match the expected entry for its `path`.
- **Group order (R6, example)** — assert `groups.map(g => g.title)` deep-equals
  `['Prospectar', 'Mi pipeline', 'Proceso comercial', 'Inteligencia', 'Operación', 'Análisis y sistema']`.
- **Render (R7, optional)** — shallow-render `App` with an authenticated user stub and assert
  one anchor per item with the expected `routerLink`.
