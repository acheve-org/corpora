<script module lang="ts">
  const ACCEPT = '.docx,.pdf,.odt,.rtf,.xlsx,.csv,.tsv,.xlf,.xliff,.srt,.vtt,.txt,.md,.html,.htm';
</script>

<script lang="ts">
  import { ApiError, del, get, qs } from '../lib/api';
  import { corpusStore } from '../lib/corpus.svelte';
  import { fmtDateTime, t } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { projectOf } from '../lib/projects.svelte';
  import { hrefFor } from '../lib/router.svelte';
  import type { Doc, SavedValidation, ValidationEvidence, ValidationFlag, ValidationRow } from '../lib/types';
  import Badge from '../lib/ui/Badge.svelte';
  import Button from '../lib/ui/Button.svelte';
  import DataTable from '../lib/ui/DataTable.svelte';
  import { cellValue, type Column } from '../lib/ui/DataTable.types';
  import Highlight from '../lib/ui/Highlight.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';
  import ReadyHint from '../lib/ui/ReadyHint.svelte';
  import SavedReports from '../lib/ui/SavedReports.svelte';
  import Select from '../lib/ui/Select.svelte';
  import Toggle from '../lib/ui/Toggle.svelte';
  import {
    flagKey,
    highlightsOf,
    sourceLabel,
    summaryChips,
    summaryLine,
    translationLabel,
    validation,
    visibleRows,
    type RowFilter,
  } from '../lib/validate.svelte';

  const SRC_COUNT = '_src_count';

  // The report (and a validation still running) lives in `validation`; the inputs are per visit and are
  // forgotten when the screen is left.
  let mode = $state<'doc' | 'paste'>('doc');
  let docId = $state('');
  let passage = $state('');
  let file = $state.raw<File | null>(null);
  let text = $state('');
  let force = $state(false);
  let filter = $state<RowFilter>('flagged');

  const project = $derived(projectOf(corpusStore.current));
  const sourceId = $derived(project?.source_corpus_id ?? null);
  const report = $derived(validation.report);
  const busy = $derived(validation.busy);
  const job = $derived(validation.job);
  const error = $derived(validation.error);

  let selected = $state.raw<ValidationRow | null>(null);
  $effect.pre(() => {
    void validation.version;
    selected = null;
  });

  // ------------------------------------------------------------------ the Source documents and saved reports
  let docs = $state.raw<Pick<Doc, 'id' | 'title'>[]>([]);
  let saved = $state.raw<SavedValidation[]>([]);

  async function loadDocs(id: number): Promise<void> {
    try {
      const rows = await get<Doc[]>(`/api/corpora/${id}/documents`);
      if (sourceId !== id) return;
      docs = rows;
      if (!rows.some((d) => String(d.id) === docId)) docId = rows.length ? String(rows[0].id) : '';
    } catch {
      docs = [];
    }
  }
  async function loadSaved(): Promise<void> {
    const id = sourceId;
    if (id === null) {
      saved = [];
      return;
    }
    try {
      const rows = await get<SavedValidation[]>(`/api/corpora/${id}/reports`, { kind: 'validation' });
      if (sourceId === id) saved = rows;
    } catch {
      saved = [];
    }
  }
  $effect(() => {
    const id = sourceId;
    if (id === null) {
      docs = [];
      saved = [];
      return;
    }
    void loadDocs(id);
    void loadSaved();
  });

  // ------------------------------------------------------------------ running
  function run(): void {
    const p = project;
    if (!p) return;
    const form = new FormData();
    if (mode === 'doc' && docId) form.append('source_doc_id', docId);
    else if (mode === 'paste' && passage.trim()) form.append('source_text', passage);
    else {
      messages.say(t('val.needSource'), 'err');
      return;
    }
    if (file) form.append('file', file);
    else if (text.trim()) form.append('text', text);
    else {
      messages.say(t('val.needTranslation'), 'err');
      return;
    }
    form.append('force_language', String(force));
    void validation.start({
      corpusId: p.source_corpus_id,
      url: `/api/projects/${p.id}/validate`,
      form,
      source: file?.name ?? '',
    });
  }
  function runAnyway(): void {
    force = true;
    run();
  }

  const fail = (err: unknown) =>
    messages.say(err instanceof ApiError || err instanceof Error ? err.message : String(err), 'err');

  async function saveReport(): Promise<void> {
    try {
      await validation.save('');
      messages.say(t('report.saved'), 'ok');
      await loadSaved();
    } catch (err) {
      fail(err);
    }
  }
  async function openReport(r: SavedValidation): Promise<void> {
    try {
      await validation.openSaved(r.id);
    } catch (err) {
      fail(err);
    }
  }
  async function deleteReport(r: SavedValidation): Promise<void> {
    try {
      await del(`/api/reports/${r.id}`);
      if (validation.savedId === r.id) validation.reset();
      messages.say(t('report.deleted'), 'ok');
      await loadSaved();
    } catch (err) {
      fail(err);
    }
  }

  // ------------------------------------------------------------------ report
  const flagLabel = (f: ValidationFlag) => t(flagKey(f));

  const rows = $derived(report ? visibleRows(report.rows, filter) : []);
  // A chosen row the filter hides is no longer chosen (its panel goes with it).
  $effect.pre(() => {
    const s = selected;
    if (s && !rows.some((r) => r.concept_id === s.concept_id)) selected = null;
  });
  const marked = $derived(report && selected ? highlightsOf(report, selected.concept_id) : null);
  const workbookUrl = $derived(`${validation.resultPath}?${qs({ format: 'xlsx' })}`);
  const tableHeight = (n: number) => `min(calc(${Math.max(n, 1) + 1} * var(--row-h) + 18px), 22rem)`;

  const termCols = $derived<Column<ValidationRow>[]>([
    { key: 'src_term', label: t('val.col.source'), hint: t('colhelp.valSource'), width: 'minmax(10rem, 2fr)' },
    { key: SRC_COUNT, label: '×', hint: t('colhelp.valCount'), num: true, width: '4rem', value: (r) => r.source_count },
    {
      key: 'approved',
      label: t('val.col.approved'),
      hint: t('colhelp.valApproved'),
      width: 'minmax(10rem, 2fr)',
      value: (r) => r.approved.map((a) => a.term).join(' '),
    },
    {
      key: 'variants',
      label: t('val.col.variants'),
      hint: t('colhelp.valVariants'),
      width: 'minmax(12rem, 3fr)',
      value: (r) => r.variants.map((v) => v.term).join(' '),
    },
    {
      key: 'flag',
      label: t('val.col.flag'),
      hint: t('colhelp.valFlag'),
      width: '9rem',
      value: (r) => flagLabel(r.flag),
    },
  ]);
  const evidenceCols = $derived<Column<ValidationEvidence>[]>([
    { key: 'item', label: t('val.ev.item'), hint: t('colhelp.evItem'), width: 'minmax(12rem, 2fr)' },
    { key: 'target_docs', label: t('val.ev.target'), hint: t('colhelp.evTarget'), num: true, width: '8rem' },
    {
      key: 'note',
      label: t('val.ev.note'),
      hint: t('colhelp.evNote'),
      width: 'minmax(10rem, 1fr)',
      value: (r) => noteLabel(r.note),
    },
  ]);
  const noteLabel = (note: string) =>
    note === 'rare' ? t('val.note.rare') : note === 'not found' ? t('val.note.notFound') : t('val.note.phrase');
