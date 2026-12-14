import { expect, test } from '@playwright/test';
import { area, createProject, escapeRegExp, newProject, unique, openScreen } from './helpers';

const context = (page: import('@playwright/test').Page) => page.getByRole('group', { name: 'Working in' });
const list = (page: import('@playwright/test').Page) => page.getByRole('navigation', { name: 'Projects' });
const item = (page: import('@playwright/test').Page, name: string) =>
  list(page).getByRole('button', { name: new RegExp(`^${escapeRegExp(name)}`) });

test('a project made with the New project dialog opens on step 1 and shows its name and pair in the header', async ({
  page,
}) => {
  await page.goto('/#/projects');
  const name = unique('Client');
  await list(page).getByRole('button', { name: 'New project' }).click();
  const dialog = page.getByRole('dialog', { name: 'New project' });
  await dialog.getByLabel('Name').fill(name);
  await dialog.getByRole('combobox', { name: 'Translate from' }).selectOption('es');
  await dialog.getByRole('combobox', { name: 'Into' }).selectOption('es');
  await expect(dialog.getByText('Choose two different languages.')).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Create project' })).toBeDisabled();
  await dialog.getByRole('combobox', { name: 'Into' }).selectOption('it');
  await dialog.getByRole('button', { name: 'Create project' }).click();
  await expect(dialog).toBeHidden();

  // It opens on step 1: the texts to translate, on its Source side.
  await expect(page.getByRole('heading', { level: 1, name: 'Sources' })).toBeVisible();
  await expect(page).toHaveURL(/#\/sources\?side=source$/);

  // Back on Projects, the new project is chosen and marked in the list, with its pair.
  await openScreen(page, 'Projects');
  await expect(item(page, name)).toHaveAttribute('aria-pressed', 'true');
  await expect(item(page, name)).toContainText('es → it');
  await expect(page.getByRole('heading', { level: 2, name, exact: true })).toBeVisible();
  await expect(page.getByText('Current', { exact: true })).toBeVisible();

  const bar = context(page);
  await expect(bar).toContainText(name);
  await expect(bar).toContainText('es → it');
  // Step 2 opens on the Source side.
  await openScreen(page, 'Concordance');
  await expect(page.getByRole('group', { name: 'Source · es' })).toBeVisible();
  await expect(area(page, 'Source', 'Concordance')).toHaveAttribute('aria-current', 'page');
  await expect(area(page, 'Target', 'Concordance')).toHaveCount(0);
});

test('switching: opening another project changes the context', async ({ page }) => {
  const a = unique('Proj A');
  const b = unique('Proj B');
  await createProject(page.request, { name: a });
  await createProject(page.request, { name: b, src: 'it', tgt: 'es' });

  await page.goto('/#/projects');
  await page.reload();
  await item(page, a).click();
  await page.getByRole('button', { name: `Open ${a}`, exact: true }).click();
  await expect(context(page).getByText(a, { exact: true })).toBeVisible();
  await expect(context(page)).toContainText('es → it');

  await item(page, b).click();
  await page.getByRole('button', { name: `Open ${b}`, exact: true }).click();
  await expect(context(page).getByText(b, { exact: true })).toBeVisible();
  await expect(context(page)).toContainText('it → es');
  await expect(context(page).getByText(a, { exact: true })).toHaveCount(0);
  // Opening a project starts on its Source side.
  await openScreen(page, 'Concordance');
  await expect(page.getByRole('group', { name: 'Source · it' })).toBeVisible();
  await expect(area(page, 'Source', 'Concordance')).toHaveAttribute('aria-current', 'page');
});

test('the project panel shows the Source, Target and Termbase cards; a side card opens that side’s documents', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const name = await newProject(page, 'Cards');
  await expect(page.getByRole('button', { name: /^Source · Spanish/ })).toContainText('0 texts to translate');
  await expect(page.getByRole('button', { name: /^Target · Italian/ })).toContainText('0 reference documents');
  await expect(page.getByRole('region', { name: 'Termbase' })).toContainText('0 entries');

  await page.getByRole('button', { name: /^Target · Italian/ }).click();
  // Step 2's Target documents are named Documents (step 1 keeps Sources).
  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  await expect(context(page)).toContainText(name);
  await expect(page).toHaveURL(/#\/sources\?side=target$/);
  await expect(page.getByRole('group', { name: 'Target · it' })).toBeVisible();
  await expect(area(page, 'Target', 'Documents')).toHaveAttribute('aria-current', 'page');
});

test('the notes of a project are saved when the field loses focus', async ({ page }) => {
  const name = await newProject(page, 'Notes');
  const notes = page.getByPlaceholder('Client, deadline, style notes…');
  await notes.fill('Client wants formal register.');
  await notes.blur();
  await expect(page.getByText('Notes saved.')).toBeVisible();
  await page.reload();
  await item(page, name).click();
  await expect(page.getByPlaceholder('Client, deadline, style notes…')).toHaveValue('Client wants formal register.');
});

test('deleting a project asks first; Cancel keeps it', async ({ page }) => {
  const name = await newProject(page, 'Kept');
  await page.getByRole('button', { name: 'Project actions' }).click();
  await page.getByRole('menuitem', { name: 'Delete project…' }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete this project?' });
  await expect(dialog).toContainText(name);
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog).toBeHidden();
  await expect(item(page, name)).toHaveCount(1);
  await openScreen(page, 'Projects');
  await expect(item(page, name)).toHaveCount(1);
});
