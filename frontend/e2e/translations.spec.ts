import { expect, test, type APIRequestContext } from '@playwright/test';
import { openScreen, railStep, startProject } from './helpers';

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
  const portaledge = table.getByRole('row').filter({ has: page.getByRole('button', { name: 'portaledge', exact: true }) });
  const tenda = table.getByRole('row').filter({ has: page.getByRole('button', { name: 'tenda pensile', exact: true }) });
  await expect(portaledge).toContainText('2/2');
  await expect(portaledge).toContainText('75%');
  await expect(tenda).toContainText('1/2');
  await expect(tenda).toContainText('25%');
  await expect(portaledge.getByRole('cell').nth(1)).toHaveText(/^3 · /);

  // The lines of the first translation found show under the table, with a button to the full Concordance.
  await expect(page.getByRole('heading', { name: 'Lines of “portaledge”' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'All lines (3) in the Concordance' })).toBeVisible();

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
