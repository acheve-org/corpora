<script lang="ts">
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
</script>

<span class="actions">
  {#if termAction() === 'term'}
    {#if !inTermbase(flags)}
      <button type="button" title={t('cc.addTermHint')} onclick={stop(() => void addTerm({ source: item, pos, origin }))}
        >{t('cc.addTerm')}</button
      >
    {/if}
  {:else if termAction() === 'candidate'}
    <!-- Short labels keep the row narrow; the tooltip and the accessible name say it in full. -->
    <button type="button" title={t('cf.action')} aria-label={t('cf.action')} onclick={stop(() => openCandidateFor(item))}
      >{t('cf.actionShort')}</button
    >
    <button
      type="button"
      title={t('cand.sendHint')}
      aria-label={t('cand.send')}
      onclick={stop(() => sendToCandidates([candidate()]))}>{t('cand.sendShort')}</button
    >
  {/if}
  {#if isDropped(flags)}
    <button type="button" title={t('cand.restoreHint')} onclick={stop(() => restoreTerms([item]))}
      >{t('cand.restore')}</button
    >
  {:else}
    <button type="button" title={t('cand.dropHint')} onclick={stop(() => dropTerms([item]))}>{t('cand.drop')}</button>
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
