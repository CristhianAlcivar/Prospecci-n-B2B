# Migración multipaís y puntuaciones (iteración 1)

Cambios aditivos y no destructivos sobre `ec_companies` más la tabla nueva
`ec_company_scores`. Hay dos caminos coherentes entre sí; ambos son idempotentes.

## Camino automático (convención actual)

Al arrancar, `init_db` (`session.py`) ejecuta `_migrate_ec_company_multicountry`:
añade `country` (NOT NULL, default `EC`), `currency` (default `USD`), `tax_status`,
`website`, `data_sources`, el índice `ix_ec_companies_country` y el único
`uq_ec_companies_country_ruc`. El único actual sobre `ruc` se conserva.
`create_all` crea `ec_company_scores`. No requiere hacer nada.

## Camino Alembic (versionado)

Revisiones: `be63b12d8cb3` (13 tablas antiguas) -> `b7e4a9c1d2f3` (baseline del
esquema actual) -> `c3a1f0d2e4b5` (multipaís + scores, comprueba con el inspector).

- **Base nueva**: `alembic upgrade head`.
- **Base existente creada con create_all** (sin tabla `alembic_version`):

  ```bash
  cd backend
  alembic stamp b7e4a9c1d2f3     # declara que el esquema actual ya está aplicado
  alembic upgrade head           # aplica solo c3a1f0d2e4b5 (inocuo si el helper ya corrió)
  ```

  No ejecutar `alembic upgrade head` sin el `stamp` previo: intentaría recrear
  las 13 tablas antiguas.

## Calcular las puntuaciones

Tras migrar, desde `backend/`:

```bash
python scripts/score_products.py                       # todo el catálogo, todos los productos
python scripts/score_products.py --product agentes_ia --country EC --limit 10000
```

Sin filas en `ec_company_scores`, el orden por `priority` y el filtro por
producto no devuelven nada; el detalle (`opportunities`) siempre se calcula en vivo.
