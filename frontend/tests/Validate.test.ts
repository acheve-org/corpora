import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Validate from '../src/screens/Validate.svelte';
import Job from '../src/screens/Job.svelte';
import PageHeader from '../src/lib/ui/PageHeader.svelte';
import { analysis } from '../src/lib/analysis.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { jobLogs, stopAllJobs, undismissedJobs } from '../src/lib/jobs.svelte';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go } from '../src/lib/router.svelte';
import { setLang } from '../src/lib/i18n';
import { highlightsOf, validation } from '../src/lib/validate.svelte';
import type { Job as JobT, ValidationReport } from '../src/lib/types';
import { project } from './fixtures';

const P1 = 'Metti le scarpette e i ramponi. Poi i ramponi.';
const P2 = 'La sosta è alla fermata.';
const at = (text: string, word: string, from = 0) => {
  const start = text.indexOf(word, from);
  return { start, end: start + word.length };
};

const report = (over: Partial<ValidationReport> = {}): ValidationReport => ({
  kind: 'validation',
  summary: { 'forbidden used': 1, missing: 1, mixed: 1, 'as expected': 1, 'not settled': 1 },
  rows: [
    {
      concept_id: 10, src_term: 'pies de gato', source_count: 3, approved: [{ term: 'scarpette', count: 1 }],
      variants: [{ term: 'ramponi', status: 'forbidden', count: 2, other_concept: false }], flag: 'forbidden used',
    },
    { concept_id: 11, src_term: 'cuerda', source_count: 4, approved: [{ term: 'corda', count: 0 }], variants: [], flag: 'missing' },
    {
      concept_id: 12, src_term: 'reunión', source_count: 2, approved: [{ term: 'sosta', count: 1 }],
      variants: [{ term: 'fermata', status: 'admitted', count: 1, other_concept: false }], flag: 'mixed',
    },
    { concept_id: 13, src_term: 'vía', source_count: 5, approved: [{ term: 'via', count: 5 }], variants: [], flag: 'as expected' },
    { concept_id: 14, src_term: 'empotrador', source_count: 1, approved: [], variants: [], flag: 'not settled' },
  ],
  evidence: {
    empty_target: false,
    items: [
      { item: 'chiodatura', words: 1, target_hits: 0, target_docs: 0, note: 'not found' },
      { item: 'via ferrata', words: 2, target_hits: 0, target_docs: 0, note: 'not found as a phrase' },
      { item: 'moschettone', words: 1, target_hits: 1, target_docs: 1, note: 'rare' },
    ],
  },
  highlights: [
    {
      text: P1,
      marks: [
        { ...at(P1, 'scarpette'), concepts: [10], kinds: { 10: 'term' } },
        { ...at(P1, 'ramponi'), concepts: [10], kinds: { 10: 'forbidden' } },
        { ...at(P1, 'ramponi', 25), concepts: [10], kinds: { 10: 'forbidden' } },
      ],
    },
    {
      text: P2,
      marks: [
        { ...at(P2, 'sosta'), concepts: [12], kinds: { 12: 'term' } },
        { ...at(P2, 'fermata'), concepts: [12], kinds: { 12: 'variant' } },
      ],
    },
  ],
  source_label: 'Guía Cassin — vía normal',
  translation_label: 'cassin.docx',
  ...over,
});

const jobOf = (status: string, over: Partial<JobT> = {}): JobT => ({
  id: 9, corpus_id: 1, kind: 'validation', label: 'cassin.docx', status, progress: 0.4, error: '', code: '', result: {}, ...over,
});

