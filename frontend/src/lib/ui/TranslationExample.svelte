<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import type { TranslationRow } from '../concepts';
  import { CORPUS_CHANGED } from '../corpus.svelte';
  import { messages } from '../messages.svelte';
  import { targetExample } from '../translations.svelte';
  import type { CompareRow, Project } from '../types';

  /** One example of a translation: the one stored with an entry carrying it, else a sentence of the Target texts. */
  let { project, row, measure }: { project: Project; row: TranslationRow; measure: CompareRow | undefined } = $props();

  const stored = $derived(
    row.uses.flatMap((u) => u.concept.rows).find((r) => r.tgt_context && r.tgt_term.toLowerCase() === row.key)
      ?.tgt_context ?? '',
  );
  // What to look for, as a value: measuring again gives a new `measure` that usually says the same.
  const query = $derived(!stored && measure && measure.hits > 0 ? measure.base_form : '');
  let found = $state('');
  let seq = 0;

  async function load(q: string): Promise<void> {
    const n = ++seq;
    if (!q) {
      found = '';
      return;
    }
    try {
      const sentence = await targetExample(project.target_corpus_id, q);
      if (n === seq) found = sentence;
    } catch (err) {
      if (n === seq) messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  $effect(() => {
    const q = query;
    untrack(() => void load(q));
  });

  onMount(() => {
    const again = () => void load(query);
    window.addEventListener(CORPUS_CHANGED, again);
    return () => {
      window.removeEventListener(CORPUS_CHANGED, again);
      seq++; // an answer still on its way is for a translation no longer shown
    };
  });
</script>

{#if stored || found}<p class="example">{stored || found}</p>{/if}

<style>
  .example {
    margin: 0;
    font-style: italic;
    overflow-wrap: anywhere;
  }
</style>
