# Implementation Plan: nav-menu-reorganization

## Overview

This is a pure frontend Angular data change. The only production code that changes is the
content of the `groups` array in `frontend/src/app/app.ts`, replaced with the approved
five-group value from the design. No markup, route, or component changes. A new spec file
exercises the four correctness properties with fast-check plus an example test for the exact
group titles/order and an optional shallow render check. Finally the existing frontend test
runner and build are run to confirm everything passes.

## Tasks

- [x] 1. Replace the `groups` array in `frontend/src/app/app.ts`
  - Replace the current four-group `groups` field value with the five-group value defined in
    the design: `Prospectar`, `Mi pipeline`, `Inteligencia`, `Operación`, `Análisis y sistema`,
    in that exact order.
  - Carry over all 14 paths, labels, and icons verbatim per the design mapping table
    (`/buscar`, `/profiles`, `/analyze`, `/prioridades`, `/companies`, `/leads`, `/messages`,
    `/investigacion`, `/knowledge`, `/import`, `/pipeline`, `/agent-runs`, `/dashboard`,
    `/settings`).
  - Do not change the `NavItem` type, the template, routes, or any other file.
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 2.4, 4.1, 4.2, 5.1, 5.2, 5.3_

- [x] 2. Add navigation correctness tests
  - [x] 2.1 Create the nav test spec and install the property-testing library
    - Create `frontend/src/app/app.nav.spec.ts` importing the `App` component (and its
      `groups` field) using the frontend's existing Angular/Jasmine test setup.
    - Add `fast-check` as a dev dependency for property-based testing (do not introduce a new
      test runner).
    - _Requirements: 5.1_

  - [ ]* 2.2 Write property test: every navigable destination is present exactly once
    - **Feature: nav-menu-reorganization, Property 1: Every navigable destination is present exactly once**
    - Flatten `groups` to paths; assert the set equals the 14 expected paths and the flattened
      length is exactly 14 (set equality + length ⇒ exactly-once).
    - Run ≥100 iterations via `fast-check`.
    - **Validates: Requirements 2.1, 2.2, 1.2, 1.3, 1.4, 1.5, 1.6**

  - [ ]* 2.3 Write property test: every group holds between one and four items
    - **Feature: nav-menu-reorganization, Property 2: Every group holds between one and four items**
    - For every group `g`, assert `1 <= g.items.length <= 4`.
    - Run ≥100 iterations via `fast-check`.
    - **Validates: Requirements 4.1, 4.2**

  - [ ]* 2.4 Write property test: every navigation path is a declared route
    - **Feature: nav-menu-reorganization, Property 3: Every navigation path is a declared route**
    - Build the set of top-level route paths declared in `frontend/src/app/app.routes.ts`; for
      every item, assert its normalized path (leading slash removed) is in that set.
    - Run ≥100 iterations via `fast-check`.
    - **Validates: Requirements 2.3**

  - [ ]* 2.5 Write property test: labels and icons are preserved for every path
    - **Feature: nav-menu-reorganization, Property 4: Labels and icons are preserved for every path**
    - Define the expected `path → { label, icon }` map; for every item, assert its `label` and
      `icon` match the expected entry for its `path`.
    - Run ≥100 iterations via `fast-check`.
    - **Validates: Requirements 2.4**

  - [ ]* 2.6 Write example test for group titles and order (R6)
    - Assert `groups.map(g => g.title)` deep-equals
      `['Prospectar', 'Mi pipeline', 'Inteligencia', 'Operación', 'Análisis y sistema']`.
    - _Requirements: 1.1_

  - [ ]* 2.7 Write optional shallow render check (R7)
    - Shallow-render `App` with an authenticated user stub and assert one `<a>` per item with
      the expected `routerLink` and `routerLinkActive="active"` bound.
    - _Requirements: 3.1, 3.3, 5.4, 5.6_

- [x] 3. Checkpoint - Verify tests and build
  - Run the frontend's existing test runner (`ng test`) and build (`ng build`) to confirm the
    property tests, example test, and render check pass and the app compiles.
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP.
- **Amendment (commercial process):** task 1 shipped the five-group menu described at the
  time. Later the "Proceso comercial" feature added a sixth group ("Proceso comercial":
  `/proceso`, `/seguimiento`, `/proyectos`, between "Mi pipeline" and "Inteligencia") and
  `/analyze` was removed. The pending optional tests (2.2–2.7) must assert that current
  state — six groups and 16 paths — as now described in `requirements.md` and `design.md`,
  not the five-group / 14-path value quoted in task 1.
- Each task references specific requirements for traceability.
- The checkpoint ensures incremental validation.
- Property tests validate the universal correctness properties (1–4); the example test covers
  the fixed group titles/order (R6) and the render check covers unchanged markup/framework
  behavior (R7).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "2.4", "2.5", "2.6", "2.7"] }
  ]
}
```
