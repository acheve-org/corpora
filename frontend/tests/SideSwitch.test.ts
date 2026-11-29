import { fireEvent, render, screen } from '@testing-library/svelte';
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
});

const button = (name: string) => screen.getByRole('button', { name });

describe('SideSwitch', () => {
  it('shows both sides with their language codes, the current one pressed', () => {
    render(SideSwitch);
    expect(screen.getByRole('group', { name: 'Side' })).toBeInTheDocument();
    expect(button('Source · es')).toHaveAttribute('aria-pressed', 'true');
    expect(button('Target · it')).toHaveAttribute('aria-pressed', 'false');
  });

  it('clicking Target selects the target corpus', async () => {
    const select = vi.spyOn(corpusStore, 'select');
    render(SideSwitch);
    await fireEvent.click(button('Target · it'));
    await tick();
    expect(select).toHaveBeenCalledWith(2);
    expect(corpusStore.currentId).toBe(2);
    expect(button('Target · it')).toHaveAttribute('aria-pressed', 'true');
    expect(button('Source · es')).toHaveAttribute('aria-pressed', 'false');
    select.mockRestore();
  });

  it('clicking the current side does nothing', async () => {
    const select = vi.spyOn(corpusStore, 'select');
    render(SideSwitch);
    await fireEvent.click(button('Source · es'));
    expect(select).not.toHaveBeenCalled();
    select.mockRestore();
  });

  it('clears the document filter when the side changes', async () => {
    corpusStore.scope = { tags: 'law', type: '', from: '', to: '' };
    render(SideSwitch);
    await fireEvent.click(button('Target · it'));
    expect(corpusStore.scope.tags).toBe('');
  });

  it('renders nothing when the working corpus has no project', () => {
    corpusStore.currentId = 9;
    render(SideSwitch);
    expect(screen.queryByRole('group')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('renders nothing without a working corpus', () => {
    corpusStore.currentId = null;
    render(SideSwitch);
    expect(screen.queryByRole('button')).toBeNull();
  });
});
