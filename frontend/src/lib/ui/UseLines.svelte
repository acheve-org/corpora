<script lang="ts">
  import { onMount } from 'svelte';
  import { CORPUS_CHANGED } from '../corpus.svelte';
  import { messages } from '../messages.svelte';
  import { sourceQueries, type SourceQuery } from '../translations.svelte';
  import type { Project } from '../types';
  import TranslationLines from './TranslationLines.svelte';

  /** The Source lines of one entry: a group for each of its terms found in the texts to translate. */
  let { project, concept }: { project: Project; concept: number } = $props();

  let queries = $state.raw<SourceQuery[]>([]);
  let seq = 0;
  // Which answer is shown: each one reads its lines anew, as the texts may have changed under the same counts.
  let round = $state(0);

  async function load(): Promise<void> {
    const n = ++seq;
    try {
      const found = await sourceQueries(project.id, concept);
      if (n !== seq) return;
      queries = found;
      round = n;
    } catch (err) {
      if (n === seq) messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  onMount(() => {
    void load();
    const again = () => void load();
    window.addEventListener(CORPUS_CHANGED, again);
    return () => {
      window.removeEventListener(CORPUS_CHANGED, again);
      seq++; // an answer still on its way is for lines no longer shown
    };
  });
</script>

<div class="groups">
  {#each queries as q (`${round} ${q.query}`)}
    <!-- Alone, the term is named by the entry above; several are told apart by their headings. -->
    <TranslationLines
      {project}
      side="source"
      term={q.term}
      row={{ hits: q.hits, base_form: q.query }}
      inline={queries.length === 1}
    />
  {/each}
</div>

<style>
  .groups {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
</style>
