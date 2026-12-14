<script module lang="ts">
  export { openTerm } from '../lib/term.svelte';
</script>

<script lang="ts">
  import { onMount } from 'svelte';
  import { registerShortcut } from '../lib/shortcuts.svelte';
  import { corpusStore } from '../lib/corpus.svelte';
  import { t } from '../lib/i18n';
  import {
    checkLemma,
    findExamples,
    GENDERS,
    NUMBERS,
    saveTerm,
    setTranslation,
    TERM_POS,
    termStore,
    useExample,
    useLemma,
  } from '../lib/term.svelte';
  import Button from '../lib/ui/Button.svelte';
  import Dialog from '../lib/ui/Dialog.svelte';
  import Field from '../lib/ui/Field.svelte';
  import Select from '../lib/ui/Select.svelte';

  const uid = $props.id();
  const d = $derived(termStore.draft);

  const statusOptions = $derived(
    ['candidate', 'approved', 'admitted', 'superseded', 'forbidden'].map((s) => ({
      value: s,
      label: t(`term.status.${s}`),
    })),
  );
  const posOptions = $derived([
    { value: '', label: t('term.pos.none') },
    ...TERM_POS.map((p) => ({ value: p, label: p })),
  ]);
  const genderOptions = $derived([
    { value: '', label: t('term.pos.none') },
    ...GENDERS.map((g) => ({ value: g, label: t(`term.gender.${g}`) })),
  ]);
  const numberOptions = $derived([
    { value: '', label: t('term.pos.none') },
    ...NUMBERS.map((n) => ({ value: n, label: t(`term.number.${n}`) })),
  ]);

  const langLine = $derived.by(() => {
    const c = termStore.ctx;
    if (!c) return '';
    const l = termStore.langs;
    return t('term.langs', { src: l[c.src_lang] ?? c.src_lang, tgt: l[c.tgt_lang] ?? c.tgt_lang });
  });

  // Examples come from the current corpus: when editing, only if it has the entry's source language.
  const canFind = $derived(
    termStore.editingId === null ||
      (corpusStore.current !== null && corpusStore.current.lang === termStore.ctx?.src_lang),
  );

  onMount(() => {
    const offs = Array.from({ length: 9 }, (_, i) =>
      registerShortcut({
        id: `term-example-${i + 1}`,
        keys: String(i + 1),
        get label() {
          return t('shortcuts.example');
        },
        when: () => termStore.open && i < termStore.examples.length,
        run: () => useExample(termStore.examples[i]),
      }),
    );
    return () => offs.forEach((f) => f());
  });

  const lemmaList = $derived(
    termStore.lemma.matches
      .map((m) => `${m.src_term} (${t(`term.status.${m.status}`)}${m.tgt_term ? ` → ${m.tgt_term}` : ''})`)
      .join(', '),
  );
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
  // Editing, the server checks only a changed term or translation: an entry that already had a duplicate still saves.
  const lemmaDuplicate = $derived(
    (termStore.editingId === null ||
      !same(d.src_term, termStore.opened.src_term) ||
      !same(d.tgt_term, termStore.opened.tgt_term)) &&
      termStore.lemma.matches.some((m) => same(m.tgt_term, d.tgt_term)),
  );

  async function submit(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    if (!d.src_term.trim()) return;
    await saveTerm();
  }
</script>

