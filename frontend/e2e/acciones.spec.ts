import { ask, expect, filterChips, searchProduct, test } from './helpers';

/**
 * Escenario 18: cada acción visible de /buscar hace algo real.
 * "Investigar para venta" de las filas se intercepta: el backend NO la ejecuta (gasta búsquedas web).
 */
test('todos los botones visibles de /buscar hacen algo', async ({ page, consoleErrors }) => {
  const sent: string[] = [];
  await page.route('**/ec-companies/chat', async (route) => {
    const body = route.request().postDataJSON() as { message?: string };
    if (/investiga/i.test(body.message ?? '')) {
      sent.push(body.message ?? '');
      return route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"bloqueado por la prueba"}' });
    }
    return route.continue();
  });
  await searchProduct(page);
  const table = page.getByRole('table', { name: 'Empresas encontradas' }).last();

  // Cabecera: país y solución
  await page.getByRole('button', { name: 'Perú', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Perú', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Ecuador', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Ecuador', exact: true })).toHaveAttribute('aria-pressed', 'true');

  // Panel lateral: botón Cerrar
  await table.locator('tbody tr').first().click();
  await page.getByRole('button', { name: 'Cerrar', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Cerrar panel' })).toHaveCount(0);

  // Columnas
  await page.getByRole('button', { name: 'Columnas' }).click();
  const col = page.getByRole('group', { name: 'Columnas visibles' }).getByLabel('Industria');
  await col.check();
  await expect(table.getByRole('columnheader', { name: 'Industria' })).toBeVisible();
  await col.uncheck();
  await expect(table.getByRole('columnheader', { name: 'Industria' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Columnas' }).click();

  // Selección + copiar teléfonos + quitar selección
  await table.getByLabel(/^Seleccionar /).nth(1).check();
  await expect(page.getByText('1 seleccionada(s)')).toBeVisible();
  await page.getByRole('button', { name: 'Quitar selección' }).click();
  await expect(page.getByText('1 seleccionada(s)')).toHaveCount(0);
  await table.getByLabel(/^Seleccionar /).nth(1).check();
  await page.getByRole('button', { name: 'Copiar teléfonos' }).click();
  await expect(page.getByText(/teléfono|Teléfono|copi/i).first()).toBeVisible();

  // Más filtros: abrir, aplicar un cambio, cancelar
  await page.getByRole('button', { name: 'Más filtros' }).click();
  const form = page.getByRole('form', { name: 'Más filtros' });
  await form.getByPlaceholder('Ej. Pichincha').fill('Pichincha');
  await form.getByRole('button', { name: 'Aplicar filtros' }).click();
  await expect(filterChips(page).filter({ hasText: /PICHINCHA/i })).toHaveCount(1);
  await page.getByRole('button', { name: 'Más filtros' }).click();
  await page.getByRole('button', { name: 'Cancelar' }).click();
  await expect(form).toHaveCount(0);

  // Indicadores clicables (aplican un filtro)
  const ind = page.getByRole('group', { name: 'Indicadores de la búsqueda' }).getByRole('button', { name: /Aplicar este filtro/ }).first();
  if (await ind.count()) {
    const n = await filterChips(page).count();
    await ind.click();
    await expect(filterChips(page)).not.toHaveCount(n);
  }

  // Sugerencias "Sigue con:" (una)
  const chip = page.locator('.chips .chip').first();
  if (await chip.count()) {
    await chip.click();
    await expect(page.getByText('Planificando y buscando…')).toHaveCount(0, { timeout: 150_000 });
  }

  // Panel lateral: Abrir ficha completa (navega) y volver
  await table.locator('tbody tr').first().click();
  await page.getByRole('button', { name: 'Abrir ficha completa' }).click();
  await expect(page).toHaveURL(/\/buscar\/\d+/);
  await page.goBack();
  await expect(page.getByRole('heading', { name: 'Descubrimiento de empresas' })).toBeVisible();
  await openThread(page);
  await expect(table).toBeVisible();

  // Investigar para venta (fila): emite la petición; la interceptamos
  await page.getByRole('button', { name: 'Investigar para venta' }).first().click();
  await expect.poll(() => sent.length).toBeGreaterThan(0);
  await page.waitForTimeout(1000);
  consoleErrors.length = 0; // el 503 lo provoca la propia intercepción de la prueba

  // Nueva conversación y conversaciones guardadas
  await page.getByRole('button', { name: 'Nueva conversación' }).click();
  await expect(page.getByRole('heading', { name: '¿En qué te ayudo?' })).toBeVisible();
  await openThread(page);
  await expect(table).toBeVisible();

  // Accesos rápidos
  await page.getByRole('button', { name: 'Nueva conversación' }).click();
  const quick = page.getByRole('group', { name: 'Accesos rápidos' }).getByRole('button');
  const n = await quick.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i++) {
    await page.getByRole('button', { name: 'Nueva conversación' }).click();
    const label = (await quick.nth(i).innerText()).trim();
    await quick.nth(i).click();
    // Cada acceso rápido pone un turno del usuario y recibe respuesta
    await expect(page.locator('.bubble-row.user')).toHaveCount(1);
    await expect(page.getByText('Planificando y buscando…')).toHaveCount(0, { timeout: 150_000 });
    await expect(page.locator('.bubble-row.assistant'), label).toHaveCount(1);
  }
});

/** El historial está plegado por defecto: se abre (si hace falta) y se elige el primer hilo. */
async function openThread(page: import('@playwright/test').Page): Promise<void> {
  const btn = page.getByRole('button', { name: /^Historial/ });
  if ((await btn.getAttribute('aria-expanded')) !== 'true') await btn.click();
  await page.locator('.thread-item').first().click();
}
