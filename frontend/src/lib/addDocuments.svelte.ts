import { SvelteSet } from 'svelte/reactivity';
import { post, upload } from './api';
import { chunk, filterLinks, type Discovery } from './catalog';
import { CORPUS_CHANGED, corpusStore } from './corpus.svelte';
import { t } from './i18n';
import { trackJobs } from './jobs.svelte';
import { messages } from './messages.svelte';
import type { Languages } from './types';

export interface Quality {
  score: number;
  level: 'good' | 'fair' | 'poor';
  issues: { code: string; message: string }[];
}
/** A cleaning step that removes lines from an imported text. */
export type Step = 'page_furniture' | 'site_furniture' | 'edges' | 'noise';
export interface Removed {
  step: Step;
  lines: string[];
}
export interface Preview {
  source: string;
  title: string;
  text: string;
  kind: 'url' | 'file';
  /** Only for a PDF: how reliable the extracted text looks. */
  quality?: Quality;
  warnings: string[];
  /** The lines cleaning removed, by step. */
  removed: Removed[];
  /** The text as extracted, before cleaning (one entry per page), and its format: what Put back cleans again. */
  raw: string[];
  fmt: 'pdf' | 'html' | 'text';
  /** Hashes of the raw lines (hex), stored with the document. */
  lineHashes: string;
  /** The steps put back so far. */
  skipped: Step[];
  /** The text as the server last returned it, to tell whether it was edited. */
  cleanText: string;
  /** The warnings of the last Put back. */
  cleanWarnings: string[];
}
/** What the previews return besides the text. */
interface Cleaned {
  title: string;
  text: string;
  quality?: Quality;
  warnings?: string[];
  removed?: Removed[];
  raw?: string[];
  fmt?: Preview['fmt'];
  line_hashes?: string;
}

/** A preview from a reply of /api/preview-url or /api/preview-file. */
const toPreview = (r: Cleaned, source: string, kind: Preview['kind']): Preview => ({
  source,
  title: r.title,
  text: r.text,
  kind,
  quality: r.quality,
  warnings: r.warnings ?? [],
  removed: r.removed ?? [],
  raw: r.raw ?? [r.text],
  fmt: r.fmt ?? 'text',
  lineHashes: r.line_hashes ?? '',
  skipped: [],
  cleanText: r.text,
  cleanWarnings: [],
});
export interface Meta {
  tags: string;
  text_type: string;
  doc_date: string;
  author: string;
}
export interface UploadResult {
  file: string;
  ok: boolean;
  job_id?: number;
  error?: string;
}

const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));
const emptyMeta = (): Meta => ({ tags: '', text_type: '', doc_date: '', author: '' });

/** Everything typed, chosen or fetched for the documents to add next. */
class AddDraft {
  // Metadata applied to the documents added next, and the language override.
  meta = $state<Meta>(emptyMeta());
  force = $state(false);
  textColumns = $state('');
  url = $state('');
  urlList = $state('');
  preview = $state<Preview | null>(null);
  catalogUrl = $state('');
  catalog = $state.raw<Discovery | null>(null);
  picked = new SvelteSet<string>();
  linkFilter = $state('');
  sameHostOnly = $state(true);
  files = $state.raw<File[]>([]);
  pairFile = $state.raw<File | null>(null);
  partner = $state('');
  pairName = $state('');
  pairLang = $state('');
  swap = $state(false);
  pasteTitle = $state('');
  pasteText = $state('');
  /** Like the old select: the first option until one is picked. Not reactive on purpose. */
  partnerPicked = false;
  /** The languages set up, loaded by the pairs form. */
  langs = $state.raw<Languages>({});
  /** The languages other than the current corpus's. */
  get otherLangs(): string[] {
    return Object.keys(this.langs).filter((l) => l !== corpusStore.current?.lang);
  }
  /** Whether more than one other language is set up, so a new partner needs its language. */
  get multiLang(): boolean {
    return this.otherLangs.length > 1;
  }
  /** File inputs register how to empty themselves, so an action can clear them after a submit. */
  #clears: Partial<Record<'files' | 'pair', () => void>> = {};

