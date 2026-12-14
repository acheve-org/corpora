import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { candidateFor, lastBenchConcept, openCandidateFor, setLastBenchConcept } from '../src/lib/candidateFor.svelte';
import { corpusStore, termAction } from '../src/lib/corpus.svelte';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

const corpus = (id: number, role: 'source' | 'target' | null, project_id: number | null = 7): Corpus =>
  ({
    id,
    name: `C${id}`,
    lang: role === 'target' ? 'it' : 'es',
    project_id,
    is_reference: 0,
    role,
    docs: 1,
    tokens: 10,
  }) as Corpus;

beforeEach(() => {
  corpusStore.list = [corpus(1, 'source'), corpus(2, 'target'), corpus(3, null, null)];
  projectStore.list = [project()];
  corpusStore.currentId = 1;
  candidateFor.open = false;
  messages.clear();
});

afterEach(() => {
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  candidateFor.open = false;
});

describe('termAction', () => {
  it("is 'term' on the Source side, 'candidate' on the Target side, null without a project", () => {
    expect(termAction()).toBe('term');
    corpusStore.currentId = 2;
    expect(termAction()).toBe('candidate');
    corpusStore.currentId = 3;
    expect(termAction()).toBeNull();
    corpusStore.currentId = null;
    expect(termAction()).toBeNull();
  });
});

describe('openCandidateFor', () => {
  it('opens the picker for the trimmed word with nothing chosen yet', () => {
    corpusStore.currentId = 2;
    openCandidateFor('  portaledge ');
    expect(candidateFor).toMatchObject({ open: true, word: 'portaledge', chosen: null });
  });

  it('does nothing for an empty word, and asks for a project without one', () => {
    corpusStore.currentId = 2;
    openCandidateFor('   ');
    expect(candidateFor.open).toBe(false);
    corpusStore.currentId = 3;
    openCandidateFor('portaledge');
    expect(candidateFor.open).toBe(false);
    expect(messages.current?.kind).toBe('err');
  });

  it('remembers the entry last opened', () => {
    setLastBenchConcept(12);
    expect(lastBenchConcept).toBe(12);
  });
});

describe('a message action on another project', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('is cleared when the working project changes, kept when only the side changes', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: true, status: 200, statusText: '', json: async () => ({ documents: 0 }) })),
    );
    corpusStore.list = [corpus(1, 'source'), corpus(2, 'target'), corpus(4, 'source', 8)];
    const action = { label: 'Open the term', href: '#/termbase?concept=3' };
    messages.say('“x” added as a candidate for “y”', 'ok', action);
    await corpusStore.select(2);
    expect(messages.current?.action).toEqual(action);
    await corpusStore.select(4);
    expect(messages.current).toBeNull();
    // A message without an action is left alone.
    messages.say('Saved', 'ok');
    await corpusStore.select(1);
    expect(messages.current?.text).toBe('Saved');
  });
});
