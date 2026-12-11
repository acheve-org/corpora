import { expect, test } from '@playwright/test';
import { area, createProject, openScreen, pickProject, railStep, startProject, unique } from './helpers';

const strip = (page: import('@playwright/test').Page) => page.getByRole('group', { name: 'Section screens' });
const title = (page: import('@playwright/test').Page) => page.getByRole('heading', { level: 1 });

test('steps remember their last screen', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await startProject(page, 'Nav');
  await openScreen(page, 'Keyness');
  await expect(title(page)).toHaveText('Keyness');

  await openScreen(page, 'Check text');
  await expect(title(page)).toHaveText('Check text');

  await railStep(page, 'Terminology').click();
  await expect(title(page)).toHaveText('Keyness');
  await railStep(page, 'Validate').click();
  await expect(title(page)).toHaveText('Check text');
});

test('Change project opens Projects and Open switches project', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const first = await startProject(page, 'First');
  const second = await startProject(page, 'Second');

  const context = page.getByRole('group', { name: 'Working in' });
  await expect(context).toContainText(second);
  await context.getByRole('link', { name: 'Change project' }).click();
  await expect(title(page)).toHaveText('Projects');
  await pickProject(page, first);
  await page.getByRole('button', { name: `Open ${first}`, exact: true }).click();
  await expect(context).toContainText(first);
  await expect(context).not.toContainText(second);
});

test('on a 390px wide screen nothing scrolls sideways and the current tool is visible', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  const long = await startProject(page, 'Narrow '.padEnd(70, 'longname'));
  expect(long.length).toBeGreaterThanOrEqual(80);
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(long);
  await openScreen(page, 'Related terms');
  await expect(title(page)).toHaveText('Related terms');
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  expect(await fits()).toBe(true);

  // With room for one row (800px and up), the icons are level with the document filter.
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: 1280, height: 800 });
  const menu = page.getByRole('button', { name: 'Menu' });
  const middle = async (name: string | RegExp) => {
    const b = (await page.getByRole('button', { name }).boundingBox())!;
    return b.y + b.height / 2;
  };
  for (const width of [1280, 800]) {
    await page.setViewportSize({ width, height: 800 });
    expect(Math.abs((await middle('Menu')) - (await middle(/^Document filter:/)))).toBeLessThanOrEqual(1);
  }

  // On a phone the header's icons stay in the top-right corner, and the document filter opens on screen.
  await page.setViewportSize({ width: 360, height: 700 });
  await expect(menu).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('link', { name: 'Settings', exact: true })).toBeInViewport({ ratio: 1 });
  const box = (await menu.boundingBox())!;
  expect(box.x + box.width).toBeGreaterThan(360 - 40);
  expect(box.y).toBeLessThan(40);
  // The filter wraps to its own line, under the project name.
  const pill = page.getByRole('button', { name: /^Document filter:/ });
  const working = page.getByRole('group', { name: 'Working in' });
  expect(Math.abs((await pill.boundingBox())!.x - (await working.boundingBox())!.x)).toBeLessThanOrEqual(1);
  await pill.click();
  await expect(page.getByRole('button', { name: 'Done', exact: true })).toBeInViewport({ ratio: 1 });
  expect(await fits()).toBe(true);
  await page.keyboard.press('Escape');
  await page.setViewportSize(size);

  // Below 900px the tree is in the rail that step 3 opens over the page.
  await railStep(page, 'Terminology').click();
  await expect(area(page, 'Source', 'Related terms')).toBeVisible();
  await expect(area(page, 'Source', 'Related terms')).toHaveAttribute('aria-current', 'page');
  expect(await fits()).toBe(true);
});

test('Settings shows Languages, Projects, then Backup and Trash', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/');
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(strip(page).getByRole('link')).toHaveText(['Languages', 'Projects', 'Backup and Trash']);
});

test('an error stays in the footer past the fade and its Dismiss button clears it', async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1280, height: 800 });
  await startProject(page, 'Footer');
  await openScreen(page, 'Concordance');
  await page.getByRole('button', { name: 'Search', exact: true }).click(); // an empty query is an error
  const status = page.getByRole('status', { name: 'Status' });
  await expect(status).toHaveText('Type a word or phrase.');
  await page.clock.fastForward(7_000); // past MESSAGE_FADE_MS: ok and info messages would be gone
  await expect(status).toHaveText('Type a word or phrase.');
  await page.getByRole('button', { name: 'Dismiss message' }).click();
  await expect(status).toHaveText('');
  await expect(page.locator('#main')).toBeFocused();
});

test('on a phone, step 3 progress leaves the project name readable and stays clear of the icons', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  const name = unique('Progress '.padEnd(70, 'longname'));
  const project = await createProject(page.request, { name });
  const made = await page.request.post('/api/terms', { data: { project_id: project.id, src_term: 'hamaca' } });
  expect(made.ok(), await made.text()).toBeTruthy();
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  await page.getByRole('button', { name: /^Target · / }).click(); // a step 3 screen

  const progress = page.getByTestId('step-progress');
  await expect(progress).toBeVisible();
  const box = async (l: import('@playwright/test').Locator) => (await l.boundingBox())!;
  const shown = page.getByRole('group', { name: 'Working in' }).getByText(name);
  expect((await box(shown)).width).toBeGreaterThan(100);
  const edge = (await box(page.getByRole('link', { name: 'Settings', exact: true }))).x;
  const p = await box(progress);
  expect(p.x + p.width).toBeLessThanOrEqual(edge);
});
