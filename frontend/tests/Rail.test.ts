import { render, screen, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Rail from '../src/lib/ui/Rail.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { route, go } from '../src/lib/router.svelte';
import { setLang } from '../src/lib/i18n';
import { progressStore } from '../src/lib/progress.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { project } from './fixtures';

afterEach(() => {
  setLang('en');
  corpusStore.aligned = false;
  corpusStore.loaded = false;
  progressStore.settled = 0;
  progressStore.total = 0;
  progressStore.loaded = false;
  go('sources');
});

describe('Rail', () => {
  it('is a nav landmark with the four steps and Settings, in order, with their numbers', () => {
    render(Rail);
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument();
    const links = screen.getAllByRole('link');
    expect(links.map((a) => a.getAttribute('title'))).toEqual(['Project', 'Texts', 'Terminology', 'Validate', 'Settings']);
    expect(links.map((a) => a.querySelector('[data-step-n]')?.textContent?.trim() ?? null)).toEqual([
      '1', '2', '3', '4', null,
    ]);
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();
  });

  it('every rail entry has an accessible name and a visible label', () => {
    render(Rail);
    for (const name of ['Project', 'Texts', 'Terminology', 'Validate', 'Settings']) {
      const link = screen.getByRole('link', { name });
      expect(link.querySelector('.label')?.textContent?.trim()).toBe(name);
      expect(link).toHaveAttribute('title', name);
      expect(link.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    }
    expect(screen.getByRole('button', { name: 'Menu' }).textContent?.trim()).toBe('Menu');
  });

  it('names step 3 Terminology, in every language', async () => {
    render(Rail);
    const step3 = () => screen.getAllByRole('link')[2];
    expect(step3()).toHaveAttribute('title', 'Terminology');
    setLang('es');
    await tick();
    expect(step3()).toHaveAttribute('title', 'Terminología');
    setLang('it');
    await tick();
    expect(step3()).toHaveAttribute('title', 'Terminologia');
  });

  it('shows the tree under step 3 only while step 3 is open', async () => {
    go('sources');
    render(Rail);
    expect(screen.queryByRole('group', { name: 'Termbase' })).toBeNull();
    go('termbase');
    await tick();
    const tree = screen.getByRole('group', { name: 'Termbase' });
    const nav = screen.getByRole('navigation', { name: 'Main navigation' });
    expect(nav).toContainElement(tree);
    const step3 = screen.getByRole('link', { name: 'Terminology' });
    expect(step3.compareDocumentPosition(tree) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tree.compareDocumentPosition(screen.getByRole('link', { name: 'Validate' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('does not keep reloading language names for a code the API lacks', async () => {
    const f = vi.fn(async (u: string) => ({
      ok: true, status: 200, statusText: 'OK',
      json: async () => (String(u) === '/api/languages' ? { es: 'Spanish' } : []),
    }));
    vi.stubGlobal('fetch', f);
    corpusStore.list = [{ id: 1, name: 'a', lang: 'zz', project_id: null, is_reference: 0, role: null, docs: 1, tokens: 1 }];
    corpusStore.currentId = 1;
    render(Rail);
    await new Promise((r) => setTimeout(r, 50));
    const n = f.mock.calls.filter((c) => String(c[0]) === '/api/languages').length;
    await new Promise((r) => setTimeout(r, 50));
    expect(f.mock.calls.filter((c) => String(c[0]) === '/api/languages').length).toBe(n);
    expect(n).toBeLessThanOrEqual(2);
    corpusStore.currentId = null;
    vi.unstubAllGlobals();
  });

  const steps = () => screen.getAllByRole('link').filter((a) => a.hasAttribute('title'));
  const activeSteps = () => steps().filter((a) => a.hasAttribute('aria-current'));

  it('marks only the active step, and step 3 as the branch holding the current page', () => {
    go('keyness');
    render(Rail);
    expect(activeSteps()).toHaveLength(1);
    expect(activeSteps()[0]).toHaveAttribute('title', 'Terminology');
    expect(activeSteps()[0]).toHaveAttribute('aria-current', 'true');
    const pages = screen.getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page');
    expect(pages.map((a) => a.textContent?.trim())).toEqual(['Keyness']);
  });

  it('files the documents under Texts on the Source side and under Terminology on the Target side', async () => {
    go('sources');
    render(Rail);
    expect(activeSteps()[0]).toHaveAttribute('title', 'Texts');
    expect(activeSteps()[0]).toHaveAttribute('aria-current', 'page');
    go('sources', { side: 'target' });
    await tick();
    expect(activeSteps()[0]).toHaveAttribute('title', 'Terminology');
    go('check');
    await tick();
    expect(activeSteps()[0]).toHaveAttribute('title', 'Validate');
  });

  it('a step links to its last used screen with its last search', () => {
    go('concordance', { q: 'x' });
    go('validate');
    render(Rail);
    expect(screen.getByRole('link', { name: 'Terminology' })).toHaveAttribute('href', '#/concordance?q=x&side=source');
    expect(screen.getByRole('link', { name: 'Validate' })).toHaveAttribute('href', '#/validate');
    expect(screen.getByRole('link', { name: 'Project' })).toHaveAttribute('href', '#/overview');
    expect(screen.getByRole('link', { name: 'Texts' })).toHaveAttribute('href', '#/sources?side=source');
    expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '#/languages');
  });

  it('a step whose last screen is hidden links to its first visible tab', () => {
    go('equivalents');
    go('validate');
    corpusStore.aligned = false;
    render(Rail);
    expect(screen.getByRole('link', { name: 'Terminology' })).toHaveAttribute('href', '#/frequency?side=source');
  });

  it('the first visible tab keeps the side step 3 was last on', () => {
    go('equivalents', { side: 'target' });
    go('validate');
    corpusStore.aligned = false;
    render(Rail);
    expect(screen.getByRole('link', { name: 'Terminology' })).toHaveAttribute('href', '#/sources?side=target');
  });

  it('an old Source candidates address lands on Entries', async () => {
    corpusStore.loaded = true;
    go('candidates', { side: 'source' });
    render(Rail);
    await tick();
    expect(window.location.hash).toBe('#/termbase');
  });

  it('keeps Target candidates', async () => {
    corpusStore.loaded = true;
    go('candidates', { side: 'target' });
    render(Rail);
    await tick();
    expect(window.location.hash).toBe('#/candidates?side=target');
  });

  describe('step marks', () => {
    afterEach(() => {
      corpusStore.list = [];
      corpusStore.currentId = null;
      projectStore.list = [];
    });

    it('a done step shows the tick and a "done" for screen readers; step 3 shows how far it is', () => {
      projectStore.list = [project({ id: 7, source_docs: 0 })];
      corpusStore.list = [{ id: 1, name: 'a', lang: 'es', project_id: 7, is_reference: 0, role: 'source', docs: 0, tokens: 0 }];
      corpusStore.currentId = 1;
      progressStore.settled = 41;
      progressStore.total = 57;
      progressStore.loaded = true;
      render(Rail);
      const step1 = screen.getByRole('link', { name: /^Project/ });
      expect(step1.querySelector('[data-step-done]')).not.toBeNull();
      expect(step1.querySelector('[data-step-n]')?.textContent?.trim()).toBe('');
      const sr = [...step1.querySelectorAll('.sr-only')].map((e) => e.textContent?.trim());
      expect(sr).toEqual(['done']);
      const step2 = screen.getByRole('link', { name: 'Texts' });
      expect(step2.querySelector('[data-step-done]')).toBeNull();
      expect(step2.querySelector('[data-step-n]')?.textContent?.trim()).toBe('2');
      const bar = within(screen.getByRole('link', { name: /^Terminology/ })).getByRole('progressbar');
      expect(bar).toHaveAttribute('aria-valuenow', '41');
      expect(bar).toHaveAttribute('aria-valuemax', '57');
      expect(bar).toHaveAccessibleName('41 of 57 settled');
      expect(screen.getByRole('link', { name: /^Terminology/ })).toHaveAccessibleName('Terminology 41 of 57 settled');
      expect(step1).toHaveAccessibleName('Project done');
    });

    it('step 3 is ticked once every entry is settled, without a progress mark', () => {
      projectStore.list = [project({ id: 7 })];
      corpusStore.list = [{ id: 1, name: 'a', lang: 'es', project_id: 7, is_reference: 0, role: 'source', docs: 0, tokens: 0 }];
      corpusStore.currentId = 1;
      progressStore.settled = 57;
      progressStore.total = 57;
      progressStore.loaded = true;
      render(Rail);
      const step3 = screen.getByRole('link', { name: /^Terminology/ });
      expect(step3.querySelector('[data-step-done]')).not.toBeNull();
      expect(within(step3).queryByRole('progressbar')).toBeNull();
    });

    it('no progress mark before the totals are known, or with an empty termbase', () => {
      render(Rail);
      expect(screen.queryByRole('progressbar')).toBeNull();
    });
  });

  describe('Equivalents redirect', () => {
    it('keeps a deep link while loading, then while aligned turns true', async () => {
      go('equivalents');
      render(Rail);
      await tick();
      expect(route.screen).toBe('equivalents');
      corpusStore.aligned = true;
      corpusStore.loaded = true;
      await tick();
      expect(route.screen).toBe('equivalents');
    });

    it('redirects to concordance once loaded with aligned=false', async () => {
      go('equivalents');
      render(Rail);
      corpusStore.loaded = true;
      await tick();
      expect(route.screen).toBe('concordance');
    });

    it('redirects after switching to a non-aligned corpus', async () => {
      vi.stubGlobal('fetch', vi.fn(async (u: string) => ({
        ok: true, status: 200, statusText: 'OK',
        json: async () => (String(u) === '/api/projects' ? [] : { documents: String(u).includes('/1/') ? 2 : 0, segments: 0, partners: [] }),
      })));
      corpusStore.list = [
        { id: 1, name: 'a', lang: 'es', project_id: null, is_reference: 0, role: null, docs: 1, tokens: 1 },
        { id: 2, name: 'b', lang: 'es', project_id: null, is_reference: 0, role: null, docs: 1, tokens: 1 },
      ];
      await corpusStore.select(1);
      go('equivalents');
      render(Rail);
      await tick();
      expect(route.screen).toBe('equivalents');
      await corpusStore.select(2);
      await tick();
      expect(route.screen).toBe('concordance');
      vi.unstubAllGlobals();
    });
  });
});
