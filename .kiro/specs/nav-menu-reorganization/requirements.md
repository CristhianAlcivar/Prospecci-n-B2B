# Requirements Document

## Introduction

The frontend sidebar navigation is defined in `frontend/src/app/app.ts` as a `groups`
array of `{ title, items: NavItem[] }`, rendered by `frontend/src/app/app.html` with
Angular `RouterLink` and `RouterLinkActive`. The current distribution is saturated: the
"Mi trabajo" group holds 6 items and mixes prospecting surfaces (company/employee search,
technology analysis) with pipeline work (qualified companies, leads, messages).

This feature reorganizes the sidebar into five focused groups that separate prospecting
from working the pipeline, with no group exceeding four items. It is a pure navigation
reorganization: every route path is preserved, no routes are added or removed, no new
pages are built, and only the grouping and group titles change. Individual item labels,
paths, and icons are carried over unchanged from their current definitions.

**Amendment (commercial process, after the reorganization shipped):** the menu now has
**six** groups. The "Proceso comercial" feature added a "Proceso comercial" group between
"Mi pipeline" and "Inteligencia" with three new destinations (`/proceso`, `/seguimiento`,
`/proyectos`), and `/analyze` ("Analizar tecnología") is no longer a route or a menu item.
Requirements 1, 2 and the glossary below describe that current state. Requirement 5 still
describes the scope of the original reorganization only; the new group came with its own
routes and pages as part of the commercial-process feature.

## Glossary

- **Sidebar**: The `<aside class="sidebar">` navigation region rendered in
  `frontend/src/app/app.html`, visible only when a user is authenticated.
- **Nav_Menu**: The collection of navigation groups defined by the `groups` property in
  `frontend/src/app/app.ts` and rendered inside the Sidebar's `<nav class="nav">` element.
- **Nav_Group**: A single entry in the `groups` array, consisting of a `title` string and
  an `items` array of Nav_Item objects, rendered as a section header followed by its links.
- **Nav_Item**: A navigation entry of shape `{ path: string; label: string; icon: string }`
  rendered as an `<a [routerLink]="path" routerLinkActive="active">` link.
- **Route_Path**: The `path` value of a Nav_Item, which must correspond to a route already
  declared in `frontend/src/app/app.routes.ts`.
- **Active_Link_Highlighting**: The behavior by which `RouterLinkActive="active"` applies
  the `active` CSS class to the Nav_Item link whose Route_Path matches the current URL.
- **Target_Grouping**: The agreed six-group organization defined in Requirement 1
  (five groups originally; see the amendment in the Introduction).

## Requirements

### Requirement 1: Reorganize the navigation into the agreed six groups

**User Story:** As an account executive using the app, I want the sidebar organized into
focused groups that separate prospecting from pipeline work, so that I can find each
destination without scanning one overcrowded list.

#### Acceptance Criteria

1. THE Nav_Menu SHALL define exactly six Nav_Groups in the following order: "Prospectar",
   "Mi pipeline", "Proceso comercial", "Inteligencia", "Operación", "Análisis y sistema".
2. THE Nav_Group titled "Prospectar" SHALL contain exactly the Nav_Items with Route_Paths
   `/buscar` ("Buscar empresas") and `/profiles` ("Buscar empleados"), in that order.
3. THE Nav_Group titled "Mi pipeline" SHALL contain exactly the Nav_Items with Route_Paths
   `/prioridades` ("Prioridades de la semana"), `/companies` ("Empresas calificadas"),
   `/leads` ("Contactos (leads)"), and `/messages` ("Mensajes sugeridos"), in that order.
4. THE Nav_Group titled "Inteligencia" SHALL contain exactly the Nav_Items with Route_Paths
   `/investigacion` ("Panel de investigación") and `/knowledge` ("Base de conocimiento"),
   in that order.
5. THE Nav_Group titled "Operación" SHALL contain exactly the Nav_Items with Route_Paths
   `/import` ("Importar contactos"), `/pipeline` ("Ejecutar pipeline"), and `/agent-runs`
   ("Ejecuciones del agente"), in that order.
