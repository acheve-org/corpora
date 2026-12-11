import { render, screen, within } from '@testing-library/svelte';
import { createRawSnippet, tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ContextHeader from '../src/lib/ui/ContextHeader.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { loadLanguageNames } from '../src/lib/context.svelte';
import { go } from '../src/lib/router.svelte';
import { progressStore } from '../src/lib/progress.svelte';
import { setLang } from '../src/lib/i18n';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

const corpus = (id: number, name: string, project_id: number | null, role: Corpus['role'], lang = 'es'): Corpus => ({
  id, name, lang, project_id, is_reference: role ? 0 : 1, role, docs: 1, tokens: 1,
});

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (u: string) => ({
    ok: true, status: 200, statusText: 'OK',
    json: async () => (String(u).includes('/parallel') ? { documents: 0, segments: 0, partners: [] } : { es: 'Spanish', it: 'Italian' }),
  })));
  await loadLanguageNames();
  projectStore.list = [
    project({ id: 7, name: 'Acme', source_corpus_id: 1, target_corpus_id: 2 }),
    project({ id: 8, name: 'Bolt', source_corpus_id: 3, target_corpus_id: 4 }),
  ];
  corpusStore.list = [
    corpus(1, 'Acme · source', 7, 'source'), corpus(2, 'Acme · target', 7, 'target', 'it'),
    corpus(3, 'Bolt · source', 8, 'source'), corpus(4, 'Bolt · target', 8, 'target', 'it'),
    corpus(5, 'RefCorpus', null, null),
  ];
  corpusStore.currentId = 1;
  corpusStore.aligned = false;
  go('sources');
});
afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.currentId = null;
  corpusStore.aligned = false;
  go('sources');
});

const change = () => screen.getByRole('link', { name: 'Change project' });

describe('ContextHeader', () => {
  it('shows Working in, the project name and its pair, not the corpus name', () => {
    render(ContextHeader);
    const group = screen.getByRole('group', { name: 'Working in' });
    expect(within(group).getByText('Working in')).toBeInTheDocument();
    expect(within(group).getByText('Acme')).toBeInTheDocument();
    expect(within(group).getByText('es → it')).toHaveAttribute('title', 'Spanish → Italian');
    expect(group).not.toHaveTextContent('Acme · source');
  });

  it('has no side switch: it lives in step 3\'s tab row', () => {
    render(ContextHeader);
    expect(screen.queryByRole('group', { name: 'Side' })).toBeNull();
    expect(screen.queryByRole('link', { name: /^Source · / })).toBeNull();
  });

  it('has no corpus dropdown', () => {
    render(ContextHeader);
    expect(document.querySelector('button[aria-expanded]')).toBeNull();
  });

  it('Change project goes to Projects, with a switch icon', () => {
    render(ContextHeader);
    expect(change()).toHaveAttribute('href', '#/projects');
    expect(change().querySelector('svg[data-icon="switch"]')).not.toBeNull();
    expect(change()).not.toHaveAttribute('aria-current');
  });

  it('Change project is the current page on Projects', async () => {
    render(ContextHeader);
    go('projects');
    await tick();
    expect(change()).toHaveAttribute('aria-current', 'page');
  });

  it('shows an aligned badge only when the corpus is aligned', async () => {
    render(ContextHeader);
    expect(screen.queryByText(/^aligned$/i)).toBeNull();
    corpusStore.aligned = true;
    await tick();
    expect(screen.getByText(/^aligned$/i)).toBeInTheDocument();
  });

  it('offers to choose a project when none is selected', () => {
    corpusStore.currentId = null;
    render(ContextHeader);
    expect(screen.getByText('No project selected')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Choose a project' })).toHaveAttribute('href', '#/projects');
    expect(screen.queryByRole('link', { name: 'Change project' })).toBeNull();
    expect(screen.queryByRole('group', { name: 'Side' })).toBeNull();
  });

  it('a corpus outside any project counts as no project selected', () => {
    corpusStore.currentId = 5;
    render(ContextHeader);
    expect(screen.getByText('No project selected')).toBeInTheDocument();
    expect(screen.queryByText('RefCorpus')).toBeNull();
  });

  it('the Choose a project link is the current page on Projects', async () => {
    corpusStore.currentId = null;
    render(ContextHeader);
    const choose = screen.getByRole('link', { name: 'Choose a project' });
    expect(choose).not.toHaveAttribute('aria-current');
    go('projects');
    await tick();
    expect(choose).toHaveAttribute('aria-current', 'page');
  });

  it('renders its children', () => {
    const children = createRawSnippet(() => ({ render: () => '<span>scope here</span>' }));
    render(ContextHeader, { props: { children } });
    expect(screen.getByText('scope here')).toBeInTheDocument();
  });

  it('long project names keep their full text in a title', () => {
    const long = 'x'.repeat(120);
    projectStore.list = [project({ id: 7, name: long })];
    render(ContextHeader);
    expect(screen.getByText(long)).toHaveAttribute('title', long);
  });

  describe('step-3 progress', () => {
    beforeEach(() => {
      progressStore.settled = 12345;
      progressStore.total = 56789;
      progressStore.loaded = true;
    });
    afterEach(() => {
      setLang('en');
      progressStore.settled = 0;
      progressStore.total = 0;
      progressStore.loaded = false;
    });

    it('shows how many entries are settled, with a bar, on step 3 only', async () => {
      go('concordance', { side: 'target' });
      render(ContextHeader);
      expect(screen.getByText('12,345 of 56,789 settled')).toBeInTheDocument();
      expect(screen.getByTestId('step-progress').querySelector('.bar')).toHaveAttribute('aria-hidden', 'true');
      go('termbase');
      await tick();
      expect(screen.getByText('12,345 of 56,789 settled')).toBeInTheDocument();
      go('validate');
      await tick();
      expect(screen.queryByText(/settled/)).toBeNull();
      go('sources', { side: 'source' });
      await tick();
      expect(screen.queryByText(/settled/)).toBeNull();
    });

    it('not with an empty termbase (no "0 of 0 settled")', () => {
      progressStore.settled = 0;
      progressStore.total = 0;
      go('termbase');
      render(ContextHeader);
      expect(screen.queryByTestId('step-progress')).toBeNull();
      expect(screen.queryByText(/settled/)).toBeNull();
    });

    it('in the interface language, and not before the totals are known', async () => {
      go('termbase');
      setLang('es');
      render(ContextHeader);
      expect(screen.getByText(/12\.345 .* 56\.789/)).toBeInTheDocument();
      progressStore.loaded = false;
      await tick();
      expect(screen.queryByTestId('step-progress')).toBeNull();
    });
  });
});
