import { expect, test } from '@playwright/test';
import { startProject, openScreen, pasteText } from './helpers';

test('a long concordance renders a window of rows and still scrolls to the end', async ({ page }) => {
  await startProject(page, 'Larga');

  const sentence = 'El contrato número N se firma hoy en la oficina del cliente con todos los socios presentes.';
  const text = Array.from({ length: 1200 }, (_, i) => sentence.replace('N', String(i))).join(' ');
  await pasteText(page, text, { row: /Pasted text/, timeout: 90_000 });

  await openScreen(page, 'Concordance');
  await page.getByLabel('Word or phrase').fill('contrato');
  await page.getByLabel('Hits').selectOption('2000');
  await page.getByRole('button', { name: 'Search', exact: true }).click();

  const grid = page.getByRole('grid');
  await expect(grid).toHaveAttribute('aria-rowcount', '1201');
  await expect(grid).toHaveAttribute('data-virtual', 'true');
  const rendered = await page.locator('[role="row"].body').count();
  expect(rendered).toBeGreaterThan(5);
  expect(rendered).toBeLessThan(120);

  await grid.focus();
  await page.keyboard.press('End');
  await expect(page.locator('[role="row"].body.selected')).toHaveAttribute('aria-rowindex', '1201');
  await expect(page.locator('[role="row"].body.selected')).toBeInViewport();

  await page.keyboard.press('Home');
  await expect(page.locator('[role="row"].body.selected')).toHaveAttribute('aria-rowindex', '2');
  await expect(page.locator('[role="row"].body.selected')).toBeInViewport();

  // the header stays on top while scrolling
  await page.locator('.dt').evaluate((el) => (el.scrollTop = el.scrollHeight / 2));
  await expect(page.getByRole('columnheader').first()).toBeInViewport();
});
