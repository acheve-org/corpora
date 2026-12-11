import { expect, test, type APIRequestContext } from '@playwright/test';
import { createProject, openScreen, pickProject, railStep, startProject, unique } from './helpers';

// Words chosen to lemmatise predictably with the small (sm) spaCy models the e2e run uses: "portaledge" and
// "tenda pensile" keep their written forms as lemmas in context (it_core_news_sm turns "amaca" into "amaco" in
// some sentences, so it is not used). Counts: portaledge 3 hits in 2/2 documents, tenda pensile 1 hit in 1/2.
const SOURCE = 'Colgamos la hamaca en la pared. La hamaca aguanta dos noches.';
const TARGET = [
  'Il portaledge è appeso alla parete. Abbiamo dormito sul portaledge per tre notti.',
  'Alcuni usano una tenda pensile, ma è più pesante del portaledge.',
];

/** Adds a text to a corpus through the API (annotated before it answers). */
async function addText(request: APIRequestContext, corpusId: number, title: string, text: string): Promise<void> {
  const r = await request.post(`/api/corpora/${corpusId}/documents`, { data: { title, text } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test('settle a term: compare translations in the target documents, approve one, forbid the other', async ({ page }) => {
  const name = await startProject(page, 'Hamaca');
  const projects: { id: number; name: string; source_corpus_id: number; target_corpus_id: number }[] = await (
    await page.request.get('/api/projects')
  ).json();
  const project = projects.find((p) => p.name === name)!;

  await addText(page.request, project.source_corpus_id, 'pared', SOURCE);
  for (const [i, text] of TARGET.entries()) await addText(page.request, project.target_corpus_id, `parete ${i}`, text);
  const term = await page.request.post('/api/terms', { data: { project_id: project.id, src_term: 'hamaca' } });
  expect(term.ok(), await term.text()).toBeTruthy();

  await openScreen(page, 'Terms & translations');
  // The context header (step 3's progress) says how far the termbase is; so does the rail.
  const header = page.getByRole('group', { name: 'Working in' });
  await expect(header.getByText('0 of 1 settled')).toBeVisible();
  await expect(railStep(page, 'Terminology')).toHaveAccessibleName('Terminology 0 of 1 settled');
  await page.getByRole('button', { name: 'hamaca', exact: true }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'hamaca' })).toBeVisible();

  const add = page.getByRole('textbox', { name: 'Add a translation' });
  await add.fill('portaledge');
  await add.press('Enter');
  await expect(page.getByRole('button', { name: 'Remove portaledge' })).toBeVisible();
  await add.fill('tenda pensile');
  await add.press('Enter');
  await expect(page.getByRole('button', { name: 'Remove tenda pensile' })).toBeVisible();

  const panel = page.locator('section').filter({ has: page.getByRole('heading', { level: 2, name: 'hamaca' }) });
  const table = panel.getByRole('table');
  const portaledge = table.getByRole('row').filter({ has: page.locator('.cname', { hasText: 'portaledge' }) });
  const tenda = table.getByRole('row').filter({ has: page.locator('.cname', { hasText: 'tenda pensile' }) });
  await expect(portaledge).toContainText('2/2');
  await expect(portaledge).toContainText('75%');
  await expect(tenda).toContainText('1/2');
  await expect(tenda).toContainText('25%');
  await expect(portaledge.getByRole('cell').nth(1)).toHaveText(/^3 · /);

  // The lines of the first translation found are open under its row, with a button to the full Concordance;
  // another translation's open beside them.
  await expect(portaledge.getByRole('button', { name: 'Lines of “portaledge”' })).toHaveAttribute('aria-expanded', 'true');
  await expect(table.getByRole('button', { name: 'All lines (3) in the Concordance' })).toBeVisible();
  await tenda.getByRole('button', { name: 'Lines of “tenda pensile”' }).click();
  await expect(table.getByRole('region', { name: 'Lines of “tenda pensile”' }).getByRole('listitem')).toHaveCount(1);
  await expect(table.getByRole('region', { name: 'Lines of “portaledge”' }).getByRole('listitem')).toHaveCount(3);

  const sideways = await table.evaluate((el) => el.parentElement!.scrollWidth - el.parentElement!.clientWidth);
  expect(sideways, 'sideways scroll with two translations open').toBe(0);

  // Each status is saved as it is chosen.
  await page.getByRole('combobox', { name: 'Status of portaledge' }).selectOption('approved');
  await page.getByRole('combobox', { name: 'Status of tenda pensile' }).selectOption('forbidden');
  await expect(header.getByText('1 of 1 settled')).toBeVisible();
  await expect(railStep(page, 'Terminology')).toHaveAccessibleName('Terminology done');

  // The target example sentence stored with the evidence is in the translation's details.
  await page.getByRole('button', { name: 'Edit portaledge' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByLabel('Target example')).toHaveValue(/portaledge/);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();

  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'hamaca' })).toBeHidden();
  const row = page.getByRole('row').filter({ has: page.getByRole('button', { name: 'hamaca', exact: true }) });
  await expect(row).toContainText('✓ portaledge');
  await expect(row).toContainText('tenda pensile');

  // The overview shows the same counts, step by step.
  await openScreen(page, 'Overview');
  const steps = page.getByRole('list', { name: 'The steps of the job' });
  await expect(steps.getByRole('listitem', { name: 'Texts' })).toContainText('1 document to translate');
  await expect(steps.getByRole('listitem', { name: 'Terminology' })).toContainText(`1 entry, 1 settled · ${TARGET.length} target documents`);
  await expect(steps.getByRole('listitem', { name: 'Validate' })).toContainText('No saved validation yet');
});

