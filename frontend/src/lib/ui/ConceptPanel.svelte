<script lang="ts">
  import { onMount } from 'svelte';
  import { post } from '../api';
  import { setLastBenchConcept } from '../candidateFor.svelte';
  import { termDraft, type Concept } from '../concepts';
  import { fmt, fmtDateTime, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { openTerm } from '../term.svelte';
  import { loadEntry } from '../translations.svelte';
  import type { JoinResult, Project } from '../types';
  import { viewport } from '../viewport.svelte';
  import Button from './Button.svelte';
  import ConceptTranslations from './ConceptTranslations.svelte';
  import Dialog from './Dialog.svelte';
  import SideBlock from './SideBlock.svelte';
  import SynonymBar from './SynonymBar.svelte';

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
  let { project, concept, all, shared, onchanged, onopen, onclose, onjoined }: Props = $props();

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
  const origins = $derived([...new Set(concept.rows.map((r) => r.origin).filter(Boolean))].join(', '));

  // A negative id is a row without a concept: nothing that names a concept to the server is offered for it.
  const editable = $derived(concept.id > 0);

  onMount(() => {
    // Stacked, the list this was opened from is gone from view; from a link of another panel, so is the link.
    if (viewport.stacked || document.activeElement === document.body) heading?.focus();
    if (!editable) return;
    setLastBenchConcept(concept.id); // the default entry of *Add as candidate for…*
    if (stored || !concept.hits) return;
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
  <!-- What belongs to the whole entry, not to one side. -->
  <div class="top">
    <p class="note meta">
      {#if origins}<span>{t('tb.origin', { origin: origins })}</span>{/if}
      {#if concept.updated}<span>{t('tb.updatedOn', { date: fmtDateTime(concept.updated) })}</span>{/if}
    </p>
    <div class="actions">
      <Button icon="edit" onclick={() => openTerm(termDraft(concept.rows[0]))}>{t('tb.editDetails')}</Button>
      <Button icon="remove" variant="danger" onclick={() => (confirmOpen = true)}>{t('tb.delete')}</Button>
      <Button icon="close" onclick={onclose}>{t('common.close')}</Button>
    </div>
  </div>

  <SideBlock side="source" lang={project.src_lang}>
    <header>
      <h2 tabindex="-1" bind:this={heading}>{name}</h2>
      {#if grammar}<p class="note">{grammar}</p>{/if}
      <p class="note">
        {concept.docs === 1
          ? t('tr.inTexts1', { n: fmt(concept.hits) })
          : t('tr.inTexts', { n: fmt(concept.hits), k: fmt(concept.docs) })}
      </p>
      {#if example}<p class="example">{example}</p>{/if}
    </header>

    {#if editable}<SynonymBar project={project.id} {concept} {all} {onchanged} {onjoined} />{/if}
  </SideBlock>

  <SideBlock side="target" lang={project.tgt_lang}>
    <ConceptTranslations {project} {concept} {all} {shared} {onchanged} {onopen} {onjoined} />
  </SideBlock>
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
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    min-width: 0;
    padding: var(--s-3);
  }
  .meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--s-3);
  }
  header {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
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
    margin-left: auto;
  }
</style>
