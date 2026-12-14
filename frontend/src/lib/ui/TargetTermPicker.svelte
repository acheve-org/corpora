<script lang="ts">
  import { onDestroy, tick } from 'svelte';
  import { SvelteMap } from 'svelte/reactivity';
  import { normTerm, targetWords } from '../candidates.svelte';
  import type { Concept } from '../concepts';
  import { t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { hrefFor } from '../routes';
  import { addCandidate, candidateError } from '../translations.svelte';
  import type { Project } from '../types';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';

  /** The words kept in *Target terms*, to add one as a translation of `concept`. Mounted while it is open. */
  interface Props {
    project: Project;
    concept: Concept;
    all: Concept[];
    onchanged(): Promise<void>;
    onclose(): void;
  }
  let { project, concept, all, onchanged, onclose }: Props = $props();

  let open = $state(true);
  let query = $state('');
  let error = $state('');
  let adding = $state(false);
  let searchBox: HTMLInputElement | undefined = $state();
  let gone = false;

  const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const words = $derived(
    targetWords(project.id, project.tgt_lang)
      .map((c) => c.item)
      .sort((a, b) => a.localeCompare(b, project.tgt_lang, { sensitivity: 'base' })),
  );
  const shown = $derived(words.filter((w) => fold(w).includes(fold(query.trim()))));
  const here = $derived(new Set(concept.translations.map((x) => normTerm(x.term))));
  // The other terms each translation serves, an approved one marked.
  const usedBy = $derived.by(() => {
    const found = new SvelteMap<string, string[]>();
    for (const other of all) {
      if (other.id === concept.id) continue;
      for (const x of other.translations) {
        const key = normTerm(x.term);
        const name = other.terms.join(' · ');
        found.set(key, [
          ...(found.get(key) ?? []),
          x.status === 'approved' ? t('tt.approvedIn', { term: name }) : name,
        ]);
      }
    }
    return found;
  });

  async function add(word: string): Promise<void> {
    if (adding) return;
    // Read now: the window may be gone when the answer arrives.
    const reload = onchanged;
    adding = true;
    error = '';
    try {
      await addCandidate(project.id, concept.id, word);
      await reload();
      // The button used is gone with the change: the focus goes back to the search.
      await tick();
      if (!gone) searchBox?.focus();
    } catch (err) {
      if (gone) messages.say(candidateError(err), 'err');
      else error = candidateError(err);
    } finally {
      adding = false;
    }
  }

  onDestroy(() => (gone = true));
</script>

<Dialog bind:open title={t('tt.title', { term: concept.terms.join(' · ') })} {onclose}>
  {#if words.length === 0}
    <p class="empty">
      {t('tt.empty')}
      <a href={hrefFor('frequency', { side: 'target' })} onclick={() => (open = false)}>{t('tt.emptyLink')}</a>
    </p>
  {:else}
    <!-- svelte-ignore a11y_autofocus -->
    <input
      type="search"
      bind:this={searchBox}
      bind:value={query}
      placeholder={t('tt.search')}
      aria-label={t('tt.search')}
      autofocus
    />
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    {#if shown.length}
      <ul class="list">
        {#each shown as word (word)}
          {@const key = normTerm(word)}
          {@const others = usedBy.get(key)}
          <li>
            <span class="word">{word}</span>
            <span class="note">
              {#if here.has(key)}
                {t('tt.here')}
              {:else if others}
                <span class="used">{t('tt.usedBy', { terms: others.join(', ') })}</span>
              {/if}
            </span>
            {#if !here.has(key)}
              <Button disabled={adding} ariaLabel={t('tt.addWord', { word })} onclick={() => void add(word)}>
                {t('cf.add')}
              </Button>
            {/if}
          </li>
        {/each}
      </ul>
    {:else}
      <p class="empty">{t('tt.noMatch')}</p>
    {/if}
  {/if}
  {#snippet footer()}
    <Button onclick={() => (open = false)}>{t('common.close')}</Button>
  {/snippet}
</Dialog>

<style>
  input {
    width: 100%;
    box-sizing: border-box;
  }
  .list {
    max-height: 18rem;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--row-h);
    padding: var(--s-1) var(--s-2);
    border-bottom: 1px solid var(--line);
  }
  .word {
    min-width: 8rem;
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .note {
    flex: 1;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .used {
    padding: 0 var(--s-1);
    color: var(--status-candidate);
    border: 1px solid currentColor;
    border-radius: var(--radius);
  }
  .empty,
  .err {
    margin: 0;
  }
  .empty {
    color: var(--muted);
  }
  .err {
    color: var(--danger);
    font-size: var(--fs-small);
    font-weight: 600;
  }
</style>
