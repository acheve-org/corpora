import { expect, test } from '@playwright/test';
import { area, openScreen, startProject } from './helpers';

const SOURCE = 'Colgamos la hamaca en la pared. La hamaca aguanta dos noches. La pared es alta.';

test('a dropped word is listed in its side\'s view and can be restored there', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const name = await startProject(page, 'Descartes');
  const projects: { name: string; source_corpus_id: number }[] = await (
    await page.request.get('/api/projects')
  ).json();
  const project = projects.find((p) => p.name === name)!;
  const added = await page.request.post(`/api/corpora/${project.source_corpus_id}/documents`, {
    data: { title: 'pared', text: SOURCE },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  await page.reload();

  await openScreen(page, 'Frequency list');
  await page.getByRole('button', { name: 'Show', exact: true }).click();
  const row = page.getByRole('row').filter({ hasText: 'hamaca' });
  await row.getByRole('button', { name: 'Drop' }).click();
  await expect(area(page, 'Source', 'Dropped words')).toHaveAccessibleName('Dropped words 1');

  await page.getByRole('link', { name: 'Dropped words (1)' }).click();
  await expect(page).toHaveURL(/#\/dropped\?side=source$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Dropped words' })).toBeVisible();
  await expect(area(page, 'Source', 'Dropped words')).toHaveAttribute('aria-current', 'page');

  // Narrow screens do not scroll sideways.
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(page.getByRole('button', { name: 'Restore hamaca' })).toBeAttached();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await page.setViewportSize({ width: 1280, height: 800 });

  await page.getByRole('button', { name: 'Restore hamaca' }).click();
  await expect(page.getByText('Nothing dropped yet')).toBeVisible();
  await expect(area(page, 'Source', 'Dropped words')).toHaveAccessibleName('Dropped words');
});
