import { render, screen, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import StepTree from '../src/lib/ui/StepTree.svelte';
import {
  removeCandidates, sendToCandidates, STOPLIST_CHANGED, syncBasket, type Candidate,
} from '../src/lib/candidates.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { setLang } from '../src/lib/i18n';
import { progressStore } from '../src/lib/progress.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go } from '../src/lib/router.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

const side = (id: number, lang: string, role: Corpus['role']): Corpus => ({
  id, name: `c${id}`, lang, project_id: 7, is_reference: 0, role, docs: 1, tokens: 1,
});
const candidate = (item: string): Candidate => ({
  item, pos: 'NOUN', origin: 'keyness', measure: 'frequency', score: null, freq: 1, example: '',
});

beforeEach(() => {
  localStorage.clear();
  projectStore.list = [project({ target_docs: 31 })];
  corpusStore.list = [side(1, 'es', 'source'), side(2, 'it', 'target')];
  corpusStore.currentId = 1;
});

afterEach(() => {
  setLang('en');
  go('sources');
  corpusStore.list = [];
  corpusStore.currentId = null;
  syncBasket();
  projectStore.list = [];
  progressStore.settled = 0;
  progressStore.total = 0;
  progressStore.used = [];
  localStorage.clear();
});

const group = (name: string) => within(screen.getByRole('group', { name }));
const current = () => screen.getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page');
const names = (name: string) => group(name).getAllByRole('link').map((a) => a.textContent!.trim());

describe('StepTree', () => {
  it('groups the areas by side', () => {
    go('frequency', { side: 'source' });
    render(StepTree);
    expect(names('Source · es')).toEqual([
      'Analysis', 'Frequency list', 'Concordance', 'Collocations', 'N-grams', 'Dispersion plot', 'Keyness',
      'Word cloud', 'Related terms', 'Dropped words',
    ]);
    expect(group('Target · it').getAllByRole('link')).toHaveLength(4); // closed analysis
    expect(group('Termbase').getByRole('link', { name: 'Terms & translations' })).toHaveAttribute('href', '#/termbase');
  });

  it('nests the tools in the current analysis area, as lists', () => {
    go('concordance', { side: 'target' });
    render(StepTree);
    const analysis = group('Target · it').getByRole('link', { name: 'Analysis' });
    const nested = within(analysis.closest('li')!).getByRole('list');
    expect(within(nested).getAllByRole('listitem')).toHaveLength(8);
    expect(names('Source · es')).toEqual(['Analysis', 'Dropped words']);
  });

  it('marks only the current place', async () => {
    go('keyness', { side: 'target' });
    render(StepTree);
    expect(current()).toHaveLength(1);
    expect(current()[0]).toHaveTextContent('Keyness');
    expect(group('Target · it').getByRole('link', { name: 'Keyness' })).toBe(current()[0]);
    go('candidates', { side: 'target' });
    await tick();
    expect(current().map((a) => a.textContent!.trim())).toEqual(['Terms']);
    go('termbase');
    await tick();
    expect(current().map((a) => a.textContent!.trim())).toEqual(['Terms & translations']);
  });

  it('marks the Analysis entry for a tool it does not list', () => {
    go('equivalents', { side: 'source' });
    render(StepTree);
    expect(current().map((a) => a.textContent!.trim())).toEqual(['Analysis']);
  });

  it.each(['sources-read', 'sources-add', 'sources'] as const)('marks Documents on %s', (id) => {
    go(id, { side: 'target', doc: '1' });
    render(StepTree);
    expect(current()).toHaveLength(1);
    expect(current()[0]).toHaveAccessibleName('Documents 31');
  });

  it('shows the counts', () => {
    localStorage.setItem('corpora.candidates.7.it', JSON.stringify([candidate('a'), candidate('b')]));
    progressStore.settled = 41;
    progressStore.total = 57;
    go('termbase');
    render(StepTree);
    expect(group('Target · it').getByRole('link', { name: 'Documents 31' })).toBeInTheDocument();
    expect(group('Target · it').getByRole('link', { name: 'Terms 2' })).toHaveAttribute('href', '#/candidates?side=target');
    expect(group('Termbase').getByRole('link', { name: 'Terms & translations 41/57' })).toBeInTheDocument();
  });

  it('has one Termbase link, with how many are settled', () => {
    progressStore.settled = 1;
    progressStore.total = 2;
    go('termbase');
    render(StepTree);
    expect(group('Termbase').getAllByRole('link')).toHaveLength(1);
    expect(group('Termbase').getByRole('link', { name: 'Terms & translations 1/2' })).toHaveAttribute('href', '#/termbase');
  });

  it('follows the words waiting as they are added and removed', async () => {
    corpusStore.currentId = 2;
    syncBasket();
    go('termbase');
    render(StepTree);
    expect(group('Target · it').getByRole('link', { name: 'Terms' })).toBeInTheDocument();
    sendToCandidates([candidate('a')]);
    await tick();
    expect(group('Target · it').getByRole('link', { name: 'Terms 1' })).toBeInTheDocument();
    removeCandidates(['a']);
    await tick();
    expect(group('Target · it').getByRole('link', { name: 'Terms' })).toBeInTheDocument();
  });

  it('counts only the words not used as a translation yet', async () => {
    localStorage.setItem('corpora.candidates.7.it', JSON.stringify([candidate('Imbracatura'), candidate('rinvio')]));
    progressStore.used = ['imbracatura'];
    go('termbase');
    render(StepTree);
    expect(group('Target · it').getByRole('link', { name: 'Terms 1' })).toBeInTheDocument();
    progressStore.used = ['imbracatura', 'rinvio'];
    await tick();
    expect(group('Target · it').getByRole('link', { name: 'Terms' })).toBeInTheDocument();
  });

  it.each(['{', 'null', '{"length":3}'])('survives damaged storage (%s)', (raw) => {
    localStorage.setItem('corpora.candidates.7.it', raw);
    go('termbase');
    render(StepTree);
    expect(group('Target · it').getByRole('link', { name: 'Terms' })).toBeInTheDocument();
  });

  it('counts each side\'s dropped words, and follows the stop list', async () => {
    let source = [{ term: 'plazo', created: '' }, { term: 'obra', created: '' }];
    vi.stubGlobal('fetch', async (path: string) => ({
      ok: true, status: 200, statusText: 'ok', json: async () => (path.includes('/corpora/1/') ? source : []),
    }));
    go('dropped', { side: 'target' });
    render(StepTree);
    expect(await group('Source · es').findByRole('link', { name: 'Dropped words 2' })).toHaveAttribute(
      'href',
      '#/dropped?side=source',
    );
    expect(current()).toHaveLength(1);
    expect(group('Target · it').getByRole('link', { name: 'Dropped words' })).toBe(current()[0]);
    source = [...source, { term: 'fianza', created: '' }];
    window.dispatchEvent(new CustomEvent(STOPLIST_CHANGED));
    expect(await group('Source · es').findByRole('link', { name: 'Dropped words 3' })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it('works with no project', () => {
    projectStore.list = [];
    corpusStore.list = [];
    corpusStore.currentId = null;
    go('termbase');
    render(StepTree);
    expect(screen.getAllByRole('group')).toHaveLength(3);
    expect(names('Source')).toEqual(['Analysis', 'Dropped words']);
    expect(names('Target')).toEqual(['Documents', 'Analysis', 'Terms', 'Dropped words']);
    expect(names('Termbase')).toEqual(['Terms & translations']);
  });

  it('follows the interface language', async () => {
    go('termbase');
    render(StepTree);
    setLang('es');
    await tick();
    expect(names('Base terminológica')).toEqual(['Términos y traducciones']);
    expect(names('Destino · it')).toEqual(['Documentos 31', 'Análisis', 'Términos', 'Palabras descartadas']);
    setLang('it');
    await tick();
    expect(names('Base terminologica')).toEqual(['Termini e traduzioni']);
    expect(names('Arrivo · it')).toEqual(['Documenti 31', 'Analisi', 'Termini', 'Parole scartate']);
  });
});
