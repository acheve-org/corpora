<script lang="ts">
  import { onMount } from 'svelte';
  import { t } from '../i18n';
  import { go, hrefFor, lastSide, replace, route, sideOfRoute, sideParams, stepHref, type ScreenId } from '../router.svelte';
  import { ALIGNED_ONLY, SIDED_SCREENS, STEPS, stepOf, stepTabs, type StepId } from '../nav';
  import { corpusStore } from '../corpus.svelte';
  import { loadSession } from '../session.svelte';
  import { ensureLanguageName, loadLanguageNames } from '../context.svelte';
  import { fmt } from '../i18n';
  import { messages } from '../messages.svelte';
  import { progressStore, stepDone, watchProgress } from '../progress.svelte';
  import { reloadProjects } from '../projects.svelte';
  import { viewport } from '../viewport.svelte';
  import { dismiss } from './dismiss';
  import Logo from './Logo.svelte';
  import NavIcon from './NavIcon.svelte';
  import RailMenu from './RailMenu.svelte';
  import StepTree from './StepTree.svelte';

  const active = $derived(stepOf(route.screen, sideOfRoute(route.params)));

  /** The step's last screen, unless the corpus has since hidden it: then its first visible tab, on the same side. */
  function railHref(step: StepId): string {
    const href = stepHref(step);
    const last = href.slice(2).split('?')[0] as ScreenId;
    const side = step === 'texts' ? 'source' : lastSide();
    const tabs = stepTabs(step, side, corpusStore.aligned);
    if (tabs.includes(last)) return href;
    return hrefFor(tabs[0], SIDED_SCREENS.includes(tabs[0]) ? { side } : {});
  }

  onMount(() => {
    void loadSession();
    const say = (err: unknown) => messages.say(err instanceof Error ? err.message : String(err), 'err');
    reloadProjects().catch(say);
    loadLanguageNames().catch(say);
    return watchProgress();
  });

  // Step 3's progress mark: while the termbase has unsettled entries.
  const showProgress = $derived(progressStore.loaded && progressStore.total > 0 && !stepDone('termbase'));
  const progressText = $derived(
    t('tr.progress', { settled: fmt(progressStore.settled), total: fmt(progressStore.total) }),
  );

  // Below 900px the rail is collapsed, and step 3 opens the full one over the page.
  let rail = $state<HTMLElement | null>(null);
  let over = $state(false);
  const collapsed = $derived(viewport.stacked && !over);

  $effect(() => {
    if (!viewport.stacked) over = false;
  });

  // Leaving step 3 by the address (Back, Forward) closes it. Only `active` is tracked: step 3 chosen from another step
  // opens the rail before the address changes.
  $effect(() => {
    if (active !== 'termbase') over = false;
  });

  // Open over the page, it closes on Escape, on a press or focus outside it, and on choosing any link but step 3 or an
  // *Analysis* that opens its tools.
  $effect(() => {
    if (!over || !rail) return;
    const node = rail;
    const step3 = node.querySelector<HTMLElement>('a[data-step="termbase"]');
    const close = () => (over = false);
    const outside = dismiss(node, { close, trigger: step3 });
    const choose = (e: Event) => {
      const link = (e.target as Element).closest('a');
      if (!link || link === step3 || link.dataset.opens !== undefined) return;
      // Later: a link taken out of the page during its own click is not followed.
      setTimeout(() => {
        const inTree = document.activeElement === link && !link.dataset.step;
        close();
        if (inTree) document.getElementById('main')?.focus(); // the tree's link goes away with the focus on it
      });
    };
    node.addEventListener('click', choose);
    return () => {
      node.removeEventListener('click', choose);
      outside.destroy();
    };
  });

  // A corpus in a language added after the names were loaded.
  $effect(() => {
    void ensureLanguageName();
  });

  // Leave a screen that is hidden, but only once the corpus load has settled
  // (a deep link to #/equivalents must survive the first load).
  $effect(() => {
    if (!corpusStore.loaded) return;
    if (ALIGNED_ONLY.includes(route.screen) && !corpusStore.aligned) go('concordance', sideParams());
  });

  // *Target terms* has no Source side: an old Source candidates address lands on the termbase's entries.
  $effect(() => {
    if (!corpusStore.loaded) return;
    if (route.screen === 'candidates' && sideOfRoute(route.params) === 'source') replace('termbase');
  });
</script>

