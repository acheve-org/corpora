<script lang="ts">
  import { untrack } from 'svelte';
  import { setLastBenchConcept } from '../lib/candidateFor.svelte';
  import { languageName } from '../lib/context.svelte';
  import { corpusStore } from '../lib/corpus.svelte';
  import { fmt, t } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { noteWorklist } from '../lib/progress.svelte';
  import { go, replace, route } from '../lib/router.svelte';
  import {
    addCandidate,
    candidateError,
    candidateLines,
    compare,
    loadEntry,
    loadWorklist,
    removeCandidate,
    saveEntry,
    MAX_CANDIDATES,
    TRANSLATION_STATUSES,
    verdictKey,
    type WorkFilter,
  } from '../lib/translations.svelte';
  import type { CompareRow, ConcordanceLine, Side, TranslationCandidate, TranslationEntry, Worklist } from '../lib/types';
  import Button from '../lib/ui/Button.svelte';
  import EmptyCard from '../lib/ui/EmptyCard.svelte';
  import ListPanel from '../lib/ui/ListPanel.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';

  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));
  const uid = $props.id();

  // Restored from the address: `#/translations?filter=all&concept=12`.
  const initial = untrack(() => ({ ...route.params }));
  let filter = $state<WorkFilter>(initial.filter === 'all' ? 'all' : 'open');
  let conceptId = $state<number | null>(Number.parseInt(initial.concept ?? '', 10) || null);

  let worklist = $state.raw<Worklist | null>(null);
  let entry = $state.raw<TranslationEntry | null>(null);
  // The status chosen for each candidate (term id), saved with Save and next.
  let statuses = $state<Record<number, string>>({});
  let rows = $state.raw<CompareRow[]>([]);
  let comparing = $state(false);
  let saving = $state(false);
  let draft = $state('');
  let addError = $state('');
  let adding = $state(false);
  // The candidate whose lines are shown (lower case), and its lines.
  let shownCand = $state<string | null>(null);
  let lines = $state.raw<ConcordanceLine[]>([]);
  let linesTotal = $state(0);
  // Stacked screens show the list or the entry: choosing opens the entry, Back closes it.
  let panelOpen = $state(false);
  let entrySeq = 0;
  let compareSeq = 0;
  let linesSeq = 0;

  // The project of the working side (either side) and its two corpora.
  const projectId = $derived(corpusStore.current?.project_id ?? null);
  const side = (role: 'source' | 'target') => corpusStore.list.find((c) => c.project_id === projectId && c.role === role) ?? null;
  const source = $derived(side('source'));
  const target = $derived(side('target'));

  const items = $derived(worklist?.items ?? []);
  const open = $derived(worklist ? worklist.total - worklist.settled : 0);
  // One per distinct translation (any case): synonyms or imports can carry the same translation on several rows.
  const candidates = $derived(groupTranslations(entry?.candidates ?? []));
  // The translations compared: at most MAX_CANDIDATES (the server measures no more).
  const compared = $derived(candidates.slice(0, MAX_CANDIDATES));
  const measured = $derived(new Map(rows.map((r) => [r.candidate.toLowerCase(), r])));
  // The entry Skip opens: the next one, the first after the last (as Save and next), none when this is the only one.
  const nextItem = $derived.by(() => {
    const at = items.findIndex((i) => i.concept_id === conceptId);
    const item = items[at + 1] ?? items[0] ?? null;
    return item && item.concept_id !== conceptId ? item : null;
  });

  interface Translation {
    /** The translation as its first row writes it. */
    term: string;
    key: string;
    /** Every termbase row of the concept carrying it. */
    ids: number[];
  }

  function groupTranslations(rows: TranslationCandidate[]): (Translation & { first: TranslationCandidate })[] {
    const groups: (Translation & { first: TranslationCandidate })[] = [];
    for (const c of rows) {
      const key = c.tgt_term.toLowerCase();
      const g = groups.find((x) => x.key === key);
      if (g) g.ids.push(c.id);
      else groups.push({ term: c.tgt_term, key, ids: [c.id], first: c });
    }
    return groups;
  }

  /** The status of a translation is set on every row carrying it. */
  function setStatus(g: Translation, status: string): void {
    for (const id of g.ids) statuses[id] = status;
  }

  // A new project (another side of the same project keeps the bench as it is).
  $effect(() => {
    const pid = projectId;
    untrack(() => {
      worklist = null;
      entry = null;
      if (pid !== null) void refresh(true);
    });
  });

  /** Reads the worklist; `pick` opens the entry of the address, or the first one. */
  async function refresh(pick: boolean): Promise<void> {
    const pid = projectId;
    if (pid === null) return;
    try {
      const list = await loadWorklist(pid, filter);
      if (pid !== projectId) return;
      worklist = list;
      noteWorklist(pid, list);
      if (pick) {
        const id = conceptId ?? list.items[0]?.concept_id ?? null;
        if (id !== null) void choose(id, false);
      }
    } catch (err) {
      messages.say(errMsg(err), 'err');
    }
  }

  /** Opens an entry: its header and candidates, then compares them. */
  async function choose(id: number, openPanel = true): Promise<void> {
    const pid = projectId;
    if (pid === null) return;
    conceptId = id;
    setLastBenchConcept(id); // the default entry of *Add as candidate for…*
    if (openPanel) panelOpen = true;
    replace('translations', { filter: filter === 'all' ? 'all' : '', concept: String(id) });
    const n = ++entrySeq;
    draft = '';
    addError = '';
    try {
      const e = await loadEntry(pid, id);
      if (n !== entrySeq) return;
      entry = e;
      statuses = Object.fromEntries(e.candidates.map((c) => [c.id, c.status]));
      rows = [];
      shownCand = null;
      lines = [];
      await runCompare();
    } catch (err) {
      if (n === entrySeq) messages.say(errMsg(err), 'err');
    }
  }

  /** Measures the entry's candidates in the Target corpus; shows the lines of the first one found. */
  async function runCompare(): Promise<void> {
    const pid = projectId;
    if (pid === null || !entry) return;
    const n = ++compareSeq;
    comparing = true;
    try {
      const found = await compare(pid, compared.map((g) => g.term));
      if (n !== compareSeq) return;
      rows = found;
      if (!shownCand || !found.some((r) => r.candidate.toLowerCase() === shownCand)) {
        const first = found.find((r) => r.hits > 0);
        if (first) void showLines(first.candidate);
        else {
          shownCand = null;
          lines = [];
        }
      }
    } catch (err) {
      if (n === compareSeq) messages.say(errMsg(err), 'err');
    } finally {
      if (n === compareSeq) comparing = false;
    }
  }

  async function showLines(candidate: string): Promise<void> {
    const key = candidate.toLowerCase();
    shownCand = key;
    lines = [];
    linesTotal = 0;
    const row = measured.get(key);
    if (!target || !row || row.hits === 0) return;
    const n = ++linesSeq;
    try {
      const res = await candidateLines(target.id, row.base_form);
      if (n !== linesSeq) return;
      lines = res.lines;
      linesTotal = res.total;
    } catch (err) {
      if (n === linesSeq) messages.say(errMsg(err), 'err');
    }
  }

  /** The candidate count of the open entry in its worklist row, kept in step after an add or a removal. */
  function recount(): void {
    if (!worklist || !entry) return;
    const n = candidates.length;
    worklist = { ...worklist, items: worklist.items.map((i) => (i.concept_id === conceptId ? { ...i, candidates: n } : i)) };
  }

  async function add(): Promise<void> {
    const text = draft.trim();
    const pid = projectId;
    if (!text || pid === null || conceptId === null || !entry || adding) return;
    adding = true;
    addError = '';
    try {
      const c = await addCandidate(pid, conceptId, text);
      entry = { ...entry, candidates: [...entry.candidates, c] };
      statuses[c.id] = c.status;
      draft = '';
      recount();
      await runCompare();
    } catch (err) {
      addError = candidateError(err);
    } finally {
      adding = false;
    }
  }

  /** Removes a translation: every row of the concept carrying it. */
  async function remove(g: Translation): Promise<void> {
    const pid = projectId;
    if (pid === null || conceptId === null || !entry) return;
    try {
      for (const id of g.ids) {
        await removeCandidate(pid, conceptId, id);
        entry = { ...entry, candidates: entry.candidates.filter((c) => c.id !== id) };
        delete statuses[id];
      }
      recount();
      await runCompare();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    }
    // A removal can unsettle the entry (its approved translation gone): the worklist totals, and with them the job's
    // progress, are read again.
    await refresh(false);
  }

  async function saveAndNext(): Promise<void> {
    const pid = projectId;
    if (pid === null || conceptId === null || saving || comparing) return;
    saving = true;
    try {
      const { next } = await saveEntry(pid, conceptId, { ...statuses }, filter);
      await refresh(false);
      const id = next ?? worklist?.items.find((i) => i.concept_id !== conceptId)?.concept_id ?? null;
      if (id !== null) await choose(id);
      else {
        conceptId = null;
        entry = null;
        replace('translations', { filter: filter === 'all' ? 'all' : '' });
      }
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      saving = false;
    }
  }

  function setFilter(f: WorkFilter): void {
    if (f === filter) return;
    filter = f;
    replace('translations', { filter: f === 'all' ? 'all' : '', concept: conceptId === null ? '' : String(conceptId) });
    void refresh(conceptId === null);
  }

  /** Opens a side of the project on another screen (the working side changes with it). */
  async function openOn(on: Side, screen: 'frequency' | 'concordance', params: Record<string, string> = {}) {
    const corpusId = on === 'source' ? source?.id : target?.id;
    if (corpusId === undefined) return;
    if (corpusStore.currentId !== corpusId) await corpusStore.select(corpusId);
    go(screen, { ...params, side: on });
  }


  const candCount = (n: number) => (n === 0 ? t('tr.candidates0') : n === 1 ? t('tr.candidates1') : t('tr.candidates', { n: fmt(n) }));
  const percent = (share: number) => fmt(share, { style: 'percent', maximumFractionDigits: 0 });
  const grammar = (pos: string, gender: string) => [pos, gender].filter(Boolean).join(' · ');
