import { render, screen, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PageHeader from '../src/lib/ui/PageHeader.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { go } from '../src/lib/router.svelte';
import { setLang } from '../src/lib/i18n';
import { projectStore } from '../src/lib/projects.svelte';
import { loadLanguageNames } from '../src/lib/context.svelte';
import { project } from './fixtures';

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: true,
    status: 200,
    statusText: 'OK',
    json: async () =>
      url.includes('/languages')
        ? { es: 'Spanish', it: 'Italian' }
        : url.includes('/facets')
        ? { tags: [], text_types: [], date_min: '', date_max: '' }
        : url.includes('/scope')
          ? { filtered: false, docs: 2, total_docs: 2, words: 10, total_words: 10 }
          : [],
  })));
  corpusStore.currentId = 1;
  corpusStore.clearScope();
  vi.stubGlobal('ResizeObserver', class {
    observe() {}
    disconnect() {}
    unobserve() {}
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.aligned = false;
  corpusStore.list = [];
  projectStore.list = [];
  setLang('en');
  go('sources');
});

const tabNames = () =>
  within(screen.getByRole('group', { name: 'Section screens' })).getAllByRole('link').map((a) => a.textContent?.trim());

describe('PageHeader', () => {
  it('shows the context band, a hidden title and no tab row on Concordance', async () => {
    go('concordance');
    render(PageHeader);
    await tick();
    expect(screen.getByRole('group', { name: 'Working in' })).toBeInTheDocument();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.getByRole('heading', { level: 1, name: 'Concordance' })).toHaveClass('sr-only');
    expect(screen.queryByRole('group', { name: 'Section screens' })).toBeNull();
  });

  it.each([
    ['concordance', 'Concordance', 'Explore'],
    ['projects', 'Projects', 'Settings'],
    ['languages', 'Languages', 'Settings'],
    ['termbase', 'Terms & translations', 'Terminology'],
    ['sources', 'Sources', 'Texts'],
    ['overview', 'Overview', 'Project'],
  ] as const)('on %s has one hidden h1 and no step label', async (id, title, area) => {
    go(id);
    render(PageHeader);
    await tick();
    const h1s = screen.getAllByRole('heading', { level: 1 });
    expect(h1s).toHaveLength(1);
    expect(h1s[0]).toHaveTextContent(title);
    expect(h1s[0]).toHaveClass('sr-only');
    expect(screen.getByRole('group', { name: 'Working in' })).toBeInTheDocument();
    expect(screen.queryByText(area)).toBeNull();
  });

  it('keeps the context header on Projects and Languages and Settings tab order', async () => {
    go('projects');
    render(PageHeader);
    await tick();
    expect(screen.getByRole('group', { name: 'Working in' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Projects' })).toBeInTheDocument();
    expect(tabNames()).toEqual(['Languages', 'Projects', 'Backup and Trash']);
    go('languages');
    await tick();
    expect(screen.getByRole('heading', { level: 1, name: 'Languages' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Working in' })).toBeInTheDocument();
  });

  it('has a title and no tab strip on single-screen steps', async () => {
    go('sources');
    render(PageHeader);
    await tick();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.queryByRole('group', { name: 'Section screens' })).toBeNull();
  });

  it('shows the Validate and Check text tabs in the Validate step', async () => {
    go('check');
    render(PageHeader);
    await tick();
    expect(screen.getByRole('heading', { level: 1, name: 'Check text' })).toBeInTheDocument();
    expect(tabNames()).toEqual(['Validate', 'Check text']);
  });

  it('follows the interface language', async () => {
    go('concordance');
    render(PageHeader);
    setLang('es');
    await tick();
    expect(screen.getByRole('heading', { level: 1 }).textContent).not.toBe('Concordance');
  });

  it('shows a back link and no tabs on the Add documents page', async () => {
    go('sources-add');
    render(PageHeader);
    await tick();
    expect(screen.getByRole('heading', { level: 1, name: 'Add documents' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Documents/ })).toHaveAttribute('href', '#/sources?side=source');
    expect(screen.queryByRole('group', { name: 'Section screens' })).not.toBeInTheDocument();
  });

  it('the back link keeps the side the page was opened with', async () => {
    go('sources-read', { doc: '7', side: 'target' });
    render(PageHeader);
    await tick();
    expect(screen.getByRole('link', { name: '← Documents' })).toHaveAttribute('href', '#/sources?side=target');
  });

  it('shows a back link and no tabs on the document reader', async () => {
    go('sources-read', { doc: '7' });
    render(PageHeader);
    await tick();
    expect(screen.getByRole('heading', { level: 1, name: 'Document' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Documents/ })).toHaveAttribute('href', '#/sources?side=source');
    expect(screen.queryByRole('group', { name: 'Section screens' })).not.toBeInTheDocument();
  });

  it.each([
    ['sources-add', {}],
    ['sources-read', { doc: '7' }],
  ] as const)('on the Target side, %s has the back link in place of the tabs', async (id, params) => {
    go(id, { ...params, side: 'target' });
    render(PageHeader);
    await tick();
    expect(screen.getByRole('link', { name: '← Documents' })).toHaveAttribute('href', '#/sources?side=target');
    expect(screen.queryByRole('group', { name: 'Section screens' })).not.toBeInTheDocument();
  });

  it('names the step-3 Target documents Documents in the hidden title (step 2 keeps Sources)', async () => {
    go('sources', { side: 'target' });
    render(PageHeader);
    await tick();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Documents');
    go('sources', { side: 'source' });
    await tick();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Sources');
  });

  it('has no back link on Sources', async () => {
    go('sources');
    render(PageHeader);
    await tick();
    expect(screen.queryByRole('link', { name: /Documents/ })).not.toBeInTheDocument();
  });

  describe('where you are', () => {
    const where = () => screen.queryByTestId('where');
    const band = () => screen.getByRole('group', { name: 'Working in' }).closest('.band');

    beforeEach(async () => {
      projectStore.list = [project({ id: 7, src_lang: 'es', tgt_lang: 'it' })];
      corpusStore.list = [
        { id: 1, name: 'c1', lang: 'es', project_id: 7, is_reference: 0, role: 'source', docs: 1, tokens: 1 },
      ];
      await loadLanguageNames();
    });

    it.each([
      ['frequency', 'source', 'source', 'Source analysis · Spanish › Frequency list'],
      ['sources', 'target', 'target', 'Target documents · Italian'],
      ['frequency', 'target', 'target', 'Target analysis · Italian › Frequency list'],
      ['candidates', 'target', 'target', 'Target terms · Italian'],
      ['dropped', 'source', 'source', 'Source dropped words · Spanish'],
      ['dropped', 'target', 'target', 'Target dropped words · Italian'],
      ['termbase', 'source', 'termbase', 'Termbase · es → it › Terms & translations'],
    ] as const)('names the place on %s (%s side)', async (id, side, group, line) => {
      go(id, { side });
      render(PageHeader);
      await tick();
      expect(where()?.textContent?.replace(/\s+/g, ' ').trim()).toBe(line);
      expect(where()).toHaveAttribute('data-group', group);
      expect(band()).toHaveAttribute('data-group', group);
    });

    it.each([
      ['validate', {}],
      ['sources', { side: 'source' }],
      ['sources-add', { side: 'source' }],
    ] as const)('has no line and no band colour outside step 3 (%s)', async (id, params) => {
      go(id, params);
      render(PageHeader);
      await tick();
      expect(where()).toBeNull();
      expect(band()).not.toHaveAttribute('data-group');
    });

    it.each(['sources-add', 'sources-read'] as const)('keeps the back row alone on the Target %s', async (id) => {
      go(id, { side: 'target' });
      render(PageHeader);
      await tick();
      expect(where()).toBeNull();
      expect(screen.getByRole('link', { name: '← Documents' })).toBeInTheDocument();
      expect(band()).toHaveAttribute('data-group', 'target');
    });

    it('has no line and no band colour without a project', async () => {
      projectStore.list = [];
      go('termbase');
      render(PageHeader);
      await tick();
      expect(where()).toBeNull();
      expect(band()).not.toHaveAttribute('data-group');
    });

    it('follows the interface language', async () => {
      setLang('es');
      go('frequency', { side: 'target' });
      render(PageHeader);
      await tick();
      expect(where()).toHaveTextContent(/^Análisis de destino · Italian ›/);
    });
  });

  describe('scope control', () => {
    const pill = () => screen.queryByRole('button', { name: /All documents|of .* documents/ });

    it.each(['concordance', 'frequency', 'keyness'] as const)('shows the pill in the context band on %s', async (id) => {
      go(id);
      render(PageHeader);
      await tick();
      expect(pill()).toBeInTheDocument();
      expect(screen.getByRole('group', { name: 'Working in' })).toBeInTheDocument();
    });

    it.each(['sources', 'termbase', 'languages', 'sources-add'] as const)('has no pill on %s', async (id) => {
      go(id);
      render(PageHeader);
      await tick();
      expect(pill()).toBeNull();
    });

    it('has no pill without a corpus', async () => {
      corpusStore.currentId = null;
      go('concordance');
      render(PageHeader);
      await tick();
      expect(pill()).toBeNull();
    });

    it('keeps the scope when moving between screens', async () => {
      corpusStore.scope.tags = 'wind';
      go('concordance');
      render(PageHeader);
      await tick();
      expect(screen.getByText('Tags: wind')).toBeInTheDocument();
      go('keyness');
      await tick();
      expect(screen.getByText('Tags: wind')).toBeInTheDocument();
    });
  });

  it('has Settings and Menu even with no project', () => {
    corpusStore.currentId = null;
    render(PageHeader);
    expect(screen.getByRole('link', { name: 'Settings' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();
  });
});
