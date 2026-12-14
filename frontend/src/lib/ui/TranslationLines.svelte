<script lang="ts">
  import { onDestroy, untrack } from 'svelte';
  import { corpusStore } from '../corpus.svelte';
  import { fmt, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { go } from '../router.svelte';
  import { candidateLines } from '../translations.svelte';
  import type { CompareRow, ConcordanceLine, Project, Side } from '../types';

  /** The first lines of a term in the corpus of one `side`; `row` is its measure, once known.
   *  `inline`: under the term's own row, which names it already, so the heading is not shown. */
  interface Props {
    project: Project;
    term: string;
    row: Pick<CompareRow, 'hits' | 'base_form'> | undefined;
    side?: Side;
    inline?: boolean;
  }
  let { project, term, row, side = 'target', inline = false }: Props = $props();

  const corpus = $derived(side === 'source' ? project.source_corpus_id : project.target_corpus_id);

  const uid = $props.id();
  let lines = $state.raw<ConcordanceLine[]>([]);
  let total = $state(0);
  let seq = 0;

  // What the lines depend on, as a value: measuring again gives a new `row` that usually says the same.
  const asked = $derived(row && row.hits > 0 ? `${row.hits}\n${row.base_form}` : '');

  $effect(() => {
    void asked;
    untrack(() => void load(row));
  });

  async function load(r: Props['row']): Promise<void> {
    const n = ++seq;
    lines = [];
    total = 0;
    if (!r || r.hits === 0) return;
    try {
      const res = await candidateLines(corpus, r.base_form);
      if (n !== seq) return;
      lines = res.lines;
      total = res.total;
    } catch (err) {
      if (n === seq) messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  /** The Concordance of this side (the working side changes with it). */
  async function openConcordance(query: string): Promise<void> {
    const wanted = corpus;
    if (corpusStore.currentId !== wanted) await corpusStore.select(wanted);
    go('concordance', { q: query, unit: 'lemma', side });
  }

  // An answer still on its way is for lines no longer shown.
  onDestroy(() => void seq++);
</script>

<section class="lines" data-side={side} aria-labelledby="{uid}-lines">
  <div class="lh" class:inline>
    <h3 id="{uid}-lines" class:sr-only={inline}>{t('tr.lines', { term })}</h3>
    {#if row && row.hits > 0}
      <!-- A button, not a link: the address cannot carry the working side, so a new tab would search the current one. -->
      <button type="button" class="more" onclick={() => void openConcordance(row.base_form)}
        >{t('tr.allLines', { n: fmt(total || row.hits) })}</button
      >
    {/if}
  </div>
  {#if row && row.hits === 0}
    <p class="note">{t('tr.notFound')}</p>
  {:else}
    <ol class="kwic">
      {#each lines as l (`${l.doc_id}:${l.pos}`)}
        <li title={l.doc}>
          <span>{l.left}</span>
          <mark>{l.node}</mark>
          <span>{l.right}</span>
        </li>
      {/each}
    </ol>
  {/if}
</section>

<style>
  .lines {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .lh {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--s-2);
  }
  /* Inline, with no heading to share the line with, the way to all of them follows the lines. */
  .inline {
    order: 1;
    justify-content: flex-start;
  }
  h3 {
    margin: 0;
    font-size: var(--fs-small);
  }
  .more {
    height: auto;
    padding: 0;
    color: var(--area-target);
    text-decoration: underline;
    background: transparent;
    border: none;
  }
  [data-side='source'] .more {
    color: var(--accent);
  }
  .note {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .kwic {
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--fs-small);
  }
  .kwic li {
    padding: 2px 0; /* literal: tight concordance lines */
    border-bottom: 1px solid var(--line);
  }
  .kwic mark {
    color: var(--hit-query-fg);
    background: var(--hit-query-bg);
  }
</style>