</script>

{#if projectId === null}
  {#if corpusStore.loaded}<NoCorpus />{/if}
{:else if worklist && worklist.total === 0}
  <div class="empty">
    <EmptyCard icon="book" title={t('tr.empty')} hint={t('tr.emptyHint')}>
      {#snippet actions()}
        <Button variant="primary" onclick={() => void openOn('source', 'frequency')}>{t('empty.cand.open')}</Button>
      {/snippet}
    </EmptyCard>
  </div>
{:else if worklist}
  <ListPanel label={t('tr.worklist')} showPanel={panelOpen} onback={() => (panelOpen = false)}>
    {#snippet list()}
      <div class="progress">
        <span class="ptext">{t('tr.progress', { settled: fmt(worklist!.settled), total: fmt(worklist!.total) })}</span>
        <span class="bar" aria-hidden="true"><span style:width="{worklist!.total ? (worklist!.settled / worklist!.total) * 100 : 0}%"></span></span>
      </div>
      <div class="chips" role="group" aria-label={t('tr.filter')}>
        <button type="button" class="chip" aria-pressed={filter === 'open'} onclick={() => setFilter('open')}
          >{t('tr.filter.open', { n: fmt(open) })}</button
        >
        <button type="button" class="chip" aria-pressed={filter === 'all'} onclick={() => setFilter('all')}>{t('tr.filter.all')}</button>
      </div>
      {#if items.length}
        <ul class="wl">
          {#each items as it (it.concept_id)}
            <li>
              <button type="button" class="pick" aria-pressed={it.concept_id === conceptId} onclick={() => void choose(it.concept_id)}>
                <span class="term">{it.src_term}</span>
                <span class="hits">{fmt(it.source_hits)}</span>
                <span class="state" class:settled={it.settled}>{it.settled ? t('tr.settled') : candCount(it.candidates)}</span>
              </button>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="note list-note">{t('tr.allSettled')}</p>
      {/if}
    {/snippet}

    {#snippet panel()}
      <section class="bench">
        {#if entry && entry.entry.concept_id === conceptId}
          {@const e = entry.entry}
          <header>
            <div class="title">
              <h2>{e.src_term}</h2>
              {#if grammar(e.pos, e.src_gender)}<span class="gram">{grammar(e.pos, e.src_gender)}</span>{/if}
            </div>
            {#if e.synonyms.length}<p class="note">{t('tr.synonyms', { terms: e.synonyms.join(', ') })}</p>{/if}
            <p class="note">
              {e.source_docs === 1
                ? t('tr.inTexts1', { n: fmt(e.source_hits) })
                : t('tr.inTexts', { n: fmt(e.source_hits), k: fmt(e.source_docs) })}
            </p>
            {#if e.example}<p class="example">{e.example}</p>{/if}
          </header>

          <div class="cands">
            {#each candidates as g (g.key)}
              <span class="cand">
                {g.term}
                <button type="button" class="x" aria-label={t('tr.remove', { term: g.term })} onclick={() => void remove(g)}>×</button>
              </span>
            {/each}
            <input
              class="add"
              bind:value={draft}
              maxlength="200"
              placeholder={t('tr.addPlaceholder')}
              aria-label={t('tr.add')}
              aria-describedby={addError ? `${uid}-adderr` : undefined}
              onkeydown={(ev) => {
                if (ev.key === 'Enter') {
                  ev.preventDefault();
                  void add();
                }
              }}
            />
          </div>
          {#if addError}<p class="err" id="{uid}-adderr" role="alert">{addError}</p>{/if}

          {#if candidates.length}
            <table class:busy={comparing}>
              <thead>
                <tr>
                  <th>{t('tr.col.candidate')}</th>
                  <th class="num">{t('tr.col.hits')}</th>
                  <th class="num">{t('tr.col.docs')}</th>
                  <th>{t('tr.col.share')}</th>
                  <th>{t('tr.col.domain')}</th>
                  <th>{t('tr.col.status')}</th>
                </tr>
              </thead>
              <tbody>
                {#each candidates as g, i (g.key)}
                  {@const c = g.first}
                  {@const r = measured.get(g.key)}
                  <tr class:shown={shownCand === g.key}>
                    <td>
                      <button type="button" class="cname" onclick={() => void showLines(c.tgt_term)}>{c.tgt_term}</button>
                      {#if r && r.base_form.toLowerCase() !== c.tgt_term.toLowerCase()}
                        <span class="base" title={t('tr.baseForm')}><span aria-hidden="true">→</span> <span>{r.base_form}</span></span>
                      {/if}
                      {#if c.evidence}
                        <span class="saved">{t('tr.measured', { hits: fmt(c.evidence.hits), date: c.evidence.measured })}</span>
                      {/if}
                    </td>
                    {#if i >= MAX_CANDIDATES}
                      <td class="num muted" colspan="3">—</td>
                    {:else if !r}
                      <td class="num muted" colspan="3">…</td>
                    {:else if r.hits === 0}
                      <td colspan="3">
                        <span class="nf">{t('tr.notFound')}</span>
                        <span class="saved">{t('tr.notFoundHint')}</span>
                      </td>
                    {:else}
                      <td class="num"><span>{fmt(r.hits)}</span> · <span class="muted">{fmt(r.per_million)}</span></td>
                      <td class="num">{fmt(r.docs)}/{fmt(r.total_docs)}</td>
                      <td>
                        <span class="share">
                          <span class="sbar" aria-hidden="true"><span style:width="{r.share * 100}%"></span></span>
                          <span>{percent(r.share)}</span>
                        </span>
                      </td>
                    {/if}
                    <td>{#if r}<span class="verdict {r.domain.replace(/ /g, '-')}">{t(verdictKey(r.domain))}</span>{/if}</td>
                    <td>
                      <select
                        value={statuses[c.id]}
                        onchange={(ev) => setStatus(g, ev.currentTarget.value)}
                        aria-label={t('tr.statusOf', { term: g.term })}
                      >
                        {#each TRANSLATION_STATUSES as s (s)}<option value={s}>{t(`badge.${s}`)}</option>{/each}
                      </select>
                    </td>
                  </tr>
                {/each}
              </tbody>
            </table>
            {#if candidates.length > MAX_CANDIDATES}<p class="note">{t('tr.firstCompared', { n: MAX_CANDIDATES })}</p>{/if}
            <p class="note">{t('tr.footnote', { language: languageName(target?.lang ?? '') })}</p>

            {#if shownCand}
              {@const r = measured.get(shownCand)}
              <section class="lines" aria-labelledby="{uid}-lines">
                <div class="lh">
                  <h3 id="{uid}-lines">{t('tr.lines', { term: candidates.find((g) => g.key === shownCand)?.term ?? shownCand })}</h3>
                  {#if r && r.hits > 0}
                    <!-- A button, not a link: the address cannot carry the working side, so a new tab would search the current one. -->
                    <button type="button" class="cname more" onclick={() => void openOn('target', 'concordance', { q: r.base_form, unit: 'lemma' })}
                      >{t('tr.allLines', { n: fmt(linesTotal || r.hits) })}</button
                    >
                  {/if}
                </div>
                {#if r && r.hits === 0}
                  <p class="note">{t('tr.notFound')}</p>
                {:else}
                  <ol class="kwic">
                    {#each lines as l (`${l.doc_id}:${l.pos}`)}
                      <li title={l.doc}>
                        <span class="left">{l.left}</span>
                        <mark>{l.node}</mark>
                        <span class="right">{l.right}</span>
                      </li>
                    {/each}
                  </ol>
                {/if}
              </section>
            {:else}
              <p class="note">{t('tr.linesHint')}</p>
            {/if}
          {:else}
            <p class="note">{t('tr.noCandidates')}</p>
          {/if}

          <div class="actions">
            <Button disabled={!nextItem || saving} onclick={() => nextItem && void choose(nextItem.concept_id)}>{t('tr.skip')}</Button>
            <Button variant="primary" disabled={comparing || saving || !candidates.length} onclick={() => void saveAndNext()}
              >{t('tr.saveNext')}</Button
            >
          </div>
        {/if}
      </section>
    {/snippet}
  </ListPanel>
{/if}

<style>
  .empty {
    padding: var(--page-pad);
  }
  .progress {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    padding: var(--s-4) var(--s-4) var(--s-2);
  }
  .ptext {
    font-weight: 600;
  }
  .bar,
  .sbar {
    display: block;
    height: 6px; /* literal: a thin progress bar */
    background: var(--surface);
    border-radius: var(--radius);
    overflow: hidden;
  }
  .bar > span,
  .sbar > span {
    display: block;
    height: 100%;
    background: var(--accent);
  }
  .chips {
    display: flex;
    gap: var(--s-1);
    padding: 0 var(--s-4) var(--s-2);
  }
  .chip {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
    border-radius: 999px; /* literal: a pill */
  }
  .chip[aria-pressed='true'] {
    color: var(--accent-fg);
    background: var(--accent);
    border-color: var(--accent);
  }
  .wl {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    margin: 0;
    padding: 0 var(--s-2) var(--s-2);
    list-style: none;
  }
  .pick {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0 var(--s-2);
    width: 100%;
    height: auto; /* base.css gives every button a fixed control height */
    min-height: var(--row-h);
    padding: var(--s-2) var(--s-3);
    text-align: left;
    background: transparent;
    border: 1px solid transparent;
    border-radius: var(--radius-lg);
  }
  .pick[aria-pressed='true'] {
    background: var(--panel);
    border-color: var(--accent);
    box-shadow: inset 3px 0 0 var(--accent); /* literal: the selection bar width */
  }
  .term {
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .hits {
    color: var(--muted);
    font-size: var(--fs-small);
    font-variant-numeric: tabular-nums;
  }
  .state {
    grid-column: 1 / -1;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .state.settled {
    color: var(--status-approved);
  }
  .bench {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    min-width: 0;
    padding: var(--page-pad) var(--s-6);
  }
  header {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .title {
    display: flex;
    align-items: baseline;
    gap: var(--s-2);
  }
  h2 {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .gram {
    padding: 0 var(--s-1);
    color: var(--muted);
    font-size: var(--fs-small);
    border: 1px solid var(--line);
    border-radius: var(--radius);
  }
  .example {
    margin: 0;
    font-style: italic;
  }
  .note {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .list-note {
    padding: 0 var(--s-4);
  }
  .cands {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
  }
  .cand {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    padding: 0 0 0 var(--s-2);
    background: var(--accent-soft);
    border-radius: 999px; /* literal: a pill */
  }
  .x {
    height: auto;
    padding: 0 var(--s-2);
    background: transparent;
    border-color: transparent;
    border-radius: 999px; /* literal: a pill */
  }
  .add {
    width: 14rem;
    border-style: dashed;
  }
  .err {
    margin: 0;
    color: var(--danger);
    font-size: var(--fs-small);
    font-weight: 600;
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  table.busy {
    opacity: 0.6;
  }
  th,
  td {
    padding: var(--s-1) var(--s-2);
    text-align: left;
    border-bottom: 1px solid var(--line);
  }
  th {
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  tr.shown td {
    background: var(--panel);
  }
  .cname {
    height: auto;
    padding: 0;
    font-weight: 600;
    color: var(--accent);
    background: transparent;
    border: none;
  }
  .more {
    font-weight: normal;
    text-decoration: underline;
  }
  .base,
  .saved,
  .muted {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .saved {
    display: block;
  }
  .nf {
    font-weight: 600;
  }
  .share {
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
  .sbar {
    flex: 1;
    min-width: 3rem;
  }
  .verdict {
    padding: 0 var(--s-1);
    font-size: var(--fs-small);
    border: 1px solid currentColor;
    border-radius: var(--radius);
    white-space: nowrap;
  }
  .verdict.domain {
    color: var(--status-approved);
  }
  .verdict.general {
    color: var(--status-candidate);
  }
  .verdict.not-found,
  .verdict.no-base-corpus {
    color: var(--muted);
  }
  .lines {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .lh {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--s-2);
  }
  h3 {
    margin: 0;
    font-size: var(--fs-small);
  }
  .kwic {
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--fs-small);
  }
  .kwic li {
    padding: 2px 0; /* literal: tight concordance lines */
    border-bottom: 1px solid var(--line);
  }
  .kwic mark {
    color: var(--hit-query-fg);
    background: var(--hit-query-bg);
  }
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-2);
  }
</style>
