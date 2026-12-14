import { fireEvent, render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TabStrip from '../src/lib/ui/TabStrip.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { go } from '../src/lib/router.svelte';
import { catalogues, setLang, type Lang } from '../src/lib/i18n';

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
  vi.stubGlobal(
    'ResizeObserver',
    class {
      entry: { cb: ResizeObserverCallback; watching: boolean };
      constructor(cb: ResizeObserverCallback) {
        this.entry = { cb, watching: false };
        observers.push(this.entry);
      }
      observe() {
        this.entry.watching = true;
      }
      disconnect() {
        this.entry.watching = false;
      }
      unobserve() {
        this.entry.watching = false;
      }
    },
  );
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
    configurable: true,
    get() {
      measured++;
      return tabWidth;
    },
  });
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    // the tab row is the element whose width is usable; its parent is wider (side margins)
    get(this: HTMLElement) {
      return this.getAttribute('role') === 'group' ? containerWidth : containerWidth + 24;
    },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).offsetWidth;
  delete (HTMLElement.prototype as unknown as Record<string, unknown>).clientWidth;
  corpusStore.aligned = false;
  setLang('en');
  go('sources');
});

async function narrow(width: number) {
  containerWidth = width;
  observers.filter((o) => o.watching).forEach((o) => o.cb([], {} as ResizeObserver));
  await tick();
}

describe('TabStrip', () => {
  const names = () => screen.getAllByRole('link').map((a) => a.textContent?.trim());

  it('renders the tabs of a step in a named group', async () => {
    go('languages');
    render(TabStrip, { step: 'settings' });
    await tick();
    expect(screen.getByRole('group', { name: 'Section screens' })).toBeInTheDocument();
    expect(names()).toEqual(['Languages', 'Projects', 'Backup and Trash']);
    expect(screen.getByRole('link', { name: 'Projects' })).toHaveAttribute('href', '#/projects');
  });

  it('renders nothing for step 2: its areas are in the rail', async () => {
    go('concordance');
    render(TabStrip, { step: 'termbase' });
    await tick();
    expect(screen.queryByRole('group')).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
  });

  it("follows the row's width when it appears after a single-screen step", async () => {
    go('sources', { side: 'source' });
    const { rerender } = render(TabStrip, { step: 'texts' });
    await tick();
    expect(screen.queryByRole('group')).toBeNull();
    go('trash');
    await rerender({ step: 'settings' });
    await tick();
    await narrow(250);
    expect(screen.getByRole('button', { name: 'More' })).toBeInTheDocument();
    expect(names()).toEqual(['Backup and Trash']);
  });

  it('renders nothing for a single-screen step', () => {
    render(TabStrip, { step: 'texts' });
    expect(screen.queryByRole('group')).toBeNull();
  });

  it('marks only the active tab', async () => {
    go('projects');
    render(TabStrip, { step: 'settings' });
    await tick();
    const current = screen.getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page');
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent('Projects');
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
  });

  // Three tabs of 100 and More at 100: at 250 there is room for one tab, the active one.
  async function overflowing() {
    go('trash');
    render(TabStrip, { step: 'settings' });
    await tick();
    await narrow(250);
  }

  it('folds tabs that do not fit into More and keeps the active one', async () => {
    await overflowing();
    const strip = screen.getByRole('group', { name: 'Section screens' });
    expect(names()).toEqual(['Backup and Trash']);
    expect(strip).toContainElement(screen.getByRole('link', { name: 'Backup and Trash' }));
    const more = screen.getByRole('button', { name: 'More' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    await fireEvent.click(more);
    expect(more).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('link', { name: 'Languages' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Backup and Trash' })).toHaveLength(1);
  });

  it('Escape closes the popover and focuses More', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    await fireEvent.click(more);
    await fireEvent.keyDown(document, { key: 'Escape' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('link', { name: 'Projects' })).toBeNull();
    expect(more).toHaveFocus();
  });

  it('a click outside closes the popover', async () => {
    await overflowing();
    const more = screen.getByRole('button', { name: 'More' });
    await fireEvent.click(more);
    await fireEvent.pointerDown(document.body);
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('link', { name: 'Projects' })).toBeNull();
  });

  it('fits tabs to the width of the tab row, not of its padded parent', async () => {
    go('languages');
    render(TabStrip, { step: 'settings' });
    await tick();
    // row 299: one tab beside More; the parent reports 323, which would wrongly allow all three
    await narrow(299);
    expect(names()).toEqual(['Languages']);
    await narrow(300);
    expect(names()).toEqual(['Languages', 'Projects', 'Backup and Trash']);
  });

  const extra = 'xx' as Lang;
  it('re-measures when the language changes and folds when the new names are wider', async () => {
    go('languages');
    render(TabStrip, { step: 'settings' });
    await narrow(450);
    expect(screen.getAllByRole('link')).toHaveLength(3);
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
    const before = measured;
    tabWidth = 200; // longer names arrive with the new language
    catalogues[extra] = { 'nav.more': 'Xx more' }; // English is the only language: make one up
    setLang(extra);
    await tick();
    await tick();
    expect(measured).toBeGreaterThan(before);
    expect(screen.getAllByRole('link').length).toBeLessThan(3);
    expect(screen.getByRole('button', { name: 'Xx more' })).toBeInTheDocument();
  });

  it('focuses the active tab after choosing one from More', async () => {
    await overflowing();
    await fireEvent.click(screen.getByRole('button', { name: 'More' }));
    await fireEvent.click(screen.getByRole('link', { name: 'Projects' }));
    await new Promise((r) => setTimeout(r, 20));
    await tick();
    expect(screen.getByRole('link', { name: 'Projects' })).toHaveFocus();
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
    const link = screen.getByRole('link', { name: 'Projects' });
    await fireEvent.focusOut(link, { relatedTarget: document.body });
    await tick();
    expect(more).toHaveAttribute('aria-expanded', 'false');
  });
});
