import { ask, expect, filterChips, login, searchProduct, test } from './helpers';

const rows = (page: import('@playwright/test').Page) =>
  page.getByRole('table', { name: 'Empresas encontradas' }).locator('tbody tr');

test('inicia sesión y busca por producto', async ({ page }) => {
  await searchProduct(page);
  await expect(filterChips(page).filter({ hasText: 'Cobranza' })).toHaveCount(1);
  expect(await rows(page).count()).toBeGreaterThan(0);
  // Regresión: la clase global .row (flex) rompía la tabla apilando las celdas.
  expect(await rows(page).first().evaluate((el) => getComputedStyle(el).display)).toBe('table-row');
  await expect(page.getByText(/Panorama de las [\d.]+ coincidencias/).last()).toBeVisible();
});

test('quita un filtro con la × y los resultados cambian', async ({ page }) => {
  await searchProduct(page);
  await ask(page, 'de esas, solo las de Guayas');
  const chip = filterChips(page).filter({ hasText: 'GUAYAS' });
  await expect(chip).toHaveCount(1);
  const before = await page.getByText(/Panorama de las [\d.]+ coincidencias/).last().innerText();
  await chip.getByRole('button', { name: /Quitar filtro/ }).click();
  await expect(filterChips(page).filter({ hasText: 'GUAYAS' })).toHaveCount(0);
  await expect(page.getByText(/Panorama de las [\d.]+ coincidencias/).last()).not.toHaveText(before);
});

test('pagina y ordena', async ({ page }) => {
  await searchProduct(page);
  const first = await rows(page).first().innerText();
  await page.getByRole('button', { name: 'Siguiente' }).click();
  await expect(page.getByRole('button', { name: 'Anterior' })).toBeEnabled();
  await expect.poll(async () => rows(page).first().innerText()).not.toBe(first);
  await page.getByRole('button', { name: 'Anterior' }).click();
  await expect.poll(async () => rows(page).first().innerText()).toBe(first);
  await page.getByRole('button', { name: /^Empresa/ }).click();
  await expect(page.getByRole('button', { name: /^Empresa/ })).toHaveClass(/on/);
  await page.getByRole('button', { name: /^Empleados/ }).click();
  await expect(page.getByRole('button', { name: /^Empleados/ })).toHaveClass(/on/);
  await page.getByRole('button', { name: /^Afinidad/ }).click();
  await expect(page.getByRole('button', { name: /^Afinidad/ })).toHaveClass(/on/);
});

test('abre y cierra el panel lateral (botón, Esc y fondo)', async ({ page }) => {
  await searchProduct(page);
  const closeBtn = page.getByRole('button', { name: 'Cerrar panel' });
  await rows(page).first().click();
  await expect(closeBtn).toBeVisible();
  await expect(page.getByText('Oportunidades', { exact: false }).first()).toBeVisible();
  await closeBtn.click();
  await expect(closeBtn).toHaveCount(0);
  await rows(page).first().click();
  await expect(closeBtn).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(closeBtn).toHaveCount(0);
  await rows(page).first().click();
  await expect(closeBtn).toBeVisible();
  await page.locator('.drawer-scrim').click({ position: { x: 5, y: 5 } });
  await expect(closeBtn).toHaveCount(0);
});

test('Perú muestra "fuente no disponible"', async ({ page }) => {
  await login(page);
  await page.goto('/buscar');
  await page.getByRole('button', { name: 'Perú' }).click();
  await ask(page, 'call centers en Lima');
  await expect(page.getByText('Fuente no disponible')).toBeVisible();
  await expect(page.getByText('No encontramos empresas con estos criterios')).toHaveCount(0);
});

test('elige un producto y los resultados traen su afinidad', async ({ page }) => {
  await login(page);
  await page.goto('/buscar');
  await page.getByLabel('Solución SETEINFO').selectOption('socialhub');
  await expect(page.getByText(/Casos de uso:/)).toBeVisible();
  await ask(page, 'retail');
  await expect(filterChips(page).filter({ hasText: /SocialHub|socialhub/ })).toHaveCount(1);
  await expect(rows(page).first()).toBeVisible();
});
