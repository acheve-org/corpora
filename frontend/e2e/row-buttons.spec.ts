import { expect, test, type Locator, type Page } from '@playwright/test';
import { createProject, openScreen, pickProject, setInterfaceLanguage, unique } from './helpers';

// Each noun comes twice or more, so the frequency list (minimum 2) has rows.
const TARGET =
  'La corda è appesa alla parete. La corda resta sulla parete. Lo scalatore controlla la sosta. ' +
  'Lo scalatore lascia la sosta.';

/** A Spanish → Italian project with one Target text, open on its Target documents. */
async function targetProject(page: Page): Promise<void> {
  const name = unique('Rows');
  const project = await createProject(page.request, { name });
  const added = await page.request.post(`/api/corpora/${project.target_corpus_id}/documents`, {
    data: { title: unique('parete'), text: TARGET },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  // The database is shared by the run: only the card makes this project the current one.
  await page.getByRole('button', { name: /^Target · .*reference document/ }).click();
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(name);
}

/**
 * Every button of every body row can be pressed where it is: whole inside the window, nothing painted over it, and the
 * table not scrolled sideways.
 */
async function expectRowButtonsInView(table: Locator, perRow: number): Promise<void> {
  const rows = table.getByRole('row').filter({ has: table.page().getByRole('button') });
  await expect(rows.first()).toBeVisible();
  for (const row of await rows.all()) {
    const buttons = row.getByRole('button');
    await expect(buttons).toHaveCount(perRow);
    for (const button of await buttons.all()) {
      const seen = await button.evaluate((el) => {
        const r = el.getBoundingClientRect();
        const y = r.top + r.height / 2;
        return {
          name: el.textContent?.trim(),
          inside: r.left >= 0 && r.right <= window.innerWidth,
          uncovered: [r.left + 2, r.left + r.width / 2, r.right - 2].every((x) => document.elementFromPoint(x, y) === el),
          scrolled: el.closest('[role="grid"]')!.parentElement!.scrollLeft,
        };
      });
      expect(seen, JSON.stringify(seen)).toMatchObject({ inside: true, uncovered: true, scrolled: 0 });
    }
  }
}

/** On a narrower window, tabbing along the headers never leaves the focused one under the pinned columns. */
async function expectKeyboardFocusUncovered(page: Page, grid: Locator): Promise<void> {
  await page.setViewportSize({ width: 800, height: 800 });
  const heads = grid.getByRole('columnheader').and(page.locator('[tabindex="0"]'));
  await heads.first().focus();
  for (let i = 1; i < (await heads.count()); i++) {
    await page.keyboard.press('Tab');
    await expect(heads.nth(i)).toBeFocused();
    const uncovered = () =>
      heads.nth(i).evaluate((el) => {
        const r = el.getBoundingClientRect();
        return document.elementFromPoint(r.right - 2, r.top + r.height / 2) === el;
      });
    await expect.poll(uncovered).toBe(true);
  }
  // A row button is in a pinned column: focusing it leaves the table where it is.
  const table = () => grid.evaluate((g) => g.parentElement!.scrollLeft);
  const before = await table();
  await grid.getByRole('button').first().focus();
  expect(await table()).toBe(before);
  await grid.evaluate((g) => (g.parentElement!.scrollLeft = 0));
  await page.setViewportSize({ width: 1280, height: 800 });
}

test('at 1280x800 every row button on the Target side is in view without scrolling sideways', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await targetProject(page);

  await openScreen(page, 'Frequency list', 'target');
  await page.getByRole('button', { name: 'Show', exact: true }).click();
  const grid = page.getByRole('grid');
  // Add as candidate for…, → Target terms, Drop, and Correct… (the lemma).
  const send = grid.getByRole('button', { name: '→ Target terms' });
  await expect(send.first()).toBeVisible();
  for (const code of ['EN', 'ES', 'IT'] as const) {
    await setInterfaceLanguage(page, code);
    await expectRowButtonsInView(grid, 4);
  }
  await expectKeyboardFocusUncovered(page, grid);

  await setInterfaceLanguage(page, 'EN');
  await send.nth(0).click();
  await send.nth(1).click();
  await openScreen(page, 'Target terms', 'target');
  for (const code of ['EN', 'ES', 'IT'] as const) {
    await setInterfaceLanguage(page, code);
    // Accept, Drop, Remove.
    await expectRowButtonsInView(page.getByRole('grid'), 3);
  }
});