6. THE Nav_Group titled "Análisis y sistema" SHALL contain exactly the Nav_Items with
   Route_Paths `/dashboard` ("Métricas") and `/settings` ("Configuración"), in that order.
7. THE Nav_Group titled "Proceso comercial" SHALL contain exactly the Nav_Items with
   Route_Paths `/proceso` ("Proceso comercial"), `/seguimiento` ("Seguimiento"), and
   `/proyectos` ("Proyectos"), in that order.

### Requirement 2: Preserve all existing destinations

**User Story:** As an account executive, I want every destination that was reachable
before the reorganization to remain reachable afterward, so that no part of my workflow
disappears.

#### Acceptance Criteria

1. THE Nav_Menu SHALL expose exactly the sixteen Route_Paths `/prioridades`, `/buscar`,
   `/profiles`, `/companies`, `/leads`, `/messages`, `/proceso`, `/seguimiento`,
   `/proyectos`, `/import`, `/pipeline`, `/investigacion`, `/dashboard`, `/knowledge`,
   `/agent-runs`, and `/settings` across its Nav_Groups.
2. THE Nav_Menu SHALL assign each of the sixteen Route_Paths to exactly one Nav_Group.
3. THE Nav_Menu SHALL reference only Route_Paths that are declared as routes in
   `frontend/src/app/app.routes.ts`.
4. WHERE a Nav_Item existed before the reorganization, THE Nav_Item SHALL retain its
   original `path`, `label`, and `icon` values after the reorganization.

### Requirement 3: Preserve active-link highlighting

**User Story:** As an account executive, I want the current page to stay highlighted in the
sidebar after the reorganization, so that I always know where I am in the app.

#### Acceptance Criteria

1. WHEN the current URL matches the Route_Path of a Nav_Item, THE Sidebar SHALL apply the
   `active` CSS class to that Nav_Item link via `RouterLinkActive`.
2. WHEN no Nav_Item Route_Path matches the current URL, THE Sidebar SHALL apply the
   `active` CSS class to zero Nav_Item links.
3. THE Sidebar SHALL render each Nav_Item as an
   `<a [routerLink]="item.path" routerLinkActive="active">` link within its Nav_Group.
4. THE Sidebar SHALL preserve the existing `RouterLinkActive` matching behavior for every
   Route_Path, keeping the applied class name exactly `active` and leaving the
   `routerLinkActiveOptions` unchanged from their pre-reorganization values.

### Requirement 4: Prevent overcrowded groups

**User Story:** As an account executive, I want no navigation group to be overcrowded, so
that each group stays scannable at a glance.

#### Acceptance Criteria

1. THE Nav_Menu SHALL render each Nav_Group with no more than four Nav_Items.
2. THE Nav_Menu SHALL render each Nav_Group with at least one Nav_Item.

### Requirement 5: Preserve the rendering structure and scope

**User Story:** As a developer, I want the change confined to grouping and group titles, so
that no routes, pages, or unrelated UI behavior are affected.

#### Acceptance Criteria

1. THE reorganization SHALL modify only the `groups` definition in
   `frontend/src/app/app.ts` and, WHERE grouping or group titles require corresponding
   markup changes, the rendering markup in `frontend/src/app/app.html`, leaving all other
   files unchanged.
2. THE reorganization SHALL keep the set of routes in `frontend/src/app/app.routes.ts`
   identical to the pre-change set, adding zero new routes and removing zero existing
   routes.
3. THE reorganization SHALL create zero new page components.
4. THE Sidebar SHALL render each Nav_Group as a `<div class="section">` element containing
   the group title text followed by that group's Nav_Item links, iterating over `groups`
   with `track group.title` and over each group's items with `track item.path`.
5. WHILE no user is authenticated, THE Sidebar SHALL remain hidden, preserving the existing
   authenticated-only rendering behavior.
6. WHEN a user is authenticated, THE Sidebar SHALL become visible and render all Nav_Group
   and Nav_Item elements defined in `groups`.