<Dialog bind:open={termStore.open} title={t(termStore.editingId === null ? 'term.add' : 'term.edit')}>
  <form id="{uid}-form" class="term" onsubmit={submit}>
    <p class="langs">{langLine}</p>
    <Field label={t('term.source')}>
      <input bind:value={termStore.draft.src_term} oninput={checkLemma} required />
    </Field>
    {#if termStore.lemma.matches.length || termStore.lemma.lemma}
      <div class="lemma" role="status">
        {#if termStore.lemma.matches.length}
          <p>{t('term.lemmaMatch', { list: lemmaList })}</p>
          {#if lemmaDuplicate}
            <p class="dup">{t('term.lemmaDuplicate')}</p>
          {:else if termStore.editingId === null && termStore.ctx?.concept_id === undefined}
            <p>{t('term.lemmaSynonym')}</p>
          {/if}
        {/if}
        {#if termStore.lemma.lemma}
          <Button onclick={useLemma}>{t('term.useLemma', { lemma: termStore.lemma.lemma })}</Button>
        {/if}
      </div>
    {/if}
    <Field label={t('term.target')}>
      <input
        value={termStore.draft.tgt_term}
        oninput={(e) => setTranslation(e.currentTarget.value)}
        placeholder={t('term.targetPlaceholder')}
      />
    </Field>
    <div class="row">
      <Field label={t('term.status')}>
        <Select label={t('term.status')} bind:value={termStore.draft.status} options={statusOptions} />
      </Field>
      <Field label={t('term.pos')}>
        <Select label={t('term.pos')} bind:value={termStore.draft.pos} options={posOptions} />
      </Field>
      <Field label={t('term.domain')}>
        <input bind:value={termStore.draft.domain} size="14" list="{uid}-domains" />
        <datalist id="{uid}-domains">
          {#each termStore.domains as d (d)}<option value={d}></option>{/each}
        </datalist>
      </Field>
    </div>
    <details
      class="termdata"
      open={!!(d.src_gender || d.src_number || d.src_note || d.tgt_gender || d.tgt_number || d.tgt_note)}
    >
      <summary>{t('term.details')}</summary>
      <p class="hint">{t('term.detailsHint')}</p>
      <div class="row">
        <Field label={t('term.srcGender')}>
          <Select label={t('term.srcGender')} bind:value={termStore.draft.src_gender} options={genderOptions} />
        </Field>
        <Field label={t('term.srcNumber')}>
          <Select label={t('term.srcNumber')} bind:value={termStore.draft.src_number} options={numberOptions} />
        </Field>
        <Field label={t('term.tgtGender')}>
          <Select label={t('term.tgtGender')} bind:value={termStore.draft.tgt_gender} options={genderOptions} />
        </Field>
        <Field label={t('term.tgtNumber')}>
          <Select label={t('term.tgtNumber')} bind:value={termStore.draft.tgt_number} options={numberOptions} />
        </Field>
      </div>
      <Field label={t('term.srcNote')}>
        <textarea bind:value={termStore.draft.src_note} rows="2"></textarea>
      </Field>
      <Field label={t('term.tgtNote')}>
        <textarea bind:value={termStore.draft.tgt_note} rows="2"></textarea>
      </Field>
    </details>
    <Field label={t('term.definition')}>
      <textarea bind:value={termStore.draft.definition} rows="2"></textarea>
    </Field>
    <Field label={t('term.notes')}>
      <textarea bind:value={termStore.draft.notes} rows="2"></textarea>
    </Field>
    <Field label={t('term.example')}>
      <textarea bind:value={termStore.draft.context} rows="3"></textarea>
    </Field>
    <Field label={t('term.exampleSource')}>
      <input bind:value={termStore.draft.context_source} />
    </Field>
    {#if canFind}
      <div class="examples">
        <Button onclick={() => findExamples(false)}>{t('term.findExamples')}</Button>
        {#if termStore.examples.length}
          <ul>
            {#each termStore.examples as x, i (i)}
              <li>
                <button type="button" class="example" title={t('term.useExample')} onclick={() => useExample(x)}>
                  {#if i < 9}<kbd>{i + 1}</kbd>{/if}
                  {x.sentence} <span class="doc">— {x.doc}</span>
                </button>
              </li>
            {/each}
          </ul>
        {:else if termStore.examplesFor}
          <p class="none">{t('term.noExamples', { q: termStore.examplesFor })}</p>
        {/if}
      </div>
    {/if}
    <Field label={t('term.tgtExample')}>
      <textarea bind:value={termStore.draft.tgt_context} rows="3"></textarea>
    </Field>
  </form>
  {#snippet footer()}
    <Button onclick={() => (termStore.open = false)}>{t('common.cancel')}</Button>
    <button type="submit" form="{uid}-form" class="primary" disabled={!d.src_term.trim() || termStore.saving}>
      {t('common.save')}
    </button>
  {/snippet}
</Dialog>

<style>
  .lemma {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--s-1);
    margin-top: calc(-1 * var(--s-1));
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .lemma p {
    margin: 0;
  }
  .lemma .dup {
    color: var(--danger);
  }
  .termdata {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--s-1) var(--s-2);
  }
  .termdata summary {
    cursor: pointer;
    font-weight: 600;
  }
  .termdata .hint {
    margin: var(--s-1) 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .term {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .term :global(.field) {
    display: flex;
  }
  .term :global(.field > input),
  .term :global(.field > textarea) {
    width: 100%;
  }
  .langs {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .row :global(.field) {
    flex: 1;
  }
  .examples {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--s-1);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    width: 100%;
  }
  .example {
    display: block;
    width: 100%;
    height: auto;
    padding: var(--s-1) var(--s-2);
    text-align: left;
    background: var(--bg);
    border-color: transparent;
    white-space: normal;
  }
  .example:hover {
    background: var(--surface);
  }
  .doc,
  .none {
    color: var(--muted);
  }
  .none {
    margin: 0;
    font-size: var(--fs-small);
  }
</style>
