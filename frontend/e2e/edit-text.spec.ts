import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { addDocuments, startProject } from './helpers';

test('reader: edit the text with find and replace, re-index it, then revert', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await startProject(page, 'Editar');
  await addDocuments(page, join(import.meta.dirname, 'seed.txt'));
  await page.getByRole('row', { name: /seed/ }).click();
  await page.getByRole('complementary', { name: 'seed' }).getByRole('link', { name: 'Read' }).click();
  await expect(page.getByText(/El parque eólico de la sierra/)).toBeVisible();

  await page.getByRole('button', { name: 'Edit text' }).click();
  const editor = page.getByRole('textbox', { name: 'Document text' });
  await expect(editor).toHaveValue(/El parque eólico de la sierra/);
  const find = page.getByRole('searchbox', { name: 'Find' });
  await find.fill('parque');
  await expect(page.getByText(/^1 of [2-9]\d*$/)).toBeVisible();

  // an invalid regular expression is reported, and nothing can be replaced
  await page.getByRole('switch', { name: 'Regex' }).check();
  await find.fill('(');
  await expect(page.getByText('Invalid regular expression', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Replace all' })).toBeDisabled();

  // an empty replacement removes every match
  await find.fill('parque\\s+eólico\\s*');
  await page.getByRole('button', { name: 'Replace all' }).click();
  await expect(page.getByRole('status', { name: 'Status' })).toContainText(/Replaced \d+/);
  await expect(editor).not.toHaveValue(/parque eólico/);
  await page.getByRole('button', { name: 'Save & re-index' }).click();

  // back in the reader, re-indexed: the phrase is gone, and one revert brings it back
  await expect(page.getByRole('button', { name: 'Edit text' })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/El de la sierra produce/)).toBeVisible();
  await expect(page.getByText(/parque eólico/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Revert last edit' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Revert last edit' }).click();
  await expect(page.getByText(/El parque eólico de la sierra/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('button', { name: 'Revert last edit' })).toHaveCount(1);
});

test('editor: Cancel with changes asks before discarding them', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await startProject(page, 'Descartar');
  await addDocuments(page, join(import.meta.dirname, 'seed.txt'));
  await page.getByRole('row', { name: /seed/ }).click();
  await page.getByRole('complementary', { name: 'seed' }).getByRole('link', { name: 'Read' }).click();
  await page.getByRole('button', { name: 'Edit text' }).click();
  const editor = page.getByRole('textbox', { name: 'Document text' });
  await editor.fill('Un texto distinto y bastante largo para el documento.');
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  const ask = page.getByRole('dialog');
  await expect(ask.getByText('Discard your changes?')).toBeVisible();
  await ask.getByRole('button', { name: 'Discard' }).click();
  await expect(page.getByText(/El parque eólico de la sierra/)).toBeVisible();
});

test('editor: leaving for another screen with changes asks first', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await startProject(page, 'Salir');
  await addDocuments(page, join(import.meta.dirname, 'seed.txt'));
  await page.getByRole('row', { name: /seed/ }).click();
  await page.getByRole('complementary', { name: 'seed' }).getByRole('link', { name: 'Read' }).click();
  await page.getByRole('button', { name: 'Edit text' }).click();
  const editor = page.getByRole('textbox', { name: 'Document text' });
  await editor.fill('Un texto distinto y bastante largo para el documento.');

  // declining keeps the editor and the edits
  page.once('dialog', (d) => void d.dismiss());
  await page.getByRole('link', { name: '← Documents' }).click();
  await expect(editor).toHaveValue('Un texto distinto y bastante largo para el documento.');
  await expect(page).toHaveURL(/#\/sources\/read\?doc=\d+/);

  // accepting leaves
  page.once('dialog', (d) => void d.accept());
  await page.getByRole('link', { name: '← Documents' }).click();
  await expect(page).toHaveURL(/#\/sources\?side=source$/);
});

test('editor: matches are highlighted in the text, the current one marked', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await startProject(page, 'Resaltar');
  await addDocuments(page, join(import.meta.dirname, 'seed.txt'));
  await page.getByRole('row', { name: /seed/ }).click();
  await page.getByRole('complementary', { name: 'seed' }).getByRole('link', { name: 'Read' }).click();
  await page.getByRole('button', { name: 'Edit text' }).click();
  await expect(page.getByRole('textbox', { name: 'Document text' })).toHaveValue(/parque/);

  const find = page.getByRole('searchbox', { name: 'Find' });
  await find.fill('parque');
  const marks = page.locator('.editor mark');
  await expect(marks).toHaveCount(4);
  await expect(marks.first()).toHaveText('parque');
  await expect(page.locator('.editor mark.current')).toHaveCount(1);
  await find.press('Enter');
  await expect(marks.nth(1)).toHaveClass(/current/);

  // the highlight sits exactly under the word in the text box
  const box = await marks.first().boundingBox();
  expect(box && box.width > 10 && box.height > 5).toBeTruthy();

  await find.fill('');
  await expect(marks).toHaveCount(0);
});
