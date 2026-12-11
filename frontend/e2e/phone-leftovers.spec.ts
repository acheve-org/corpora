import { expect, test, type Page } from '@playwright/test';
import { area, newProject, openScreen, pasteText, pickProject, railStep, startProject } from './helpers';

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

  // The Target card opens step 3 on the Target side, on its documents: the page does not scroll sideways.
  await page.getByRole('button', { name: /^Target · Italian/ }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  expect(await noHorizontalScroll(page)).toBe(true);
  await railStep(page, 'Terminology').click();
  await expect(area(page, 'Target', 'Documents')).toHaveAttribute('aria-current', 'page');
  expect(await noHorizontalScroll(page)).toBe(true);
});

test('at 360px by 600px the rail is collapsed, and step 3 opens it over the page', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 600 });
  await startProject(page, 'Rail');

  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  const rail = page.locator('aside', { has: nav });
  const width = async () => (await rail.boundingBox())!.width;
  const mainLeft = async () => (await page.locator('main').boundingBox())!.x;
  const menu = page.getByRole('button', { name: 'Menu' });
  const dark = page.getByRole('button', { name: 'Dark', exact: true });
  const group = nav.getByRole('group', { name: 'Termbase' });
  const step3 = railStep(page, 'Terminology');

  /** The Menu's popover is inside the window and its buttons take clicks. */
  const useMenu = async () => {
    await menu.click();
    await expect(dark).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('button', { name: 'Italiano', exact: true })).toBeInViewport({ ratio: 1 });
    await dark.click();
    await expect(dark).toHaveAttribute('aria-pressed', 'true');
    await page.keyboard.press('Escape');
    await expect(dark).toHaveCount(0);
  };

  expect(await width()).toBe(56);
  await useMenu();

  await step3.click();
  await expect(group).toBeVisible();
  expect(await width()).toBe(224);
  expect(await mainLeft()).toBe(56); // the page column stays
  expect(await noHorizontalScroll(page)).toBe(true);
  // The tree is taller than the window: the nav scrolls to its last link.
  await area(page, 'Termbase', 'Terms & translations').scrollIntoViewIfNeeded();
  await expect(area(page, 'Termbase', 'Terms & translations')).toBeInViewport({ ratio: 1 });
  await menu.click();
  await expect(group).toHaveCount(0); // a press outside the rail closes it
  await expect(dark).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Escape');
  await step3.click();

  await page.keyboard.press('Escape');
  await expect(group).toHaveCount(0);
  await expect(step3).toBeFocused();

  await step3.click();
  await page.mouse.click(320, 300); // beside the rail
  await expect(group).toHaveCount(0);

  await step3.click();
  await area(page, 'Termbase', 'Terms & translations').click();
  await expect(page.getByRole('heading', { level: 1, name: 'Terms & translations' })).toBeVisible();
  await expect(group).toHaveCount(0);
  expect(await width()).toBe(56);

  // An Analysis that opens its branch keeps the rail: the tool is one opening away.
  await step3.click();
  await area(page, 'Source', 'Analysis').click();
  await expect(area(page, 'Source', 'Concordance')).toBeVisible();
  await expect(area(page, 'Source', 'Analysis')).not.toHaveAttribute('data-opens');
  await area(page, 'Source', 'Concordance').click();
  await expect(page.getByRole('heading', { level: 1, name: 'Concordance' })).toBeVisible();
  await expect(group).toHaveCount(0);
});

test('at 640px the Concordance shows the full toolbar', async ({ page }) => {
  await page.setViewportSize({ width: 640, height: 800 });
  await startProject(page, 'Wide');
  await openScreen(page, 'Concordance');
  await expect(page.getByRole('button', { name: /^Options/ })).toHaveCount(0);
  await expect(page.getByLabel('Search by')).toBeVisible();
  await expect(page.getByLabel('Sort', { exact: true })).toBeVisible();
});
