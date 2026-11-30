import { expect, test } from '@playwright/test';
import { chooseSide, escapeRegExp, openScreen, pasteText, sideSwitch, unique } from './helpers';

const context = (page: import('@playwright/test').Page) => page.getByRole('group', { name: 'Working in' });

test('a project has a Source and a Target side: the side survives a reload, Projects counts both, and the project goes to the Trash whole', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  // The database is shared by the run: move the other projects to the Trash, so deleting this one
  // leaves none and the header shows its empty state. Every other test starts its own project.
  const live = (await (await page.request.get('/api/projects')).json()) as { id: number }[];
  for (const p of live) expect((await page.request.delete(`/api/projects/${p.id}`)).ok()).toBeTruthy();

  // Create the project in the UI, with its pair.
  await page.goto('/#/projects');
  const name = unique('Sides');
  await page.getByRole('navigation', { name: 'Projects' }).getByRole('button', { name: 'New project' }).click();
  const dialog = page.getByRole('dialog', { name: 'New project' });
  await dialog.getByLabel('Name').fill(name);
  await dialog.getByRole('combobox', { name: 'Translate from' }).selectOption('es');
  await dialog.getByRole('combobox', { name: 'Into' }).selectOption('it');
  await dialog.getByRole('button', { name: 'Create project' }).click();
  await expect(dialog).toBeHidden();

  // It opens on step 2, the Source side's texts.
  await expect(page.getByRole('heading', { level: 1, name: 'Sources' })).toBeVisible();
  await expect(page).toHaveURL(/#\/sources\?side=source$/);
  await expect(context(page)).toContainText(name);
  await expect(context(page)).toContainText('es → it');
  await openScreen(page, 'Concordance');
  await expect(sideSwitch(page).getByRole('link', { name: 'Source · es' })).toHaveAttribute('aria-current', 'page');
  await expect(page).toHaveURL(/side=source/);

  // On the Target side, add a reference document: the same tool on the other side, then its documents.
  await chooseSide(page, 'target');
  await expect(page.getByRole('heading', { level: 1, name: 'Concordance' })).toBeVisible();
  await expect(page).toHaveURL(/#\/concordance\?side=target$/);
  await page.getByRole('group', { name: 'Section screens' }).getByRole('link', { name: 'Documents', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  const title = unique('Riferimento');
  await pasteText(page, 'Il parco eolico produce energia pulita. Il parco eolico della sierra è nuovo.', {
    title,
    row: new RegExp(escapeRegExp(title)),
    timeout: 60_000,
  });

  // A reload keeps the side and its document.
  await page.reload();
  await expect(sideSwitch(page).getByRole('link', { name: 'Target · it' })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('row', { name: new RegExp(escapeRegExp(title)) })).toBeVisible();
  // The Source side does not have it: step 2 is always the Source side.
  await openScreen(page, 'Sources');
  await expect(page).toHaveURL(/side=source/);
  await expect(page.getByText('No documents yet.')).toBeVisible();
  await expect(page.getByRole('row', { name: new RegExp(escapeRegExp(title)) })).toHaveCount(0);
  // Back in history, the working corpus follows the URL to the Target side again.
  await page.goBack();
  await expect(page).toHaveURL(/side=target/);
  await expect(page.getByRole('row', { name: new RegExp(escapeRegExp(title)) })).toBeVisible();

  // Projects counts each side.
  await openScreen(page, 'Projects');
  await expect(page.getByRole('heading', { level: 2, name, exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Source · Spanish/ })).toContainText('0 texts to translate');
  await expect(page.getByRole('button', { name: /^Target · Italian/ })).toContainText('1 reference document');
  await expect(page.getByRole('region', { name: 'Termbase' })).toContainText('0 entries');

  // Delete the project: one row in the Trash, and no project left to work in.
  await page.getByRole('button', { name: 'Project actions' }).click();
  await page.getByRole('menuitem', { name: 'Delete project…' }).click();
  const confirm = page.getByRole('dialog', { name: 'Delete this project?' });
  await confirm.getByRole('button', { name: 'Move to Trash' }).click();
  await expect(confirm).toBeHidden();
  await expect(page.getByText('Project moved to the Trash.')).toBeVisible();
  await expect(context(page)).toContainText('No project selected');
  await expect(sideSwitch(page)).toHaveCount(0);

  await openScreen(page, 'Backup and Trash');
  await expect(page.getByRole('row').filter({ hasText: name })).toHaveCount(1);
  await expect(page.getByRole('row').filter({ hasText: name })).toContainText('(es → it)');
  await expect(page.getByRole('row').filter({ hasText: title })).toHaveCount(0);
});