interface Call { method: string; path: string; params: URLSearchParams; body?: unknown }
let calls: Call[];
let statuses: JobT[];
let result: ValidationReport;
let savedList: unknown[];

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => body });
// The source (1) and target (2) sides of project 7.
const corpus = (id: number) => ({
  id, name: `C${id}`, lang: id === 2 ? 'it' : 'es', project_id: 7, is_reference: 0,
  role: id === 2 ? ('target' as const) : ('source' as const), docs: 2, tokens: 10,
});
const SAVED = {
  id: 5, title: 'cassin.docx · 2026-11-29 10:00', source: 'cassin.docx', created: '2026-11-29 10:00:00',
  summary: { 'forbidden used': 1, missing: 1, mixed: 1, 'as expected': 1, 'not settled': 1 },
  source_label: 'Guía Cassin — vía normal', translation_label: 'cassin.docx',
};

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  calls = [];
  statuses = [jobOf('queued'), jobOf('running'), jobOf('done', { progress: 1 })];
  result = report();
  savedList = [];
  corpusStore.list = [corpus(1), corpus(2)];
  projectStore.list = [project()];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  corpusStore.clearScope();
  messages.clear();
  vi.stubGlobal('ResizeObserver', class {
    observe() {}
    disconnect() {}
    unobserve() {}
  });
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const u = new URL(url, 'http://x');
    calls.push({ method, path: u.pathname, params: u.searchParams, body: init?.body });
    const p = u.pathname;
    if (p === '/api/projects/7/validate') return res(202, { job_id: 9 });
    if (p === '/api/corpora/1/documents') {
      return res(200, [
        { id: 21, title: 'Guía Cassin — vía normal' },
        { id: 22, title: 'Badile — spigolo nord' },
      ]);
    }
    if (p === '/api/jobs/9/save') {
      savedList = [SAVED];
      return res(200, { id: 5, saved_before: false });
    }
    if (/\/corpora\/\d+\/reports$/.test(p)) {
      // Job reports live in the same table: only the validation ones are asked for here.
      return res(200, u.searchParams.get('kind') === 'validation' ? savedList : [{ id: 99, title: 'A Job report', source: '', created: '2026-11-28 09:00:00', has_text: false, words: 10, coverage_tokens_pct: 50, gaps: 1, terms_found: 0 }]);
    }
    if (p === '/api/reports/5/result') {
      return res(200, { ...result, highlights: [], text_kept: false, report_id: 5, title: SAVED.title, source: 'cassin.docx' });
    }
    if (p === '/api/reports/5' && method === 'DELETE') { savedList = []; return res(204, null); }
    if (/^\/api\/jobs\/\d+$/.test(p)) return res(200, statuses.length > 1 ? statuses.shift()! : statuses[0]);
    if (/^\/api\/jobs\/\d+\/result$/.test(p)) return res(200, result);
    if (/\/jobs$/.test(p)) return res(200, []);
    if (/\/facets$/.test(p)) return res(200, { tags: [], text_types: [], date_min: '', date_max: '' });
    if (/\/scope$/.test(p)) return res(200, { filtered: false, docs: 2, words: 10, total_docs: 2, total_words: 10 });
    if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
    return res(404, { detail: 'nope' });
  }));
});

afterEach(() => {
  setLang('en');
  validation.reset();
  analysis.reset();
  stopAllJobs();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  projectStore.list = [];
  corpusStore.list = [];
  corpusStore.currentId = null;
  go('sources');
});

const submitCalls = () => calls.filter((c) => c.path === '/api/projects/7/validate');
const validateBtn = () => screen.getByRole('button', { name: 'Validate' });
const form = (i = 0) => submitCalls()[i].body as FormData;

async function pasteTranslation(text = 'Metti le scarpette e i ramponi.') {
  await fireEvent.input(screen.getByLabelText('Or paste the translation'), { target: { value: text } });
}
/** Picks the first document, pastes a translation and runs timers until the report is on screen. */
async function runToReport() {
  render(Validate);
  await screen.findByRole('option', { name: 'Guía Cassin — vía normal' });
  await pasteTranslation();
  await fireEvent.click(validateBtn());
  await vi.advanceTimersByTimeAsync(3000);
  await screen.findByRole('region', { name: 'Termbase check' });
}
// The sections are regions named by their headings; each table is the grid inside.
const section = (name: string) => screen.getByRole('region', { name });
const termTable = () => within(section('Termbase check')).getByRole('grid');

