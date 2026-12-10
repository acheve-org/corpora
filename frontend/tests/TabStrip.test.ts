import { fireEvent, render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TabStrip from '../src/lib/ui/TabStrip.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { go } from '../src/lib/router.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';
import { setLang } from '../src/lib/i18n';

let containerWidth = 10000;
let measured = 0;
let tabWidth = 100;
// Only observers watching an element hear about resizes, as in a browser.
let observers: { cb: ResizeObserverCallback; watching: boolean }[] = [];

beforeEach(() => {
  containerWidth = 10000;
  measured = 0;
  tabWidth = 100;
  observers = [];
  vi.stubGlobal('ResizeObserver', class {
    entry: { cb: ResizeObserverCallback; watching: boolean };
    constructor(cb: ResizeObserverCallback) { this.entry = { cb, watching: false }; observers.push(this.entry); }
    observe() { this.entry.watching = true; }
    disconnect() { this.entry.watching = false; }
    unobserve() { this.entry.watching = false; }
  });
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
    configurable: true,
    get() { measured++; return tabWidth; },
  });
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    // the tab row is the element whose width is usable; its parent is wider (side margins)
    get(this: HTMLElement) { return this.getAttribute('role') === 'group' ? containerWidth : containerWidth + 24; },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).offsetWidth;
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientWidth;
  corpusStore.aligned = false;
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  setLang('en');
  go('sources');
});

async function narrow(width: number) {
  containerWidth = width;
  observers.filter((o) => o.watching).forEach((o) => o.cb([], {} as ResizeObserver));
  await tick();
}

