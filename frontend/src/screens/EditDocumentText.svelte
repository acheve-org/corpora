<script lang="ts">
  import { onDestroy, tick } from 'svelte';
  import { get, post } from '../lib/api';
  import { fmt, t } from '../lib/i18n';
  import { followJob } from '../lib/jobs.svelte';
  import { messages } from '../lib/messages.svelte';
  import { setLeaveGuard } from '../lib/router.svelte';
  import { buildPattern, findAll, replaceAll, replaceAt, type FindOptions } from '../lib/textEdit';
  import Button from '../lib/ui/Button.svelte';
  import Dialog from '../lib/ui/Dialog.svelte';
  import Toggle from '../lib/ui/Toggle.svelte';

  interface Props {
    docId: number;
    corpusId: number;
    /** `saved`: the text was saved and re-indexed, so the reader reloads it. */
    onclose: (saved: boolean) => void;
  }
  let { docId, corpusId, onclose }: Props = $props();

  let original = $state<string | null>(null);
  let text = $state('');
  let error = $state('');
  let saving = $state(false);
  let discardOpen = $state(false);

  let query = $state('');
  let replacement = $state('');
  let opts = $state<FindOptions>({ regex: false, matchCase: false, wholeWord: false });
  let current = $state(0);
  let area = $state<HTMLTextAreaElement>();
  // The highlights: a layer behind the (transparent) text box with the same text and layout, matches marked.
  let backdrop = $state<HTMLElement>();
  let findEl = $state<HTMLInputElement>();
  let stopWatch: (() => void) | null = null;

  const pattern = $derived(buildPattern(query, opts));
  const found = $derived(pattern instanceof RegExp ? findAll(text, pattern) : []);
  /** The text cut into plain runs and matches (`i`: the match's place, null for plain text). */
  const pieces = $derived.by(() => {
    const out: { text: string; i: number | null }[] = [];
    let at = 0;
    found.forEach((m, i) => {
      if (m.start > at) out.push({ text: text.slice(at, m.start), i: null });
      out.push({ text: text.slice(m.start, m.end), i });
      at = m.end;
    });
    // a final line break: the text box keeps an empty last line after a trailing newline, so must the layer
    out.push({ text: text.slice(at) + '\n', i: null });
    return out;
  });
  const shown = $derived(found.length ? Math.min(current, found.length - 1) : -1);
  const changed = $derived(original !== null && text !== original);
  const status = $derived(
    pattern === 'invalid'
      ? t('edit.invalid')
      : pattern === null
        ? ''
        : found.length
          ? t('reader.findCount', { n: Math.min(current, found.length - 1) + 1, total: found.length })
          : t('reader.findNone'),
  );

  $effect(() => {
    const id = docId;
    get<{ text: string }>(`/api/documents/${id}`)
      .then((d) => {
        original = d.text;
        text = d.text;
      })
      .catch((err) => (error = err instanceof Error ? err.message : String(err)));
  });

  // Unsaved edits: leaving for another screen asks first, and so does reloading or closing the tab.
  const unsaved = () => changed && !saving;
  setLeaveGuard(() => !unsaved() || window.confirm(t('edit.discard')));
  function onBeforeUnload(e: BeforeUnloadEvent): void {
    if (unsaved()) e.preventDefault();
  }

  onDestroy(() => {
    stopWatch?.();
    setLeaveGuard(null);
  });

  /** Selects match `i` in the text and scrolls it into view, leaving the focus in the find box. */
  async function show(i: number): Promise<void> {
    current = i;
    await tick();
    const m = found[i];
    if (!m || !area) return;
    area.setSelectionRange(m.start, m.end);
    // put the match in the middle, measured on its highlight (same layout as the text box)
    const mark = backdrop?.querySelector<HTMLElement>('mark.current');
    if (mark) area.scrollTop = Math.max(0, mark.offsetTop - area.clientHeight / 2);
    syncScroll();
    findEl?.focus({ preventScroll: true });
  }

  function syncScroll(): void {
    if (area && backdrop) {
      backdrop.scrollTop = area.scrollTop;
      backdrop.scrollLeft = area.scrollLeft;
    }
  }

  function step(by: 1 | -1): void {
    const n = found.length;
    if (n) void show((Math.min(current, n - 1) + by + n) % n);
  }

  function onFindKey(e: KeyboardEvent): void {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    step(e.shiftKey ? -1 : 1);
  }

  function replaceOne(): void {
    if (!(pattern instanceof RegExp) || !found.length) return;
    const i = Math.min(current, found.length - 1);
    text = replaceAt(text, found[i], pattern, replacement);
    void tick().then(() => {
      if (found.length) void show(Math.min(i, found.length - 1));
    });
  }

  function replaceEvery(): void {
    if (!(pattern instanceof RegExp)) return;
    const r = replaceAll(text, pattern, replacement);
    text = r.text;
    current = 0;
    messages.say(t('edit.replaced', { n: fmt(r.count) }), 'ok');
  }

  async function save(): Promise<void> {
    if (!changed || saving) return;
    saving = true;
    error = '';
    try {
      const r = await post<{ job_id: number | null }>(`/api/documents/${docId}/text`, { text });
      if (r.job_id === null) {
        onclose(false);
        return;
      }
      stopWatch = followJob(corpusId, r.job_id, (err) => {
        if (err === null) onclose(true);
        else {
          error = err;
          saving = false;
        }
      });
    } catch (err) {
      error = err instanceof Error ? err.message : String(err);
      saving = false;
    }
  }

  function cancel(): void {
    if (changed) discardOpen = true;
    else onclose(false);
  }
