<script lang="ts">
  import IconButton from './IconButton.svelte';
  import { get, qs } from '../api';
  import { scopeParams } from '../corpus.svelte';
  import { t } from '../i18n';
  import { removeFix, saveFix } from '../lemmaFix';
  import { messages } from '../messages.svelte';
  import type { LemmaForm } from '../types';
  import Badge from './Badge.svelte';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';
  import Toggle from './Toggle.svelte';

  /**
   * "Correct lemma" for a Frequency row: the word forms behind a lemma (or one form), each with a field for the
   * lemma it should have. A correction applies to the whole language, every corpus included.
   */
  interface Props {
    open: boolean;
    corpusId: number | null;
    /** The row's item and whether it is a lemma or a word form. */
    item: string;
    unit: 'lemma' | 'form';
    /** Called after a correction was saved or removed, to refresh the results. */
    onchanged?: () => void;
  }
  let { open = $bindable(), corpusId, item, unit, onchanged }: Props = $props();

  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));

  let lang = $state('');
  let rows = $state.raw<LemmaForm[]>([]);
  let edits = $state<Record<string, { lemma: string; onlyPos: boolean }>>({});
  let loading = $state(false);
  let busy = $state(false);
  let changed = false;
  let seq = 0;

  const key = (r: LemmaForm) => `${r.form}\u0001${r.upos}`;

  // After the first load the dialog follows the word forms it showed: once corrected they no longer have the lemma
  // it was opened for, and must stay listed so the correction can be changed or removed.
  let shown: string[] = [];

  async function load(first = false): Promise<void> {
    if (corpusId === null) return;
    const n = ++seq;
    loading = true;
    try {
      const query = first
        ? qs({ ...scopeParams(), [unit]: item })
        : [qs(scopeParams()), ...shown.map((f) => `form=${encodeURIComponent(f)}`)].filter(Boolean).join('&');
      const got = await get<{ lang: string; forms: LemmaForm[] }>(`/api/corpora/${corpusId}/lemma-forms?${query}`);
      if (n !== seq) return;
      lang = got.lang;
      rows = got.forms;
      if (first) shown = [...new Set(got.forms.map((r) => r.form))];
      edits = Object.fromEntries(got.forms.map((r) => [key(r), { lemma: r.lemma, onlyPos: !!r.rule?.upos }]));
    } catch (err) {
      if (n === seq) messages.say(errMsg(err), 'err');
    } finally {
      if (n === seq) loading = false;
    }
  }

  $effect(() => {
    if (open) load(true);
  });

  // However the dialog closes (button, ×, Escape): refresh the results once if anything changed.
  function closed(): void {
    if (!changed) return;
    changed = false;
    onchanged?.();
  }

  const changedText = (n: number) => (n === 1 ? t('lemma.changed1') : t('lemma.changed', { n }));
  /** Something to save: a new lemma, or a correction whose lemma or reach (one part of speech or all) changed. */
  const dirty = (r: LemmaForm) => {
    const e = edits[key(r)];
    const lemma = e?.lemma.trim().toLowerCase();
    if (!lemma) return false;
    if (!r.rule) return lemma !== r.lemma;
    return lemma !== r.rule.lemma || (r.rule.upos !== '') !== e.onlyPos;
  };

  async function run(fn: () => Promise<number>, done: string): Promise<void> {
    if (busy) return;
    busy = true;
    try {
      const n = await fn();
      changed = true;
      messages.say(`${done} ${changedText(n)}`, 'ok');
      await load();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
    }
  }

  const save = (r: LemmaForm) => {
    const e = edits[key(r)];
    return run(
      () => saveFix(lang, { form: r.form, upos: e.onlyPos ? r.upos : '', lemma: e.lemma.trim() }),
      t('lemma.saved'),
    );
  };
  const undo = (r: LemmaForm) => run(() => removeFix(lang, r.rule!), t('lemma.removed'));
</script>

<Dialog bind:open title={t('lemma.dialogTitle', { item })} onclose={closed}>
  <p class="muted small intro">{t('lemma.dialogIntro')}</p>
  {#if loading && !rows.length}
    <p class="muted small">{t('table.loading')}</p>
  {:else if !rows.length}
    <p class="muted small">{t('common.noResults')}</p>
  {:else}
    <ul class="forms">
      {#each rows as r (key(r))}
        {@const e = edits[key(r)]}
        <li>
          <div class="head">
            <span class="form">{r.form}</span>
            <Badge kind="neutral" label={r.upos} />
            <span class="muted small">{t('lemma.freq', { n: r.freq })}</span>
            {#if r.rule}<Badge kind="approved" label={t('lemma.corrected')} />{/if}
          </div>
          {#if e}
            <div class="edit">
              <label class="lbl">
                <span class="muted small">{t('lemma.lemma')}</span>
                <input
                  bind:value={e.lemma}
                  maxlength="80"
                  autocomplete="off"
                  aria-label={t('lemma.lemmaOf', { form: r.form, pos: r.upos })}
                />
              </label>
              <Toggle bind:checked={e.onlyPos} label={t('lemma.onlyPos', { pos: r.upos })} />
              <Button
                variant="primary"
                disabled={busy || !dirty(r)}
                ariaLabel={t('lemma.saveFor', { form: r.form })}
                onclick={() => save(r)}
              >
                {t('common.save')}
              </Button>
              {#if r.rule}
                <IconButton
                  icon="remove"
                  disabled={busy}
                  label={t('lemma.removeFor', { form: r.form })}
                  title={t('lemma.removeFor', { form: r.form })}
                  onclick={() => undo(r)}
                />
              {/if}
            </div>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
  {#snippet footer()}
    <Button onclick={() => (open = false)}>{t('common.close')}</Button>
  {/snippet}
</Dialog>

<style>
  .intro {
    margin: 0 0 var(--s-2);
  }
  .muted {
    color: var(--muted);
  }
  .small {
    font-size: var(--fs-small);
  }
  .forms {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .forms li {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    padding: var(--s-2) 0;
    border-bottom: 1px solid var(--line);
  }
  .head,
  .edit {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
  }
  .edit {
    align-items: flex-end;
  }
  .form {
    font-weight: 600;
  }
  .lbl {
    display: inline-flex;
    flex-direction: column;
    gap: 2px;
  }
  .lbl input {
    width: 10rem;
  }
</style>
