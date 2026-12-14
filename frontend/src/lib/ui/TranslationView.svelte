<script lang="ts">
  import IconButton from './IconButton.svelte';
  import Icon from './Icon.svelte';
  import { onMount, untrack } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import type { Concept, Translation, TranslationRow } from '../concepts';
  import { CORPUS_CHANGED } from '../corpus.svelte';
  import { fmt, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import {
    candidateError,
    comparable,
    joinConcepts,
    MAX_CANDIDATES,
    removeCandidate,
    setStatus,
    targetHits,
    TRANSLATION_STATUSES,
  } from '../translations.svelte';
  import type { CompareRow, JoinResult, Project } from '../types';
  import { viewport } from '../viewport.svelte';
  import Button from './Button.svelte';
  import SideBlock from './SideBlock.svelte';
  import StatusChip from './StatusChip.svelte';
  import TranslationExample from './TranslationExample.svelte';
  import UseLines from './UseLines.svelte';

  /** Rows rendered at first, and added by *Show more*. */
  const PAGE = 200;

  /** The termbase turned around: one row per translation, and the open one beside the list (two panes of the parent). */
  interface Props {
    project: Project;
    /** The translations the filters keep, in order, each with every concept it serves. */
    rows: TranslationRow[];
    open: TranslationRow | null;
    filtered: boolean;
    onopen(key: string): void;
    onconcept(id: number): void;
    onclose(): void;
    onchanged(): Promise<void>;
    onjoined(r: JoinResult): void;
  }
  let { project, rows, open, filtered, onopen, onconcept, onclose, onchanged, onjoined }: Props = $props();

  const uid = $props.id();
  let limit = $state(PAGE);
  const rendered = $derived(rows.slice(0, limit));
  // What needs its hits: the open translation first, then the rows rendered.
  const wanted = $derived([...(open ? [open] : []), ...rendered]);
  // A string, so that a reload which leaves the translations as they were does not measure again.
  const wantedTerms = $derived(wanted.map((r) => r.term).join('\n'));

  let measured = $state.raw<Record<string, CompareRow>>({});
  const measureOf = (key: string): CompareRow | undefined => (Object.hasOwn(measured, key) ? measured[key] : undefined);
  let asked: Record<string, true> = Object.create(null); // keys measured, being measured, or given up
  let failed = $state.raw<Record<string, true>>({}); // keys of the batches given up
  let reported = false; // one failure is said, not one per batch
  let round = 0; // another one when the documents changed: earlier answers no longer count
  let running = false;
  let gone = false;

  /** In place of the hits not known: still to come, or never to. */
  const pending = (r: TranslationRow): string => (!comparable(r.term) || Object.hasOwn(failed, r.key) ? '—' : '…');

  $effect(() => {
    void wantedTerms;
    untrack(() => void measure());
  });

  /** One request at a time, always for what is wanted now. */
  async function measure(): Promise<void> {
    if (running) return;
    running = true;
    try {
      while (!gone) {
        const next = [
          ...new Map(wanted.filter((r) => !asked[r.key] && comparable(r.term)).map((r) => [r.key, r.term])),
        ].slice(0, MAX_CANDIDATES);
        if (!next.length) break;
        for (const [key] of next) asked[key] = true;
        const n = round;
        try {
          await targetHits(
            project.id,
            next.map(([, term]) => term),
            (found) => {
              if (n === round) {
                measured = { ...measured, ...Object.fromEntries(found.map((r) => [r.candidate.toLowerCase(), r])) };
              }
            },
          );
        } catch (err) {
          if (n !== round) continue;
          // Given up until the documents change; the rest is still measured.
          failed = { ...failed, ...Object.fromEntries(next.map(([key]) => [key, true as const])) };
          if (!gone && !reported) messages.say(err instanceof Error ? err.message : String(err), 'err');
          reported = true;
        }
      }
    } finally {
      running = false;
    }
  }

  onMount(() => {
    const mounted = project.id;
    // The same project's documents or side changed: its hits may have. The old numbers stay until the new ones.
    const again = () => {
      if (project.id !== mounted) return;
      round++;
      asked = Object.create(null);
      failed = {};
      reported = false;
      void measure();
    };
    window.addEventListener(CORPUS_CHANGED, again);
    return () => {
      window.removeEventListener(CORPUS_CHANGED, again);
      gone = true;
    };
  });

  /** A click anywhere on a row opens it (the keyboard has its translation button). */
  function rowClick(e: MouseEvent, key: string): void {
    if (!(e.target as Element).closest('button')) onopen(key);
  }

  let heading: HTMLElement | undefined = $state();

  /** Stacked, the list this was opened from is gone from view. */
  function arrive(node: HTMLElement): void {
    if (viewport.stacked || document.activeElement === document.body) node.focus();
  }

  // The entries whose lines are open, for the translation shown. The first one found opens by itself once (its hits
  // may arrive after the panel); from then on only the user opens and closes.
  const openUses = new SvelteSet<number>();
  let usesKey: string | undefined;
  let chosen = false;
  $effect.pre(() => {
    const key = open?.key;
    const first = open?.uses.find((u) => u.concept.id > 0 && u.concept.hits > 0)?.concept.id;
    untrack(() => {
      if (key !== usesKey) {
        usesKey = key;
        openUses.clear();
        chosen = false;
      }
      if (!chosen && first !== undefined) {
        openUses.add(first);
        chosen = true;
      }
    });
  });

  function toggleLines(id: number): void {
    chosen = true;
    if (!openUses.delete(id)) openUses.add(id);
  }

  // The concept the others join: the first listed. A negative id names none to the server.
  const target = $derived(open?.uses.find((u) => u.concept.id > 0)?.concept.id);
  const removing: Record<number, true> = {}; // concepts losing the translation
  let joining = false;

  /** Saves the translation's status for one concept at once. */
  async function saveStatus(concept: Concept, translation: Translation, select: HTMLSelectElement): Promise<void> {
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

  /** Takes the translation from one concept: every row of it carrying the translation. */
  async function drop(concept: Concept, translation: Translation): Promise<void> {
    const { id } = concept;
    if (removing[id]) return;
    removing[id] = true;
    const reload = onchanged;
    const ids = [...translation.ids];
    heading?.focus(); // the button goes with the removal
    try {
      for (const termId of ids) await removeCandidate(project.id, id, termId);
    } catch (err) {
      messages.say(candidateError(err), 'err');
    }
    // Also after a failure: some rows may be gone.
    await reload();
    delete removing[id];
  }

  /** *Same meaning?*: the user says this concept's terms are synonyms of the first listed one's. */
  async function sameMeaning(other: number): Promise<void> {
    if (joining || target === undefined) return;
    joining = true;
    const joined = onjoined;
    heading?.focus(); // the button goes with the join
    try {
      joined(await joinConcepts(project.id, target, [other]));
    } catch (err) {
      messages.say(candidateError(err), 'err');
    } finally {
      joining = false;
    }
  }
</script>

<div class="pane" hidden={open !== null && viewport.stacked}>
  {#if rows.length}
    <table class="list">
      <thead>
        <tr>
          <th title={t('colhelp.trTranslation')}>{t('tr.col.translation')}</th>
          <th title={t('colhelp.trTranslates')}>{t('tb.col.translates')}</th>
          <th class="num" title={t('colhelp.trTargetHits')}>{t('tb.col.hits')}</th>
        </tr>
      </thead>
      <tbody>
        {#each rendered as r, i (r.key)}
          {@const m = measureOf(r.key)}
          <tr class:on={r.key === open?.key} aria-labelledby="{uid}-{i}" onclick={(e) => rowClick(e, r.key)}>
            <td id="{uid}-{i}">
              <button
                type="button"
                class="name"
                data-translation={r.key}
                aria-current={r.key === open?.key ? 'true' : undefined}
                onclick={() => onopen(r.key)}
              >
                {r.term}
              </button>
            </td>
            <td>
              {#each r.uses as u (u.concept.id)}
                <StatusChip text={u.concept.terms[0]} status={u.translation.status} />
              {/each}
            </td>
            <td class="num">{m ? fmt(m.hits) : pending(r)}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    {#if rows.length > limit}
      <div class="more"><Button onclick={() => (limit += PAGE)}>{t('tb.showMore')}</Button></div>
    {/if}
  {:else}
    <p class="none" role="status">{filtered ? t('tb.noFilterMatch') : t('tb.noTranslations')}</p>
  {/if}
</div>

{#if open}
  {@const m = measureOf(open.key)}
  <div class="pane side">
    {#if viewport.stacked}
      <div class="back">
        <Button onclick={onclose}><span aria-hidden="true">←</span> {t('common.back')}</Button>
      </div>
    {/if}
    {#key open.key}
      <section class="translation">
        <SideBlock side="target" lang={project.tgt_lang}>
          <header>
            <div class="title">
              <h2 tabindex="-1" bind:this={heading} use:arrive>{open.term}</h2>
              <Button icon="close" onclick={onclose}>{t('common.close')}</Button>
            </div>
            <p class="note">
              {#if !m}
                {pending(open)}
              {:else if m.hits === 0}
                {t('tr.notFound')}
              {:else}
                {t('tr.targetHits', { n: fmt(m.hits), k: fmt(m.docs), m: fmt(m.total_docs) })}
              {/if}
            </p>
            <TranslationExample {project} row={open} measure={m} />
          </header>
        </SideBlock>

        <SideBlock side="source" lang={project.src_lang}>
          <div class="scroll">
            <table class="uses">
              <thead>
                <tr>
                  <th title={t('colhelp.trTranslates')}>{t('tb.col.translates')}</th>
                  <th title={t('colhelp.trStatus')}>{t('tr.col.status')}</th>
                  <th title={t('colhelp.trActions')}><span class="sr-only">{t('tr.col.actions')}</span></th>
                </tr>
              </thead>
              <tbody>
                {#each open.uses as { concept, translation } (concept.id)}
                  {@const source = concept.terms.join(' · ')}
                  {@const found = concept.id > 0 && concept.hits > 0}
                  {@const shown = found && openUses.has(concept.id)}
                  <tr class:open={shown}>
                    <td>
                      <button
                        type="button"
                        class="name link"
                        id="{uid}-c{concept.id}"
                        onclick={() => onconcept(concept.id)}
                      >
                        {source}
                      </button>
                      {#if found}
                        <button
                          type="button"
                          class="toggle"
                          aria-expanded={shown}
                          aria-label={t('tr.lines', { term: source })}
                          onclick={() => toggleLines(concept.id)}
                        >
                          {t('tr.linesButton')}
                          <Icon name={shown ? 'chevron-up' : 'chevron-down'} />
                        </button>
                      {:else if concept.id > 0}
                        <span class="nf">{t('tr.notInTexts')}</span>
                      {/if}
                    </td>
                    <td>
                      {#if concept.id > 0}
                        <select
                          value={translation.status}
                          onchange={(e) => void saveStatus(concept, translation, e.currentTarget)}
                          aria-label={t('tr.statusFor', { term: open.term, source })}
                        >
                          {#each TRANSLATION_STATUSES as s (s)}<option value={s}>{t(`badge.${s}`)}</option>{/each}
                        </select>
                      {:else}
                        {t(`badge.${translation.status}`)}
                      {/if}
                    </td>
                    <td class="tools">
                      {#if concept.id > 0}
                        <IconButton
                          icon="remove"
                          label={t('tr.removeFor', { term: open.term, source })}
                          title={t('tr.removeFor', { term: open.term, source })}
                          onclick={() => void drop(concept, translation)}
                        />
                        {#if concept.id !== target}
                          <button
                            type="button"
                            class="same"
                            aria-describedby="{uid}-c{concept.id}"
                            onclick={() => void sameMeaning(concept.id)}
                          >
                            {t('tb.sameMeaning')}
                          </button>
                        {/if}
                      {/if}
                    </td>
                  </tr>
                  {#if shown}
                    <tr class="detail">
                      <td colspan="3"><UseLines {project} concept={concept.id} /></td>
                    </tr>
                  {/if}
                {/each}
              </tbody>
            </table>
          </div>
        </SideBlock>
      </section>
    {/key}
  </div>
{/if}

<style>
  .list th,
  .list td {
    padding-block: var(--s-1);
    vertical-align: top;
  }
  .list thead th {
    vertical-align: middle;
  }
  .list tbody tr {
    cursor: pointer;
  }
  .list tr.on {
    background: var(--panel);
  }
  .list tr.on td:first-child {
    box-shadow: inset 3px 0 0 var(--accent);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .name {
    height: auto;
    padding: 0;
    text-align: left;
    font-weight: 650;
    background: none;
    border: 0;
    overflow-wrap: anywhere;
  }
  .link {
    font-weight: normal;
    color: var(--accent);
    text-decoration: underline;
  }
  .more,
  .none {
    margin: 0;
    padding: var(--s-3);
    text-align: center;
  }
  .none {
    color: var(--muted);
  }
  .back {
    padding: var(--s-2) var(--s-3) 0;
  }
  .translation {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    min-width: 0;
    padding: var(--s-3);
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
  .note {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  /* The panel is narrow: the table scrolls inside it. */
  .scroll {
    overflow-x: auto;
  }
  .uses {
    width: 100%;
    border-collapse: collapse;
  }
  .uses th,
  .uses td {
    padding: var(--s-1) var(--s-2);
    text-align: left;
    border-bottom: 1px solid var(--line);
  }
  .tools {
    white-space: nowrap;
  }
  /* An open entry and its lines read as one block. */
  .uses tr.open td {
    border-bottom: none;
  }
  .uses .detail td {
    padding-left: var(--s-3);
    border-left: 2px solid var(--accent); /* literal: the mark that ties the lines to their entry */
  }
  .toggle {
    height: auto;
    margin-left: var(--s-2);
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .nf {
    display: block;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .same {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
</style>
