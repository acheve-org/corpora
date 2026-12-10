import { expect, test, type APIRequestContext } from '@playwright/test';
import { area, createProject, escapeRegExp, openScreen, pickProject, railStep, unique } from './helpers';

// Words chosen to lemmatise predictably with the small (sm) spaCy models the e2e run uses: "hamaca" (es_core_news_sm)
// and "portaledge" (it_core_news_sm) keep their written forms as lemmas in these sentences, so a lemma search finds them.
const SOURCE = 'Colgamos la hamaca en la pared. La hamaca aguanta dos noches.';
const TARGET = 'Il portaledge è appeso alla parete. Abbiamo dormito sul portaledge per tre notti.';

/** Adds a text to a corpus through the API (annotated before it answers). */
async function addText(request: APIRequestContext, corpusId: number, title: string, text: string): Promise<void> {
  const r = await request.post(`/api/corpora/${corpusId}/documents`, { data: { title, text } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test('the job rail: texts, a term found on the Source side, translated at once, a candidate added from the Target side', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const name = unique('Flow');
  const project = await createProject(page.request, { name, src: 'es', tgt: 'it' });
  const source = unique('pared');
  await addText(page.request, project.source_corpus_id, source, SOURCE);
  await addText(page.request, project.target_corpus_id, unique('parete'), TARGET);

  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  await page.getByRole('button', { name: /^Source · .*to translate/ }).click();

  // Step 2 shows the document, and the rail ticks Texts.
  await expect(page.getByRole('heading', { level: 1, name: 'Sources' })).toBeVisible();
  await expect(page.getByRole('row', { name: new RegExp(escapeRegExp(source)) })).toBeVisible();
  await expect(railStep(page, 'Texts')).toHaveAccessibleName('Texts done');

  // Step 3, Source side: find the word in the Concordance and add it as a term.
  await openScreen(page, 'Concordance');
  await expect(page).toHaveURL(/side=source/);
  await page.getByLabel('Word or phrase').fill('hamaca');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page).toHaveURL(/q=hamaca/);
  await page.getByRole('button', { name: '+ Term', exact: true }).click();
  const termDialog = page.getByRole('dialog', { name: 'Add term' });
  await expect(termDialog.getByLabel('Source term')).toHaveValue('hamaca');
  await termDialog.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(termDialog).toBeHidden();

  // Translate now (in the status line) opens the bench on the new entry.
  const status = page.getByRole('status', { name: 'Status' });
  await expect(status).toContainText('Term added to the termbase.');
  await status.getByRole('link', { name: 'Translate now' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Translations' })).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'hamaca' })).toBeVisible();

  // From the bench: the Concordance, then the same tool on the Target side.
  await openScreen(page, 'Concordance');
  await openScreen(page, 'Concordance', 'target');
  await expect(page).toHaveURL(/side=target/);
  await page.getByLabel('Word or phrase').fill('portaledge');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page).toHaveURL(/q=portaledge/);

  // Add as candidate for…: the default is the entry last opened on the bench.
  await page.getByRole('button', { name: 'Add as candidate for…' }).first().click();
  const picker = page.getByRole('dialog', { name: 'Add “portaledge” as a candidate for…' });
  await expect(picker.getByRole('button', { name: /^hamaca/ })).toHaveAttribute('aria-pressed', 'true');
  await picker.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(picker).toBeHidden();
  await expect(status).toContainText('“portaledge” added as a candidate for “hamaca”');

  // Open on the bench: portaledge is a candidate of hamaca.
  await status.getByRole('link', { name: 'Open on the bench' }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'hamaca' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Remove portaledge' })).toBeVisible();

  // The overview counts it: one entry, none settled, one target document (singular forms).
  await openScreen(page, 'Overview');
  const steps = page.getByRole('list', { name: 'The steps of the job' });
  await expect(steps.getByRole('listitem', { name: 'Terminology' })).toContainText('1 entry, 0 settled · 1 target document');
});

test('a side switch starts the Concordance empty; Back brings the Source search back', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const name = unique('Sides');
  const project = await createProject(page.request, { name, src: 'es', tgt: 'it' });
  await addText(page.request, project.source_corpus_id, unique('pared'), SOURCE);
  await addText(page.request, project.target_corpus_id, unique('parete'), TARGET);

  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  await page.getByRole('button', { name: /^Source · .*to translate/ }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Sources' })).toBeVisible();

  await openScreen(page, 'Concordance');
  await page.getByLabel('Word or phrase').fill('hamaca');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page).toHaveURL(/q=hamaca/);
  await expect(page.getByText(/hits ·/)).toBeVisible();

  // The other side is another language: neither the query nor the results come along.
  await openScreen(page, 'Concordance', 'target');
  await expect(page).toHaveURL(/#\/concordance\?side=target$/);
  await expect(page.getByLabel('Word or phrase')).toHaveValue('');
  await expect(page.getByText(/hits ·/)).toHaveCount(0);

  // Back (past the Target side's Analysis, then to the Source side): the search is restored and run again.
  await page.goBack();
  await expect(page).toHaveURL(/#\/frequency\?side=target$/);
  await page.goBack();
  await expect(page).toHaveURL(/side=source/);
  await expect(page.getByLabel('Word or phrase')).toHaveValue('hamaca');
  await expect(page.getByText(/hits ·/)).toBeVisible();
  await expect(page.getByRole('grid').getByText('hamaca').first()).toBeVisible();
  await expect(area(page, 'Source', 'Concordance')).toHaveAttribute('aria-current', 'page');
});
