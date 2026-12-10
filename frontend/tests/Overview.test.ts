import { render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Overview from '../src/screens/Overview.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { setLang } from '../src/lib/i18n';
import { progressStore, reloadProgress } from '../src/lib/progress.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go } from '../src/lib/router.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

/** A UTC instant as the interface shows it: local time, in English. */
const local = (ms: number) =>
  new Date(ms).toLocaleString('en', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });

const corpus = (id: number, role: Corpus['role'], lang: string): Corpus => ({
  id, name: `c${id}`, lang, project_id: 7, is_reference: 0, role, docs: 1, tokens: 1,
});

let reports: unknown[];
let worklist: { settled: number; total: number; items: never[] };

beforeEach(() => {
  setLang('en');
  reports = [];
  worklist = { settled: 41, total: 57, items: [] };
  const projects = [
    project({
      id: 7, name: 'Big wall guide', source_corpus_id: 1, target_corpus_id: 2,
      source_docs: 3, source_tokens: 18400, target_docs: 12,
    }),
  ];
  vi.stubGlobal('fetch', vi.fn(async (u: string) => {
    const path = String(u).split('?')[0];
    const body =
      path === '/api/projects' ? projects
      : path === '/api/projects/7/translations/progress' ? worklist
      : path === '/api/corpora/1/reports' ? reports
      : [];
    return { ok: true, status: 200, statusText: 'OK', json: async () => structuredClone(body) };
  }));
  projectStore.list = structuredClone(projects);
  corpusStore.list = [corpus(1, 'source', 'es'), corpus(2, 'target', 'it')];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  go('overview');
});
afterEach(() => {
  vi.unstubAllGlobals();
  setLang('en');
  corpusStore.list = [];
  corpusStore.currentId = null;
  corpusStore.loaded = false;
  projectStore.list = [];
  progressStore.settled = 0;
  progressStore.total = 0;
  progressStore.lastValidation = null;
  progressStore.loaded = false;
});

const row = (name: string) => screen.getByRole('listitem', { name: new RegExp(name) });

describe('Overview', () => {
  it('loads fresh counts when opened', async () => {
    projectStore.list = [];
    render(Overview);
    await waitFor(() => expect(row('Terminology')).toHaveTextContent('57 entries, 41 settled · 12 target documents'));
    expect(row('Texts')).toHaveTextContent('3 documents to translate');
  });

  it('shows one row per step with its summary', async () => {
    await reloadProgress();
    render(Overview);
    expect(row('Project')).toHaveTextContent('Big wall guide · es → it');
    expect(row('Texts')).toHaveTextContent('3 documents to translate · 18,400 words');
    expect(row('Terminology')).toHaveTextContent('57 entries, 41 settled · 12 target documents');
    expect(row('Validate')).toHaveTextContent('No saved validation yet');
  });

  it('formats the words in the interface language', async () => {
    setLang('es');
    await reloadProgress();
    render(Overview);
    await tick();
    expect(screen.getByText(/18\.400/)).toBeInTheDocument();
  });

  it('shows the latest saved validation with the flag summary of Validate', async () => {
    reports = [
      { id: 9, title: 'x', created: '2026-11-29 10:00:00', summary: { 'forbidden used': 1, missing: 2, mixed: 0, 'as expected': 5, 'not settled': 0 } },
    ];
    await reloadProgress();
    render(Overview);
    const r = row('Validate');
    expect(r).toHaveTextContent(`${local(Date.UTC(2026, 10, 29, 10, 0))} · 2 missing · 1 forbidden used · 0 mixed · 5 as expected`);
    expect(r).not.toHaveTextContent('not settled');
    expect(r).not.toHaveTextContent('No saved validation yet');
  });

  it('the date of the latest validation is the stored UTC time in local time, as on Validate', async () => {
    reports = [{ id: 9, title: 'x', created: '2026-11-29 10:05:33', summary: {} }];
    await reloadProgress();
    render(Overview);
    expect(row('Validate')).toHaveTextContent(`${local(Date.UTC(2026, 10, 29, 10, 5))} · `);
  });

  it.each([
    ['en', { settled: 1, total: 1 }, '1 entry, 1 settled'],
    ['es', { settled: 1, total: 57 }, '57 entradas, 1 resuelta'],
    ['es', { settled: 41, total: 57 }, '57 entradas, 41 resueltas'],
    ['it', { settled: 1, total: 57 }, '57 voci, 1 risolta'],
    ['it', { settled: 0, total: 1 }, '1 voce, 0 risolte'],
  ] as const)('the termbase counts agree with their numbers (%s, %o)', async (lang, totals, text) => {
    setLang(lang);
    worklist = { ...totals, items: [] };
    await reloadProgress();
    render(Overview);
    await tick();
    expect(screen.getAllByRole('listitem')[2]).toHaveTextContent(`${text} · `);
  });

  it('ticks the steps that are done', async () => {
    await reloadProgress();
    render(Overview);
    expect(within(row('Project')).getByText('done')).toHaveClass('sr-only');
    expect(within(row('Texts')).getByText('done')).toBeInTheDocument();
    expect(within(row('Terminology')).queryByText('done')).toBeNull();
    expect(within(row('Validate')).queryByText('done')).toBeNull();
  });

  it('links each row to its action', async () => {
    go('frequency', { side: 'target' });
    go('overview');
    await reloadProgress();
    render(Overview);
    expect(within(row('Project')).getByRole('link', { name: 'Edit' })).toHaveAttribute('href', '#/projects');
    expect(within(row('Texts')).getByRole('link', { name: 'Add' })).toHaveAttribute('href', '#/sources/add?side=source');
    expect(within(row('Terminology')).getByRole('link', { name: 'Continue' })).toHaveAttribute('href', '#/frequency?side=target');
    expect(within(row('Validate')).getByRole('link', { name: 'Open' })).toHaveAttribute('href', '#/validate');
  });

  it('without a project, shows the gate instead of the rows', async () => {
    corpusStore.currentId = null;
    render(Overview);
    await waitFor(() => expect(screen.getByText('Start or choose a project first.')).toBeInTheDocument());
    expect(screen.queryAllByRole('listitem')).toHaveLength(0);
  });
});
