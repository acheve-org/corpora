<script lang="ts">
  import { onMount } from 'svelte';
  import { get } from '../lib/api';
  import {
    accept,
    basket,
    type Candidate,
    dropTerms,
    type Flagged,
    flagsFor,
    isDropped,
    normTerm,
    removeCandidates,
    restoreTerms,
    STOPLIST_CHANGED,
    syncBasket,
    visible,
  } from '../lib/candidates.svelte';
  import { CANDIDATE_ADDED } from '../lib/candidateFor.svelte';
  import { byTranslation, type Concept, groupConcepts, TERM_LIMIT } from '../lib/concepts';
  import { CORPUS_CHANGED, corpusStore, termAction } from '../lib/corpus.svelte';
  import { t } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { hrefFor, sideParams } from '../lib/router.svelte';
  import { registerShortcut, withKeys } from '../lib/shortcuts.svelte';
  import { TERM_SAVED } from '../lib/term.svelte';
  import type { Term } from '../lib/types';
  import DataTable from '../lib/ui/DataTable.svelte';
  import { cellValue, type Column } from '../lib/ui/DataTable.types';
  import EmptyCard from '../lib/ui/EmptyCard.svelte';
  import IconButton from '../lib/ui/IconButton.svelte';
  import LinkButton from '../lib/ui/LinkButton.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';
  import ReviewControls from '../lib/ui/ReviewControls.svelte';
  import ReviewStatus from '../lib/ui/ReviewStatus.svelte';
  import WordLink from '../lib/ui/WordLink.svelte';

  /** `usedFor`: the concepts the word already translates. */
  type Row = Candidate & Flagged & { usedFor: Concept[] };

  // The server's flags of the basket's terms (in termbase, dropped), refreshed on every change.
  let flags = $state.raw<Record<string, Flagged>>({});
  // The project's concepts by translation, refreshed with the flags.
  let uses = $state.raw(new Map<string, Concept[]>());
  let seq = 0;
  let selected = $state.raw<Row | null>(null);
  let filter = $state('');

  const rows = $derived<Row[]>(
    basket.items.map((c) => ({
      ...c,
      in_termbase: flags[normTerm(c.item)]?.in_termbase ?? '',
      dropped: flags[normTerm(c.item)]?.dropped ?? false,
      usedFor: uses.get(normTerm(c.item)) ?? [],
    })),
  );
  const shown = $derived(visible(rows));

  /** The table fits its pane, so widths are shares of it. */
  const share = (n: number) => `minmax(0, ${n}fr)`;
  const columns = $derived<Column<Row>[]>([
    { key: 'item', label: t('cand.col.term'), hint: t('colhelp.candTerm'), width: share(2) },
    {
      key: 'usedFor',
      label: t('cand.col.used'),
      hint: t('colhelp.candUsed'),
      width: share(1.6),
      value: (r) => r.usedFor.map((c) => c.terms[0]).join(', '),
    },
    { key: 'pos', label: t('ex.col.pos'), hint: t('colhelp.pos'), width: share(0.8) },
    {
      key: 'score',
      label: t('cand.col.score'),
      hint: t('colhelp.candScore'),
      num: true,
      width: share(1.4),
      value: (r) => (r.score === null ? '' : t('cand.measure', { measure: r.measure, score: r.score })),
      sortValue: (r) => r.score ?? 0,
    },
    { key: 'freq', label: t('ex.col.freq'), hint: t('colhelp.candFreq'), num: true, width: share(0.7) },
    { key: 'origin', label: t('cand.col.origin'), hint: t('colhelp.candOrigin'), width: share(1.2) },
    { key: 'example', label: t('cand.col.example'), hint: t('colhelp.candExample'), width: share(2.3) },
    { key: '_actions', label: t('cand.col.actions'), hint: t('colhelp.candActions'), sortable: false, width: '7rem' },
  ]);

  async function loadUses(project: number): Promise<Map<string, Concept[]>> {
    try {
      const terms = await get<Term[]>('/api/terms', { project, limit: TERM_LIMIT });
      return new Map(
        byTranslation(groupConcepts(terms, new Map())).map((r) => [normTerm(r.term), r.uses.map((u) => u.concept)]),
      );
    } catch (err) {
      messages.say(err instanceof Error ? err.message : String(err), 'err');
      return new Map();
    }
  }

  async function refresh(): Promise<void> {
    const n = ++seq;
    syncBasket();
    const project = corpusStore.current?.project_id ?? null;
    if (corpusStore.currentId === null) return;
    const words = basket.items.map((c) => c.item);
    const [f, found] = await Promise.all([
      flagsFor(words),
      project === null || !words.length ? new Map<string, Concept[]>() : loadUses(project),
    ]);
    if (n !== seq) return;
    flags = Object.fromEntries(f.map((x, i) => [normTerm(words[i] ?? x.item), x]));
    uses = found;
  }

  onMount(() => {
    void refresh();
    const again = () => void refresh();
    const onCorpus = () => {
      flags = {};
      uses = new Map();
      void refresh();
    };
    window.addEventListener(CANDIDATE_ADDED, again);
    window.addEventListener(TERM_SAVED, again);
    window.addEventListener(STOPLIST_CHANGED, again);
    window.addEventListener(CORPUS_CHANGED, onCorpus);
    const offs = [
      registerShortcut({
        id: 'cand-accept',
        keys: 'a',
        get label() {
          return t('shortcuts.accept');
        },
        scope: 'table',
        when: () => selected !== null && termAction() === 'candidate' && !document.querySelector('dialog[open]'),
        run: () => selected && accept(selected),
      }),
      registerShortcut({
        id: 'cand-drop',
        keys: 'd',
        get label() {
          return t('shortcuts.drop');
        },
        scope: 'table',
        when: () => selected !== null && !document.querySelector('dialog[open]'),
        run: () => {
          if (!selected) return;
          void (isDropped(selected) ? restoreTerms([selected.item]) : dropTerms([selected.item]));
        },
      }),
    ];
    return () => {
      offs.forEach((f) => f());
      window.removeEventListener(CANDIDATE_ADDED, again);
      window.removeEventListener(TERM_SAVED, again);
      window.removeEventListener(STOPLIST_CHANGED, again);
      window.removeEventListener(CORPUS_CHANGED, onCorpus);
    };
  });