describe('Validate: the form', () => {
  it('shows the source choice, the translation in the target language and the privacy line', async () => {
    render(Validate);
    expect(screen.getByRole('radio', { name: 'Whole document' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Pasted passage' })).not.toBeChecked();
    await screen.findByRole('option', { name: 'Guía Cassin — vía normal' });
    const select = screen.getByLabelText('Source document');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Guía Cassin — vía normal', 'Badile — spigolo nord',
    ]);
    expect(screen.getByText('Translation (it)')).toBeInTheDocument();
    expect(screen.getByLabelText('Translation file')).toBeInTheDocument();
    expect(
      screen.getByText('The translation is analysed and then forgotten. Only a saved report is kept.'),
    ).toBeInTheDocument();
    expect(screen.getByText('No validation yet')).toBeInTheDocument();
  });

  it('lists the Source-side documents even when working on the Target side', async () => {
    corpusStore.currentId = 2;
    render(Validate);
    await screen.findByRole('option', { name: 'Guía Cassin — vía normal' });
    expect(calls.some((c) => c.path === '/api/corpora/1/documents')).toBe(true);
    expect(calls.some((c) => c.path === '/api/corpora/2/documents')).toBe(false);
  });

  it('posts the chosen document and the pasted translation as form fields', async () => {
    render(Validate);
    await screen.findByRole('option', { name: 'Badile — spigolo nord' });
    await fireEvent.change(screen.getByLabelText('Source document'), { target: { value: '22' } });
    await pasteTranslation('Una traduzione.');
    await fireEvent.click(validateBtn());
    await waitFor(() => expect(submitCalls()).toHaveLength(1));
    const c = submitCalls()[0];
    expect(c.method).toBe('POST');
    expect([...c.params.keys()]).toEqual([]);
    expect(form().get('source_doc_id')).toBe('22');
    expect(form().get('source_text')).toBeNull();
    expect(form().get('text')).toBe('Una traduzione.');
    expect(form().get('file')).toBeNull();
    expect(form().get('force_language')).toBe('false');
  });

  it('posts a pasted source passage and an uploaded translation', async () => {
    render(Validate);
    await fireEvent.click(screen.getByRole('radio', { name: 'Pasted passage' }));
    expect(screen.queryByLabelText('Source document')).toBeNull();
    await fireEvent.input(screen.getByLabelText('Source passage'), { target: { value: 'Ponte los pies de gato.' } });
    const file = new File(['ciao'], 'cassin.docx');
    await fireEvent.change(screen.getByLabelText('Translation file'), { target: { files: [file] } });
    await fireEvent.click(validateBtn());
    await waitFor(() => expect(submitCalls()).toHaveLength(1));
    expect(form().get('source_text')).toBe('Ponte los pies de gato.');
    expect(form().get('source_doc_id')).toBeNull();
    expect((form().get('file') as File).name).toBe('cassin.docx');
    expect(form().get('text')).toBeNull();
  });

  it('asks for the missing input instead of posting', async () => {
    render(Validate);
    await fireEvent.click(screen.getByRole('radio', { name: 'Pasted passage' }));
    await fireEvent.click(validateBtn());
    expect(messages.current).toEqual({ text: 'Choose a source document or paste the source passage.', kind: 'err' });
    await fireEvent.input(screen.getByLabelText('Source passage'), { target: { value: 'Texto.' } });
    await fireEvent.click(validateBtn());
    expect(messages.current).toEqual({ text: 'Upload the translation or paste it.', kind: 'err' });
    expect(submitCalls()).toHaveLength(0);
  });

  it('offers the language override after a language mismatch, and sends it', async () => {
    statuses = [jobOf('error', {
      error: 'This translation looks Spanish, but the project translates into Italian.', code: 'language_mismatch',
    })];
    render(Validate);
    await screen.findByRole('option', { name: 'Guía Cassin — vía normal' });
    await pasteTranslation();
    await fireEvent.click(validateBtn());
    await vi.advanceTimersByTimeAsync(1000);
    expect(await screen.findByRole('alert')).toHaveTextContent('looks Spanish');
    statuses = [jobOf('done', { progress: 1 })];
    await fireEvent.click(screen.getByRole('button', { name: 'Validate anyway' }));
    await waitFor(() => expect(submitCalls()).toHaveLength(2));
    expect(form(1).get('force_language')).toBe('true');
    await screen.findByRole('region', { name: 'Termbase check' });
    expect(screen.getByRole('switch', { name: 'analyse even if the language looks wrong' })).toBeChecked();
  });
});

describe('Validate: the report', () => {
  it('heads the report with its source and translation, and counts each flag', async () => {
    await runToReport();
    expect(screen.getByText('Guía Cassin — vía normal → cassin.docx')).toBeInTheDocument();
    const chips = screen.getByRole('list', { name: 'Summary' });
    expect(within(chips).getAllByRole('listitem').map((li) => li.textContent?.trim())).toEqual([
      '1 missing', '1 forbidden used', '1 mixed', '1 as expected', '1 not settled',
    ]);
  });

  it('shows the flagged rows by default and every row under All', async () => {
    await runToReport();
    expect(screen.getByRole('button', { name: 'Flagged' })).toHaveAttribute('aria-pressed', 'true');
    const t = termTable();
    expect(within(t).getByText('pies de gato')).toBeInTheDocument();
    expect(within(t).getByText('cuerda')).toBeInTheDocument();
    expect(within(t).getByText('reunión')).toBeInTheDocument();
    expect(within(t).queryByText('vía')).toBeNull();
    expect(within(t).queryByText('empotrador')).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: 'All' }));
    expect(within(termTable()).getByText('vía')).toBeInTheDocument();
    const link = within(termTable()).getByRole('link', { name: 'not settled' });
    expect(link).toHaveAttribute('href', '#/translations?concept=14');
  });

  it('shows the source count, the approved count (0 in danger colour), the variants and the flag', async () => {
    await runToReport();
    const row = within(termTable()).getByText('pies de gato').closest('[role="row"]') as HTMLElement;
    expect(within(row).getByText('×3')).toBeInTheDocument();
    expect(within(row).getByText('scarpette')).toHaveTextContent('scarpette ×1');
    expect(within(row).getByText('ramponi ×2')).toHaveClass('forbidden');
    expect(within(row).getByText('forbidden used')).toHaveClass('flag');
    const missing = within(termTable()).getByText('cuerda').closest('[role="row"]') as HTMLElement;
    expect(within(missing).getByText('×0')).toHaveClass('zero');
    expect(
      screen.getByText("Counts are for the whole document and won't match exactly (rephrasing, pronouns). A flag is something to look at, not a verdict."),
    ).toBeInTheDocument();
  });

  it('shows a hint until a row is chosen, then that entry in the translation', async () => {
    await runToReport();
    expect(screen.getByText('Click a row to see where its translations are in the text.')).toBeInTheDocument();
    expect(screen.queryByText(/Metti le/)).toBeNull();
    await fireEvent.click(within(termTable()).getByText('pies de gato'));
    expect(screen.getByText('In the translation: pies de gato · 3 places')).toBeInTheDocument();
    const panel = screen.getByRole('region', { name: 'In the translation' });
    expect(within(panel).getByText('scarpette')).toHaveClass('hit-term');
    const struck = panel.querySelectorAll('.hit-forbidden');
    expect([...struck].map((s) => s.textContent)).toEqual(['ramponi', 'ramponi']);
    expect(within(panel).queryByText(/La sosta/)).toBeNull();
    await fireEvent.click(within(termTable()).getByText('reunión'));
    expect(within(panel).getByText('fermata')).toHaveClass('hit-equiv');
    expect(within(panel).getByText('sosta')).toHaveClass('hit-term');
  });

  it('lists the corpus evidence with its notes', async () => {
    await runToReport();
    const t = within(section('Corpus evidence')).getByRole('grid');
    expect(within(t).getByText('chiodatura')).toBeInTheDocument();
    expect(within(t).getByText('not found as a phrase')).toBeInTheDocument();
    expect(within(t).getByText('rare')).toBeInTheDocument();
  });

  it('asks for target documents when the Target side is empty', async () => {
    result = report({ evidence: { empty_target: true, items: [] } });
    await runToReport();
    expect(screen.getByText('Add target documents to check the wording')).toBeInTheDocument();
    expect(within(section('Corpus evidence')).queryByRole('grid')).toBeNull();
  });
});