</script>

<svelte:window onbeforeunload={onBeforeUnload} />

<div class="editor">
  <div class="bar" role="search">
    <input
      type="search"
      bind:this={findEl}
      bind:value={query}
      oninput={() => (current = 0)}
      onkeydown={onFindKey}
      placeholder={t('edit.find')}
      aria-label={t('edit.find')}
    />
    <input type="text" bind:value={replacement} placeholder={t('edit.replace')} aria-label={t('edit.replace')} />
    <Toggle bind:checked={opts.regex} label={t('edit.regex')} />
    <Toggle bind:checked={opts.matchCase} label={t('edit.matchCase')} />
    <Toggle bind:checked={opts.wholeWord} label={t('edit.wholeWord')} />
    <span class="count" class:bad={pattern === 'invalid'} aria-live="polite">{status}</span>
    <span class="actions">
      <Button disabled={!found.length} onclick={() => step(-1)}>{t('edit.prev')}</Button>
      <Button disabled={!found.length} onclick={() => step(1)}>{t('edit.next')}</Button>
      <Button disabled={!found.length || saving} onclick={replaceOne}>{t('edit.replaceOne')}</Button>
      <Button disabled={!found.length || saving} onclick={replaceEvery}>{t('edit.replaceAll')}</Button>
    </span>
  </div>
  <div class="field">
    <div class="backdrop" bind:this={backdrop} aria-hidden="true">
      {#each pieces as p, k (k)}{#if p.i === null}{p.text}{:else}<mark class:current={p.i === shown}>
            {p.text}
          </mark>{/if}{/each}
    </div>
    <textarea
      bind:this={area}
      bind:value={text}
      onscroll={syncScroll}
      readonly={original === null || saving}
      spellcheck="false"
      aria-label={t('edit.textLabel')}></textarea>
  </div>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  <div class="foot">
    <span class="hint">{saving ? t('edit.saving') : ''}</span>
    <Button disabled={saving} onclick={cancel}>{t('common.cancel')}</Button>
    <Button variant="primary" disabled={!changed} pending={saving} onclick={save}>{t('edit.save')}</Button>
  </div>
</div>

<Dialog bind:open={discardOpen} title={t('edit.discard')}>
  <p class="confirm">{t('edit.discardBody')}</p>
  {#snippet footer()}
    <Button onclick={() => (discardOpen = false)}>{t('edit.keep')}</Button>
    <Button variant="danger" onclick={() => onclose(false)}>{t('edit.discardYes')}</Button>
  {/snippet}
</Dialog>

<style>
  .editor {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    padding: var(--s-4) var(--page-pad) 0;
  }
  .bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2) var(--s-3);
  }
  .bar input[type='search'],
  .bar input[type='text'] {
    width: 14rem;
    max-width: 100%;
  }
  .count {
    color: var(--muted);
    font-size: var(--fs-small);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .count.bad {
    color: var(--status-forbidden);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
    margin-left: auto;
  }
  /* The text box and its highlight layer share one box: same font, padding, border and wrapping, so every mark
     sits under its characters. Neither can be resized on its own. */
  .field {
    position: relative;
    height: 60vh;
    background: var(--panel);
    border-radius: var(--radius);
  }
  .backdrop,
  textarea {
    position: absolute;
    inset: 0;
    margin: 0;
    padding: var(--s-3);
    border: 1px solid transparent;
    box-sizing: border-box;
    font-family: var(--font-mono, ui-monospace, monospace);
    font-size: var(--fs-small);
    line-height: 1.6;
    letter-spacing: normal;
    white-space: pre-wrap;
    overflow-wrap: break-word;
    word-break: normal;
    tab-size: 4;
    overflow-y: scroll;
    overflow-x: hidden;
  }
  .backdrop {
    color: transparent;
    pointer-events: none;
  }
  textarea {
    width: 100%;
    height: 100%;
    resize: none;
    background: transparent;
    color: var(--fg);
    border-radius: var(--radius);
    border-color: var(--line);
  }
  .backdrop mark {
    color: transparent;
    background: var(--hit-query-bg);
    border-radius: var(--radius);
  }
  .backdrop mark.current {
    outline: 2px solid var(--accent);
    outline-offset: 0;
  }
  .error {
    margin: 0;
    color: var(--status-forbidden);
    font-size: var(--fs-small);
  }
  .foot {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: var(--s-2);
  }
  .hint {
    margin-right: auto;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .confirm {
    margin: 0;
  }
</style>
