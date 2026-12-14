<script lang="ts">
  import IconButton from './IconButton.svelte';
  import { t } from '../i18n';
  import { listFixes, removeFix, saveFix, UPOS } from '../lemmaFix';
  import { messages } from '../messages.svelte';
  import type { LemmaFix } from '../types';
  import Button from './Button.svelte';
  import Field from './Field.svelte';

  /** The lemma corrections of one language: the list, and a line to add one. */
  let { lang, name }: { lang: string; name: string } = $props();

  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));

  let fixes = $state.raw<LemmaFix[]>([]);
  let form = $state('');
  let upos = $state('');
  let lemma = $state('');
  let busy = $state(false);
  let seq = 0;

  async function load(): Promise<void> {
    const n = ++seq;
    try {
      const got = await listFixes(lang);
      if (n === seq) fixes = Array.isArray(got) ? got : [];
    } catch (err) {
      if (n === seq) messages.say(errMsg(err), 'err');
    }
  }

  $effect(() => {
    void lang;
    form = '';
    upos = '';
    lemma = '';
    load();
  });

  const changedText = (n: number) => (n === 1 ? t('lemma.changed1') : t('lemma.changed', { n }));
  const posText = (p: string) => p || t('lemma.anyPos');

  async function add(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    if (busy || !form.trim() || !lemma.trim()) return;
    busy = true;
    try {
      const n = await saveFix(lang, { form: form.trim(), upos, lemma: lemma.trim() });
      messages.say(`${t('lemma.saved')} ${changedText(n)}`, 'ok');
      form = '';
      lemma = '';
      upos = '';
      await load();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
    }
  }

  async function remove(fix: LemmaFix): Promise<void> {
    if (busy) return;
    busy = true;
    try {
      const n = await removeFix(lang, fix);
      messages.say(`${t('lemma.removed')} ${changedText(n)}`, 'ok');
      await load();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
    }
  }
</script>

<p class="muted small intro">{t('lemma.intro')}</p>
{#if fixes.length}
  <table class="fixes">
    <thead>
      <tr>
        <th scope="col" title={t('colhelp.lfForm')}>{t('lemma.form')}</th>
        <th scope="col" title={t('colhelp.lfPos')}>{t('lemma.pos')}</th>
        <th scope="col" title={t('colhelp.lfLemma')}>{t('lemma.lemma')}</th>
        <th scope="col" class="num" title={t('colhelp.lfWords')}>{t('lemma.words')}</th>
        <th scope="col" title={t('colhelp.lfActions')}><span class="sr-only">{t('lemma.actions')}</span></th>
      </tr>
    </thead>
    <tbody>
      {#each fixes as f (`${f.form}\u0001${f.upos}`)}
        <tr>
          <td>{f.form}</td>
          <td class="muted">{posText(f.upos)}</td>
          <td><span class="arrow" aria-hidden="true">→</span>{f.lemma}</td>
          <td class="num">{f.tokens ?? ''}</td>
          <td class="act">
            <IconButton
              icon="remove"
              disabled={busy}
              label={t('lemma.removeFor', { form: f.form })}
              title={t('lemma.removeFor', { form: f.form })}
              onclick={() => remove(f)}
            />
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
{:else}
  <p class="muted small">{t('lemma.none', { name })}</p>
{/if}
<form class="addrow" onsubmit={add}>
  <Field label={t('lemma.form')}>
    <input bind:value={form} maxlength="80" placeholder="petates" autocomplete="off" />
  </Field>
  <Field label={t('lemma.pos')}>
    <select bind:value={upos}>
      <option value="">{t('lemma.anyPos')}</option>
      {#each UPOS as p (p)}<option value={p}>{p}</option>{/each}
    </select>
  </Field>
  <Field label={t('lemma.lemma')}>
    <input bind:value={lemma} maxlength="80" placeholder="petate" autocomplete="off" />
  </Field>
  <Button type="submit" variant="primary" disabled={busy || !form.trim() || !lemma.trim()}>{t('lemma.add')}</Button>
</form>

<style>
  .intro {
    margin: 0;
  }
  .muted {
    color: var(--muted);
  }
  .small {
    font-size: var(--fs-small);
  }
  .fixes {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--fs-small);
  }
  .fixes th,
  .fixes td {
    padding: var(--s-1) var(--s-2);
    border-bottom: 1px solid var(--line);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .act {
    text-align: right;
  }
  .arrow {
    margin-right: var(--s-1);
    color: var(--muted);
  }
  .addrow {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--s-2);
  }
  .addrow input {
    width: 10rem;
  }
</style>