// The list beside the panel at 1400px, and a phone: neither is wide enough for the table's columns.
test('a translation\'s status, edit and remove are in view without scrolling sideways', async ({ page }) => {
  const name = unique('Narrow');
  const project = await createProject(page.request, { name });
  for (const src_term of ['hamaca de pared', 'plataforma colgante']) {
    const made = await page.request.post('/api/terms', {
      data: { project_id: project.id, src_term, tgt_term: 'tenda pensile da parete' },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
  }
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  await page.getByRole('button', { name: /^Source · .*to translate/ }).click();
  await openScreen(page, 'Terms & translations');
  await page.getByRole('button', { name: 'hamaca de pared', exact: true }).click();
  const heading = page.getByRole('heading', { level: 2, name: 'hamaca de pared' });
  await expect(heading).toBeVisible();
  const panel = page.locator('section').filter({ has: heading });
  const controls = [
    panel.getByRole('combobox', { name: 'Status of tenda pensile da parete' }),
    panel.getByRole('button', { name: 'Edit tenda pensile da parete' }),
    panel.getByRole('button', { name: 'Remove tenda pensile da parete' }),
  ];

  for (const width of [1400, 375]) {
    await page.setViewportSize({ width, height: 900 });
    // Measure only once the panes follow the new width: below 900px the panel takes the list's place, with Back.
    await expect(page.getByRole('button', { name: 'Back' })).toBeVisible({ visible: width < 900 });
    await expect(panel.getByRole('button', { name: 'Same meaning?' })).toBeVisible();
    const edge = await panel.boundingBox();
    for (const control of controls) {
      const box = await control.boundingBox();
      expect(box!.x, `left edge at ${width}px`).toBeGreaterThanOrEqual(edge!.x);
      expect(box!.x + box!.width, `right edge at ${width}px`).toBeLessThanOrEqual(Math.min(edge!.x + edge!.width, width));
    }
    const hidden = await panel.getByRole('table').evaluate((el) => el.parentElement!.scrollWidth - el.parentElement!.clientWidth);
    expect(hidden, `sideways scroll at ${width}px`).toBe(0);
    // Nor does a cell spill onto the next line.
    const spilled = await panel.getByRole('cell').evaluateAll((cells) => cells.filter((c) => c.scrollHeight > c.clientHeight + 1).length);
    expect(spilled, `overflowing cells at ${width}px`).toBe(0);
  }
});
