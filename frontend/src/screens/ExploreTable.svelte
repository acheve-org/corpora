<script lang="ts" generics="Row extends { item: string; pos?: string }">
  import { type Flagged, visible } from '../lib/candidates.svelte';
  import { termAction } from '../lib/corpus.svelte';
  import { t } from '../lib/i18n';
  import DataTable from '../lib/ui/DataTable.svelte';
  import { cellValue, type Column } from '../lib/ui/DataTable.types';
  import DroppedLink from '../lib/ui/DroppedLink.svelte';
  import IconButton from '../lib/ui/IconButton.svelte';
  import ReviewActions from '../lib/ui/ReviewActions.svelte';
  import ReviewControls from '../lib/ui/ReviewControls.svelte';
  import ReviewStatus from '../lib/ui/ReviewStatus.svelte';
  import TargetActions from '../lib/ui/TargetActions.svelte';
  import WordLink from '../lib/ui/WordLink.svelte';

  /** The key of the column holding the row's buttons: `+ Term` or the review actions, and *Correct lemma*. */
  const TERM_KEY = '_term';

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

  const flagged = (r: Row) => r as Row & Flagged;
  const shown = $derived(review ? (visible(rows.map(flagged)) as Row[]) : rows);
  const hasTerm = $derived(!!onterm && (!!review || !!termAction()));
  /** The table fits its pane: the word gets the most, the other columns one share each. */
  const share = (n: number) => `minmax(0, ${n}fr)`;
  /** The buttons are icons, so their column has the width of as many as a row holds, in every language. */
  const actionsWidth = (): string => {
    const words = !hasTerm ? 0 : termAction() === 'candidate' ? 2 : 1; // + Term, or the two Target actions
    const buttons = words + (review ? 1 : 0) + (onfix ? 1 : 0);
    // 1.75rem per button (`.iconbtn`), a `--s-2` gap between two and as much padding on each side of the cell.
    return `max(5rem, calc(${buttons * 1.75}rem + ${buttons + 1} * var(--s-2)))`;
  };
  const allColumns = $derived<Column<Row>[]>([
    ...columns.map((c, i) => ({ ...c, width: share(i === 0 ? 2 : 1) })),
    ...(hasTerm || onfix
      ? [
          {
            key: TERM_KEY,
            label: !hasTerm ? t('lemma.col') : termAction() === 'candidate' ? t('ex.col.use') : t('ex.col.term'),
            hint: t('colhelp.rowActions'),
            sortable: false,
            width: actionsWidth(),
          },
        ]
      : []),
  ]);
  const numeric = (r: Row, k?: string): number | null => {
    const v = k ? (r as Record<string, unknown>)[k] : null;
    return typeof v === 'number' ? v : null;
  };
  const rowKey = (r: Row) => `${r.item}\u0001${r.pos ?? ''}`;
</script>

{#snippet termButtons(row: Row)}
  {#if review}
    <ReviewActions
      item={row.item}
      pos={row.pos ?? ''}
      origin={review.origin}
      measure={review.measure ?? 'frequency'}
      score={numeric(row, review.score ?? 'freq')}
      freq={numeric(row, 'freq')}
      flags={flagged(row)}
    />
  {:else if termAction() === 'candidate'}
    <TargetActions
      compact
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
  {:else}
    <IconButton icon="term" label={t('cc.addTerm')} title={t('cand.addHint')} onclick={() => onterm?.(row)} />
  {/if}
{/snippet}

{#snippet cell(row: Row, col: Column<Row>)}
  {#if col.key === columns[0].key}
    <span class="cell-wrap">
      {#if col.key === 'item' && unit}<WordLink word={row.item} {unit} />{:else}<span>{cellValue(row, col)}</span>{/if}
      {#if review}<ReviewStatus row={flagged(row)} />{/if}
    </span>
  {:else if col.key === TERM_KEY}
    <span class="cell-wrap buttons">
      {#if hasTerm}{@render termButtons(row)}{/if}
      {#if onfix}
        <IconButton
          icon="edit"
          label={t('lemma.actionFor', { item: row.item })}
          title={t('lemma.actionHint')}
          onclick={() => onfix?.(row)}
        />
      {/if}
    </span>
  {:else}
    {cellValue(row, col)}
  {/if}
{/snippet}

<div class="strip">
  <span class="count">{summary}</span>
  {#if review}<ReviewControls />{/if}
  <input class="filter" type="search" bind:value={filter} placeholder={t('cc.filter')} aria-label={t('cc.filter')} />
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
  .buttons :global(.actions) {
    display: contents;
  }
</style>
