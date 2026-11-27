import { expect, test as base, Page } from '@playwright/test';

/** Mensajes de consola que se ignoran (ninguno por ahora). */
const IGNORED: RegExp[] = [];

export const test = base.extend<{ consoleErrors: string[]; guard: void }>({
  consoleErrors: async ({}, use) => use([]),
  guard: [
    async ({ page, consoleErrors }, use) => {
      page.on('console', (m) => {
        if (m.type() === 'error' && !IGNORED.some((r) => r.test(m.text()))) consoleErrors.push(m.text());
      });
      page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message));
      // Seguridad de costo: ninguna prueba debe lanzar investigaciones, personas ni enriquecimiento.
      await page.route(/\/(sales-intel|people|enrich|prospect)/, (r) => r.abort());
      await use();
      expect(consoleErrors, 'errores de consola').toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

export async function login(page: Page): Promise<void> {
  await page.goto('/login');
  await page.locator('input[type=email]').fill(process.env['E2E_EMAIL'] ?? '');
  await page.locator('input[type=password]').fill(process.env['E2E_PASSWORD'] ?? '');
  await page.locator('button[type=submit]').click();
  await expect(page).toHaveURL(/\/(buscar|dashboard)/);
}

export async function ask(page: Page, text: string): Promise<void> {
  const box = page.getByLabel('¿Qué empresas quieres descubrir hoy?');
  await box.fill(text);
  await page.getByRole('button', { name: 'Enviar' }).click();
  await expect(page.getByText('Planificando y buscando…')).toHaveCount(0, { timeout: 150_000 });
}

/** Abre /buscar con sesión y lanza la búsqueda base (las cobranzas funcionan igual con LLM fake). */
export async function searchProduct(page: Page): Promise<void> {
  await login(page);
  await page.goto('/buscar');
  await page.getByLabel('Solución SETEINFO').selectOption('agentes_ia');
  await ask(page, 'Prospectos para Agentes de IA de cobranzas');
  // En pantallas estrechas (<720 px) la tabla se sustituye por tarjetas.
  await expect(page.locator('table[aria-label="Empresas encontradas"] tbody tr:visible, .co-card:visible').first()).toBeVisible();
}

export const filterChips = (page: Page) => page.getByRole('list', { name: 'Filtros aplicados' }).getByRole('listitem');