<aside class="rail" class:collapsed class:over bind:this={rail}>
  <div class="brand" title={t('app.name')}>
    <Logo size={36} />
    <span class="sr">{t('app.name')}</span>
  </div>
  <nav aria-label={t('nav.label')}>
    {#each STEPS as s (s.id)}
      {@const done = stepDone(s.id)}
      <a
        href={railHref(s.id)}
        class:bottom={s.bottom}
        class:active={active === s.id}
        title={t(s.label)}
        data-step={s.id}
        aria-current={active !== s.id ? undefined : s.id === 'termbase' ? 'true' : 'page'}
        onclick={s.id === 'termbase' ? () => (over = viewport.stacked) : undefined}
      >
        <!-- The name first (then "done", then the progress): shown as number, icon, name. -->
        {#if collapsed && s.id === 'termbase'}
          <span class="sr-only">{t(s.label)}</span>
          <span class="label" aria-hidden="true">{t('nav.step.termbase.short')}</span>
        {:else}
          <span class="label">{t(s.label)}</span>
        {/if}
        {#if done}<span class="sr-only">{t('setup.step.done')}</span>{/if}
        <span class="icon">
          {#if s.n}
            <span class="n" class:done aria-hidden="true" data-step-n={s.n}>
              {#if done}
                <svg data-step-done viewBox="0 0 16 16" width="8" height="8" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M3 8.5 6.5 12 13 4.5" />
                </svg>
              {:else}
                {s.n}
              {/if}
            </span>
          {/if}
          {#if s.id === 'termbase' && showProgress}
            <span
              class="progress"
              role="progressbar"
              aria-valuemin={0}
              aria-valuenow={progressStore.settled}
              aria-valuemax={progressStore.total}
              aria-label={progressText}
              aria-valuetext={progressText}
              ><span style:width="{(progressStore.settled / progressStore.total) * 100}%"></span></span
            >
          {/if}
          <NavIcon name={s.id} />
        </span>
      </a>
      <!-- Step 3 opens as a tree: where you are is one of its links. -->
      {#if s.id === 'termbase' && active === 'termbase' && !collapsed}<StepTree />{/if}
    {/each}
  </nav>
  <RailMenu {collapsed} {over} />
</aside>

<style>
  .rail {
    display: flex;
    flex-direction: column;
    width: 224px;
    min-height: 0;
    background: var(--rail-bg);
    color: var(--rail-fg);
    overflow: visible; /* the menu's popover opens beside the rail */
  }
  .rail.collapsed {
    width: 56px;
  }
  /* Over the page: wider than its grid column, above the side panels (30). */
  .rail.over {
    position: relative;
    z-index: 40;
    box-shadow: var(--shadow-pop);
  }
  /* The heart-hands mark in the rail's own colours carries the identity. */
  .brand {
    display: flex;
    justify-content: center;
    padding: var(--s-4) 0 var(--s-2);
    --logo-left: var(--rail-accent);
    --logo-right: var(--rail-accent-2);
  }
  /* A short window scrolls the steps and the tree; the brand and the menu stay. */
  nav {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    scrollbar-color: var(--rail-hover) transparent;
    padding: var(--s-2) 0;
  }
  nav > :global(*) {
    flex-shrink: 0;
  }
  /* The steps only: the tree's links are styled by StepTree. */
  nav > a {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    padding: var(--s-2) var(--s-3);
    color: var(--rail-muted);
    text-decoration: none;
    border-left: 3px solid transparent;
  }
  nav > a.bottom {
    margin-top: auto;
  }
  nav > a:hover {
    color: var(--rail-fg);
    background: var(--rail-hover);
  }
  nav > a.active {
    color: var(--rail-fg);
    background: var(--rail-hover);
    border-left-color: var(--rail-accent);
  }
  nav > a:focus-visible {
    outline-color: var(--rail-accent);
    outline-offset: -2px;
  }
  .icon {
    order: -1;
    position: relative;
    display: flex;
    align-items: center;
    gap: var(--s-2);
  }
  /* A step without a number keeps its icon in line with the others. */
  .bottom .icon {
    padding-left: calc(18px + var(--s-2));
  }
  .n {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    border: 1px solid currentColor;
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: var(--fs-small);
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
  a.active .n {
    border-color: var(--rail-accent);
  }
  .n.done {
    border-color: var(--rail-accent);
    color: var(--rail-accent);
  }
  /* Step 3's progress: a thin bar under the number. */
  .progress {
    position: absolute;
    top: calc(100% - 1px);
    left: 3px;
    width: 12px;
    height: 2px;
    border-radius: 1px;
    background: color-mix(in srgb, var(--rail-muted) 45%, transparent);
    overflow: hidden;
  }
  .progress > span {
    display: block;
    height: 100%;
    background: var(--rail-accent);
  }
  .sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .label {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* Collapsed: the icon over a short label, the step number in a small circle at the icon's top left. */
  .collapsed nav > a {
    flex-direction: column;
    gap: 2px;
    padding: var(--s-2) 0;
  }
  .collapsed .bottom .icon {
    padding-left: 0;
  }
  .collapsed .n {
    position: absolute;
    top: -4px;
    left: -11px;
    width: 12px;
    height: 12px;
    font-size: 8px; /* literal: fits the 12px circle */
  }
  .collapsed .progress {
    top: 10px;
    left: -11px;
  }
  .collapsed .label {
    font-size: 10px; /* literal: label must fit the fixed 56px rail */
    line-height: 1.2;
    max-width: 100%;
    padding: 0 2px;
    box-sizing: border-box;
  }
  /* A laptop's window: tighter lines, so that the rail does not need a scrollbar of its own. */
  @media (max-height: 820px) {
    .brand {
      padding: var(--s-2) 0 0;
    }
    nav {
      padding: var(--s-1) 0;
    }
    nav > a {
      padding-top: var(--s-1);
      padding-bottom: var(--s-1);
    }
  }
</style>
