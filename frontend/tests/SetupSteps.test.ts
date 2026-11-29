import { render, screen, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { loadLanguageNames } from '../src/lib/context.svelte';
import { setLang } from '../src/lib/i18n';
import type { SetupStep } from '../src/lib/setup.svelte';
import SetupSteps from '../src/lib/ui/SetupSteps.svelte';

async function setLanguages(l: Record<string, string>) {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, statusText: 'OK', json: async () => l })));
  await loadLanguageNames();
}

beforeEach(async () => {
  setLang('en');
  await setLanguages({ es: 'Spanish' });
});
afterEach(() => {
  setLang('en');
  vi.unstubAllGlobals();
});

const items = () => screen.getAllByRole('listitem');
const links = () => screen.queryAllByRole('link');
const title = (li: HTMLElement) => li.querySelector('.title')?.textContent;

describe('SetupSteps', () => {
  it('is an ordered list of the two steps: languages, then a project (no corpus step)', () => {
    const { container } = render(SetupSteps, { props: { step: 'project' } });
    expect(container.querySelector('ol')).not.toBeNull();
    expect(items().map(title)).toEqual(['Install at least two languages', 'Start a project']);
  });

  it('language with one installed: step 1 is current, shows (1 of 2) and links to Languages; step 2 is dimmed', () => {
    render(SetupSteps, { props: { step: 'language' } });
    const [one, two] = items();
    expect(title(one)).toBe('Install at least two languages (1 of 2)');
    expect(one).toHaveAttribute('aria-current', 'step');
    expect(one).toHaveAttribute('data-state', 'current');
    expect(within(one).getByRole('link', { name: 'Add language' })).toHaveAttribute('href', '#/languages');
    expect(two).toHaveAttribute('data-state', 'later');
    expect(two).not.toHaveAttribute('aria-current');
    expect(within(two).queryByText('done')).toBeNull();
    expect(links()).toHaveLength(1);
  });

  it('language with none installed reads (0 of 2)', async () => {
    await setLanguages({});
    render(SetupSteps, { props: { step: 'language' } });
    expect(title(items()[0])).toBe('Install at least two languages (0 of 2)');
  });

  it('project with three languages: step 1 is done (no count), step 2 is current and opens the New project dialog', async () => {
    await setLanguages({ es: 'Spanish', it: 'Italian', en: 'English' });
    render(SetupSteps, { props: { step: 'project' } });
    const [one, two] = items();
    expect(one).toHaveAttribute('data-state', 'done');
    expect(title(one)).toBe('Install at least two languages');
    expect(within(one).getByText('done')).toBeInTheDocument();
    expect(within(one).queryByRole('link')).toBeNull();
    expect(two).toHaveAttribute('aria-current', 'step');
    expect(within(two).getByRole('link', { name: 'New project' })).toHaveAttribute('href', '#/projects?new=1');
    expect(links()).toHaveLength(1);
  });

  it('every step shows its hint text', () => {
    render(SetupSteps, { props: { step: 'project' } });
    expect(screen.getByText('Install the language you translate from and the one you translate into.')).toBeInTheDocument();
    expect(screen.getByText('A project is one translation job, from one language into another.')).toBeInTheDocument();
  });

  it('is translated', () => {
    setLang('es');
    render(SetupSteps, { props: { step: 'language' } });
    expect(title(items()[0])).toBe('Instala al menos dos idiomas (1 de 2)');
  });

  it.each<SetupStep>(['language', 'project'])('%s: marks the done check glyph as decorative', (step) => {
    const { container } = render(SetupSteps, { props: { step } });
    for (const mark of container.querySelectorAll('.mark')) {
      expect(mark).toHaveAttribute('aria-hidden', 'true');
    }
  });
});
