import { expect, test, type Page } from '@playwright/test';
import { newProject, openScreen, pasteText, pickProject, startProject } from './helpers';

const TEXT =
  'El parque eólico produce energía limpia. El parque eólico de la sierra es nuevo. ' +
  'Los vecinos visitan el parque eólico cada verano. Un parque eólico marino se construye en la costa. ' +
  'El parque eólico más grande de España genera electricidad para miles de hogares.';

const noHorizontalScroll = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

/** A corpus holding one pasted text with several hits for "parque eólico", on the Concordance screen. */
async function concordance(page: Page): Promise<void> {
  await startProject(page, 'Phone');
  await pasteText(page, TEXT, { row: /Pasted text|Untitled|parque/i, timeout: 60_000 });
  await openScreen(page, 'Concordance');
}

test('at 390px the Concordance folds the options, searches with Enter and leaves room for results', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await concordance(page);

  const query = page.getByLabel('Word or phrase');
  const options = page.getByRole('button', { name: /^Options/ });
  await expect(query).toBeVisible();
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toBeVisible();
  await expect(options).toBeVisible();
  await expect(options).toHaveAttribute('aria-expanded', 'false');
  await expect(page.getByLabel('Search by')).toHaveCount(0);
  await expect(page.getByLabel('Sort', { exact: true })).toHaveCount(0);

  await query.fill('parque eólico');
  await query.press('Enter');
  const cards = page.getByRole('listbox', { name: 'Hit list' }).getByRole('option');
  await expect(cards.first()).toBeVisible();

  const box = await page.getByRole('listbox', { name: 'Hit list' }).boundingBox();
  expect(box?.height ?? 0).toBeGreaterThan(200);
  expect(await noHorizontalScroll(page)).toBe(true);

  // Opening shows the controls; a toggle that is on stays visible as a chip once the panel is closed again.
  await options.click();
  await expect(options).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByLabel('Search by')).toBeVisible();
  await expect(page.getByLabel('Sort', { exact: true })).toBeVisible();
  await page.getByRole('switch', { name: 'Case sensitive' }).click();
  await options.click();
  await expect(page.getByLabel('Search by')).toHaveCount(0);
  await expect(options.getByText('Case sensitive')).toBeVisible();
  await expect(options).toBeFocused();
});

test('the Concordance options and the query survive crossing 640px', async ({ page }) => {
  await page.setViewportSize({ width: 600, height: 800 });
  await concordance(page);

  await page.getByLabel('Word or phrase').fill('parque');
  await page.getByRole('button', { name: /^Options/ }).click();
  await page.getByLabel('Context width').fill('12');

  await page.setViewportSize({ width: 700, height: 800 });
  await expect(page.getByRole('button', { name: /^Options/ })).toHaveCount(0);
  await expect(page.getByLabel('Context width')).toHaveValue('12'); // the full toolbar is back
  await expect(page.getByLabel('Word or phrase')).toHaveValue('parque');

  await page.setViewportSize({ width: 600, height: 800 });
  await expect(page.getByRole('button', { name: /^Options/ })).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByLabel('Context width')).toHaveValue('12');
});

test('at 390px Projects shows the list first, then the project panel with Back and its three cards', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  const proj = await newProject(page, 'Cards');
  await page.reload();

  // Below 900px the list comes first; choosing the project shows its panel with a Back button.
  await expect(page.getByRole('button', { name: 'Back', exact: true })).toHaveCount(0);
  await pickProject(page, proj);
  await expect(page.getByRole('button', { name: 'Back', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Source · Spanish/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Target · Italian/ })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Termbase' })).toBeVisible();
  await expect(page.locator('table')).toHaveCount(0);
  expect(await noHorizontalScroll(page)).toBe(true);

  // The Target card opens step 3 on the Target side: its switch fits the tab row without scrolling sideways.
  await page.getByRole('button', { name: /^Target · Italian/ }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  const sw = page.getByRole('group', { name: 'Section screens' }).getByRole('group', { name: 'Side' });
  await expect(sw.getByRole('link', { name: 'Target · it' })).toHaveAttribute('aria-current', 'page');
  await expect(sw.getByRole('link', { name: 'Source · es' })).toBeVisible();
  expect(await noHorizontalScroll(page)).toBe(true);
});

test('at 640px the Concordance shows the full toolbar', async ({ page }) => {
  await page.setViewportSize({ width: 640, height: 800 });
  await startProject(page, 'Wide');
  await openScreen(page, 'Concordance');
  await expect(page.getByRole('button', { name: /^Options/ })).toHaveCount(0);
  await expect(page.getByLabel('Search by')).toBeVisible();
  await expect(page.getByLabel('Sort', { exact: true })).toBeVisible();
});