</script>

{#snippet termCell(row: ValidationRow, col: Column<ValidationRow>)}
  {#if col.key === 'src_term'}
    <b>{row.src_term}</b>
  {:else if col.key === SRC_COUNT}
    ×{row.source_count}
  {:else if col.key === 'approved'}
    <span class="cell-wrap">
      {#each row.approved as a (a.term)}
        <span class="appr">{a.term} <span class="count" class:zero={a.count === 0}>×{a.count}</span></span>
      {/each}
    </span>
  {:else if col.key === 'variants'}
    <span class="cell-wrap">
      {#each row.variants as v (v.term)}
        <span class="tr" title={v.other_concept ? t('val.otherConcept') : t(`badge.${v.status}`)}>
          <Badge
            kind={v.status as 'candidate' | 'admitted' | 'superseded' | 'forbidden'}
            label={`${v.term} ×${v.count}`}
          />
        </span>
      {/each}
    </span>
  {:else if col.key === 'flag'}
    {#if row.flag === 'not settled'}
      <a
        class="flag unsettled"
        href={hrefFor('termbase', { concept: String(row.concept_id) })}
        title={t('val.unsettledHint')}
      >
        {flagLabel(row.flag)}
      </a>
    {:else}
      <span class="flag" data-flag={row.flag}>{flagLabel(row.flag)}</span>
    {/if}
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

{#snippet evidenceCell(row: ValidationEvidence, col: Column<ValidationEvidence>)}
  {#if col.key === 'item'}
    <b>{row.item}</b>
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

{#snippet savedMeta(r: SavedValidation)}
  {fmtDateTime(r.created)} · {sourceLabel(r)} → {translationLabel(r)} · {summaryLine(r.summary)}
{/snippet}

<div class="val">
  {#if !project}
    {#if corpusStore.loaded}<NoCorpus />{/if}
  {:else}
    <div class="body">
      <form
        class="card"
        onsubmit={(e) => {
          e.preventDefault();
          run();
        }}
        aria-label={t('val.toolbar')}
      >
        <fieldset>
          <legend>{t('val.source')}</legend>
          <div class="modes">
            <label><input type="radio" name="val-mode" value="doc" bind:group={mode} /> {t('val.mode.doc')}</label>
            <label><input type="radio" name="val-mode" value="paste" bind:group={mode} /> {t('val.mode.paste')}</label>
          </div>
          {#if mode === 'doc'}
            {#if docs.length}
              <Select
                label={t('val.doc')}
                bind:value={docId}
                options={docs.map((d) => ({ value: String(d.id), label: d.title }))}
              />
            {:else}
              <p class="muted">{t('val.noDocs')}</p>
            {/if}
          {:else}
            <textarea
              rows="4"
              bind:value={passage}
              aria-label={t('val.passage')}
              placeholder={t('val.passagePlaceholder')}></textarea>
          {/if}
        </fieldset>
        <fieldset>
          <legend>{t('val.translation', { lang: project.tgt_lang })}</legend>
          <label class="upload">
            <span class="lbl">{t('val.file')}</span>
            <input type="file" accept={ACCEPT} onchange={(e) => (file = e.currentTarget.files?.[0] ?? null)} />
          </label>
          <textarea rows="4" bind:value={text} aria-label={t('val.paste')} placeholder={t('val.pastePlaceholder')}
          ></textarea>
        </fieldset>
        <p class="privacy">
          <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
            <rect x="3" y="7" width="10" height="7" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5" />
            <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" stroke-width="1.5" />
          </svg>
          {t('val.privacy')}
        </p>
        <div class="actions">
          <Button type="submit" variant="primary" disabled={busy} pending={!report && !busy && !error}>
            {t('val.go')}
          </Button>
          <Toggle bind:checked={force} label={t('report.force')} />
          <span class="progress" aria-live="polite">
            {#if busy}
              {#if job && job.status !== 'queued'}
                <progress max="100" value={Math.round((job.progress || 0) * 100)}></progress>
                {t('report.running')}
              {:else}
                {t('report.queued')}
              {/if}
            {/if}
          </span>
        </div>
      </form>
      {#if error}
        <div class="failed">
          <p class="error" role="alert">{t('val.failed', { error })}</p>
          {#if validation.errorCode === 'language_mismatch'}
            <Button onclick={runAnyway} disabled={busy}>{t('val.anyway')}</Button>
          {/if}
        </div>
      {/if}

      <SavedReports
        reports={saved}
        openId={validation.savedId}
        meta={savedMeta}
        onopen={openReport}
        ondelete={deleteReport}
        confirmBody={(title) => t('val.confirmBody', { title })}
      />

      {#if report}
        <div class="reportbar">
          <b class="what">{sourceLabel(report)} → {translationLabel(report)}</b>
          <ul class="chips" aria-label={t('val.summary')}>
            {#each summaryChips(report.summary) as c (c.flag)}
              <li class="chip" data-flag={c.flag}>{c.n} {flagLabel(c.flag)}</li>
            {/each}
          </ul>
          <span class="grow"></span>
          {#if validation.savedId === null}
            <Button onclick={saveReport}>{t('report.save')}</Button>
          {:else}
            <span class="muted">{t('report.savedState')}</span>
          {/if}
          <a class="csv" href={workbookUrl} download>{t('report.excelAll')}</a>
        </div>

        <section aria-labelledby="val-check-h">
          <h3 id="val-check-h">{t('val.check')}</h3>
          <div class="filter" role="group" aria-label={t('val.filter')}>
            <button type="button" class="chip" aria-pressed={filter === 'flagged'} onclick={() => (filter = 'flagged')}>
              {t('val.flagged')}
            </button>
            <button type="button" class="chip" aria-pressed={filter === 'all'} onclick={() => (filter = 'all')}>
              {t('val.all')}
            </button>
          </div>
          <div class="table" style:height={tableHeight(rows.length)}>
            <DataTable
              columns={termCols}
              {rows}
              rowKey={(r) => r.concept_id}
              bind:selected
              cell={termCell}
              emptyText={filter === 'flagged' ? t('val.emptyFlagged') : t('val.emptyAll')}
            />
          </div>
          <p class="muted">{t('val.footnote')}</p>
        </section>

        <section class="text" aria-label={t('val.inTextTitle')}>
          {#if report.text_kept === false}
            <p class="muted">{t('val.notKept')}</p>
          {:else if selected && marked}
            <h3>
              {t(marked.places === 1 ? 'val.inText1' : 'val.inText', { term: selected.src_term, n: marked.places })}
            </h3>
            {#each marked.paragraphs as p, i (i)}
              <p class="para"><Highlight text={p.text} ranges={p.ranges} /></p>
            {/each}
            <p class="muted">{t('val.legend')}</p>
          {:else}
            <p class="muted">{t('val.pickRow')}</p>
          {/if}
        </section>

        <section aria-labelledby="val-ev-h">
          <h3 id="val-ev-h">{t('val.evidence')}</h3>
          {#if report.evidence.empty_target}
            <p class="muted">{t('val.emptyTarget')}</p>
          {:else}
            <p class="muted">{t('val.evidenceIntro')}</p>
            <div class="table" style:height={tableHeight(report.evidence.items.length)}>
              <DataTable
                columns={evidenceCols}
                rows={report.evidence.items}
                rowKey={(r) => r.item}
                cell={evidenceCell}
                emptyText={t('val.noEvidence')}
              />
            </div>
          {/if}
        </section>
      {:else if !busy && !error}
        <ReadyHint title={t('val.start')} hint={t('val.startHint')} />
      {/if}
    </div>
  {/if}
</div>

<style>
  .val {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .body {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
    padding: var(--s-2) var(--s-3) var(--s-4);
  }
  .card {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
    padding: var(--s-2) var(--s-3);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    background: var(--panel);
  }
  fieldset {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    margin: 0;
    padding: 0;
    border: 0;
    min-width: 0;
  }
  legend,
  .lbl {
    padding: 0;
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
  }
  .modes {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .upload {
    display: inline-flex;
    flex-direction: column;
    gap: 2px;
  }
  textarea {
    width: 100%;
    box-sizing: border-box;
  }
  .privacy {
    display: flex;
    align-items: center;
    gap: var(--s-1);
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .actions,
  .failed,
  .reportbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .progress {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .progress progress {
    width: 8rem;
  }
  .muted {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .error {
    margin: 0;
    color: var(--danger);
  }
  .grow {
    flex: 1;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-1);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .chip {
    padding: 0 var(--s-2);
    border: 1px solid var(--line);
    border-radius: 999px;
    background: var(--surface);
    font-size: var(--fs-small);
    line-height: 1.6;
  }
  .chip[data-flag='forbidden used'],
  .flag[data-flag='forbidden used'] {
    color: var(--status-forbidden);
    border-color: currentColor;
  }
  .chip[data-flag='missing'],
  .chip[data-flag='mixed'],
  .flag[data-flag='missing'],
  .flag[data-flag='mixed'] {
    color: var(--status-candidate);
    border-color: currentColor;
  }
  .chip[data-flag='as expected'],
  .flag[data-flag='as expected'] {
    color: var(--status-approved);
  }
  button.chip {
    cursor: pointer;
    color: var(--fg);
  }
  button.chip[aria-pressed='true'] {
    border-color: var(--accent);
    color: var(--accent);
    font-weight: 600;
  }
  .filter {
    display: flex;
    gap: var(--s-1);
    margin: var(--s-1) 0;
  }
  .flag {
    display: inline-block;
    padding: 0 var(--s-1);
    border: 1px solid var(--line);
    border-radius: 999px;
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .flag.unsettled {
    color: var(--muted);
    border-style: dashed;
  }
  .count {
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }
  .count.zero {
    color: var(--danger);
    font-weight: 600;
  }
  .table {
    flex: none;
  }
  h3 {
    margin: var(--s-2) 0 0;
    font-size: var(--fs-base);
  }
  .text {
    position: relative;
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    padding: var(--s-2) var(--s-3);
    background: var(--panel);
    max-height: 22rem;
    overflow: auto;
  }
  .text h3 {
    margin: 0 0 var(--s-1);
  }
  .para {
    margin: 0 0 var(--s-1);
    line-height: 1.7;
  }
  .csv {
    font-size: var(--fs-small);
  }
  .what {
    overflow-wrap: anywhere;
  }
</style>
