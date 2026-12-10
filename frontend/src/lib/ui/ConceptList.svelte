<script lang="ts">
  import type { SvelteSet } from 'svelte/reactivity';
  import { patch, post } from '../api';
  import type { Concept } from '../concepts';
  import { fmt, t } from '../i18n';
  import { messages } from '../messages.svelte';
  import { candidateError, joinConcepts, TRANSLATION_STATUSES } from '../translations.svelte';
  import type { JoinResult } from '../types';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';
  import Select from './Select.svelte';

  /** Rows rendered at first, and added by *Show more*. */
  const PAGE = 200;

  interface Props {
    project: number;
    /** The concepts the filters keep, in order. */
    concepts: Concept[];
    shared: Map<string, number[]>;
    /** Every concept of the project: names the others a translation is shared with. */
    all: Concept[];
    openId: number | null;
    /** Ticked concept ids; the bulk actions reach only those in `concepts`. */
    checked: SvelteSet<number>;
    onopen(id: number): void;
    onchanged(): void;
    onjoined(r: JoinResult): void;
  }
  let { project, concepts, shared, all, openId, checked, onopen, onchanged, onjoined }: Props = $props();

  const uid = $props.id();
  let limit = $state(PAGE);
  const rendered = $derived(concepts.slice(0, limit));
  const ticked = $derived(concepts.filter((c) => checked.has(c.id)));
  const byId = $derived(new Map(all.map((c) => [c.id, c])));

  /** The concept's translations that other concepts have too, with those concepts' first terms. */
  const sharedOf = (c: Concept) =>
    c.translations.flatMap(({ key, term }) => {
      const others = (shared.get(key) ?? []).filter((id) => id !== c.id).map((id) => byId.get(id)?.terms[0]);
      return others.length ? [{ key, term, others: others.join(', ') }] : [];
    });

  let busy = $state(false);
  let bulkStatus = $state('');
  let bulkDomain = $state('');
  let ask = $state.raw<{ status: string; ids: number[]; n: number } | null>(null);
  let askOpen = $state(false);
  let deleteOpen = $state(false);

  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));
  const statusOptions = $derived([
    { value: '', label: t('tb.bulkStatus') },
    ...TRANSLATION_STATUSES.map((s) => ({ value: s as string, label: t(`badge.${s}`) })),
  ]);
  const tickedIds = $derived(ticked.flatMap((c) => c.rows.map((r) => r.id)));

  /** The ticked concepts join the first of them in list order. */
  async function markSynonyms(): Promise<void> {
    if (busy) return;
    busy = true;
    const ids = ticked.map((c) => c.id);
    const joined = onjoined;
    try {
      const [first, ...others] = ids;
      const res = await joinConcepts(project, first, others);
      for (const id of ids) checked.delete(id);
      joined(res);
    } catch (err) {
      messages.say(candidateError(err), 'err');
    } finally {
      busy = false;
    }
  }

  function toggle(id: number, on: boolean): void {
    if (on) checked.add(id);
    else checked.delete(id);
  }

  function toggleAll(on: boolean): void {
    checked.clear();
    if (on) for (const c of concepts) checked.add(c.id);
  }

  /** Any status but candidate needs a translation: it goes to the rows that have one, asking first when they are many. */
  function chooseStatus(status: string): void {
    if (!status) return;
    const candidate = status === 'candidate';
    const blocked = candidate ? [] : ticked.filter((c) => !c.translations.length);
    if (blocked.length) {
      bulkStatus = '';
      const terms = blocked.slice(0, 3).map((c) => c.terms[0]).join(', ') + (blocked.length > 3 ? '…' : '');
      messages.say(t('tb.statusBlocked', { terms }), 'err');
      return;
    }
    const ids = ticked.flatMap((c) => c.rows.filter((r) => candidate || r.tgt_term).map((r) => r.id));
    const n = ticked.reduce((sum, c) => sum + c.translations.length, 0);
    if (n > ticked.length) {
      ask = { status, ids, n };
      askOpen = true;
    } else void update({ ids, status });
  }

  async function update(body: { ids: number[]; status?: string; domain?: string }): Promise<void> {
    if (busy) return;
    busy = true;
    try {
      const res = await patch<{ updated: number }>('/api/terms', body);
      messages.say(t('tb.bulkDone', { n: res.updated }), 'ok');
      if (body.domain !== undefined) bulkDomain = '';
      onchanged();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
      bulkStatus = '';
    }
  }

  function confirmStatus(): void {
    const wanted = ask;
    askOpen = false;
    if (wanted) void update({ ids: wanted.ids, status: wanted.status });
  }

  async function remove(): Promise<void> {
    deleteOpen = false;
    if (busy || !ticked.length) return;
    busy = true;
    try {
      const res = await post<{ deleted: number }>('/api/terms/delete', { ids: tickedIds });
      checked.clear();
      messages.say(t('tb.bulkDeleted', { n: res.deleted }), 'ok');
      onchanged();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
    }
  }

  /** A click anywhere on a row opens it (the keyboard has its term buttons); its own controls do their own thing. */
  function rowClick(e: MouseEvent, id: number): void {
    if (!(e.target as Element).closest('button, input')) onopen(id);
  }
</script>

