<script lang="ts">
  import { go, hrefFor, sideParams } from '../router.svelte';

  /**
   * A word in a results table: opens it in the Concordance (a phrase is searched as exact form), on the side of the
   * results it is in.
   */
  let { word, unit = 'lemma' }: { word: string; unit?: string } = $props();

  const effective = $derived(word.includes(' ') ? 'form' : unit);
  const params = $derived({ q: word, unit: effective, ...sideParams() });
  const href = $derived(hrefFor('concordance', params));

  function onclick(e: MouseEvent): void {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    go('concordance', params);
  }
</script>

<a {href} {onclick}>{word}</a>
