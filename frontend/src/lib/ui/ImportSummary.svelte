<script lang="ts">
  import Icon from './Icon.svelte';
  import { tick, type Snippet } from 'svelte';
  import { t } from '../i18n';
  import { isActive } from '../jobs.svelte';
  import type { Job } from '../types';
  import { dismiss } from './dismiss';

  /** A finished batch with no failures dismisses itself after this long. */
  const AUTO_DISMISS_MS = 15_000;

  let {
    jobs,
    row,
    ondismiss,
  }: {
    /** The jobs to summarise, oldest first (those after the last dismissal). */
    jobs: Job[];
    /** One job in the popover (label, progress, near-duplicate decision). */
    row: Snippet<[Job]>;
    /** The user (or the timer) closed the summary of these jobs. */
    ondismiss: () => void;
  } = $props();

  let open = $state(false);
  let trigger = $state<HTMLButtonElement | null>(null);

  const isHeld = (j: Job) => j.code === 'near_duplicate';
  const held = $derived(jobs.filter(isHeld));
  const active = $derived(jobs.filter(isActive));
  const failed = $derived(
    jobs.filter((j) => j.status === 'error' && !isHeld(j) && j.code !== 'skipped' && j.code !== 'resolved'),
  );
  const skipped = $derived(jobs.filter((j) => j.code === 'skipped'));
  const done = $derived(jobs.filter((j) => j.status === 'done'));
  const phase = $derived<'decide' | 'active' | 'done'>(held.length ? 'decide' : active.length ? 'active' : 'done');

  const label = $derived.by(() => {
    if (phase === 'decide') return held.length === 1 ? t('jobs.sum.decide1') : t('jobs.sum.decide', { n: held.length });
    if (phase === 'active') {
      const vars = { done: jobs.length - active.length, total: jobs.length };
      return jobs.every((j) => j.kind === 'reannotate')
        ? t('jobs.sum.reannotating', vars)
        : t('jobs.sum.importing', vars);
    }
    const parts = [t('jobs.sum.done', { n: done.length })];
    if (failed.length) parts.push(t('jobs.sum.failed', { n: failed.length }));
    if (skipped.length) parts.push(t('jobs.sum.skipped', { n: skipped.length }));
    return parts.join(', ');
  });

  // A newly held import opens the popover once, so its decision is not missed; the user can close it again.
  let heldSeen = 0;
  $effect(() => {
    const top = Math.max(0, ...held.map((j) => j.id));
    if (top > heldSeen) {
      heldSeen = top;
      open = true;
    }
  });

  // A clean finished batch goes away by itself; failures stay until dismissed.
  $effect(() => {
    if (phase !== 'done' || failed.length || !jobs.length) return;
    const timer = setTimeout(close, AUTO_DISMISS_MS);
    return () => clearTimeout(timer);
  });

  function close(): void {
    open = false;
    ondismiss();
  }

  async function closePopover(): Promise<void> {
    open = false;
    await tick();
    trigger?.focus();
  }
</script>

{#if jobs.length}
  <span class="is">
    <span class="chip" class:warn={phase === 'decide'} class:err={phase === 'done' && failed.length > 0}>
      <button
        type="button"
        class="sum"
        aria-expanded={open}
        aria-haspopup="dialog"
        title={t('jobs.sum.details')}
        bind:this={trigger}
        onclick={() => (open = !open)}
      >
        {#if phase === 'active'}<span class="spin" aria-hidden="true"></span>{:else if phase === 'decide'}<span
            aria-hidden="true"
          >
            ⚠
          </span>{:else}<span class:ok={!failed.length} aria-hidden="true">{failed.length ? '!' : '✓'}</span>{/if}
        <span aria-live="polite">{label}</span>
      </button>
      {#if phase === 'done'}
        <button
          type="button"
          class="x"
          aria-label={t('jobs.sum.dismiss')}
          title={t('jobs.sum.dismiss')}
          onclick={close}
        >
          <Icon name="close" />
        </button>
      {/if}
    </span>
    {#if open}
      <div
        class="pop"
        role="dialog"
        aria-label={t('jobs.label')}
        use:dismiss={{ close: () => (open = false), trigger }}
      >
        <div class="head">
          <strong>{t('jobs.label')}</strong>
          <button type="button" class="x" aria-label={t('dup.close')} onclick={closePopover}>
            <Icon name="close" />
          </button>
        </div>
        <ul class="jobs">
          {#each [...jobs].reverse() as j (j.id)}{@render row(j)}{/each}
        </ul>
      </div>
    {/if}
  </span>
{/if}

<style>
  /* The popover hangs from the nearest positioned ancestor (the Sources toolbar), not from the chip, so it never
     runs off the right edge wherever the chip wraps to. */
  .is {
    flex: none;
    max-width: 100%;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    max-width: 100%;
    border: 1px solid var(--line);
    border-radius: 999px;
    background: var(--panel);
    font-size: var(--fs-small);
  }
  .chip.warn {
    border-color: var(--status-candidate);
    color: var(--status-candidate);
  }
  .chip.err {
    border-color: var(--danger);
  }
  .sum,
  .x {
    height: auto;
    min-height: 1.75rem;
    padding: 0 var(--s-2);
    color: inherit;
    background: none;
    border: 0;
    border-radius: 999px;
    font: inherit;
    cursor: pointer;
  }
  .sum {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    font-weight: 600;
    white-space: nowrap;
  }
  .sum:hover,
  .x:hover {
    background: var(--surface);
  }
  .x {
    padding: 0 var(--s-2) 0 var(--s-1);
    color: var(--muted);
  }
  .ok {
    color: var(--status-approved);
  }
  .err .sum > span:first-child {
    color: var(--danger);
  }
  .spin {
    width: 0.8em;
    height: 0.8em;
    border: 2px solid var(--line);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
  }
  @media (prefers-reduced-motion: reduce) {
    .spin {
      animation: none;
    }
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .pop {
    position: absolute;
    left: var(--s-2);
    top: calc(100% + var(--s-1));
    z-index: 10;
    box-sizing: border-box;
    width: min(32rem, calc(100% - var(--s-2) * 2));
    max-height: min(24rem, 60vh);
    overflow: auto;
    padding: var(--s-2) var(--s-3);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-pop);
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-2);
    margin-bottom: var(--s-1);
  }
  .jobs {
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--fs-small);
  }
</style>
