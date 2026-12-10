<script lang="ts">
  import { onDestroy, onMount, tick, untrack } from 'svelte';
  import { post } from '../api';
  import { setLastBenchConcept } from '../candidateFor.svelte';
  import { targetWords } from '../candidates.svelte';
  import { suggestions, termDraft, type Concept, type Translation } from '../concepts';
  import { languageName } from '../context.svelte';
  import { corpusStore } from '../corpus.svelte';
  import { fmt, fmtDateTime, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { go } from '../router.svelte';
  import { hrefFor } from '../routes';
  import { openTerm } from '../term.svelte';
  import {
    addCandidate,
    candidateError,
    candidateLines,
    compare,
    loadEntry,
    MAX_CANDIDATES,
    removeCandidate,
    setStatus,
    TRANSLATION_STATUSES,
    verdictKey,
  } from '../translations.svelte';
  import type { CompareRow, ConcordanceLine, JoinResult, Project } from '../types';
  import { viewport } from '../viewport.svelte';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';

  /** One concept beside the list. The parent keys it by concept id. */
  interface Props {
    project: Project;
    concept: Concept;
    all: Concept[];
    shared: Map<string, number[]>;
    onchanged(): Promise<void>;
    onopen(id: number): void;
    onclose(): void;
    onjoined(r: JoinResult): void;
  }
  let { project, concept, all, shared, onchanged, onopen, onclose }: Props = $props();
  const uid = $props.id();
  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));

  let heading: HTMLElement | undefined = $state();
  let confirmOpen = $state(false);
  // An example found in the Source texts, for a concept none of whose entries stores one.
  let found = $state('');

  const name = $derived(concept.terms.join(' · '));
  const grammar = $derived.by(() => {
    const { pos, src_gender } = concept.rows[0];
    return [pos, src_gender ? t(`term.gender.${src_gender}`) : ''].filter(Boolean).join(', ');
  });
  const stored = $derived(concept.rows.find((r) => r.context)?.context ?? '');
  const example = $derived(stored || found);
  const origins = $derived([...new Set(concept.rows.map((r) => r.origin).filter(Boolean))].join(', '));

  // A negative id is a row without a concept: nothing that names a concept to the server is offered for it.
  const editable = $derived(concept.id > 0);
  // The server measures no more than these.
  const compared = $derived(concept.translations.slice(0, MAX_CANDIDATES));
  // A string, so that a reload which leaves the translations as they were does not measure again.
  const comparedTerms = $derived(compared.map((x) => x.term).join('\n'));
  const offered = $derived(suggestions(targetWords(project.id, project.tgt_lang), concept, all));

  let measures = $state.raw<CompareRow[]>([]);
  let comparing = $state(false);
  const measured = $derived(new Map(measures.map((r) => [r.candidate.toLowerCase(), r])));
  // The translation whose lines are shown (its key), and its lines.
  let shownKey = $state<string | null>(null);
  let lines = $state.raw<ConcordanceLine[]>([]);
  let linesTotal = $state(0);
  let draft = $state('');
  let addError = $state('');
  let adding = $state(false);
  let addBox: HTMLInputElement | undefined = $state();
  const removing: Record<string, true> = {}; // translations on their way out, by key
  let compareSeq = 0;
  let linesSeq = 0;
  let gone = false;

  $effect(() => {
    const terms = comparedTerms;
    untrack(() => void measure(terms ? terms.split('\n') : []));
  });

  /** Measures the translations in the Target corpus; shows the lines of the one chosen, or of the first one found. */
  async function measure(terms: string[]): Promise<void> {
    const n = ++compareSeq;
    comparing = true;
    try {
      const rows = await compare(project.id, terms);
      if (n !== compareSeq) return;
      measures = rows;
      const next = rows.find((r) => r.candidate.toLowerCase() === shownKey) ?? rows.find((r) => r.hits > 0);
      if (next) void showLines(next.candidate);
      else {
        linesSeq++;
        shownKey = null;
        lines = [];
      }
    } catch (err) {
      if (n === compareSeq) messages.say(errMsg(err), 'err');
    } finally {
      if (n === compareSeq) comparing = false;
    }
  }

  async function showLines(term: string): Promise<void> {
    const key = term.toLowerCase();
    const n = ++linesSeq;
    shownKey = key;
    lines = [];
    linesTotal = 0;
    const row = measured.get(key);
    if (!row || row.hits === 0) return;
    try {
      const res = await candidateLines(project.target_corpus_id, row.base_form);
      if (n !== linesSeq) return;
      lines = res.lines;
      linesTotal = res.total;
    } catch (err) {
      if (n === linesSeq) messages.say(errMsg(err), 'err');
    }
  }

  /** The Concordance of the Target side (the working side changes with it). */
  async function openConcordance(query: string): Promise<void> {
    const target = project.target_corpus_id;
    if (corpusStore.currentId !== target) await corpusStore.select(target);
    go('concordance', { q: query, unit: 'lemma', side: 'target' });
  }

  /** The button used may be gone with the change: the focus goes to the box rather than to the page. */
  async function keepFocus(): Promise<void> {
    await tick();
    if (document.activeElement === document.body) addBox?.focus();
  }

  async function add(word: string): Promise<void> {
    const text = word.trim();
    if (!text || !editable || adding) return;
    // Read now: the panel may be gone when the answer arrives.
    const reload = onchanged;
    const typed = draft;
    adding = true;
    addError = '';
    try {
      await addCandidate(project.id, concept.id, text);
      if (typed.trim() === text && draft === typed) draft = '';
      await reload();
      if (!gone) await keepFocus();
    } catch (err) {
      if (gone) messages.say(candidateError(err), 'err');
      else addError = candidateError(err);
    } finally {
      adding = false;
    }
  }

  /** Saves a translation's status at once (the server gives it to every row carrying it). */
  async function saveStatus(translation: Translation, select: HTMLSelectElement): Promise<void> {
    const reload = onchanged;
    const before = translation.status;
    try {
      await setStatus(project.id, concept.id, translation.ids[0], select.value);
      await reload();
    } catch (err) {
      select.value = before;
      messages.say(candidateError(err), 'err');
    }
  }

  /** Removes a translation: every row of the concept carrying it. */
  async function drop(translation: Translation): Promise<void> {
    if (removing[translation.key]) return;
    removing[translation.key] = true;
    const reload = onchanged;
    const { id } = concept;
    const ids = [...translation.ids];
    try {
      for (const termId of ids) await removeCandidate(project.id, id, termId);
    } catch (err) {
      messages.say(errMsg(err), 'err');
    }
    // Also after a failure: some rows may be gone.
    await reload();
    delete removing[translation.key];
    if (!gone) await keepFocus();
  }

  /** The other concepts a translation serves. */
  const others = (key: string) =>
    (shared.get(key) ?? [])
      .filter((id) => id !== concept.id)
      .flatMap((id) => all.find((c) => c.id === id) ?? []);
  const approvedIn = (c: Concept, key: string) => c.translations.some((x) => x.key === key && x.status === 'approved');
  const percent = (share: number) => fmt(share, { style: 'percent', maximumFractionDigits: 0 });

  onMount(() => {
    // Stacked, the list this was opened from is gone from view; from a link of another panel, so is the link.
    if (viewport.stacked || document.activeElement === document.body) heading?.focus();
    if (!editable) return;
    setLastBenchConcept(concept.id); // the default entry of *Add as candidate for…*
    if (stored || !concept.hits) return;
    loadEntry(project.id, concept.id).then(
      (e) => (found = e.entry.example),
      () => {}, // the panel stands without an example
    );
  });

  onDestroy(() => {
    // Answers still on their way are for a concept no longer shown.
    gone = true;
    compareSeq++;
    linesSeq++;
  });

  async function remove(): Promise<void> {
    confirmOpen = false;
    // Read now: closing the panel destroys it.
    const ids = concept.rows.map((r) => r.id);
    const reload = onchanged;
    try {
      await post('/api/terms/delete', { ids });
      messages.say(t('tb.deleted'), 'ok');
      onclose();
      await reload();
    } catch (err) {
      messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }
</script>

<section class="concept">
  <header>
    <div class="title">
      <h2 tabindex="-1" bind:this={heading}>{name}</h2>
      <Button onclick={onclose}><span aria-hidden="true">✕</span> {t('common.close')}</Button>
    </div>
    {#if grammar}<p class="note">{grammar}</p>{/if}
    <p class="note">
      {concept.docs === 1
        ? t('tr.inTexts1', { n: fmt(concept.hits) })
        : t('tr.inTexts', { n: fmt(concept.hits), k: fmt(concept.docs) })}
    </p>
    {#if example}<p class="example">{example}</p>{/if}
    <p class="note meta">
      {#if origins}<span>{t('tb.origin', { origin: origins })}</span>{/if}
      {#if concept.updated}<span>{t('tb.updatedOn', { date: fmtDateTime(concept.updated) })}</span>{/if}
    </p>
    <div class="actions">
      <Button onclick={() => openTerm(termDraft(concept.rows[0]))}>{t('tb.editDetails')}</Button>
      <Button variant="danger" onclick={() => (confirmOpen = true)}>{t('tb.delete')}</Button>
    </div>
  </header>

  {#if concept.translations.length}
    <div class="scroll">
      <table class:busy={comparing}>
        <thead>
          <tr>
            <th>{t('tr.col.translation')}</th>
            <th class="num">{t('tr.col.hits')}</th>
            <th class="num">{t('tr.col.docs')}</th>
            <th>{t('tr.col.share')}</th>
            <th>{t('tr.col.domain')}</th>
            <th>{t('tr.col.also')}</th>
            <th>{t('tr.col.status')}</th>
            <th><span class="sr-only">{t('tr.col.actions')}</span></th>
          </tr>
        </thead>
        <tbody>
          {#each concept.translations as x, i (x.key)}
            {@const r = measured.get(x.key)}
            {@const also = others(x.key)}
            <tr class:shown={shownKey === x.key}>
              <td>
                <button type="button" class="cname" aria-pressed={shownKey === x.key} onclick={() => void showLines(x.term)}
                  >{x.term}</button
                >
                {#if r && r.base_form.toLowerCase() !== x.key}
                  <span class="base" title={t('tr.baseForm')}><span aria-hidden="true">→</span> <span>{r.base_form}</span></span>
                {/if}
              </td>
              {#if i >= MAX_CANDIDATES}
                <td class="num muted" colspan="3">—</td>
              {:else if !r}
                <td class="num muted" colspan="3">…</td>
              {:else if r.hits === 0}
                <td colspan="3">
                  <span class="nf">{t('tr.notFound')}</span>
                  <span class="hint">{t('tr.notFoundHint')}</span>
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
                {#each also as c (c.id)}
                  <button type="button" class="cname also" onclick={() => onopen(c.id)}>
                    {c.terms.join(' · ')}
                    {#if approvedIn(c, x.key)}<span aria-hidden="true">✓</span><span class="sr-only">{t('badge.approved')}</span>{/if}
                  </button>
                {:else}
                  <span class="muted">—</span>
                {/each}
              </td>
              <td>
                {#if editable}
                  <select
                    value={x.status}
                    onchange={(e) => void saveStatus(x, e.currentTarget)}
                    aria-label={t('tr.statusOf', { term: x.term })}
                  >
                    {#each TRANSLATION_STATUSES as s (s)}<option value={s}>{t(`badge.${s}`)}</option>{/each}
                  </select>
                {:else}
                  {t(`badge.${x.status}`)}
                {/if}
              </td>
              <td class="tools">
                <button
                  type="button"
                  class="icon"
                  title={t('tr.edit', { term: x.term })}
                  aria-label={t('tr.edit', { term: x.term })}
                  onclick={() => openTerm(termDraft(x.first))}>✎</button
                >
                {#if editable}
                  <button
                    type="button"
                    class="icon"
                    title={t('tr.remove', { term: x.term })}
                    aria-label={t('tr.remove', { term: x.term })}
                    onclick={() => void drop(x)}>×</button
                  >
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    {#if concept.translations.length > MAX_CANDIDATES}<p class="note">{t('tr.firstCompared', { n: MAX_CANDIDATES })}</p>{/if}
    <p class="note">{t('tr.footnote', { language: languageName(project.tgt_lang) })}</p>
  {:else if editable}
    <p class="note">{t('tr.noCandidates')}</p>
  {/if}

  {#if editable}
    {#if offered.length}
      <div class="suggest" role="group" aria-labelledby="{uid}-suggest">
        <span class="note" id="{uid}-suggest">{t('tr.suggest')}</span>
        {#each offered as s (s.item)}
          <button type="button" class="word" disabled={adding} onclick={() => void add(s.item)}>
            + {s.item}
            {#if s.usedFor}<span class="note">{t('tr.usedFor', { term: s.usedFor })}</span>{/if}
          </button>
        {/each}
      </div>
    {:else}
      <p class="note">
        {t('tr.noSuggestions')}
        <a href={hrefFor('frequency', { side: 'target' })}>{t('tr.toWordList')}</a>
      </p>
    {/if}
    <input
      class="add"
      bind:this={addBox}
      bind:value={draft}
      maxlength="200"
      placeholder={t('tr.typeTranslation')}
      aria-label={t('tr.addTranslation')}
      aria-describedby={addError ? `${uid}-adderr` : undefined}
      onkeydown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          void add(draft);
        }
      }}
    />
    {#if addError}<p class="err" id="{uid}-adderr" role="alert">{addError}</p>{/if}
  {/if}

  {#if shownKey}
    {@const r = measured.get(shownKey)}
    <section class="lines" aria-labelledby="{uid}-lines">
      <div class="lh">
        <h3 id="{uid}-lines">{t('tr.lines', { term: concept.translations.find((x) => x.key === shownKey)?.term ?? shownKey })}</h3>
        {#if r && r.hits > 0}
          <!-- A button, not a link: the address cannot carry the working side, so a new tab would search the current one. -->
          <button type="button" class="cname more" onclick={() => void openConcordance(r.base_form)}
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
              <span>{l.left}</span>
              <mark>{l.node}</mark>
              <span>{l.right}</span>
            </li>
          {/each}
        </ol>
      {/if}
    </section>
  {:else if concept.translations.length}
    <p class="note">{t('tr.linesHint')}</p>
  {/if}
</section>

<Dialog bind:open={confirmOpen} title={t('tb.confirmTitle')}>
  <p class="confirm">{t('tb.confirmBody', { term: name })}</p>
  {#snippet footer()}
    <Button onclick={() => (confirmOpen = false)}>{t('common.cancel')}</Button>
    <Button variant="danger" onclick={remove}>{t('tb.delete')}</Button>
  {/snippet}
</Dialog>

<style>
  .concept {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    min-width: 0;
    padding: var(--s-3);
  }
  .meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--s-3);
  }
  header {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .title {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--s-2);
  }
  h2 {
    overflow-wrap: anywhere;
  }
  .note,
  .example,
  .confirm {
    margin: 0;
  }
  .note {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .example {
    font-style: italic;
    overflow-wrap: anywhere;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  /* The panel is narrow: the table scrolls inside it. */
  .scroll {
    overflow-x: auto;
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
  .also {
    display: block;
    font-weight: normal;
    text-align: left;
    text-decoration: underline;
  }
  .more {
    font-weight: normal;
    text-decoration: underline;
  }
  .base,
  .hint,
  .muted {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .hint {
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
    display: block;
    flex: 1;
    min-width: 3rem;
    height: 6px; /* literal: a thin progress bar */
    background: var(--surface);
    border-radius: var(--radius);
    overflow: hidden;
  }
  .sbar > span {
    display: block;
    height: 100%;
    background: var(--accent);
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
  .tools {
    white-space: nowrap;
  }
  .icon {
    padding: 0 var(--s-2);
    background: transparent;
    border-color: transparent;
  }
  .suggest {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
  }
  .suggest > .note {
    width: 100%;
  }
  .word {
    height: auto;
    min-height: var(--row-h);
    padding: 0 var(--s-2);
    color: var(--accent);
    background: transparent;
    border: 1px dashed var(--accent);
    border-radius: 999px; /* literal: a pill */
  }
  .add {
    width: 100%;
    max-width: 20rem;
    border-style: dashed;
  }
  .err {
    margin: 0;
    color: var(--danger);
    font-size: var(--fs-small);
    font-weight: 600;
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
</style>
