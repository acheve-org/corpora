import { expect, test, type Page } from '@playwright/test';
import { createProject, openScreen, pickProject, setInterfaceLanguage, unique, type Side } from './helpers';

const TEXT: Record<Side, string> = {
  source:
    'La cuerda cuelga de la pared. La cuerda sigue en la pared. El escalador revisa la reunión. ' +
    'El escalador deja la reunión. La cuerda dinámica aguanta la caída. La cuerda dinámica frena la caída.',
  target:
    'La corda è appesa alla parete. La corda resta sulla parete. Lo scalatore controlla la sosta. ' +
    'Lo scalatore lascia la sosta. La corda dinamica tiene la caduta. La corda dinamica frena la caduta.',
};

/** Every column header of the table on screen explains itself in a tooltip. */
async function expectTooltips(page: Page, label: string): Promise<void> {
  const heads = page.getByRole('grid').getByRole('columnheader');
  for (const head of await heads.all()) await expect(head, label).toHaveAttribute('title', /.{10,}/);
}

/** A project with one text on `side`, open on that side's documents. */
async function sideProject(page: Page, side: Side): Promise<void> {
  const name = unique('Fit');
  const project = await createProject(page.request, { name });
  const corpus = side === 'source' ? project.source_corpus_id : project.target_corpus_id;
  const added = await page.request.post(`/api/corpora/${corpus}/documents`, {
    data: { title: unique('pared'), text: TEXT[side] },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  const card = side === 'source' ? /^Source · .*to translate/ : /^Target · .*reference document/;
  await page.getByRole('button', { name: card }).click();
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(name);
}

/** How far the table can be scrolled sideways, and the column headers that are cut off or out of sight. */
async function expectNoSidewaysScroll(page: Page, label: string): Promise<void> {
  const grid = page.getByRole('grid');
  await expect(grid.getByRole('row').nth(1)).toBeVisible();
  await expect
    .poll(
      () =>
        grid.evaluate((g) => {
          const box = g.parentElement!;
          const right = box.getBoundingClientRect().right;
          return {
            scroll: box.scrollWidth - box.clientWidth,
            hidden: [...g.querySelectorAll<HTMLElement>('[role="columnheader"]')]
              .filter((h) => h.getBoundingClientRect().right > right + 1 || h.scrollWidth > h.clientWidth + 1)
              .map((h) => h.textContent!.trim()),
          };
        }),
      { message: label },
    )
    .toEqual({ scroll: 0, hidden: [] });
}

for (const side of ['source', 'target'] as const) {
  test(`Frequency list, Collocations and Keyness (${side}) never scroll sideways`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 1280, height: 800 });
    await sideProject(page, side);
    const screens: [string, () => Promise<void>][] = [
      ['Frequency list', () => page.getByRole('button', { name: 'Show', exact: true }).click()],
      [
        'Collocations',
        async () => {
          await page.getByLabel('Node word (lemma)').fill(side === 'source' ? 'cuerda' : 'corda');
          await page.getByRole('button', { name: 'Find', exact: true }).click();
        },
      ],
      ['Keyness', () => page.getByRole('button', { name: 'Compare', exact: true }).click()],
    ];
    // Keyness needs a reference: a second corpus of the same language.
    await sideProject(page, side);
    for (const [screen, run] of screens) {
      await page.setViewportSize({ width: 1280, height: 800 });
      await setInterfaceLanguage(page, 'EN');
      await openScreen(page, screen, side);
      await run();
      await expectNoSidewaysScroll(page, screen);
      await expectTooltips(page, screen);
      for (const code of ['EN', 'ES', 'IT'] as const) {
        await setInterfaceLanguage(page, code);
        for (const width of [1440, 1280, 1024]) {
          await page.setViewportSize({ width, height: 800 });
          await expectNoSidewaysScroll(page, `${screen} ${code} ${width}`);
        }
        await page.screenshot({ path: `test-results/fit-${side}-${screen.replace(/ /g, '-')}-${code}-1024.png` });
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.screenshot({ path: `test-results/fit-${side}-${screen.replace(/ /g, '-')}-${code}-1280.png` });
      }
    }
  });
}

test('Target terms never scrolls sideways', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await sideProject(page, 'target');
  await openScreen(page, 'Frequency list', 'target');
  await page.getByRole('button', { name: 'Show', exact: true }).click();
  const send = page.getByRole('grid').getByRole('button', { name: '→ Terms' });
  await send.nth(0).click();
  await send.nth(1).click();
  await openScreen(page, 'Target terms', 'target');
  await expectTooltips(page, 'Target terms');
  for (const code of ['EN', 'ES', 'IT'] as const) {
    await setInterfaceLanguage(page, code);
    for (const width of [1440, 1280, 1024]) {
      await page.setViewportSize({ width, height: 800 });
      await expectNoSidewaysScroll(page, `Target terms ${code} ${width}`);
    }
    await page.screenshot({ path: `test-results/fit-terms-${code}-1024.png` });
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.screenshot({ path: `test-results/fit-terms-${code}-1280.png` });
  }
});

test('Sources keeps its titles readable with the side panel open', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await sideProject(page, 'source');
  await page.getByRole('row', { name: /pared/ }).click();
  await expectNoSidewaysScroll(page, 'Sources');
  await expectTooltips(page, 'Sources');
  const title = page.getByRole('columnheader', { name: /^Title/ });
  expect((await title.boundingBox())!.width).toBeGreaterThan(150);
});
