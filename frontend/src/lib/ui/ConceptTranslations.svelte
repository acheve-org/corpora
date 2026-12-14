<script lang="ts">
  import Button from './Button.svelte';
  import Icon from './Icon.svelte';
  import IconButton from './IconButton.svelte';
  import { onDestroy, tick, untrack } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import { termDraft, type Concept, type Translation } from '../concepts';
  import { languageName } from '../context.svelte';
  import { fmt, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { openTerm } from '../term.svelte';
  import {
    addCandidate,
    candidateError,
    compare,
    joinConcepts,
    MAX_CANDIDATES,
    removeCandidate,
    setStatus,
    TRANSLATION_STATUSES,
    verdictKey,
  } from '../translations.svelte';
  import type { CompareRow, JoinResult, Project } from '../types';
  import TargetTermPicker from './TargetTermPicker.svelte';
  import TranslationLines from './TranslationLines.svelte';
  import VerdictPopover from './VerdictPopover.svelte';

  /** The concept's translations: measured in the Target corpus, decided, added; and the lines of those opened. */
  interface Props {
    project: Project;
    concept: Concept;
    all: Concept[];
    shared: Map<string, number[]>;
    onchanged(): Promise<void>;
    onopen(id: number): void;
    onjoined(r: JoinResult): void;
  }
  let { project, concept, all, shared, onchanged, onopen, onjoined }: Props = $props();
  const uid = $props.id();
  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));

  // A negative id is a row without a concept: nothing that names a concept to the server is offered for it.
  const editable = $derived(concept.id > 0);
  // The server measures no more than these.
  const compared = $derived(concept.translations.slice(0, MAX_CANDIDATES));
  // A string, so that a reload which leaves the translations as they were does not measure again.
  const comparedTerms = $derived(compared.map((x) => x.term).join('\n'));

  let measures = $state.raw<CompareRow[]>([]);
  let comparing = $state(false);
  const measured = $derived(new Map(measures.map((r) => [r.candidate.toLowerCase(), r])));
  // The translations whose lines are open (their keys).
  const openKeys = new SvelteSet<string>();
  // The first translation found opens by itself once; from then on only the user opens and closes.
  let chosen = false;
  // The verdict being explained: its translation and the chip pressed.
  let why = $state.raw<{ concept: number; key: string; chip: HTMLButtonElement } | null>(null);
  // Nothing once its translation, or the whole concept, is gone from the table.
  const whyRow = $derived(
    why && why.concept === concept.id && concept.translations.some((x) => x.key === why!.key)
      ? measured.get(why.key)
      : undefined,
  );
  let draft = $state('');
  let addError = $state('');
  let adding = $state(false);
  let picking = $state(false);
  let addBox: HTMLInputElement | undefined = $state();
  const removing: Record<string, true> = {}; // translations on their way out, by key
  let compareSeq = 0;
  let gone = false;
  let joining = false;

  $effect(() => {
    const terms = comparedTerms;
    untrack(() => void measure(terms ? terms.split('\n') : []));
  });

  /** Measures the translations in the Target corpus; the first time one is found, its lines open. */
  async function measure(terms: string[]): Promise<void> {
    const n = ++compareSeq;
    comparing = true;
    try {
      const rows = await compare(project.id, terms);
      if (n !== compareSeq) return;
      measures = rows;
      const first = chosen ? undefined : rows.find((r) => r.hits > 0);
      if (first) {
        openKeys.add(first.candidate.toLowerCase());
        chosen = true;
      }
    } catch (err) {
      if (n === compareSeq) messages.say(errMsg(err), 'err');
    } finally {
      if (n === compareSeq) comparing = false;
    }
  }

  function toggleLines(key: string): void {
    chosen = true;
    if (!openKeys.delete(key)) openKeys.add(key);
  }

  function explain(key: string, chip: HTMLButtonElement): void {
    const open = why?.chip === chip && why.key === key;
    // Safari does not focus a clicked button, and leaving the chip is what closes the explanation.
    chip.focus();
    why = open ? null : { concept: concept.id, key, chip };
  }

  /** Tabbed away from the chip: the explanation goes, unless the focus went into it. */
  function leftChip(e: FocusEvent): void {
    const next = e.relatedTarget as HTMLElement | null;
    if (next && why?.chip === e.currentTarget && !next.closest(`#${CSS.escape(`${uid}-why`)}`)) why = null;
  }

  /** The button used may be gone with the change: the focus goes to the box rather than to the page. */
  async function keepFocus(): Promise<void> {
    await tick();
    if (document.activeElement === document.body) addBox?.focus();
  }

  async function add(): Promise<void> {
    const text = draft.trim();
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
    if (why?.key === translation.key) why = null;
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

  /** *Same meaning?*: the user says the other concept's terms are synonyms of these. */
  async function sameMeaning(other: number): Promise<void> {
    if (joining) return;
    joining = true;
    const joined = onjoined;
    addBox?.focus(); // the button goes with the join
    try {
      joined(await joinConcepts(project.id, concept.id, [other]));
    } catch (err) {
      messages.say(candidateError(err), 'err');
    } finally {
      joining = false;
    }
  }

  /** The other concepts a translation serves. */
  const others = (key: string) =>
    (shared.get(key) ?? []).filter((id) => id !== concept.id).flatMap((id) => all.find((c) => c.id === id) ?? []);
  const approvedIn = (c: Concept, key: string) => c.translations.some((x) => x.key === key && x.status === 'approved');
  const percent = (share: number) => fmt(share, { style: 'percent', maximumFractionDigits: 0 });

  onDestroy(() => {
    // Answers still on their way are for a concept no longer shown.
    gone = true;
    compareSeq++;
  });

  // The counted form joins the words with spaces (*big - wall*): that alone does not make it another form.
  const otherForm = (base: string, typed: string) =>
    base.toLowerCase().replace(/\s+/g, '') !== typed.replace(/\s+/g, '');
</script>

<!-- First, so that a long list of translations never pushes the box out of sight. -->
{#if editable}
  <div class="adding">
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
          void add();
        }
      }}
    />
    <Button onclick={() => (picking = true)}>{t('tt.open')}</Button>
  </div>
  {#if addError}<p class="err" id="{uid}-adderr" role="alert">{addError}</p>{/if}
{/if}

{#if picking}
  <TargetTermPicker {project} {concept} {all} {onchanged} onclose={() => (picking = false)} />
{/if}

{#if concept.translations.length}
  <div class="around">
    <div class="scroll" onscroll={() => (why = null)}>
      <!-- The roles say what the elements do already: restated because the narrow layout changes their `display`,
         which makes some browsers forget that this is a table. -->
      <!-- svelte-ignore a11y_no_redundant_roles -->
      <table class:busy={comparing} role="table">
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader" title={t('colhelp.trTranslation')}>{t('tr.col.translation')}</th>
            <th role="columnheader" class="num" title={t('colhelp.ctHits')}>{t('tr.col.hits')}</th>
            <th role="columnheader" class="num" title={t('colhelp.ctDocs')}>{t('tr.col.docs')}</th>
            <th role="columnheader" title={t('colhelp.ctShare')}>{t('tr.col.share')}</th>
            <th role="columnheader" title={t('colhelp.ctDomain')}>{t('tr.col.domain')}</th>
            <th role="columnheader" title={t('colhelp.ctAlso')}>{t('tr.col.also')}</th>
            <th role="columnheader" title={t('colhelp.trStatus')}>{t('tr.col.status')}</th>
            <th role="columnheader" title={t('colhelp.trActions')}>
              <span class="sr-only">{t('tr.col.actions')}</span>
            </th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {#each concept.translations as x, i (x.key)}
            {@const r = measured.get(x.key)}
            {@const also = others(x.key)}
            {@const found = i < MAX_CANDIDATES && !!r && r.hits > 0}
            {@const open = found && openKeys.has(x.key)}
            <tr role="row" class:open>
              <td role="cell" class="name">
                <span class="cname">{x.term}</span>
                {#if r && r.base_form && otherForm(r.base_form, x.key)}
                  <span class="base" title={t('tr.baseForm')}>
                    <span aria-hidden="true">→</span> <span>{r.base_form}</span>
                  </span>
                {/if}
                {#if found}
                  <button
                    type="button"
                    class="toggle"
                    aria-expanded={open}
                    aria-label={t('tr.lines', { term: x.term })}
                    onclick={() => toggleLines(x.key)}
                  >
                    {t('tr.linesButton')}
                    <Icon name={open ? 'chevron-up' : 'chevron-down'} />
                  </button>
                {/if}
              </td>
              {#if i >= MAX_CANDIDATES}
                <td role="cell" class="num muted" colspan="3" data-label={t('tr.col.hits')}>—</td>
              {:else if !r}
                <td role="cell" class="num muted" colspan="3" data-label={t('tr.col.hits')}>…</td>
              {:else if r.hits === 0}
                <td role="cell" class="none" colspan="3">
                  <span class="nf">{t('tr.notFound')}</span>
                  <span class="hint">{t('tr.notFoundHint')}</span>
                </td>
              {:else}
                <td role="cell" class="num" data-label={t('tr.col.hits')}>
                  <span>{fmt(r.hits)}</span> · <span class="muted">{fmt(r.per_million)}</span>
                </td>
                <td role="cell" class="num" data-label={t('tr.col.docs')}>{fmt(r.docs)}/{fmt(r.total_docs)}</td>
                <td role="cell" data-label={t('tr.col.share')}>
                  <span class="share">
                    <span class="sbar" aria-hidden="true"><span style:width="{r.share * 100}%"></span></span>
                    <span>{percent(r.share)}</span>
                  </span>
                </td>
              {/if}
              <td role="cell" data-label={r ? t('tr.col.domain') : undefined}>
                {#if r}
                  {@const shown = !!whyRow && why?.key === x.key}
                  <button
                    type="button"
                    class="verdict {r.domain.replace(/ /g, '-')}"
                    aria-label={t('tr.why.label', { verdict: t(verdictKey(r.domain)), term: x.term })}
                    aria-expanded={shown}
                    aria-describedby={shown ? `${uid}-why` : undefined}
                    onclick={(e) => explain(x.key, e.currentTarget)}
                    onfocusout={leftChip}
                  >
                    {t(verdictKey(r.domain))}
                  </button>
                {/if}
              </td>
              <td role="cell" class="uses" data-label={t('tr.col.also')}>
                {#each also as c (c.id)}
                  <span class="other">
                    <button type="button" class="cname also" id="{uid}-also-{i}-{c.id}" onclick={() => onopen(c.id)}>
                      {c.terms.join(' · ')}
                      {#if approvedIn(c, x.key)}<span aria-hidden="true">✓</span><span class="sr-only">
                          {t('badge.approved')}
                        </span>{/if}
                    </button>
                    {#if editable && c.id > 0}
                      <button
                        type="button"
                        class="same"
                        aria-describedby="{uid}-also-{i}-{c.id}"
                        onclick={() => void sameMeaning(c.id)}
                      >
                        {t('tb.sameMeaning')}
                      </button>
                    {/if}
                  </span>
                {:else}
                  <span class="muted">—</span>
                {/each}
              </td>
              <td role="cell" class="status" data-label={t('tr.col.status')}>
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
              <td role="cell" class="tools">
                <IconButton
                  icon="edit"
                  label={t('tr.edit', { term: x.term })}
                  title={t('tr.edit', { term: x.term })}
                  onclick={() => openTerm(termDraft(x.first))}
                />
                {#if editable}
                  <IconButton
                    icon="remove"
                    label={t('tr.remove', { term: x.term })}
                    title={t('tr.remove', { term: x.term })}
                    onclick={() => void drop(x)}
                  />
                {/if}
              </td>
            </tr>
            {#if open}
              <tr role="row" class="detail">
                <td role="cell" colspan="8">
                  <TranslationLines {project} term={x.term} row={r} inline />
                </td>
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
    </div>
    {#if why && whyRow}
      <VerdictPopover
        id="{uid}-why"
        row={whyRow}
        language={languageName(project.tgt_lang)}
        trigger={why.chip}
        onclose={() => (why = null)}
      />
    {/if}
  </div>
  {#if concept.translations.length > MAX_CANDIDATES}<p class="note">
      {t('tr.firstCompared', { n: MAX_CANDIDATES })}
    </p>{/if}
{:else if editable}
  <p class="note">{t('tr.noCandidates')}</p>
{/if}

<style>
  .note {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  /* Where the explanation of a verdict is placed. */
  .around {
    position: relative;
  }
  /* The table's layout follows the width of the panel, not of the window (see the container query below). */
  .scroll {
    container-type: inline-size;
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
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  /* An open translation and its lines read as one block. */
  tr.open td {
    border-bottom: none;
  }
  .detail td {
    padding-top: 0;
    padding-left: var(--s-3);
    border-left: 2px solid var(--area-target); /* literal: the mark that ties the lines to their translation */
  }
  .toggle {
    height: auto;
    margin-left: var(--s-2);
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .cname {
    height: auto;
    padding: 0;
    font-weight: 600;
    color: var(--area-target);
    background: transparent;
    border: none;
  }
  .other {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
  }
  .same {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
  /* Another concept's terms: Source, though listed among the translations. */
  .also {
    color: var(--accent);
    font-weight: normal;
    text-align: left;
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
    background: var(--area-target);
  }
  .verdict {
    height: auto;
    padding: 0 var(--s-1);
    font-size: var(--fs-small);
    background: transparent;
    cursor: pointer;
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
  .verdict.not-counted,
  .verdict.no-base-corpus {
    color: var(--muted);
  }
  .tools {
    white-space: nowrap;
  }
  /* Too narrow for the columns: each translation is a block, its values labelled with the column names and in the
     table's order, with the status and the buttons on its last line. */
  @container (max-width: 64rem) {
    table,
    tbody {
      display: block;
    }
    /* Out of sight, still the names of the columns to a screen reader. */
    thead {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
    }
    tr {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: var(--s-1) var(--s-3);
      padding: var(--s-2);
      border-bottom: 1px solid var(--line);
    }
    tr.open {
      border-bottom: none;
    }
    td {
      min-width: 0;
      height: auto; /* a row's height is the table's business: here it would let wrapped content spill */
      padding: 0;
      border: none;
      overflow-wrap: anywhere;
    }
    td[data-label]::before {
      /* The empty alternative text: a screen reader has the column's name already. */
      content: attr(data-label) / '';
      margin-right: var(--s-1);
      color: var(--muted);
      font-size: var(--fs-small);
      font-weight: normal;
    }
    .detail td {
      flex-basis: 100%;
      padding-left: var(--s-2);
      border-left: 2px solid var(--area-target);
    }
    .name,
    .none,
    .uses {
      flex-basis: 100%;
    }
    .share {
      display: inline-flex;
    }
    .sbar {
      flex: none;
      width: 3rem;
    }
    .tools {
      margin-left: auto;
    }
  }
  .adding {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .add {
    flex: 1 1 12rem;
    max-width: 20rem;
    border-style: dashed;
  }
  .err {
    margin: 0;
    color: var(--danger);
    font-size: var(--fs-small);
    font-weight: 600;
  }
</style>
