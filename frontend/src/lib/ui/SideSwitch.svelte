<script lang="ts">
  // The working project's two sides, Source and Target: choosing one makes its corpus the working corpus.
  import { corpusStore } from '../corpus.svelte';
  import { languageName } from '../context.svelte';
  import { t } from '../i18n';
  import { projectOf, sideOf } from '../projects.svelte';
  import type { Side } from '../types';

  const project = $derived(projectOf(corpusStore.current));
  const current = $derived(sideOf(corpusStore.current));
  const sides = $derived(
    project
      ? ([
          { side: 'source', lang: project.src_lang, id: project.source_corpus_id },
          { side: 'target', lang: project.tgt_lang, id: project.target_corpus_id },
        ] satisfies { side: Side; lang: string; id: number }[])
      : [],
  );

  function choose(id: number): void {
    if (id !== corpusStore.currentId) void corpusStore.select(id);
  }
</script>

{#if project}
  <div class="switch" role="group" aria-label={t('side.group')}>
    {#each sides as s (s.side)}
      <button type="button" aria-pressed={s.side === current} title={languageName(s.lang)} onclick={() => choose(s.id)}
        >{t(`side.${s.side}`)} · {s.lang}</button
      >
    {/each}
  </div>
{/if}

<style>
  .switch {
    display: inline-flex;
    flex: none;
    padding: 2px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
  }
  button {
    height: 26px; /* literal: fits the 30px gear with the 2px track around it */
    padding: 0 var(--s-2);
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
    white-space: nowrap;
  }
  button:hover {
    color: var(--fg);
  }
  button[aria-pressed='true'] {
    background: var(--accent-soft);
    color: var(--accent);
  }
</style>
