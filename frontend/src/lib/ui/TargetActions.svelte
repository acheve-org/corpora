<script lang="ts">
  import { type Candidate, sendToCandidates } from '../candidates.svelte';
  import { openCandidateFor } from '../candidateFor.svelte';
  import { t } from '../i18n';

  /**
   * What a Target word can become: a translation of a termbase entry, or a word kept in *Target terms*. Both are
   * offered wherever an analysis names a word.
   */
  let { candidate }: { candidate: Candidate } = $props();

  const stop = (fn: () => void) => (e: MouseEvent) => {
    e.stopPropagation(); // in a table, the click must not also select the row
    fn();
  };
</script>

<span class="actions">
  <!-- Short labels keep the row narrow. An accessible name must contain the text shown (WCAG 2.5.3): the first
       button's full name does in every language, the second is named by its text and explained by its tooltip. -->
  <button type="button" title={t('cf.action')} aria-label={t('cf.action')} onclick={stop(() => openCandidateFor(candidate.item))}
    >{t('cf.actionShort')}</button
  >
  <button type="button" title={t('cand.sendHint')} onclick={stop(() => sendToCandidates([candidate]))}
    >{t('cand.sendShort')}</button
  >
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
