<script lang="ts">
  import IconButton from '../lib/ui/IconButton.svelte';
  import { tick, untrack } from 'svelte';
  import { restoreTerms } from '../lib/candidates.svelte';
  import { corpusStore } from '../lib/corpus.svelte';
  import { droppedFailed, droppedWords, loadDropped, type Rejection } from '../lib/dropped.svelte';
  import { fmtDateTime, t } from '../lib/i18n';
  import { hrefFor, sideParams } from '../lib/router.svelte';
  import DataTable from '../lib/ui/DataTable.svelte';
  import { cellValue, type Column, type SortState } from '../lib/ui/DataTable.types';
  import EmptyCard from '../lib/ui/EmptyCard.svelte';
  import LinkButton from '../lib/ui/LinkButton.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';

  // The working side's stop list. The working corpus follows the address's side.
  const id = $derived(corpusStore.currentId);
  const words = $derived(droppedWords(id));
  const broken = $derived(droppedFailed(id));

  let filter = $state('');
  let sort = $state<SortState | null>({ key: 'created', dir: 'desc' });
  let page: HTMLDivElement | undefined = $state();

  const columns = $derived<Column<Rejection>[]>([
    { key: 'term', label: t('dropped.col.word'), hint: t('colhelp.droppedWord'), width: 'minmax(12rem, 2fr)' },
    {
      key: 'created',
      label: t('dropped.col.date'),
      hint: t('colhelp.droppedDate'),
      width: 'minmax(10rem, 1fr)',
      value: (r) => fmtDateTime(r.created),
      sortValue: (r) => r.created,
    },
    {
      key: '_actions',
      label: t('cand.col.actions'),
      hint: t('colhelp.droppedActions'),
      sortable: false,
      width: '5rem',
      value: () => '',
    },
  ]);

  $effect(() => {
    const corpus = id;
    if (corpus !== null) untrack(() => void loadDropped(corpus));
  });

  const buttons = (): HTMLButtonElement[] => [...(page?.querySelectorAll<HTMLButtonElement>('[data-restore]') ?? [])];

  /** Restores a word; its row goes, so focus moves to the one that takes its place. */
  async function restore(term: string, button: HTMLButtonElement): Promise<void> {
    const corpus = id;
    if (corpus === null) return;
    const at = buttons().indexOf(button);
    if (!(await restoreTerms([term]))) return;
    await loadDropped(corpus);
    await tick();
    const left = buttons();
    const next = left[Math.min(at, left.length - 1)] ?? page?.querySelector<HTMLElement>('a[href], input');
    next?.focus();
  }
</script>

{#snippet cell(row: Rejection, col: Column<Rejection>)}
  {#if col.key === '_actions'}
    <IconButton
      data-restore
      icon="restore"
      label={t('dropped.restoreWord', { word: row.term })}
      title={t('cand.restoreHint')}
      onclick={(e) => void restore(row.term, e.currentTarget)}
    />
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

<div class="dropped" bind:this={page}>
  {#if id === null}
    {#if corpusStore.loaded}<NoCorpus />{/if}
  {:else}
    {#if broken}
      <div class="failed" role="alert">
        <span>{t('dropped.failed')}</span>
        <button type="button" onclick={() => id !== null && void loadDropped(id)}>{t('dropped.retry')}</button>
      </div>
    {/if}
    {#if words && !words.length}
      <EmptyCard icon="list" title={t('dropped.empty')} hint={t('dropped.emptyHint')}>
        {#snippet actions()}
          <LinkButton href={hrefFor('frequency', sideParams())} variant="primary">{t('empty.cand.open')}</LinkButton>
        {/snippet}
      </EmptyCard>
    {:else if words || !broken}
      <div class="strip">
        <span class="count">{words ? t('cand.summary', { n: words.length }) : ''}</span>
        <input
          class="filter"
          type="search"
          bind:value={filter}
          placeholder={t('cc.filter')}
          aria-label={t('cc.filter')}
        />
      </div>
      <div class="table">
        <DataTable
          {columns}
          rows={words ?? []}
          rowKey={(r) => r.term}
          bind:filter
          bind:sort
          loading={!words}
          {cell}
          emptyText={t('ex.noFilterMatch')}
        />
      </div>
    {/if}
  {/if}
</div>

<style>
  .dropped {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .strip,
  .failed {
    display: flex;
    flex-wrap: wrap;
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
  .table {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 12rem;
  }
  .failed button {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
</style>