{#if ticked.length}
  <div class="bulk" role="group" aria-label={t('tb.bulk')}>
    <b>{t('tb.selected', { n: ticked.length })}</b>
    {#if ticked.length > 1 && ticked.every((c) => c.id > 0)}
      <Button disabled={busy} onclick={() => void markSynonyms()}>{t('tb.markSynonyms')}</Button>
    {/if}
    <Select label={t('tb.bulkStatus')} bind:value={bulkStatus} options={statusOptions} disabled={busy} onchange={chooseStatus} />
    <input
      class="domain"
      bind:value={bulkDomain}
      placeholder={t('tb.bulkDomainPlaceholder')}
      aria-label={t('tb.bulkDomain')}
      maxlength="80"
    />
    <Button disabled={busy} onclick={() => void update({ ids: tickedIds, domain: bulkDomain })}>{t('tb.bulkApply')}</Button>
    <Button variant="danger" disabled={busy} onclick={() => (deleteOpen = true)}>{t('tb.bulkDelete')}</Button>
  </div>
{/if}

{#if concepts.length}
  <table>
    <thead>
      <tr>
        <th class="sel">
          <input
            type="checkbox"
            checked={ticked.length === concepts.length}
            indeterminate={ticked.length > 0 && ticked.length < concepts.length}
            aria-label={t('tb.selectAll')}
            title={t('tb.selectAll')}
            onchange={(e) => toggleAll(e.currentTarget.checked)}
          />
        </th>
        <th>{t('term.source')}</th>
        <th>{t('tb.col.translations')}</th>
        <th class="num">{t('tb.col.hits')}</th>
      </tr>
    </thead>
    <tbody>
      {#each rendered as c (c.id)}
        <tr class:on={c.id === openId} aria-labelledby="{uid}-{c.id}" onclick={(e) => rowClick(e, c.id)}>
          <td class="sel">
            <input
              type="checkbox"
              checked={checked.has(c.id)}
              aria-label={t('tb.selectRow', { term: c.terms[0] })}
              onchange={(e) => toggle(c.id, e.currentTarget.checked)}
            />
          </td>
          <td id="{uid}-{c.id}">
            {#each c.terms as term (term)}
              <button
                type="button"
                class="term"
                data-concept={c.id}
                aria-current={c.id === openId ? 'true' : undefined}
                onclick={() => onopen(c.id)}>{term}</button
              >
            {/each}
          </td>
          <td>
            {#each c.translations as x (x.key)}
              <span class="chip {x.status}">
                {#if x.status === 'approved'}<span aria-hidden="true">✓&nbsp;</span>{/if}{x.term}
                {#if x.status === 'approved' || x.status === 'forbidden'}<span class="sr-only">{t(`badge.${x.status}`)}</span>{/if}
              </span>
            {:else}
              <span class="muted">{t('tb.noTranslation')}</span>
            {/each}
            {#each sharedOf(c) as s (s.key)}
              <div class="shared"><span aria-hidden="true">⇄</span> {s.term} {t('tb.also', { terms: s.others })}</div>
            {/each}
          </td>
          <td class="num">{fmt(c.hits)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
  {#if concepts.length > limit}
    <div class="more"><Button onclick={() => (limit += PAGE)}>{t('tb.showMore')}</Button></div>
  {/if}
{:else}
  <p class="none" role="status">{t('tb.noFilterMatch')}</p>
{/if}

<Dialog bind:open={askOpen} title={t('tb.statusConfirmTitle')} onclose={() => (bulkStatus = '')}>
  <p class="confirm">{t('tb.statusConfirmBody', { n: ask?.n ?? 0, status: ask ? t(`badge.${ask.status}`) : '' })}</p>
  {#snippet footer()}
    <Button onclick={() => (askOpen = false)}>{t('common.cancel')}</Button>
    <Button variant="primary" onclick={confirmStatus}>{t('tb.bulkApply')}</Button>
  {/snippet}
</Dialog>

<Dialog bind:open={deleteOpen} title={t('tb.bulkConfirmTitle')}>
  <p class="confirm">{t('tb.bulkConfirmBody', { n: tickedIds.length })}</p>
  {#snippet footer()}
    <Button onclick={() => (deleteOpen = false)}>{t('common.cancel')}</Button>
    <Button variant="danger" onclick={remove}>{t('tb.bulkDelete')}</Button>
  {/snippet}
</Dialog>

<style>
  .bulk {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2);
    padding: var(--s-1) var(--s-3);
    font-size: var(--fs-small);
    background: var(--surface);
    border-bottom: 1px solid var(--line);
  }
  .domain {
    width: 10rem;
  }
  th,
  td {
    padding-block: var(--s-1);
    vertical-align: top;
  }
  thead th {
    vertical-align: middle;
  }
  tbody tr {
    cursor: pointer;
  }
  tr.on {
    background: var(--panel);
  }
  tr.on .sel {
    box-shadow: inset 3px 0 0 var(--accent);
  }
  .sel {
    width: 2.5rem;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .term {
    display: block;
    height: auto;
    padding: 0;
    text-align: left;
    font-weight: 650;
    background: none;
    border: 0;
    overflow-wrap: anywhere;
  }
  .chip {
    display: inline-block;
    margin: 0 var(--s-1) var(--s-1) 0;
    padding: 1px var(--s-2);
    background: var(--accent-soft);
    border-radius: 999px;
    overflow-wrap: anywhere;
  }
  .chip.approved {
    color: var(--panel);
    background: var(--status-approved);
  }
  .chip.forbidden {
    color: var(--hit-forbidden-fg);
    background: var(--hit-forbidden-bg);
    text-decoration: line-through;
  }
  .shared {
    color: var(--area-target);
    font-size: var(--fs-small);
  }
  .muted {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .more,
  .none {
    margin: 0;
    padding: var(--s-3);
    text-align: center;
  }
  .none {
    color: var(--muted);
  }
  .confirm {
    margin: 0;
  }
</style>
