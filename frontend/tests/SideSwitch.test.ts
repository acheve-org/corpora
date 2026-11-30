import { render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import SideSwitch from '../src/lib/ui/SideSwitch.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

const side = (id: number, lang: string, role: Corpus['role'], project_id: number | null = 7): Corpus => ({
  id, name: `c${id}`, lang, project_id, is_reference: role ? 0 : 1, role, docs: 1, tokens: 1,
});

/** Opens an address as a typed link would (the router follows hashchange). */
async function at(hash: string): Promise<void> {
  location.hash = hash;
  window.dispatchEvent(new HashChangeEvent('hashchange'));
  await tick();
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true, status: 200, statusText: 'OK', json: async () => ({ documents: 0, segments: 0, partners: [] }),
  })));
  projectStore.list = [project()];
  corpusStore.list = [side(1, 'es', 'source'), side(2, 'it', 'target'), side(9, 'es', null, null)];
  corpusStore.currentId = 1;
});
afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  location.hash = '';
});

const link = (name: string) => screen.getByRole('link', { name });

describe('SideSwitch', () => {
  it('links both sides with their language codes, the side in the URL current', async () => {
    await at('#/concordance?side=source');
    render(SideSwitch);
    expect(screen.getByRole('group', { name: 'Side' })).toBeInTheDocument();
    expect(link('Source · es')).toHaveAttribute('aria-current', 'page');
    expect(link('Target · it')).not.toHaveAttribute('aria-current');
    expect(link('Target · it')).toHaveAttribute('href', '#/concordance?side=target');
    expect(link('Source · es')).toHaveAttribute('href', '#/concordance?side=source');
  });

  it('follows the URL, not the working corpus', async () => {
    await at('#/frequency?side=target');
    render(SideSwitch);
    expect(link('Target · it')).toHaveAttribute('aria-current', 'page');
    expect(link('Source · es')).not.toHaveAttribute('aria-current');
  });

  it('marks neither side on a shared tool', async () => {
    await at('#/translations');
    render(SideSwitch);
    expect(link('Source · es')).not.toHaveAttribute('aria-current');
    expect(link('Target · it')).not.toHaveAttribute('aria-current');
  });

  it('falls back to Documents for a tool the other side does not have', async () => {
    await at('#/job?side=source');
    render(SideSwitch);
    expect(link('Target · it')).toHaveAttribute('href', '#/sources?side=target');
  });

  it('renders nothing when the working corpus has no project', () => {
    corpusStore.currentId = 9;
    render(SideSwitch);
    expect(screen.queryByRole('group')).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('renders nothing without a working corpus', () => {
    corpusStore.currentId = null;
    render(SideSwitch);
    expect(screen.queryByRole('link')).toBeNull();
  });
});
