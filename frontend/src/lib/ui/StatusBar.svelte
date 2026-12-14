<script lang="ts">
  import Icon from './Icon.svelte';
  import { activity } from '../activity.svelte';
  import { jobs, jobWhat, jobWhere } from '../jobs.svelte';
  import { messages } from '../messages.svelte';
  import { t } from '../i18n';

  const kind = $derived(messages.current?.kind ?? '');
  const text = $derived(messages.current?.text ?? (activity.busy ? t('activity.working') : ''));

  // One job is named in the bar; with several, the count opens the list of what runs where.
  const one = $derived(jobs.list.length === 1 ? jobs.list[0] : null);
  let open = $state(false);
  let jobsEl: HTMLDivElement | undefined = $state();
  $effect(() => {
    if (jobs.running < 2) open = false;
  });
  $effect(() => {
    if (!open) return;
    const away = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !jobsEl?.contains(e.target as Node)) open = false;
    };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', away);
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', away);
    };
  });
  const pct = (p: number) => Math.round((p || 0) * 100);

  function dismiss() {
    messages.clear();
    document.getElementById('main')?.focus();
  }
</script>

<footer class="bar">
  <div
    class="status {kind}"
    class:oneline={kind !== 'err'}
    role="status"
    aria-label={t('status.label')}
    title={text || undefined}
  >
    {#if activity.busy}<span class="spin" aria-hidden="true"></span>{/if}
    {text}
    {#if messages.current?.action}
      <a class="action" href={messages.current.action.href}>{messages.current.action.label}</a>
    {/if}
  </div>
  {#if messages.current?.kind === 'err'}
    <button type="button" class="dismiss" aria-label={t('status.dismiss')} onclick={dismiss}>
      <Icon name="close" />
    </button>
  {/if}
  {#if jobs.running}
    <div class="jobs" bind:this={jobsEl} data-testid="jobs">
      <progress max="100" value={pct(jobs.progress)} aria-label={t('jobs.label')}></progress>
      {#if one}
        {@const where = jobWhere(one)}
        <span class="one" title="{jobWhat(one)}{where ? ` · ${where}` : ''}">
          {jobWhat(one)}{#if where}<span class="where">{` · ${where}`}</span>{/if}
        </span>
      {:else}
        <button
          type="button"
          class="count"
          aria-expanded={open}
          aria-controls="running-jobs"
          title={t('jobs.show')}
          onclick={() => (open = !open)}
        >
          {t('jobs.running', { n: jobs.running })}
          {open ? '▾' : '▴'}
        </button>
        {#if open}
          <ul class="list" id="running-jobs" aria-label={t('jobs.label')}>
            {#each jobs.list as j (j.id)}
              {@const where = jobWhere(j)}
              <li>
                <span class="what" title={jobWhat(j)}>{jobWhat(j)}</span>
                <span class="where">
                  {where}{where ? ' · ' : ''}{j.status === 'queued' ? t('jobs.queued') : `${pct(j.progress)}%`}
                </span>
              </li>
            {/each}
          </ul>
        {/if}
      {/if}
    </div>
  {/if}
</footer>

<style>
  .bar {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: 28px;
    box-sizing: border-box;
    flex-shrink: 0;
    padding: 0 var(--s-3);
    font-size: var(--fs-small);
    background: var(--surface);
    border-top: 1px solid var(--line);
  }
  .spin {
    display: inline-block;
    width: 10px;
    height: 10px;
    margin-right: var(--s-1);
    vertical-align: -1px;
    border: 1.5px solid var(--line);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spin {
      animation: none;
    }
  }
  .status {
    flex: 1;
    min-width: 0;
    color: var(--muted);
  }
  .oneline {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .err {
    padding: var(--s-1) 0;
    white-space: normal;
    overflow-wrap: anywhere;
    color: var(--danger);
  }
  .ok {
    color: var(--status-approved);
  }
  .action {
    margin-left: var(--s-2);
    color: var(--accent);
    font-weight: 600;
  }
  .dismiss {
    flex: none;
    width: 20px;
    height: 20px;
    padding: 0;
    border: 0;
    border-radius: var(--radius);
    background: none;
    color: var(--muted);
    line-height: 1;
    cursor: pointer;
  }
  .dismiss:hover {
    color: var(--fg);
  }
  .jobs {
    position: relative;
    display: flex;
    align-items: center;
    gap: var(--s-2);
    min-width: 0;
    max-width: 50%;
    color: var(--accent);
    white-space: nowrap;
  }
  .one {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .where {
    color: var(--muted);
  }
  .count {
    height: auto;
    padding: 0 var(--s-1);
    border: 0;
    background: none;
    color: var(--accent);
    font: inherit;
  }
  .count:hover {
    text-decoration: underline;
  }
  .list {
    position: absolute;
    right: 0;
    bottom: calc(100% + var(--s-2));
    z-index: 20;
    width: min(28rem, 80vw);
    max-height: 50vh;
    overflow: auto;
    margin: 0;
    padding: var(--s-1) 0;
    list-style: none;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-pop);
    color: var(--fg);
  }
  .list li {
    display: flex;
    flex-direction: column;
    padding: var(--s-1) var(--s-3);
  }
  .list li + li {
    border-top: 1px solid var(--line);
  }
  .what {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  progress {
    flex: none;
    width: 6rem;
    height: 8px;
    accent-color: var(--accent);
  }
</style>