describe('TabStrip', () => {
  it('renders the tabs of step 3 on the Source side in a named group', async () => {
    go('concordance');
    render(TabStrip, { step: 'termbase' });
    await tick();
    const group = screen.getByRole('group', { name: 'Section screens' });
    expect(group).toBeInTheDocument();
    expect(screen.getAllByRole('link')).toHaveLength(10);
    expect(screen.getByRole('link', { name: 'Concordance' })).toHaveAttribute('href', '#/concordance?side=source');
    expect(screen.getAllByRole('link').map((a) => a.textContent?.trim()).slice(-3)).toEqual([
      'Related terms', 'Termbase', 'Translations',
    ]);
  });

  it('follows the row\'s width when it appears after a single-screen step', async () => {
    go('sources', { side: 'source' });
    const { rerender } = render(TabStrip, { step: 'texts' });
    await tick();
    expect(screen.queryByRole('group')).toBeNull();
    go('cloud', { side: 'source' });
    await rerender({ step: 'termbase' });
    await tick();
    await narrow(400);
    expect(screen.getByRole('button', { name: 'More' })).toBeInTheDocument();
    expect(screen.getAllByRole('link').map((a) => a.textContent?.trim())).toEqual(['Word cloud', 'Termbase', 'Translations']);
  });

  it('renders nothing for a single-screen step', () => {
    render(TabStrip, { step: 'texts' });
    expect(screen.queryByRole('group')).toBeNull();
  });

  it('marks only the active tab', async () => {
    go('keyness');
    render(TabStrip, { step: 'termbase' });
    await tick();
    const current = screen.getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page');
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent('Keyness');
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
  });

  async function overflowing() {
    go('cloud');
    render(TabStrip, { step: 'termbase' });
    await tick();
    await narrow(350);
  }

  it('folds tabs that do not fit into More and keeps the active one', async () => {
    await overflowing();
    const strip = screen.getByRole('group', { name: 'Section screens' });
    // 350 - More - the pinned Termbase and Translations leaves 50: only the active tool
    const names = screen.getAllByRole('link').map((a) => a.textContent?.trim());
    expect(names).toEqual(['Word cloud', 'Termbase', 'Translations']);
    expect(strip).toContainElement(screen.getByRole('link', { name: 'Word cloud' }));
    const more = screen.getByRole('button', { name: 'More' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    await fireEvent.click(more);
    expect(more).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('link', { name: 'Collocations' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Related terms' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Word cloud' })).toHaveLength(1);
  });

  it('Escape closes the popover and focuses More', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    await fireEvent.click(more);
    await fireEvent.keyDown(document, { key: 'Escape' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('link', { name: 'Collocations' })).toBeNull();
    expect(more).toHaveFocus();
  });

  it('a click outside closes the popover', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    await fireEvent.click(more);
    await fireEvent.pointerDown(document.body);
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('link', { name: 'Collocations' })).toBeNull();
  });

  it('fits tabs to the width of the tab row, not of its padded parent', async () => {
    go('concordance');
    render(TabStrip, { step: 'termbase' });
    await tick();
    // row 499: 99 left after More and the pinned shared tools, so no tool but the active one; the parent reports
    // 523, which would wrongly allow one more
    await narrow(499);
    expect(screen.getAllByRole('link').map((a) => a.textContent?.trim())).toEqual(['Concordance', 'Termbase', 'Translations']);
    await narrow(500);
    expect(screen.getAllByRole('link').map((a) => a.textContent?.trim())).toEqual(['Frequency list', 'Concordance', 'Termbase', 'Translations']);
  });

  it('re-measures when the language changes and folds when the new names are wider', async () => {
    go('concordance');
    render(TabStrip, { step: 'termbase' });
    await narrow(1250);
    expect(screen.getAllByRole('link')).toHaveLength(10);
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
    const before = measured;
    tabWidth = 200; // longer names arrive with the new language
    setLang('es');
    await tick();
    await tick();
    expect(measured).toBeGreaterThan(before);
    expect(screen.getAllByRole('link').length).toBeLessThan(10);
    expect(screen.getByRole('button', { name: 'Más' })).toBeInTheDocument();
  });

  it('focuses the active tab after choosing one from More', async () => {
    await overflowing();
    await fireEvent.click(screen.getByRole('button', { name: 'More' }));
    await fireEvent.click(screen.getByRole('link', { name: 'Collocations' }));
    await new Promise((r) => setTimeout(r, 20));
    await tick();
    expect(screen.getByRole('link', { name: 'Collocations' })).toHaveFocus();
  });

  it('renders More with the same tab class as a regular tab and no offset class', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    const regular = screen.getAllByRole('link')[0];
    expect(more.classList.contains('tab')).toBe(true);
    expect(regular.classList.contains('tab')).toBe(true);
    const extra = [...more.classList].filter((c) => c !== 'tab' && c !== 'more' && !c.startsWith('svelte-'));
    expect(extra).toEqual([]);
    expect(more.hasAttribute('style')).toBe(false);
    expect(more.parentElement?.classList.contains('morewrap')).toBe(true);
    expect(more.parentElement?.hasAttribute('style')).toBe(false);
  });

  it('does not announce the More popover as a menu', async () => {
    await overflowing();
    expect(screen.getByRole('button', { name: 'More' })).not.toHaveAttribute('aria-haspopup');
  });

  it('closes the popover when focus leaves it', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    await fireEvent.click(more);
    const link = screen.getByRole('link', { name: 'Collocations' });
    await fireEvent.focusOut(link, { relatedTarget: document.body });
    await tick();
    expect(more).toHaveAttribute('aria-expanded', 'false');
  });

  describe('step 3', () => {
    const side = (id: number, lang: string, role: Corpus['role']): Corpus => ({
      id, name: `c${id}`, lang, project_id: 7, is_reference: 0, role, docs: 1, tokens: 1,
    });
    let switchWidth = 0;

    beforeEach(() => {
      projectStore.list = [project()];
      corpusStore.list = [side(1, 'es', 'source'), side(2, 'it', 'target')];
      corpusStore.currentId = 1;
      switchWidth = 0;
      // The switch is measured with its box (it is not a tab): give it a width of its own.
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
        const width = this.classList.contains('side') ? switchWidth : 0;
        return { width, height: 0, x: 0, y: 0, top: 0, left: 0, right: width, bottom: 0, toJSON: () => ({}) } as DOMRect;
      });
    });
    afterEach(() => {
      vi.restoreAllMocks();
    });

    const row = () => screen.getByRole('group', { name: 'Section screens' });
    const tabNames = () =>
      [...row().querySelectorAll('a.tab')].map((a) => a.textContent?.trim());

    it('starts with the side switch, then the side\'s tools, a divider and the shared tools', async () => {
      go('concordance', { side: 'source' });
      render(TabStrip, { step: 'termbase' });
      await tick();
      const sw = screen.getByRole('group', { name: 'Side' });
      expect(row()).toContainElement(sw);
      expect(row().firstElementChild).toContainElement(sw);
      expect(screen.getByRole('link', { name: 'Source · es' })).toHaveAttribute('aria-current', 'page');
      const divider = row().querySelector('.divider');
      expect(divider).not.toBeNull();
      expect(divider).toHaveAttribute('aria-hidden', 'true');
      expect(divider?.nextElementSibling).toHaveTextContent('Termbase');
      expect(tabNames().slice(-3)).toEqual(['Related terms', 'Termbase', 'Translations']);
    });

    it('links the tools on the side shown, and the shared tools without one', async () => {
      go('concordance', { side: 'target', q: 'casa' });
      render(TabStrip, { step: 'termbase' });
      await tick();
      expect(tabNames()[0]).toBe('Documents');
      expect(screen.getByRole('link', { name: 'Concordance' })).toHaveAttribute('href', '#/concordance?side=target&q=casa');
      expect(screen.getByRole('link', { name: 'Frequency list' })).toHaveAttribute('href', '#/frequency?side=target');
      expect(screen.getByRole('link', { name: 'Termbase' })).toHaveAttribute('href', '#/termbase');
    });

    it('on a shared tool, shows the tools of the side last used, with neither side current', async () => {
      go('frequency', { side: 'target' });
      go('translations');
      render(TabStrip, { step: 'termbase' });
      await tick();
      expect(tabNames()[0]).toBe('Documents');
      expect(screen.getByRole('link', { name: 'Translations' })).toHaveAttribute('aria-current', 'page');
      expect(screen.getByRole('link', { name: 'Source · es' })).not.toHaveAttribute('aria-current');
      expect(screen.getByRole('link', { name: 'Target · it' })).not.toHaveAttribute('aria-current');
    });

    it('names the Target documents tab Documents, in every language', async () => {
      go('sources', { side: 'target' });
      render(TabStrip, { step: 'termbase' });
      await tick();
      expect(screen.getByRole('link', { name: 'Documents' })).toHaveAttribute('aria-current', 'page');
      expect(screen.getByRole('link', { name: 'Documents' })).toHaveAttribute('href', '#/sources?side=target');
      setLang('es');
      await tick();
      expect(screen.getByRole('link', { name: 'Documentos' })).toBeInTheDocument();
      setLang('it');
      await tick();
      expect(screen.getByRole('link', { name: 'Documenti' })).toBeInTheDocument();
    });

    it('measures the tabs again on a side switch (both sides have as many tools)', async () => {
      go('concordance', { side: 'source' });
      render(TabStrip, { step: 'termbase' });
      await tick();
      await tick();
      const before = measured;
      go('concordance', { side: 'target' });
      await tick();
      await tick();
      expect(tabNames()[0]).toBe('Documents');
      expect(measured).toBeGreaterThan(before);
    });

    it('never folds Termbase and Translations under More', async () => {
      go('cloud', { side: 'source' });
      render(TabStrip, { step: 'termbase' });
      await tick();
      await narrow(400);
      expect(tabNames()).toEqual(['Word cloud', 'Termbase', 'Translations']);
      await fireEvent.click(screen.getByRole('button', { name: 'More' }));
      expect(screen.getByRole('link', { name: 'Collocations' })).toBeInTheDocument();
      expect(screen.getAllByRole('link', { name: 'Termbase' })).toHaveLength(1);
    });

    it('keeps room for the switch on the same row', async () => {
      go('concordance', { side: 'source' });
      switchWidth = 100;
      render(TabStrip, { step: 'termbase' });
      await tick();
      // 700 - switch 100 - More 100 - shared 200 = 300: three tools, the active one last
      await narrow(700);
      expect(tabNames()).toEqual(['Frequency list', 'Concordance', 'Collocations', 'Termbase', 'Translations']);
      expect(row()).not.toHaveClass('stacked');
    });

    it('puts the switch on a row of its own when it leaves no room for the tabs', async () => {
      go('concordance', { side: 'source' });
      switchWidth = 250;
      render(TabStrip, { step: 'termbase' });
      await tick();
      // 450 - switch 250 = 200 < More + shared + active: stacked, so the tabs get the whole 450
      await narrow(450);
      expect(row()).toHaveClass('stacked');
      expect(tabNames()).toEqual(['Concordance', 'Termbase', 'Translations']);
      await narrow(550);
      expect(tabNames()).toEqual(['Frequency list', 'Concordance', 'Termbase', 'Translations']);
    });
  });
});
