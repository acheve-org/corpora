import { expect, test } from '@playwright/test';
import { openScreen, pasteText, startProject } from './helpers';

test('job report: save it, reopen it after a reload, delete it', async ({ page }) => {
  const project = await startProject(page, 'Informes');
  await pasteText(page, 'El parque eólico produce energía limpia. El parque eólico de la sierra es nuevo.', {
    row: /Pasted text|parque/i,
    timeout: 60_000,
  });

  await openScreen(page, 'Job');
  await page.getByLabel('Or paste the text here').fill('El parque eólico necesita energía. El parque nuevo produce mucho.');
  await page.getByLabel('keep the text with a saved report').check();
  await page.getByRole('button', { name: 'Analyse', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save report' })).toBeVisible({ timeout: 90_000 });

  // the workbook of the whole report
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'Excel: whole report' }).click(),
  ]);
  expect(download.suggestedFilename()).toBe('job-report.xlsx');

  await page.getByRole('button', { name: 'Save report' }).click();
  await expect(page.getByText('Saved reports')).toBeVisible();
  await expect(page.getByText(/· text kept/)).toBeVisible();

  // leave and come back to a fresh page: the report is still there
  await page.reload();
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(project);
  await openScreen(page, 'Job');
  await page.getByRole('button', { name: /^Open report/ }).click();
  await expect(page.getByText('Saved', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Show the text' }).click();
  await expect(page.getByRole('region', { name: 'Analysed text' })).toContainText('El parque eólico necesita energía');

  await page.getByRole('button', { name: /^Delete report/ }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(page.getByText('Saved reports')).toHaveCount(0);
});
