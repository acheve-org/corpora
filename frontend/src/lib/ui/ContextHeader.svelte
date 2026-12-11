<script lang="ts">
  import type { Snippet } from 'svelte';
  import { corpusStore } from '../corpus.svelte';
  import { languageName, workingContext } from '../context.svelte';
  import { fmt, t } from '../i18n';
  import { stepOf, type GroupId } from '../nav';
  import { progressStore } from '../progress.svelte';
  import { route, screenHref, sideOfRoute } from '../router.svelte';
  import NavIcon from './NavIcon.svelte';

  /** `actions` stay in the band's top-right corner, whatever the rest wraps to. */
  let { group, children, actions }: { group?: GroupId; children?: Snippet; actions?: Snippet } = $props();

  const ctx = $derived(workingContext());
  const onProjects = $derived(route.screen === 'projects');
  // Step 3's progress: how many termbase entries are settled (the worklist totals).
  const showProgress = $derived(
    progressStore.loaded && progressStore.total > 0 && stepOf(route.screen, sideOfRoute(route.params)) === 'termbase',
  );
</script>

<div class="band" data-group={group}>
  <div class="content">
    <div class="working" role="group" aria-label={t('ctx.working')}>
      {#if ctx?.project}
        {@const p = ctx.project}
        <div class="text">
          <span class="label">{t('ctx.working')}</span>
          <div class="row">
            <span class="name" title={p.name}>{p.name}</span>
            <span class="pair" title="{languageName(p.src_lang)} → {languageName(p.tgt_lang)}">{p.src_lang} → {p.tgt_lang}</span>
            {#if corpusStore.aligned}<span class="badge aligned">{t('src.check.aligned')}</span>{/if}
            {#if showProgress}
              <span class="progress" data-testid="step-progress">
                <span class="ptext"
                  >{t('tr.progress', { settled: fmt(progressStore.settled), total: fmt(progressStore.total) })}</span
                >
                <span class="bar" aria-hidden="true"
                  ><span style:width="{progressStore.total ? (progressStore.settled / progressStore.total) * 100 : 0}%"
                  ></span></span
                >
              </span>
            {/if}
          </div>
        </div>
        <a
          class="change"
          href={screenHref('projects')}
          aria-label={t('ctx.change')}
          title={t('ctx.change')}
          aria-current={onProjects ? 'page' : undefined}><NavIcon name="switch" /></a
        >
      {:else}
        <span class="empty">{t('ctx.none')}</span>
        <a class="choose" href={screenHref('projects')} aria-current={onProjects ? 'page' : undefined}
          >{t('ctx.choose')}</a
        >
      {/if}
    </div>
    {#if children}<div class="extra">{@render children()}</div>{/if}
  </div>
  {#if actions}<div class="actions">{@render actions()}</div>{/if}
</div>

<style>
  .band {
    position: relative; /* anchors the scope panel */
    display: flex;
    align-items: center;
    gap: var(--s-3);
    padding: 12px var(--page-pad);
    background: var(--panel);
    border-bottom: 1px solid var(--line);
    min-width: 0;
  }
  /* Step 3: the top edge takes the colour of the side (the padding makes room, so the band keeps its height). */
  .band[data-group] {
    padding-top: 9px;
    border-top: 3px solid;
  }
  .band[data-group='source'] {
    border-top-color: var(--accent);
  }
  .band[data-group='target'] {
    border-top-color: var(--area-target);
  }
  .band[data-group='termbase'] {
    border-top-color: var(--status-candidate);
  }
  /* Not positioned: the scope panel anchors to the band. */
  .content {
    flex: 1;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
    min-width: 0;
  }
  .actions {
    flex: none;
    align-self: flex-start;
  }
  .working {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-width: 0;
    flex: 0 1 auto;
  }
  .text {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .label {
    font-size: 12px; /* literal: the label line sits just under --fs-small, per the context band spec */
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    min-width: 0;
  }
  .name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 19px; /* literal: project name, per the context band spec */
    font-weight: 650;
  }
  .pair {
    flex: none;
    color: var(--muted);
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .badge {
    flex: none;
    padding: 1px 6px;
    border-radius: var(--radius);
    background: var(--accent-soft);
    color: var(--accent);
    font-size: var(--fs-small);
    font-weight: 600;
  }
  .progress {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--s-1);
    color: var(--muted);
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .bar {
    width: 48px;
    height: 4px;
    border-radius: 2px;
    background: var(--line);
    overflow: hidden;
  }
  .bar > span {
    display: block;
    height: 100%;
    background: var(--accent);
  }
  .aligned::first-letter {
    text-transform: uppercase;
  }
  .change,
  .choose {
    flex: none;
    box-sizing: border-box;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
    color: var(--muted);
  }
  .change {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
  }
  .choose {
    padding: 4px 10px;
    text-decoration: none;
    white-space: nowrap;
  }
  .change:hover,
  .choose:hover {
    color: var(--fg);
  }
  .change[aria-current='page'],
  .choose[aria-current='page'] {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .empty {
    color: var(--muted);
  }
  .extra {
    margin-left: auto;
    min-width: 0;
  }
  /* With room for one row, level with the icons: a long project name is cut short rather than wrapping. */
  @media (min-width: 700px) {
    .content {
      flex-wrap: nowrap;
    }
    .extra {
      flex: none;
      max-width: 50%;
    }
    .actions {
      align-self: center;
    }
  }
  /* A phone: the name keeps its line (the pair and the progress go under it), and so does the filter. */
  @media (max-width: 699px) {
    .row {
      flex-wrap: wrap;
      row-gap: 0;
    }
    .extra {
      margin-left: 0;
    }
  }
</style>
