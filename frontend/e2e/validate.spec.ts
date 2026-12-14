import { expect, test, type APIRequestContext } from '@playwright/test';
import { openScreen, startProject } from './helpers';

// Words chosen to lemmatise predictably with the small (sm) spaCy models the e2e run uses (the same sentences as
// the pytest of the endpoint): es_core_news_sm matches "pies de gato" in both sentences, and it_core_news_sm keeps
// "ramponi" as a form of the forbidden "ramponi" in both. The approved "scarpette" never occurs, but the
// forbidden translation takes precedence, so the row is `forbidden used`.
const SOURCE = 'Llevamos pies de gato. Los pies de gato aprietan.';
const TRANSLATION = 'Portiamo i ramponi. I ramponi stringono.';

async function post(request: APIRequestContext, url: string, data: object): Promise<void> {
  const r = await request.post(url, { data });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test('validate a translation: a forbidden term is flagged and highlighted, the saved report keeps no text', async ({
  page,
}) => {
  const name = await startProject(page, 'Escalada');
  const projects: { id: number; name: string; source_corpus_id: number }[] = await (
    await page.request.get('/api/projects')
  ).json();
  const project = projects.find((p) => p.name === name)!;

  await post(page.request, `/api/corpora/${project.source_corpus_id}/documents`, {
    title: 'Manual de escalada',
    text: SOURCE,
  });
  await post(page.request, '/api/terms', {
    project_id: project.id,
    src_term: 'pies de gato',
    tgt_term: 'scarpette',
    status: 'approved',
  });
  await post(page.request, '/api/terms', {
    project_id: project.id,
    src_term: 'pies de gato',
    tgt_term: 'ramponi',
    status: 'forbidden',
  });

  await openScreen(page, 'Validate');
  await page.getByLabel('Source document').selectOption({ label: 'Manual de escalada' });
  await page.getByLabel('Or paste the translation').fill(TRANSLATION);
  await page.getByRole('button', { name: 'Validate', exact: true }).click();

  await expect(page.getByRole('list', { name: 'Summary' }).getByText('1 forbidden used')).toBeVisible({
    timeout: 90_000,
  });
  const row = page.getByRole('row').filter({ hasText: 'pies de gato' });
  await expect(row).toContainText('forbidden used');
  await expect(row).toContainText('ramponi ×2');

  // Clicking the row shows where its translations are: the forbidden one struck through, twice.
  await expect(page.getByText('Click a row to see where its translations are in the text.')).toBeVisible();
  await row.click();
  const text = page.getByRole('region', { name: 'In the translation' });
  await expect(text.getByRole('heading', { name: 'In the translation: pies de gato · 2 places' })).toBeVisible();
  const struck = text.locator('.hit-forbidden');
  await expect(struck).toHaveCount(2);
  await expect(struck.first()).toHaveText('ramponi');
  await expect(struck.first()).toHaveCSS('text-decoration-line', 'line-through');

  await page.getByRole('button', { name: 'Save report' }).click();
  await expect(page.getByText('Saved reports')).toBeVisible();

  // Reopen it on a fresh page: the tables are back, the text is not.
  await page.reload();
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(name);
  await openScreen(page, 'Validate');
  await page.getByRole('button', { name: /^Open report/ }).click();
  await expect(page.getByRole('row').filter({ hasText: 'pies de gato' })).toContainText('forbidden used');
  await expect(page.getByText('The text was not kept.')).toBeVisible();
  await expect(text.locator('.hit-forbidden')).toHaveCount(0);

  // The saved report downloads as one workbook, and can be deleted for good.
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'Excel', exact: true }).click(),
  ]);
  expect(download.suggestedFilename()).toBe('validation-report.xlsx');
  await page.getByRole('button', { name: /^Delete report/ }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(page.getByText('Saved reports')).toHaveCount(0);
});
