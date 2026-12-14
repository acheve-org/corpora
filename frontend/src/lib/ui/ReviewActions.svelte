<script lang="ts">
  import { tick } from 'svelte';
  import { type Candidate, dropTerms, inTermbase, isDropped, restoreTerms } from '../candidates.svelte';
  import { termAction } from '../corpus.svelte';
  import { t } from '../i18n';
  import { addTerm } from '../term.svelte';
  import IconButton from './IconButton.svelte';
  import TargetActions from './TargetActions.svelte';

  interface Props {
    item: string;
    pos?: string;
    origin: string;
    /** The word's score, its measure and frequency, kept when it is sent to *Target terms*. */
    measure?: string;
    score?: number | null;
    freq?: number | null;
    example?: string;
    flags: { item: string; in_termbase?: string; dropped?: boolean };
  }
  let { item, pos = '', origin, measure = '', score = null, freq = null, example = '', flags }: Props = $props();

  const candidate = (): Candidate => ({ item, pos, origin, measure, score, freq, example });

  /** `+ Term` goes away once saved: if it had the focus, move it on rather than let it fall to the page. */
  async function add(e: MouseEvent): Promise<void> {
    const button = e.currentTarget as HTMLElement;
    const focused = document.activeElement === button;
    // Looked up now: the row may be gone afterwards (*Only not in termbase*).
    const actions = button.parentElement;
    const grid = button.closest<HTMLElement>('[role="grid"]');
    if (!(await addTerm({ source: item, pos, origin })) || !focused) return;
    await tick();
    const now = document.activeElement;
    if (now && now !== document.body && now !== button) return; // the user has moved on
    const next = actions?.isConnected ? actions.querySelector<HTMLElement>('[data-drop]') : grid;
    next?.focus({ preventScroll: true });
  }
</script>

<span class="actions">
  {#if termAction() === 'term'}
    {#if !inTermbase(flags)}
      <IconButton icon="term" label={t('cc.addTerm')} title={t('cand.addHint')} onclick={add} />
    {/if}
  {:else if termAction() === 'candidate'}
    <TargetActions candidate={candidate()} compact />
  {/if}
  {#if isDropped(flags)}
    <IconButton
      data-drop
      icon="restore"
      label={t('cand.restore')}
      title={t('cand.restoreHint')}
      onclick={() => restoreTerms([item])}
    />
  {:else}
    <IconButton
      data-drop
      icon="drop"
      label={t('cand.drop')}
      title={t('cand.dropHint')}
      onclick={() => dropTerms([item])}
    />
  {/if}
</span>

<style>
  .actions {
    display: inline-flex;
    gap: var(--s-1);
  }
</style>