</script>

{#snippet cell(row: Row, col: Column<Row>)}
  {#if col.key === 'item'}
    <span class="cell-wrap">
      <WordLink word={row.item} unit={row.item.includes(' ') ? 'form' : 'lemma'} />
      <ReviewStatus {row} />
    </span>
  {:else if col.key === 'usedFor'}
    <span class="cell-wrap">
      {#each row.usedFor as concept (concept.id)}<a href={hrefFor('termbase', { concept: String(concept.id) })}>
          {concept.terms[0]}
        </a>{/each}
    </span>
  {:else if col.key === 'score'}
    <span class="cell-wrap end">{cellValue(row, col)}</span>
  {:else if col.key === '_actions'}
    <span class="actions">
      {#if termAction() === 'candidate'}
        <IconButton
          icon="candidate"
          label={t('cand.accept')}
          title={withKeys(t('cand.acceptTargetHint'), 'cand-accept')}
          onclick={() => accept(row)}
        />
      {/if}
      {#if isDropped(row)}
        <IconButton
          icon="restore"
          label={t('cand.restore')}
          title={t('cand.restoreHint')}
          onclick={() => void restoreTerms([row.item])}
        />
      {:else}
        <IconButton
          icon="drop"
          label={t('cand.drop')}
          title={withKeys(t('cand.dropHint'), 'cand-drop')}
          onclick={() => void dropTerms([row.item])}
        />
      {/if}
      <IconButton
        icon="remove"
        label={t('cand.remove')}
        title={t('cand.removeHint')}
        onclick={() => {
          removeCandidates([row.item]);
          void refresh();
        }}
      />
    </span>
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

<div class="cand">
  {#if corpusStore.currentId === null}
    {#if corpusStore.loaded}<NoCorpus />{/if}
  {:else}
    <div class="strip">
      <span class="count">{t('cand.summary', { n: shown.length })}</span>
      <ReviewControls />
      <input
        class="filter"
        type="search"
        bind:value={filter}
        placeholder={t('cc.filter')}
        aria-label={t('cc.filter')}
      />
    </div>
    <p class="note">{t('cand.intro')}</p>
    {#if basket.items.length}
      <div class="table">
        <DataTable
          {columns}
          rows={shown}
          rowKey={(r) => normTerm(r.item)}
          bind:selected
          bind:filter
          {cell}
          emptyText={t('ex.noFilterMatch')}
        />
      </div>
    {:else}
      <EmptyCard icon="list" title={t('cand.empty')} hint={t('cand.emptyHint')}>
        {#snippet actions()}
          <LinkButton href={hrefFor('frequency', sideParams())} variant="primary">{t('empty.cand.open')}</LinkButton>
        {/snippet}
      </EmptyCard>
    {/if}
  {/if}
</div>

<style>
  .cand {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .strip {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    padding: var(--s-1) var(--s-3);
    font-size: var(--fs-small);
    border-bottom: 1px solid var(--line);
  }
  .count {
    font-weight: 600;
  }
  .filter {
    width: 14rem;
    margin-left: var(--s-2);
  }
  .note {
    margin: 0;
    padding: var(--s-1) var(--s-3);
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .table {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 12rem;
  }
  .actions {
    display: flex;
    gap: var(--s-1);
  }
  .end {
    justify-content: flex-end;
  }
</style>
