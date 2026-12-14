<script lang="ts">
  import { type Candidate, sendToCandidates } from '../candidates.svelte';
  import { openCandidateFor } from '../candidateFor.svelte';
  import { t } from '../i18n';
  import Icon from './Icon.svelte';
  import { bare } from './label';
  import IconButton from './IconButton.svelte';

  /**
   * What a Target word can become: a translation of a termbase entry, or a word kept in *Target terms*. Both are
   * offered wherever an analysis names a word.
   */
  let { candidate, compact = false }: { candidate: Candidate; compact?: boolean } = $props();
  // `compact` (table rows): the buttons are icons, to save width.

  const stop = (fn: () => void) => (e: MouseEvent) => {
    e.stopPropagation(); // in a table, the click must not also select the row
    fn();
  };
</script>

<span class="actions">
  {#if compact}
    <IconButton
      icon="candidate"
      label={t('cf.action')}
      title={t('cf.actionHint')}
      onclick={() => openCandidateFor(candidate.item)}
    />
    <IconButton
      icon="keep"
      label={t('cand.sendShort')}
      title={t('cand.sendHint')}
      onclick={() => sendToCandidates([candidate])}
    />
  {:else}
    <!-- An accessible name must contain the text shown (WCAG 2.5.3): both names do, in every language. -->
    <button
      type="button"
      title={t('cf.actionHint')}
      aria-label={t('cf.action')}
      onclick={stop(() => openCandidateFor(candidate.item))}
    >
      <Icon name="candidate" lead />{t('cf.actionShort')}
    </button>
    <button
      type="button"
      title={t('cand.sendHint')}
      aria-label={t('cand.sendShort')}
      onclick={stop(() => sendToCandidates([candidate]))}
    >
      <Icon name="keep" lead />{bare(t('cand.sendShort'))}
    </button>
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
