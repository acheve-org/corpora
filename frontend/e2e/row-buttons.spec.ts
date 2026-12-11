import { expect, test, type Locator, type Page } from '@playwright/test';
import { createProject, openScreen, pickProject, setInterfaceLanguage, unique } from './helpers';

// Each noun and one three-word run come twice, so the frequency list and the n-grams (minimum 2) have rows.
const TARGET =
  'La corda è appesa alla parete. La corda resta sulla parete. Lo scalatore controlla la sosta. ' +
  'Lo scalatore lascia la sosta. Serve una corda dinamica nuova. Compra una corda dinamica nuova.';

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
 * table not scrolled sideways. The buttons of a row sit side by side on one line.
 */
async function expectRowButtonsInView(table: Locator, perRow: number): Promise<void> {
  const rows = table.getByRole('row').filter({ has: table.page().getByRole('button') });
  await expect(rows.first()).toBeVisible();
  for (const row of await rows.all()) {
    const buttons = row.getByRole('button');
    await expect(buttons).toHaveCount(perRow);
    const tops = await buttons.evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().top)));
    expect(new Set(tops).size, `buttons on ${tops.join(', ')}`).toBe(1);
    for (const button of await buttons.all()) {
      const seen = await button.evaluate((el) => {
        const r = el.getBoundingClientRect();
        const y = r.top + r.height / 2;
        return {
          name: el.getAttribute('aria-label') ?? el.textContent?.trim(),
          inside: r.left >= 0 && r.right <= window.innerWidth,
          uncovered: [r.left + 2, r.left + r.width / 2, r.right - 2].every((x) => el.contains(document.elementFromPoint(x, y))),
          scrolled: el.closest('[role="grid"]')!.parentElement!.scrollLeft,
        };
      });
      expect(seen, JSON.stringify(seen)).toMatchObject({ inside: true, uncovered: true, scrolled: 0 });
    }
  }
}

test('at 1280x800 every row button on the Target side is in view without scrolling sideways', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await targetProject(page);
  await targetProject(page); // a second Italian corpus: Keyness needs a reference

  await openScreen(page, 'Frequency list', 'target');
  await page.getByRole('button', { name: 'Show', exact: true }).click();
  const grid = page.getByRole('grid');
  // Icon buttons: Add as candidate for…, → Terms, Drop, and Correct… (the lemma).
  const send = grid.getByRole('button', { name: '→ Terms' });
  await expect(send.first()).toBeVisible();
  for (const code of ['EN', 'ES', 'IT'] as const) {
    await setInterfaceLanguage(page, code);
    await expectRowButtonsInView(grid, 4);
  }

  const others: [string, () => Promise<void>][] = [
    [
      'Collocations',
      async () => {
        await page.getByLabel('Node word (lemma)').fill('corda');
        await page.getByRole('button', { name: 'Find', exact: true }).click();
      },
    ],
    ['N-grams', () => page.getByRole('button', { name: 'Show', exact: true }).click()],
    ['Keyness', () => page.getByRole('button', { name: 'Compare', exact: true }).click()],
  ];
  for (const [screen, run] of others) {
    await setInterfaceLanguage(page, 'EN');
    await openScreen(page, screen, 'target');
    await run();
    await expect(send.first()).toBeVisible();
    for (const code of ['EN', 'ES', 'IT'] as const) {
      await setInterfaceLanguage(page, code);
      // Add as candidate for…, → Terms, Drop.
      await expectRowButtonsInView(grid, 3);
    }
  }

  await setInterfaceLanguage(page, 'EN');
  await openScreen(page, 'Frequency list', 'target');
  await page.getByRole('button', { name: 'Show', exact: true }).click();
  await send.nth(0).click();
  await send.nth(1).click();
  await openScreen(page, 'Target terms', 'target');
  for (const code of ['EN', 'ES', 'IT'] as const) {
    await setInterfaceLanguage(page, code);
    // Use for…, Drop, Remove.
    await expectRowButtonsInView(page.getByRole('grid'), 3);
  }
});
