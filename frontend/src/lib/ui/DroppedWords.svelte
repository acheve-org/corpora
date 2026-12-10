<script lang="ts">
  import { onMount } from 'svelte';
  import { get } from '../api';
  import { restoreTerms, STOPLIST_CHANGED } from '../candidates.svelte';
  import { CORPUS_CHANGED, corpusStore } from '../corpus.svelte';
  import { t } from '../i18n';

  // The stop list of the working corpus's project and language: dropped words, to restore.
  let words = $state.raw<{ term: string; created: string }[]>([]);

  async function load(): Promise<void> {
    const id = corpusStore.currentId;
    if (id === null) return;
    const list = await get<{ term: string; created: string }[]>(`/api/corpora/${id}/rejections`).catch(() => []);
    if (corpusStore.currentId === id) words = list;
  }

  onMount(() => {
    void load();
    const again = () => void load();
    const onCorpus = () => {
      words = [];
      void load();
    };
    window.addEventListener(STOPLIST_CHANGED, again);
    window.addEventListener(CORPUS_CHANGED, onCorpus);
    return () => {
      window.removeEventListener(STOPLIST_CHANGED, again);
      window.removeEventListener(CORPUS_CHANGED, onCorpus);
    };
  });
</script>

<details>
  <summary>{t('cand.stoplist', { n: words.length })}</summary>
  <p>{t('cand.stoplistHint')}</p>
  {#if words.length}
    <ul>
      {#each words as w (w.term)}
        <li>
          <span>{w.term}</span>
          <button type="button" onclick={() => restoreTerms([w.term])}>{t('cand.restore')}</button>
        </li>
      {/each}
    </ul>
  {:else}
    <p>{t('cand.stoplistEmpty')}</p>
  {/if}
</details>

<style>
  /* Never taller than a few rows: a long list scrolls instead of squeezing the table above. */
  details {
    flex: none;
    max-height: 12rem;
    overflow: auto;
    padding: var(--s-2) var(--s-3);
    border-top: 1px solid var(--line);
  }
  p {
    margin: 0;
    padding: var(--s-1) var(--s-3);
    color: var(--muted);
    font-size: var(--fs-small);
  }
  ul {
    margin: 0;
    padding: 0 var(--s-3);
    list-style: none;
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  li {
    display: inline-flex;
    gap: var(--s-1);
    align-items: center;
  }
  button {
    height: auto;
    padding: 0 var(--s-2);
    font-size: var(--fs-small);
  }
</style>
