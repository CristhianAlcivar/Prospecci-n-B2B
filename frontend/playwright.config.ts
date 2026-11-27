import { defineConfig, devices } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// Credenciales: variables E2E_EMAIL / E2E_PASSWORD o, si faltan, SEED_ADMIN_* del .env de la raíz.
// Nunca se imprimen.
function fromDotenv(key: string): string | undefined {
  try {
    const txt = readFileSync(resolve(__dirname, '../.env'), 'utf8');
    const m = txt.match(new RegExp(`^${key}=(.*)$`, 'm'));
    return m?.[1].trim().replace(/^['"]|['"]$/g, '');
  } catch {
    return undefined;
  }
}
process.env['E2E_EMAIL'] ??= fromDotenv('SEED_ADMIN_EMAIL');
process.env['E2E_PASSWORD'] ??= fromDotenv('SEED_ADMIN_PASSWORD');

/**
 * Pruebas e2e de /buscar contra el backend REAL en http://localhost:8000.
 *
 * Requisitos (ver docs/descubrimiento/contrato-api-iteracion1.md):
 *  - Backend sobre una COPIA de la base (DATABASE_URL=sqlite:///.../copia.db) con las
 *    puntuaciones calculadas (backend/scripts/score_products.py) y LLM_PROVIDER=fake para
 *    no gastar créditos. No uses la base real ni ejecutes investigaciones de venta.
 *  - El frontend se levanta solo en :4200 (o se reutiliza si ya corre).
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 240_000,
  expect: { timeout: 90_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: 'http://localhost:4200',
    trace: 'retain-on-failure',
    locale: 'es-EC',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npx ng serve --port 4200',
    url: 'http://localhost:4200',
    reuseExistingServer: true,
    timeout: 180_000,
  },
});