  /** Registers how the input for `key` empties itself; the returned function unregisters it (only if it is still the current one). */
  onClear(key: 'files' | 'pair', fn: () => void): () => void {
    this.#clears[key] = fn;
    return () => {
      if (this.#clears[key] === fn) delete this.#clears[key];
    };
  }

  clearInput(key: 'files' | 'pair'): void {
    this.#clears[key]?.();
  }

  /** Clears the source inputs; with `keepMeta` the details of the documents and the language override stay. */
  reset(keepMeta = false): void {
    if (!keepMeta) {
      this.meta = emptyMeta();
      this.force = false;
    }
    this.textColumns = '';
    this.url = '';
    this.urlList = '';
    this.preview = null;
    answerPutBack(false);
    this.catalogUrl = '';
    this.catalog = null;
    this.picked.clear();
    this.linkFilter = '';
    this.sameHostOnly = true;
    this.files = [];
    this.pairFile = null;
    this.partner = '';
    this.pairName = '';
    this.pairLang = '';
    this.swap = false;
    this.pasteTitle = '';
    this.pasteText = '';
    this.partnerPicked = false;
    this.clearInput('files');
    this.clearInput('pair');
  }
}

export const draft = new AddDraft();
/** Clears everything, or with `keepMeta` only the source inputs (what a successful submit does). */
export const resetDraft = (opts: { keepMeta?: boolean } = {}): void => draft.reset(opts.keepMeta);

/** What is being sent; the matching buttons are disabled meanwhile. */
export const work = $state<{ busy: string | null }>({ busy: null });

/** True while `id` is still the current corpus. */
export const still = (id: number): boolean => corpusStore.currentId === id;

/** Follows the jobs of the current corpus app-wide; `started` after submitting one. */
export function watch(started: boolean): void {
  const id = corpusStore.currentId;
  if (id !== null) trackJobs(id, started);
}

/**
 * Runs an action for the current corpus; nothing is applied if the corpus changed meanwhile.
 * Resolves to true only when the action resolved to true.
 */
export async function act(name: string, fn: (id: number) => Promise<boolean | void>): Promise<boolean> {
  const id = corpusStore.currentId;
  if (id === null) {
    messages.say(t('corpus.selectFirst'), 'err');
    return false;
  }
  if (work.busy) return false;
  work.busy = name;
  messages.say(t('corpus.working'));
  let ok = false;
  try {
    ok = (await fn(id)) === true;
  } catch (err) {
    if (corpusStore.currentId === id) messages.say(errMsg(err), 'err');
  } finally {
    if (work.busy === name) work.busy = null;
    // An action that ended without a message of its own (the corpus changed meanwhile).
    messages.clearWorking();
  }
  return ok;
}

export function metaSummary(): string {
  const m = draft.meta;
  return [
    m.tags.trim() && t('src.meta.sumTags', { v: m.tags.trim() }),
    m.text_type.trim() && t('src.meta.sumType', { v: m.text_type.trim() }),
    m.doc_date.trim() && t('src.meta.sumDate', { v: m.doc_date.trim() }),
    m.author.trim() && t('src.meta.sumAuthor', { v: m.author.trim() }),
  ]
    .filter(Boolean)
    .join(' · ');
}

const metaParams = () => ({ ...draft.meta });

function reportUpload(res: UploadResult[]): void {
  const bad = res.filter((r) => !r.ok);
  const n = res.length - bad.length;
  if (bad.length) {
    const list = bad.map((b) => `${b.file} (${b.error ?? ''})`).join('; ');
    messages.say(t('src.queuedRejected', { n, list }), 'err');
  } else {
    messages.say(t('src.queued', { n }), 'ok');
  }
}

export const visibleLinks = () =>
  draft.catalog ? filterLinks(draft.catalog.links, draft.linkFilter, draft.sameHostOnly) : [];
export const pickedCount = () => visibleLinks().filter((l) => draft.picked.has(l.url)).length;

export type Method = 'web' | 'up' | 'paste' | 'al';

/** The primary action of the add page for a method and sub-choice: its label, whether it can run, and the summary line. */
export function actionFor(m: Method, sub: string): { label: string; enabled: boolean; summary: string } {
  let label: string;
  let enabled: boolean;
  let what: string;
  if (m === 'web' && sub === 'list') {
    const n = draft.urlList.split('\n').filter((l) => l.trim()).length;
    label = t('src.urls.go');
    enabled = n > 0;
    what = n ? t(n === 1 ? 'add.what.address1' : 'add.what.addresses', { n }) : t('add.what.typeAddresses');
  } else if (m === 'web' && sub === 'index') {
    const n = pickedCount();
    const found = draft.catalog !== null;
    label = found ? t(n === 1 ? 'add.act.import1' : 'add.act.import', { n }) : t('add.act.importNone');
    enabled = found && n > 0;
    what = found ? t('add.what.selected', { n, total: visibleLinks().length }) : t('add.what.findLinks');
  } else if (m === 'web') {
    label = t('src.url.add');
    enabled = draft.preview?.kind === 'url';
    what = enabled ? t('add.what.page') : t('add.what.fetchFirst');
  } else if (m === 'up' && draft.preview?.kind === 'file') {
    label = t('src.url.add');
    enabled = draft.preview.text.trim() !== '';
    what = t('add.what.page');
  } else if (m === 'up') {
    const n = draft.files.length;
    label = t('src.upload.go');
    enabled = n > 0;
    what = n ? t(n === 1 ? 'add.what.file1' : 'add.what.files', { n }) : t('add.what.chooseFiles');
  } else if (m === 'paste') {
    label = t('src.paste.go');
    enabled = draft.pasteText.trim() !== '';
    what = enabled ? t('add.what.text') : t('add.what.pasteFirst');
  } else {
    label = t('src.pair.go');
    const named = draft.partner !== 'new' || draft.pairName.trim() !== '';
    enabled = draft.pairFile !== null && named;
    what = draft.pairFile === null ? t('add.what.chooseFile') : named ? draft.pairFile.name : t('add.what.nameCorpus');
  }
  const into = t('add.summary.into', { name: corpusStore.current?.name ?? '' });
  return { label, enabled, summary: [what, into, metaSummary() || t('add.noMeta')].join(' · ') };
}

export function pickLinks(urls: string[], on: boolean): void {
  for (const u of urls) {
    if (on) draft.picked.add(u);
    else draft.picked.delete(u);
  }
}

export const fetchPreview = () =>
  act('preview', async (id) => {
    const u = draft.url.trim();
    if (!u) {
      messages.say(t('src.url.needed'), 'err');
      return false;
    }
    const r = await post<Cleaned & { url: string }>('/api/preview-url', { url: u, corpus_id: id });
    if (!still(id)) return false;
    draft.preview = toPreview(r, r.url, 'url');
    messages.clear();
    return true;
  });

/** Read the one chosen file without adding it, so the text (and, for a PDF, its quality) can be checked first. */
export const previewFile = () =>
  act('preview', async (id) => {
    if (draft.files.length !== 1) {
      messages.say(t('src.preview.one'), 'err');
      return false;
    }
    const fd = new FormData();
    fd.append('file', draft.files[0]);
    const r = await upload<Cleaned & { source: string }>('/api/preview-file', fd, {
      corpus_id: id,
      columns: draft.textColumns.trim(),
    });
    if (!still(id)) return false;
    draft.preview = toPreview(r, r.source, 'file');
    messages.clear();
    return true;
  });

export const addPreview = () =>
  act('add', async (id) => {
    const p = draft.preview;
    if (!p) return false;
    await post(
      `/api/corpora/${id}/documents`,
      { title: p.title, text: p.text, source: p.source, kind: p.kind, ...metaParams(), line_hashes: p.lineHashes },
      { background: true, force_language: draft.force },
    );
    if (!still(id)) return false;
    draft.preview = null;
    draft.url = '';
    messages.say(t('src.queuedProgress'), 'ok');
    watch(true);
    return true;
  });

/** The start of the note the server adds when cleaning would have removed almost everything (ingest.KEPT_AS_EXTRACTED). */
const KEPT_AS_EXTRACTED = 'Cleaning would have removed almost everything';

/** The question Put back asks before discarding edits to the preview text; the preview shows it as a dialog. */
export const putBackAsk = $state<{ open: boolean }>({ open: false });
let putBackAnswer: ((ok: boolean) => void) | null = null;

/** Answers the open Put back question (closing the dialog counts as Cancel). */
export function answerPutBack(ok: boolean): void {
  const answer = putBackAnswer;
  putBackAnswer = null;
  putBackAsk.open = false;
  answer?.(ok);
}

function askPutBack(): Promise<boolean> {
  putBackAnswer?.(false);
  putBackAsk.open = true;
  return new Promise((resolve) => (putBackAnswer = resolve));
}

/**
 * Cleans the preview again without `step` (and the steps put back before), so the lines it removed come back.
 * When the text was edited, asks first: the edits are discarded. Resolves to false when cancelled or failed.
 */
export async function putBack(step: Step): Promise<boolean> {
  const p = draft.preview;
  if (!p) return false;
  if (p.text !== p.cleanText && !(await askPutBack())) return false;
  return act('clean', async (id) => {
    const skip = [...p.skipped, step];
    const r = await post<{ text: string; removed: Removed[]; warnings?: string[]; quality?: Quality }>('/api/clean', {
      raw: p.raw,
      fmt: p.fmt,
      corpus_id: id,
      ...(p.kind === 'url' ? { source: p.source } : {}),
      skip,
    });
    // The preview was discarded or replaced meanwhile.
    if (!still(id) || draft.preview !== p) return false;
    p.text = r.text;
    p.cleanText = r.text;
    p.removed = r.removed;
    p.skipped = skip;
    // A PDF's quality is of the text it describes (an OCRed PDF has none: its preview gets none either).
    if (r.quality && p.quality) p.quality = r.quality;
    // The guard's note from an earlier clean is shown only when the latest clean returned it.
    p.warnings = p.warnings.filter((w) => !w.startsWith(KEPT_AS_EXTRACTED));
    p.cleanWarnings = r.warnings ?? [];
    messages.clear();
    return true;
  });
}

export const addUrlList = () =>
  act('urls', async (id) => {
    const urls = draft.urlList
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    if (!urls.length) {
      messages.say(t('src.urls.needed'), 'err');
      return false;
    }
    const res = await post<{ url: string; ok: boolean; error?: string }[]>(`/api/corpora/${id}/urls`, {
      urls,
      force_language: draft.force,
      ...metaParams(),
    });
    if (!still(id)) return false;
    const results = res.map((r) => ({ file: r.url, ok: r.ok, error: r.error }));
    reportUpload(results);
    // Nothing accepted: stay on the page with the addresses, so they can be fixed.
    if (results.every((r) => !r.ok)) return false;
    draft.urlList = '';
    watch(true);
    return true;
  });

export const findLinks = () =>
  act('catalog', async (id) => {
    const u = draft.catalogUrl.trim();
    if (!u) {
      messages.say(t('src.url.needed'), 'err');
      return false;
    }
    const found = await post<Discovery>('/api/discover-links', { url: u });
    if (!still(id)) return false;
    draft.catalog = found;
    draft.picked.clear();
    for (const l of filterLinks(found.links, '', true)) draft.picked.add(l.url);
    draft.linkFilter = '';
    draft.sameHostOnly = true;
    messages.say(found.links.length ? t('src.catalog.found', { n: found.links.length }) : t('src.catalog.none'), 'ok');
    return true;
  });

export const importSelected = () =>
  act('catalog', async (id) => {
    const urls = visibleLinks()
      .filter((l) => draft.picked.has(l.url))
      .map((l) => l.url);
    if (!urls.length) {
      messages.say(t('src.catalog.needed'), 'err');
      return false;
    }
    const results: UploadResult[] = [];
    for (const part of chunk(urls, draft.catalog?.max_per_request ?? 20)) {
      try {
        const res = await post<{ url: string; ok: boolean; error?: string }[]>(`/api/corpora/${id}/urls`, {
          urls: part,
          force_language: draft.force,
          ...metaParams(),
        });
        results.push(...res.map((r) => ({ file: r.url, ok: r.ok, error: r.error })));
      } catch (err) {
        // one failed request must not stop the next ones
        results.push(...part.map((u) => ({ file: u, ok: false, error: errMsg(err) })));
      }
      if (!still(id)) return false;
    }
    reportUpload(results);
    // Nothing accepted: stay on the page with the catalog and the selection intact.
    if (results.every((r) => !r.ok)) return false;
    watch(true);
    return true;
  });

export const uploadFiles = () =>
  act('upload', async (id) => {
    if (!draft.files.length) {
      messages.say(t('src.upload.choose'), 'err');
      return false;
    }
    const fd = new FormData();
    for (const f of draft.files) fd.append('files', f);
    const res = await upload<UploadResult[]>(`/api/corpora/${id}/upload`, fd, {
      force_language: draft.force,
      columns: draft.textColumns.trim(),
      ...metaParams(),
    });
    if (!still(id)) return false;
    reportUpload(res);
    // Nothing accepted: stay on the page with the files chosen.
    if (res.every((r) => !r.ok)) return false;
    draft.files = [];
    draft.clearInput('files');
    watch(true);
    return true;
  });

export const uploadPairs = () =>
  act('pairs', async (id) => {
    const f = draft.pairFile;
    if (!f) {
      messages.say(t('src.pair.choose'), 'err');
      return false;
    }
    if (draft.partner === 'new' && !draft.pairName.trim()) {
      messages.say(t('src.pair.nameNeeded'), 'err');
      return false;
    }
    const fd = new FormData();
    fd.append('files', f);
    const target =
      draft.partner === 'new'
        ? { partner_name: draft.pairName.trim(), ...(draft.multiLang ? { partner_lang: draft.pairLang } : {}) }
        : { partner_corpus_id: draft.partner };
    const res = await upload<UploadResult[]>(`/api/corpora/${id}/upload-pairs`, fd, {
      ...target,
      swap: draft.swap,
      force_language: draft.force,
      ...metaParams(),
    });
    if (!still(id)) return false;
    // On a mixed response the whole selection is kept (the endpoint takes one file today).
    const bad = res.filter((r) => !r.ok);
    watch(true);
    if (bad.length) {
      // Stays on the page with the file, so it can be fixed or replaced.
      messages.say(t('src.pair.rejected', { error: bad[0].error ?? '' }), 'err');
      return false;
    }
    draft.pairFile = null;
    draft.pairName = '';
    draft.partnerPicked = false; // back to the first option, which may be the corpus just created
    draft.partner = '';
    draft.clearInput('pair');
    messages.say(t('src.queuedProgress'), 'ok');
    return true;
  });

export const addPaste = () =>
  act('paste', async (id) => {
    if (!draft.pasteText.trim()) {
      messages.say(t('src.paste.needed'), 'err');
      return false;
    }
    await post(
      `/api/corpora/${id}/documents`,
      {
        title: draft.pasteTitle.trim() || t('src.paste.defaultTitle'),
        text: draft.pasteText,
        kind: 'paste',
        ...metaParams(),
      },
      { background: true, force_language: draft.force },
    );
    if (!still(id)) return false;
    draft.pasteText = '';
    draft.pasteTitle = '';
    messages.say(t('src.queuedProgress'), 'ok');
    watch(true);
    return true;
  });

if (typeof window !== 'undefined') {
  window.addEventListener(CORPUS_CHANGED, () => {
    resetDraft();
    work.busy = null;
  });
}
