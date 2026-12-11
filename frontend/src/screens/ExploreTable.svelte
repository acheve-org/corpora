<script lang="ts" generics="Row extends { item: string; pos?: string }">
  import { type Flagged, visible } from '../lib/candidates.svelte';
  import { termAction } from '../lib/corpus.svelte';
  import { t } from '../lib/i18n';
  import DataTable from '../lib/ui/DataTable.svelte';
  import { cellValue, type Column } from '../lib/ui/DataTable.types';
  import DroppedLink from '../lib/ui/DroppedLink.svelte';
  import ReviewActions from '../lib/ui/ReviewActions.svelte';
  import ReviewControls from '../lib/ui/ReviewControls.svelte';
  import ReviewStatus from '../lib/ui/ReviewStatus.svelte';
  import TargetActions from '../lib/ui/TargetActions.svelte';
  import WordLink from '../lib/ui/WordLink.svelte';

  /** The key of the column holding the `+ Term` button (added when `onterm` is set) and the review actions. */
  const TERM_KEY = '_term';
  /** The key of the column holding the *Correct lemma* button (added when `onfix` is set). */
  const FIX_KEY = '_fix';

  interface Props {
    columns: Column<Row>[];
    rows: Row[];
    loading?: boolean;
    /** Count line above the table. */
    summary: string;
    /** Explanatory line under the count (muted). */
    note?: string;
    /** Makes the `item` cells links to the Concordance, searching by this unit. */
    unit?: string;
    onterm?: (r: Row) => void;
    /**
     * Without `review`: what a Target word keeps when it is sent to *Target terms* (`measure` names the row key
     * `score`).
     */
    keep?: { origin: string; measure?: string; score?: string };
    /**
     * Candidate review (T02): adds the status column, the row actions (`ReviewActions`), the
     * "only not in termbase" / "show dropped" switches and the dropped words. `origin` is the termbase origin of an
     * added term, `measure` names the score column `score` (a key of the row).
     */
    review?: { origin: string; measure?: string; score?: string };
    /** Adds a *Correct lemma* button to each row. */
    onfix?: (r: Row) => void;
  }
  let { columns, rows, loading = false, summary, note, unit, onterm, keep, review, onfix }: Props = $props();

  // Selection compared by key inside DataTable; raw so rows are never proxied.
  let selected = $state.raw<Row | null>(null);
  let filter = $state('');

  const STATUS_KEY = '_status';
  /**
   * Width of the `TERM_KEY` column, wide enough for its buttons in the longest locale (Spanish): with review,
   * *Candidate for…*, *→ Terms* and *Drop* (Target), or `+ Term` and *Drop* (Source); without,
   * `+ Term` alone, or *Candidate for…* and *→ Terms*.
   */
  const termWidth = (): string => {
    const action = termAction();
    if (review) return action === 'candidate' ? '20rem' : '13rem';
    return action === 'candidate' ? '15rem' : '6rem';
  };
  const flagged = (r: Row) => r as Row & Flagged;
  const shown = $derived(review ? visible(rows.map(flagged)) as Row[] : rows);
  const allColumns = $derived<Column<Row>[]>([
    ...columns.slice(0, 1),
    ...(review ? [{ key: STATUS_KEY, label: t('cand.col.status'), sortable: false, width: '13rem' }] : []),
    ...columns.slice(1),
    // Without review the column only holds `+ Term` (Source) or the two Target actions.
    ...(onterm && (review || termAction())
      ? [{ key: TERM_KEY, label: t('ex.col.term'), sortable: false, width: termWidth(), pin: 'end' as const }]
      : []),
    ...(onfix ? [{ key: FIX_KEY, label: t('lemma.col'), sortable: false, width: '8rem', pin: 'end' as const }] : []),
  ]);
  const numeric = (r: Row, k?: string): number | null => {
    const v = k ? (r as Record<string, unknown>)[k] : null;
    return typeof v === 'number' ? v : null;
  };
  const rowKey = (r: Row) => `${r.item}\u0001${r.pos ?? ''}`;
</script>

{#snippet cell(row: Row, col: Column<Row>)}
  {#if col.key === 'item' && unit}
    <WordLink word={row.item} {unit} />
  {:else if col.key === STATUS_KEY}
    <ReviewStatus row={flagged(row)} />
  {:else if col.key === FIX_KEY}
    <button
      type="button"
      class="term"
      title={t('lemma.actionHint')}
      aria-label={t('lemma.actionFor', { item: row.item })}
      onclick={(e) => {
        e.stopPropagation();
        onfix?.(row);
      }}>{t('lemma.action')}</button
    >
  {:else if col.key === TERM_KEY && review}
    <ReviewActions
      item={row.item}
      pos={row.pos ?? ''}
      origin={review.origin}
      measure={review.measure ?? 'frequency'}
      score={numeric(row, review.score ?? 'freq')}
      freq={numeric(row, 'freq')}
      flags={flagged(row)}
    />
  {:else if col.key === TERM_KEY && termAction() === 'candidate'}
    <TargetActions
      candidate={{
        item: row.item,
        pos: row.pos ?? '',
        origin: keep?.origin ?? '',
        measure: keep?.measure ?? 'frequency',
        score: numeric(row, keep?.score ?? 'freq'),
        freq: numeric(row, 'freq'),
        example: '',
      }}
    />
  {:else if col.key === TERM_KEY}
    <button
      type="button"
      class="term"
      title={t('cc.addTermHint')}
      onclick={(e) => {
        e.stopPropagation();
        onterm?.(row);
      }}>{t('cc.addTerm')}</button
    >
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

<div class="strip">
  <span class="count">{summary}</span>
  {#if review}<ReviewControls />{/if}
  <input
    class="filter"
    type="search"
    bind:value={filter}
    placeholder={t('cc.filter')}
    aria-label={t('cc.filter')}
  />
</div>
{#if note}<p class="note">{note}</p>{/if}
<div class="table">
  <DataTable
    columns={allColumns}
    rows={shown}
    {rowKey}
    bind:selected
    bind:filter
    {loading}
    {cell}
    emptyText={shown.length ? t('ex.noFilterMatch') : t('common.noResults')}
  />
</div>
{#if review}<DroppedLink />{/if}

<style>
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
    border-bottom: 1px solid var(--line);
  }
  .table {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
  }
  .table :global(.dt) {
    border-width: 0;
  }
  .term {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
</style>
