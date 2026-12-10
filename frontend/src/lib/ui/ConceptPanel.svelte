<script lang="ts">
  import { onMount } from 'svelte';
  import { post } from '../api';
  import { termDraft, type Concept } from '../concepts';
  import { fmt, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { openTerm } from '../term.svelte';
  import { loadEntry } from '../translations.svelte';
  import type { JoinResult, Project } from '../types';
  import { viewport } from '../viewport.svelte';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';

  /** One concept beside the list. The parent keys it by concept id. */
  interface Props {
    project: Project;
    concept: Concept;
    all: Concept[];
    shared: Map<string, number[]>;
    onchanged(): Promise<void>;
    onopen(id: number): void;
    onclose(): void;
    onjoined(r: JoinResult): void;
  }
  let { project, concept, onchanged, onclose }: Props = $props();

  let heading: HTMLElement | undefined = $state();
  let confirmOpen = $state(false);
  // An example found in the Source texts, for a concept none of whose entries stores one.
  let found = $state('');

  const name = $derived(concept.terms.join(' · '));
  const grammar = $derived.by(() => {
    const { pos, src_gender } = concept.rows[0];
    return [pos, src_gender ? t(`term.gender.${src_gender}`) : ''].filter(Boolean).join(', ');
  });
  const stored = $derived(concept.rows.find((r) => r.context)?.context ?? '');
  const example = $derived(stored || found);

  onMount(() => {
    // Stacked, the list this was opened from is gone from view.
    if (viewport.stacked) heading?.focus();
    // A negative id is a row without a concept: the server knows nothing of it.
    if (stored || concept.id < 0 || !concept.hits) return;
    loadEntry(project.id, concept.id).then(
      (e) => (found = e.entry.example),
      () => {}, // the panel stands without an example
    );
  });

  async function remove(): Promise<void> {
    confirmOpen = false;
    // Read now: closing the panel destroys it.
    const ids = concept.rows.map((r) => r.id);
    const reload = onchanged;
    try {
      await post('/api/terms/delete', { ids });
      messages.say(t('tb.deleted'), 'ok');
      onclose();
      await reload();
    } catch (err) {
      messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }
</script>

<section class="concept">
  <header>
    <div class="title">
      <h2 tabindex="-1" bind:this={heading}>{name}</h2>
      <Button onclick={onclose}><span aria-hidden="true">✕</span> {t('common.close')}</Button>
    </div>
    {#if grammar}<p class="note">{grammar}</p>{/if}
    <p class="note">
      {concept.docs === 1
        ? t('tr.inTexts1', { n: fmt(concept.hits) })
        : t('tr.inTexts', { n: fmt(concept.hits), k: fmt(concept.docs) })}
    </p>
    {#if example}<p class="example">{example}</p>{/if}
    <div class="actions">
      <Button onclick={() => openTerm(termDraft(concept.rows[0]))}>{t('tb.editDetails')}</Button>
      <Button variant="danger" onclick={() => (confirmOpen = true)}>{t('tb.delete')}</Button>
    </div>
  </header>
</section>

<Dialog bind:open={confirmOpen} title={t('tb.confirmTitle')}>
  <p class="confirm">{t('tb.confirmBody', { term: name })}</p>
  {#snippet footer()}
    <Button onclick={() => (confirmOpen = false)}>{t('common.cancel')}</Button>
    <Button variant="danger" onclick={remove}>{t('tb.delete')}</Button>
  {/snippet}
</Dialog>

<style>
  .concept {
    padding: var(--s-3);
  }
  header {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .title {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--s-2);
  }
  h2 {
    overflow-wrap: anywhere;
  }
  .note,
  .example,
  .confirm {
    margin: 0;
  }
  .note {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .example {
    font-style: italic;
    overflow-wrap: anywhere;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
</style>
