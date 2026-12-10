import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Rail from '../src/lib/ui/Rail.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { route, go } from '../src/lib/router.svelte';
import { setLang } from '../src/lib/i18n';
import { progressStore } from '../src/lib/progress.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { __setViewportForTests } from '../src/lib/viewport.svelte';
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

  it('an old Source candidates address lands on Terms & translations', async () => {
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

  describe('below 900px', () => {
    beforeEach(() => __setViewportForTests({ stacked: true }));
    afterEach(() => __setViewportForTests({ stacked: false }));

    const step3 = () => screen.getByRole('link', { name: 'Terminology' });
    const tree = () => screen.queryByRole('group', { name: 'Termbase' });
    /** Open over the page. */
    const isOver = () => document.querySelector('.rail')!.classList.contains('over');

    /** Opens the rail over the page from step 3. */
    async function open(): Promise<void> {
      await fireEvent.click(step3());
      await waitFor(() => expect(tree()).not.toBeNull());
    }

    it('narrow: no tree until step 3 is chosen', async () => {
      go('keyness');
      render(Rail);
      expect(tree()).toBeNull();
      expect(isOver()).toBe(false);
      await open();
      expect(isOver()).toBe(true);
      // Not a disclosure: step 3 again keeps it open, so it announces no expanded state.
      expect(step3()).not.toHaveAttribute('aria-expanded');
      await fireEvent.click(step3());
      await new Promise((r) => setTimeout(r, 10));
      expect(tree()).not.toBeNull();
    });

    it('narrow: the other steps only navigate', async () => {
      go('keyness');
      render(Rail);
      await fireEvent.click(screen.getByRole('link', { name: 'Validate' }));
      await waitFor(() => expect(route.screen).toBe('validate'));
      expect(tree()).toBeNull();
      expect(isOver()).toBe(false);
    });

    it('narrow: choosing a tool closes the rail', async () => {
      go('keyness');
      render(Rail);
      await open();
      const tool = screen.getByRole('link', { name: 'Collocations' });
      tool.focus();
      await fireEvent.click(tool);
      await waitFor(() => expect(tree()).toBeNull());
      // The link still navigated: it was not removed before the browser followed it.
      await waitFor(() => expect(route.screen).toBe('collocations'));
    });

    it('narrow: an Analysis that opens its branch keeps the rail, so a tool is one opening away', async () => {
      go('termbase');
      render(Rail);
      await open();
      const source = () => within(screen.getByRole('group', { name: /^Source/ }));
      await fireEvent.click(source().getByRole('link', { name: 'Analysis' }));
      await waitFor(() => expect(source().getByRole('link', { name: 'Collocations' })).toBeInTheDocument());
      await new Promise((r) => setTimeout(r, 10));
      expect(tree()).not.toBeNull();
      await fireEvent.click(source().getByRole('link', { name: 'Collocations' }));
      await waitFor(() => expect(tree()).toBeNull());
    });

    it('narrow: an Analysis whose branch is already open closes the rail', async () => {
      go('keyness');
      render(Rail);
      await open();
      await fireEvent.click(within(screen.getByRole('group', { name: /^Source/ })).getByRole('link', { name: 'Analysis' }));
      await waitFor(() => expect(tree()).toBeNull());
    });

    it('narrow: leaving step 3 by the address (Back, Forward) closes the rail', async () => {
      go('keyness');
      render(Rail);
      await open();
      go('validate');
      await tick();
      expect(isOver()).toBe(false);
    });

    it('narrow: step 3 chosen from another step opens the rail', async () => {
      go('validate');
      render(Rail);
      await open();
      expect(isOver()).toBe(true);
    });

    it('narrow: choosing another step closes the rail', async () => {
      go('keyness');
      render(Rail);
      await open();
      await fireEvent.click(screen.getByRole('link', { name: 'Texts' }));
      await waitFor(() => expect(isOver()).toBe(false));
    });

    it('narrow: Escape closes it and focuses step 3', async () => {
      go('keyness');
      render(Rail);
      await open();
      screen.getByRole('link', { name: 'Collocations' }).focus();
      await fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
      expect(tree()).toBeNull();
      expect(step3()).toHaveFocus();
    });

    it('narrow: a click outside closes it, one inside does not', async () => {
      go('keyness');
      render(Rail);
      await open();
      await fireEvent.pointerDown(screen.getByRole('navigation', { name: 'Main navigation' }));
      expect(tree()).not.toBeNull();
      await fireEvent.pointerDown(document.body);
      expect(tree()).toBeNull();
    });

    it('narrow: Escape in the open Menu closes only the Menu', async () => {
      go('keyness');
      render(Rail);
      await open();
      const menu = screen.getByRole('button', { name: 'Menu' });
      menu.focus();
      await fireEvent.click(menu);
      await fireEvent.keyDown(menu, { key: 'Escape' });
      expect(menu).toHaveAttribute('aria-expanded', 'false');
      expect(menu).toHaveFocus();
      expect(tree()).not.toBeNull();
    });

    it('narrow: short labels, full names', async () => {
      go('keyness');
      render(Rail);
      for (const [lang, short, full] of [
        ['en', 'Terms', 'Terminology'],
        ['es', 'Términos', 'Terminología'],
        ['it', 'Termini', 'Terminologia'],
      ] as const) {
        setLang(lang);
        await tick();
        const link = screen.getByRole('link', { name: full });
        expect(link).toHaveAttribute('title', full);
        expect(link.querySelector('.label')?.textContent?.trim()).toBe(short);
        expect(link.querySelector('.label')).toHaveAttribute('aria-hidden', 'true');
      }
      // The full rail shows the full name.
      setLang('en');
      await tick();
      await open();
      expect(step3().querySelector('.label')?.textContent?.trim()).toBe('Terminology');
    });

    it('narrow: widening the window forgets the open rail', async () => {
      go('keyness');
      render(Rail);
      await open();
      __setViewportForTests({ stacked: false });
      await tick();
      expect(isOver()).toBe(false);
      __setViewportForTests({ stacked: true });
      await tick();
      expect(tree()).toBeNull();
    });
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
