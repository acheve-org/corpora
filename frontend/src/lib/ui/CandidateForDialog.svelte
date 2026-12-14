<script lang="ts">
  import { untrack } from 'svelte';
  import { addToChosen, candidateFor, lastBenchConcept } from '../candidateFor.svelte';
  import { corpusStore } from '../corpus.svelte';
  import { t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { projectOf } from '../projects.svelte';
  import { hrefFor } from '../routes';
  import { loadEntries } from '../translations.svelte';
  import type { TermEntry } from '../types';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';

  // The project's termbase entries, A to Z, loaded each time the picker opens.
  let items = $state.raw<TermEntry[] | null>(null);
  let query = $state('');
  let adding = $state(false);
  let seq = 0;

  const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const shown = $derived.by(() => {
    const q = fold(query.trim());
    const all = items ?? [];
    return q ? all.filter((i) => [i.src_term, ...i.synonyms].some((s) => fold(s).includes(q))) : all;
  });
  // Only an entry in view can be added to: a search that hides the choice disables Add.
  const chosenItem = $derived(shown.find((i) => i.concept_id === candidateFor.chosen) ?? null);

  $effect(() => {
    if (!candidateFor.open) return;
    const project = projectOf(corpusStore.current);
    untrack(() => void load(project?.id ?? null, project?.src_lang));
  });

  async function load(project: number | null, lang: string | undefined): Promise<void> {
    const n = ++seq;
    items = null;
    query = '';
    if (project === null) return;
    try {
      const list = await loadEntries(project);
      if (n !== seq) return;
      items = [...list].sort((a, b) => a.src_term.localeCompare(b.src_term, lang, { sensitivity: 'base' }));
      const last = lastBenchConcept;
      if (candidateFor.chosen === null && last !== null && list.some((i) => i.concept_id === last)) {
        candidateFor.chosen = last;
      }
    } catch (err) {
      if (n === seq) messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  async function add(): Promise<void> {
    if (!chosenItem || adding) return;
    adding = true;
    try {
      await addToChosen(chosenItem.src_term);
    } finally {
      adding = false;
    }
  }
</script>

<Dialog bind:open={candidateFor.open} title={t('cf.title', { word: candidateFor.word })} onclose={() => seq++}>
  {#if candidateFor.open && items}
    {#if items.length === 0}
      <p class="empty">
        {t('cf.empty')}
        <a href={hrefFor('frequency', { side: 'source' })} onclick={() => (candidateFor.open = false)}>
          {t('cf.emptyLink')}
        </a>
      </p>
    {:else}
      <form
        class="find"
        onsubmit={(e) => {
          e.preventDefault();
          void add();
        }}
      >
        <!-- svelte-ignore a11y_autofocus -->
        <input type="search" bind:value={query} placeholder={t('cf.search')} aria-label={t('cf.search')} autofocus />
      </form>
      {#if shown.length}
        <ul class="list">
          {#each shown as it (it.concept_id)}
            <li>
              <button
                type="button"
                class="pick"
                aria-pressed={it.concept_id === candidateFor.chosen}
                onclick={() => (candidateFor.chosen = it.concept_id)}
                ondblclick={() => void add()}
              >
                <span class="term">{it.src_term}</span>
                {#if it.synonyms.length}<span class="syn">{it.synonyms.join(', ')}</span>{/if}
                <span class="state" class:settled={it.settled}>{it.settled ? t('tr.settled') : ''}</span>
              </button>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="empty">{t('cf.noMatch')}</p>
      {/if}
    {/if}
  {/if}
  {#snippet footer()}
    <Button onclick={() => (candidateFor.open = false)}>{t('common.cancel')}</Button>
    {#if items?.length}
      <Button variant="primary" disabled={!chosenItem || adding} onclick={() => void add()}>{t('cf.add')}</Button>
    {/if}
  {/snippet}
</Dialog>

<style>
  .find input {
    width: 100%;
    box-sizing: border-box;
  }
  .list {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    max-height: 18rem;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    list-style: none;
  }
  .pick {
    display: flex;
    align-items: baseline;
    gap: var(--s-2);
    width: 100%;
    height: auto; /* base.css gives every button a fixed control height */
    min-height: var(--row-h);
    padding: var(--s-1) var(--s-2);
    text-align: left;
    background: transparent;
    border: 1px solid transparent;
    border-radius: var(--radius);
  }
  .pick[aria-pressed='true'] {
    background: var(--surface);
    border-color: var(--accent);
  }
  .term {
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .syn,
  .state {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .state {
    margin-left: auto;
  }
  .state.settled {
    color: var(--status-approved);
  }
  .empty {
    margin: 0;
    color: var(--muted);
  }
</style>
