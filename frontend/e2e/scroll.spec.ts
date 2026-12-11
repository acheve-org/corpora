import { expect, test, type Page } from '@playwright/test';
import { createProject, pickProject, unique } from './helpers';

/** How far the page, and the screen's frame, can be scrolled: both should stay where they are. */
const overflow = (page: Page) =>
  page.evaluate(() => {
    const main = document.querySelector('main')!;
    return {
      page: document.documentElement.scrollHeight - document.documentElement.clientHeight,
      main: main.scrollHeight - main.clientHeight,
    };
  });

test.use({ viewport: { width: 1200, height: 700 } });

test('a long termbase scrolls inside its panes: no blank under the status line', async ({ page }) => {
  const name = unique('Scroll');
  const project = await createProject(page.request, { name });
  // Approved translations carry a label for screen readers only, far down the list.
  for (let i = 0; i < 40; i++) {
    const made = await page.request.post('/api/terms', {
      data: { project_id: project.id, src_term: `término ${i}`, tgt_term: `termine ${i}`, status: 'approved' },
    });
    expect(made.ok()).toBeTruthy();
  }
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  // A side card makes the project the current one.
  await page.getByRole('button', { name: /^Source · .*to translate/ }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Sources' })).toBeVisible(); // arrived
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(name);

  for (const hash of ['#/termbase', '#/termbase?view=translation']) {
    await page.goto(`/${hash}`);
    await expect(page.locator('main')).toContainText('termine 39');
    expect(await overflow(page), hash).toEqual({ page: 0, main: 0 });
  }
});