describe('Validate: saved reports', () => {
  it('saves the report, lists only validations and reopens one without its text', async () => {
    await runToReport();
    await fireEvent.click(screen.getByRole('button', { name: 'Save report' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/jobs/9/save' && c.method === 'POST')).toBe(true));
    const lists = calls.filter((c) => /\/reports$/.test(c.path));
    expect(lists.length).toBeGreaterThan(0);
    expect(lists.every((c) => c.path === '/api/corpora/1/reports' && c.params.get('kind') === 'validation')).toBe(true);
    await screen.findByRole('button', { name: `Open report ${SAVED.title}` });
    expect(screen.queryByText('A Job report')).toBeNull();

    validation.reset();
    await tick();
    await fireEvent.click(screen.getByRole('button', { name: `Open report ${SAVED.title}` }));
    await screen.findByRole('region', { name: 'Termbase check' });
    expect(screen.getByText('The text was not kept.')).toBeInTheDocument();
    expect(within(termTable()).getByText('pies de gato')).toBeInTheDocument();
    expect(within(section('Corpus evidence')).getByText('chiodatura')).toBeInTheDocument();
  });
});

describe('Validate: saved report times', () => {
  it('lists a saved report at its stored UTC time in local time', async () => {
    savedList = [SAVED];
    render(Validate);
    const when = new Date(Date.UTC(2026, 10, 29, 10, 0)).toLocaleString('en', {
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    });
    expect(await screen.findByText(new RegExp(`^${when.replace(/[/.]/g, '\\$&')} · `))).toBeInTheDocument();
  });
});

describe('Validate: without a project, and next to Job', () => {
  it('shows the NoCorpus card without a project', () => {
    corpusStore.list = [];
    corpusStore.currentId = null;
    render(Validate);
    expect(screen.getByText('Start or choose a project first.')).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it('has no document-filter pill in the header', async () => {
    go('validate');
    render(PageHeader);
    await tick();
    expect(screen.queryByRole('button', { name: /All documents|of .* documents/ })).toBeNull();
    expect(screen.getByRole('group', { name: 'Section screens' })).toHaveTextContent('Validate');
  });

  it('keeps its report out of the Job screen, and its jobs out of the import summary', async () => {
    await runToReport();
    render(Job);
    expect(screen.getByText('No analysis yet')).toBeInTheDocument();
    jobLogs.by = { 1: [jobOf('done'), jobOf('done', { id: 10, kind: 'analysis' }), jobOf('done', { id: 11, kind: 'upload' })] };
    expect(undismissedJobs(1).map((j) => j.id)).toEqual([11]);
  });
});

describe('Validate: review fixes', () => {
  it('words the labels of a pasted source and translation in the interface language', async () => {
    setLang('es');
    const pasted = { source_label: 'pasted passage, 5 words', translation_label: 'pasted text', source_words: 5, translation_pasted: true };
    savedList = [{ ...SAVED, ...pasted }];
    validation.report = report(pasted);
    render(Validate);
    expect(await screen.findByText('fragmento pegado, 5 palabras → texto pegado')).toBeInTheDocument();
    expect(await screen.findByText(/· fragmento pegado, 5 palabras → texto pegado ·/)).toBeInTheDocument();
  });

  it('keeps a document title and a file name as they are, and old reports as stored', async () => {
    setLang('es');
    savedList = [{ ...SAVED, source_label: 'pasted passage, 3 words', translation_label: 'pasted text' }];
    validation.report = report({ source_words: null, translation_pasted: false });
    render(Validate);
    expect(await screen.findByText('Guía Cassin — vía normal → cassin.docx')).toBeInTheDocument();
    expect(await screen.findByText(/· pasted passage, 3 words → pasted text ·/)).toBeInTheDocument();
  });

  it('marks a word with the kind it has for the entry shown', () => {
    const r = report({
      highlights: [{ text: 'La corda.', marks: [{ start: 3, end: 8, concepts: [10, 12], kinds: { 10: 'variant', 12: 'forbidden' } }] }],
    });
    expect(highlightsOf(r, 10).paragraphs[0].ranges).toEqual([{ start: 3, end: 8, kind: 'equiv' }]);
    expect(highlightsOf(r, 12).paragraphs[0].ranges).toEqual([{ start: 3, end: 8, kind: 'forbidden' }]);
    expect(highlightsOf(r, 11)).toEqual({ paragraphs: [], places: 0 });
  });

  it('keeps the validation when switching side, and drops it on another project (Job drops on both)', async () => {
    await runToReport();
    analysis.report = { title: 'x' } as never;
    corpusStore.list = [corpus(1), corpus(2), { ...corpus(3), project_id: 8 }];
    await corpusStore.select(2);
    expect(validation.report).not.toBeNull();
    expect(analysis.report).toBeNull();
    await corpusStore.select(1);
    expect(validation.report).not.toBeNull();
    await corpusStore.select(3);
    expect(validation.report).toBeNull();
  });

  it('clears the chosen row when the filter hides it', async () => {
    await runToReport();
    await fireEvent.click(screen.getByRole('button', { name: 'All' }));
    await fireEvent.click(within(termTable()).getByText('vía'));
    expect(screen.getByText('In the translation: vía · 0 places')).toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: 'Flagged' }));
    expect(screen.queryByText(/In the translation: vía/)).toBeNull();
    expect(screen.getByText('Click a row to see where its translations are in the text.')).toBeInTheDocument();
  });

  it('clears the chosen row when the filter leaves no row at all', async () => {
    result = report({ rows: report().rows.filter((r) => r.flag === 'as expected') });
    await runToReport();
    await fireEvent.click(screen.getByRole('button', { name: 'All' }));
    await fireEvent.click(within(termTable()).getByText('vía'));
    expect(screen.getByText('In the translation: vía · 0 places')).toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: 'Flagged' }));
    expect(screen.queryByText(/In the translation: vía/)).toBeNull();
  });
});
