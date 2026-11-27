import { join } from 'node:path';
import { expect, searchProduct, test } from './helpers';

// Escenario 17: capturas responsive en docs/descubrimiento/capturas/.
const OUT = join(__dirname, '../../docs/descubrimiento/capturas');

for (const width of [1440, 1024, 768, 390]) {
  test(`captura ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: width < 600 ? 844 : 900 });
    await searchProduct(page);
    const table = page.getByRole('table', { name: 'Empresas encontradas' });
    const first = width <= 720 ? page.locator('.co-card').first() : table.locator('tbody tr').first();
    await first.scrollIntoViewIfNeeded();
    // Sin desbordamiento horizontal de la página.
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await page.screenshot({ path: join(OUT, `buscar-${width}-resultados.png`), fullPage: false });
    await first.click();
    await expect(page.getByRole('button', { name: 'Cerrar panel' })).toBeVisible();
    await page.waitForTimeout(500);
    await page.screenshot({ path: join(OUT, `buscar-${width}-panel.png`), fullPage: false });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}
