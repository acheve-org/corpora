<script lang="ts" generics="R extends { id: number; title: string; created: string }">
  import type { Snippet } from 'svelte';
  import { qs } from '../api';
  import { t } from '../i18n';
  import Button from './Button.svelte';
  import Dialog from './Dialog.svelte';

  /** The saved reports of a screen (Job, Validate): open, Excel download and delete (after a confirmation). */
  interface Props {
    reports: R[];
    /** The id of the report on screen, outlined in the list. */
    openId: number | null;
    /** The line under the title. */
    meta: Snippet<[R]>;
    onopen: (r: R) => void;
    /** Called once the deletion is confirmed. */
    ondelete: (r: R) => void;
    /** The confirmation text for a report title. */
    confirmBody: (title: string) => string;
  }
  let { reports, openId, meta, onopen, ondelete, confirmBody }: Props = $props();

  let target = $state.raw<R | null>(null);
  let open = $state(false);

  function ask(r: R): void {
    target = r;
    open = true;
  }
  function confirm(): void {
    open = false;
    if (target) ondelete(target);
  }
</script>

{#if reports.length}
  <section aria-labelledby="saved-h">
    <h3 id="saved-h">{t('report.savedTitle')}</h3>
    <ul class="saved">
      {#each reports as r (r.id)}
        <li class:open={openId === r.id}>
          <span class="grow">
            <b>{r.title}</b>
            <span class="muted">{@render meta(r)}</span>
          </span>
          <Button onclick={() => onopen(r)} ariaLabel={t('report.openOf', { title: r.title })}>
            {t('report.open')}
          </Button>
          <a class="csv" href={`/api/reports/${r.id}/result?${qs({ format: 'xlsx' })}`} download>{t('report.excel')}</a>
          <Button
            icon="remove"
            variant="danger"
            onclick={() => ask(r)}
            ariaLabel={t('report.deleteOf', { title: r.title })}
          >
            {t('common.delete')}
          </Button>
        </li>
      {/each}
    </ul>
  </section>
{/if}

<Dialog bind:open title={t('report.confirmTitle')}>
  <p>{confirmBody(target?.title ?? '')}</p>
  <div class="actions">
    <Button onclick={() => (open = false)}>{t('common.cancel')}</Button>
    <Button variant="danger" onclick={confirm}>{t('common.delete')}</Button>
  </div>
</Dialog>

<style>
  h3 {
    margin: var(--s-2) 0 0;
    font-size: var(--fs-base);
  }
  .saved {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
  }
  .saved li {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    padding: var(--s-1) var(--s-2);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    background: var(--panel);
  }
  .saved li.open {
    border-color: var(--accent);
  }
  .grow {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .muted {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .csv {
    margin-left: var(--s-1);
    font-size: var(--fs-small);
  }
  .actions {
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
</style>
