<script lang="ts">
  import { fmt, t } from '../i18n';
  import type { CompareRow, DomainVerdict } from '../types';
  import { dismiss } from './dismiss';

  /** Why a translation got its domain verdict, with the figures behind it, under the chip that opened it. */
  interface Props {
    id: string;
    row: CompareRow;
    /** The target language, by name. */
    language: string;
    trigger: HTMLElement;
    onclose(): void;
  }
  let { id, row, language, trigger, onclose }: Props = $props();

  const WHY = {
    domain: 'tr.why.domain',
    general: 'tr.why.general',
    'not found': 'tr.why.notFound',
    'no base corpus': 'tr.why.noBase',
    'not counted': 'tr.why.notCounted',
  } as const satisfies Record<DomainVerdict, string>;

  // Nothing was counted, or nothing found: there is no figure to show.
  const counted = $derived(row.hits > 0);
  // Something that is there never reads as none.
  const perMillion = (value: number, there: boolean) =>
    t('tr.why.perMillion', { n: there && value < 0.1 ? `< ${fmt(0.1)}` : fmt(value) });

  let box: HTMLElement | undefined = $state();

  /** Under the chip, and inside the wrapper both are in: outside the table, whose scrolling box would clip it. */
  function place(): void {
    const parent = box?.offsetParent;
    if (!box || !parent) return;
    const around = parent.getBoundingClientRect();
    const chip = trigger.getBoundingClientRect();
    box.style.left = `${Math.max(0, Math.min(chip.left - around.left, around.width - box.offsetWidth))}px`;
    box.style.top = `${chip.bottom - around.top}px`;
  }

  $effect(() => {
    place();
    // The chip moves when the lines of a translation arrive above it, or the panel changes width.
    const parent = box?.offsetParent;
    if (!parent || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(place);
    observer.observe(parent);
    return () => observer.disconnect();
  });

  /** Esc closes this and nothing else, wherever the focus is: the panel around it closes on an Esc nobody took. */
  function onescape(e: KeyboardEvent): void {
    if (e.key !== 'Escape') return;
    e.preventDefault();
    e.stopPropagation();
    // Read before closing: the parent drops it with the explanation.
    const chip = trigger;
    onclose();
    chip.focus();
  }
</script>

<svelte:window onkeydowncapture={onescape} />

<div {id} class="why" role="note" bind:this={box} use:dismiss={{ close: onclose, trigger }}>
  <p>{t(WHY[row.domain], { language })}</p>
  {#if counted}
    <dl>
      <dt>{t('tr.why.target')}</dt>
      <dd>{perMillion(row.per_million, true)}</dd>
      {#if row.base_per_million !== null}
        <dt>{t('tr.why.base')}</dt>
        <dd>{perMillion(row.base_per_million, row.base_per_million > 0)}</dd>
      {/if}
    </dl>
  {/if}
</div>

<style>
  .why {
    position: absolute;
    z-index: 20;
    box-sizing: border-box;
    width: max-content;
    max-width: min(22rem, 100%);
    margin-top: var(--s-1);
    padding: var(--s-2);
    font-size: var(--fs-small);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-pop);
  }
  p {
    margin: 0;
  }
  dl {
    display: grid;
    grid-template-columns: auto auto;
    gap: var(--s-1) var(--s-3);
    margin: var(--s-2) 0 0;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
</style>
