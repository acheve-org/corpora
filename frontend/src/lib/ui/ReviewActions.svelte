<script lang="ts">
  import { tick } from 'svelte';
  import { type Candidate, dropTerms, inTermbase, isDropped, restoreTerms, sendToCandidates } from '../candidates.svelte';
  import { openCandidateFor } from '../candidateFor.svelte';
  import { termAction } from '../corpus.svelte';
  import { t } from '../i18n';
  import { addTerm } from '../term.svelte';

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

  const stop = (fn: () => void) => (e: MouseEvent) => {
    e.stopPropagation();
    fn();
  };
  const candidate = (): Candidate => ({ item, pos, origin, measure, score, freq, example });

  /** `+ Term` goes away once saved: if it had the focus, move it on rather than let it fall to the page. */
  async function add(e: MouseEvent): Promise<void> {
    e.stopPropagation();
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
      <button type="button" title={t('cc.addTermHint')} onclick={add}>{t('cc.addTerm')}</button>
    {/if}
  {:else if termAction() === 'candidate'}
    <!-- Short labels keep the row narrow. An accessible name must contain the text shown (WCAG 2.5.3): the first
         button's full name does in every language, the second is named by its text and explained by its tooltip. -->
    <button type="button" title={t('cf.action')} aria-label={t('cf.action')} onclick={stop(() => openCandidateFor(item))}
      >{t('cf.actionShort')}</button
    >
    <button type="button" title={t('cand.sendHint')} onclick={stop(() => sendToCandidates([candidate()]))}
      >{t('cand.sendShort')}</button
    >
  {/if}
  {#if isDropped(flags)}
    <button type="button" data-drop title={t('cand.restoreHint')} onclick={stop(() => restoreTerms([item]))}
      >{t('cand.restore')}</button
    >
  {:else}
    <button type="button" data-drop title={t('cand.dropHint')} onclick={stop(() => dropTerms([item]))}
      >{t('cand.drop')}</button
    >
  {/if}
</span>

<style>
  .actions {
    display: inline-flex;
    gap: var(--s-1);
  }
  button {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
</style>
