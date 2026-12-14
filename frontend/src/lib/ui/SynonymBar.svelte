<script lang="ts">
  import Icon from './Icon.svelte';
  import { tick } from 'svelte';
  import type { Concept } from '../concepts';
  import { t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { addSynonym, candidateError, joinConcepts, separateTerm } from '../translations.svelte';
  import type { JoinResult } from '../types';
  import { dismiss } from './dismiss';

  /** The most terms the box lists at once. */
  const SHOWN = 20;

  /** The source terms of one concept: separate one, join another concept's, or add a new one. */
  interface Props {
    project: number;
    /** A concept the server knows (positive id). */
    concept: Concept;
    all: Concept[];
    onchanged(): Promise<void>;
    onjoined(r: JoinResult): void;
  }
  let { project, concept, all, onchanged, onjoined }: Props = $props();
  const uid = $props.id();

  let open = $state(false);
  let query = $state('');
  let active = $state(0);
  let trigger: HTMLButtonElement | undefined = $state();
  let input: HTMLInputElement | undefined = $state();
  let busy = false;

  /** What the box offers: the other concepts' terms (`id`), then the text typed as a new term (`id` null). */
  const options = $derived.by(() => {
    const text = query.trim();
    const wanted = text.toLowerCase();
    if (!wanted) return [];
    const { src_lang, tgt_lang } = concept.rows[0];
    const starts = (term: string) => Number(term.toLowerCase().startsWith(wanted));
    const found: { term: string; id: number | null }[] = all
      .filter((c) => c.id > 0 && c.id !== concept.id)
      .filter((c) => c.rows[0].src_lang === src_lang && c.rows[0].tgt_lang === tgt_lang)
      .flatMap((c) => c.terms.map((term) => ({ term, id: c.id })))
      .filter((o) => o.term.toLowerCase().includes(wanted))
      .sort((a, b) => starts(b.term) - starts(a.term) || a.term.localeCompare(b.term))
      .slice(0, SHOWN);
    if (!found.some((o) => o.term.toLowerCase() === wanted)) found.push({ term: text, id: null });
    return found;
  });

  async function toggle(): Promise<void> {
    open = !open;
    query = '';
    active = 0;
    if (!open) return;
    await tick();
    input?.focus();
  }

  /** Runs one change at a time. The control used is about to go, so the focus goes to the add button first. */
  async function change(run: () => Promise<void>): Promise<void> {
    if (busy) return;
    busy = true;
    open = false;
    trigger?.focus();
    try {
      await run();
    } catch (err) {
      messages.say(candidateError(err), 'err');
    } finally {
      busy = false;
    }
  }

  function pick(option: { term: string; id: number | null }): void {
    // Read now: the panel may be gone when the answer arrives.
    const { id } = concept;
    const reload = onchanged;
    const joined = onjoined;
    void change(async () => {
      const r =
        option.id === null ? await addSynonym(project, id, option.term) : await joinConcepts(project, id, [option.id]);
      // A term that was in no concept got a row of its own: nothing was joined.
      if (r.added_id === null) joined(r);
      else await reload();
    });
  }

  function separate(term: string): void {
    const { id } = concept;
    const reload = onchanged;
    void change(async () => {
      await separateTerm(project, id, term);
      await reload();
    });
  }

  function onkeydown(e: KeyboardEvent): void {
    if (!open) return;
    if (e.key === 'Escape') {
      // Used here: the panel stays open.
      e.preventDefault();
      open = false;
      trigger?.focus();
    } else if (e.target !== input) {
      return;
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (options.length) active = (active + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (options[active]) pick(options[active]);
    }
  }
</script>

<div class="bar">
  <span class="label">{t('tb.synonyms')}</span>
  {#if concept.terms.length > 1}
    <ul class="terms">
      {#each concept.terms as term (term)}
        <li class="term">
          <span>{term}</span>
          <button
            type="button"
            class="x"
            title={t('tb.separate', { term })}
            aria-label={t('tb.separate', { term })}
            onclick={() => separate(term)}
          >
            <Icon name="close" />
          </button>
        </li>
      {/each}
    </ul>
  {/if}
  <!-- svelte-ignore a11y_no_static_element_interactions (the keys of the button and the box inside) -->
  <div class="adder" class:open {onkeydown}>
    <button type="button" bind:this={trigger} aria-expanded={open} onclick={() => void toggle()}>
      {t('tb.addSynonym')}
    </button>
    {#if open}
      <div class="pop" use:dismiss={{ close: () => (open = false), trigger }}>
        <input
          bind:this={input}
          bind:value={query}
          role="combobox"
          aria-label={t('tb.synonym')}
          aria-autocomplete="list"
          aria-expanded={options.length > 0}
          aria-controls="{uid}-list"
          aria-activedescendant={options[active] ? `${uid}-${active}` : undefined}
          autocomplete="off"
          maxlength="200"
          oninput={() => (active = 0)}
        />
        <!-- A press on the list leaves the focus in the box. -->
        <ul id="{uid}-list" role="listbox" aria-label={t('tb.synonym')} onmousedown={(e) => e.preventDefault()}>
          {#each options as o, i (`${o.id}:${o.term}`)}
            <!-- svelte-ignore a11y_click_events_have_key_events (the keyboard picks from the box) -->
            <li id="{uid}-{i}" role="option" tabindex="-1" aria-selected={i === active} onclick={() => pick(o)}>
              {#if o.id === null}
                {t('tb.synonymNew', { term: o.term })}
              {:else}
                <b>{o.term}</b> <span class="label">{t('tb.synonymJoin')}</span>
              {/if}
            </li>
          {/each}
        </ul>
      </div>
    {/if}
  </div>
</div>

<style>
  .bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
  }
  .label {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .terms {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .term {
    display: inline-flex;
    align-items: center;
    padding-left: var(--s-2);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    overflow-wrap: anywhere;
  }
  .x {
    padding: 0 var(--s-2);
    background: transparent;
    border-color: transparent;
  }
  .adder.open {
    flex-basis: 100%;
  }
  .pop {
    max-width: 22rem;
    margin-top: var(--s-1);
    background: var(--panel);
    border: 1px solid var(--accent);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-pop);
  }
  .pop input {
    box-sizing: border-box;
    width: 100%;
    border: 0;
  }
  [role='option'] {
    padding: var(--s-1) var(--s-2);
    border-top: 1px solid var(--line);
    overflow-wrap: anywhere;
    cursor: pointer;
  }
  [role='option']:hover,
  [role='option'][aria-selected='true'] {
    background: var(--accent-soft);
  }
</style>
