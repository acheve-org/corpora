<script lang="ts">
  import { untrack } from 'svelte';
  import { corpusStore } from '../corpus.svelte';
  import { droppedWords, loadDropped } from '../dropped.svelte';
  import { t } from '../i18n';
  import { hrefFor, sideParams } from '../router.svelte';

  // Under an analysis table: the way to the working side's dropped words, where they are restored.
  const id = $derived(corpusStore.currentId);
  const n = $derived(droppedWords(id)?.length ?? 0);

  $effect(() => {
    const corpus = id;
    if (corpus !== null) untrack(() => void loadDropped(corpus));
  });
</script>

<p>
  <a href={hrefFor('dropped', sideParams())}>{t('cand.stoplist', { n })} <span aria-hidden="true">→</span></a>
</p>

<style>
  p {
    flex: none;
    margin: 0;
    padding: var(--s-2) var(--s-3);
    border-top: 1px solid var(--line);
    font-size: var(--fs-small);
  }
</style>
