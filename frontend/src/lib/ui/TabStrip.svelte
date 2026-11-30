<script lang="ts">
  import { tick } from 'svelte';
  import { t, locale } from '../i18n';
  import { lastSide, route, sideOfRoute, tabHref } from '../router.svelte';
  import { corpusStore } from '../corpus.svelte';
  import { projectOf } from '../projects.svelte';
  import { SHARED_TOOLS, fitTabs, stepTabs, type StepId } from '../nav';
  import { dismiss } from './dismiss';
  import SideSwitch from './SideSwitch.svelte';

  let { step }: { step: StepId } = $props();

  // Step 3 is one row: the side switch, that side's tools, a divider, then the shared tools (never folded).
  const step3 = $derived(step === 'termbase');
  // A shared tool has no side of its own: the row keeps the tools of the side last used.
  const side = $derived(step3 && SHARED_TOOLS.includes(route.screen) ? lastSide() : sideOfRoute(route.params));
  const tabs = $derived(stepTabs(step, side, corpusStore.aligned));
  const active = $derived(tabs.indexOf(route.screen));
  const pinned = $derived(step3 ? tabs.flatMap((tab, i) => (SHARED_TOOLS.includes(tab) ? [i] : [])) : []);
  const hasSwitch = $derived(step3 && projectOf(corpusStore.current) !== null);

  let strip: HTMLElement | undefined = $state(); // the tab row: no padding, so clientWidth is the usable width
  let measure: HTMLElement | undefined = $state();
  let moreProbe: HTMLElement | undefined = $state();
  let dividerProbe: HTMLElement | undefined = $state();
  let switchBox: HTMLElement | undefined = $state();
  let moreBtn: HTMLButtonElement | null = $state(null);
  let widths = $state<number[]>([]);
  let moreWidth = $state(0);
  let dividerWidth = $state(0);
  let switchWidth = $state(0);
  let available = $state(0);
  let open = $state(false);

  // How the room is shared out on step 3. Worked example, a 310px row at 360px with the switch at 180, the divider at
  // 17, More at 58, Termbase 91 + Translations 107 (pinned) and Concordance (active) at 114:
  // - inline, the tabs would get 310 - 17 - 180 = 113, less than pinned + More + active = 370, so the switch stacks;
  // - stacked, they get 310 - 17 = 293: fitTabs keeps the pinned tabs and the active one, folds the rest under More,
  //   and the line (370 > 293) shrinks its tabs with an ellipsis rather than scroll sideways.
  // At 1280px (row 1200) the inline room is 1003: no stacking, and the tools fill it before More.
  const sum = (ix: number[]) => ix.reduce((total, i) => total + (widths[i] ?? 0), 0);
  // The switch and the divider are not tabs: their room comes off the row's width before the tabs are fitted.
  const inlineRoom = $derived(available - (pinned.length ? dividerWidth : 0) - (hasSwitch ? switchWidth : 0));
  // When the switch leaves no room for the shared tools, More and the active tab, it takes a row of its own.
  const stacked = $derived(
    hasSwitch &&
      widths.length === tabs.length &&
      sum(tabs.map((_, i) => i)) > inlineRoom &&
      sum(pinned) + moreWidth + (active >= 0 && !pinned.includes(active) ? widths[active] : 0) > inlineRoom,
  );
  const room = $derived(stacked ? available - (pinned.length ? dividerWidth : 0) : inlineRoom);

  const shown = $derived(
    widths.length === tabs.length ? fitTabs(widths, room, active, moreWidth, pinned) : tabs.map((_, i) => i),
  );
  const folded = $derived(tabs.map((_, i) => i).filter((i) => !shown.includes(i)));
  const shownTools = $derived(shown.filter((i) => !pinned.includes(i)));
  const shownShared = $derived(shown.filter((i) => pinned.includes(i)));

  /** A tab's name: in step 3 the documents screen is the Target side's *Documents* (step 2 keeps *Sources*). */
  const label = (screen: string): string => t(step3 && screen === 'sources' ? 'nav.documents' : 'nav.' + screen);

  /** An element's width with its side margins (the switch and the divider). */
  function outer(el: HTMLElement | undefined): number {
    if (!el) return 0;
    const cs = getComputedStyle(el);
    return el.getBoundingClientRect().width + (parseFloat(cs.marginLeft) || 0) + (parseFloat(cs.marginRight) || 0);
  }

  function remeasure() {
    if (!measure) return;
    widths = Array.from(measure.querySelectorAll<HTMLElement>('[data-tab]')).map((el) => el.offsetWidth);
    moreWidth = moreProbe?.offsetWidth ?? 0;
    dividerWidth = outer(dividerProbe);
    switchWidth = outer(switchBox);
    available = strip?.clientWidth ?? 0;
  }

  // Watch the row whenever it is there: it comes and goes with the step (a single-screen step has none).
  $effect(() => {
    const row = strip;
    if (!row || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => {
      available = row.clientWidth;
    });
    ro.observe(row);
    return () => ro.disconnect();
  });

  // Tab names change with the language, the tab list with the corpus and the side (both sides have as many tools, so
  // it is the tabs themselves that count, not their number), and the switch comes and goes with the project: measure
  // again once the DOM has caught up.
  $effect(() => {
    void locale.code;
    void tabs.join(',');
    void hasSwitch;
    if (!measure) return;
    tick().then(remeasure);
  });

  $effect(() => {
    if (folded.length === 0) open = false;
  });

  // The More popover unmounts when a tab is chosen from it: put focus on the newly active tab instead.
  let refocus = false;
  $effect(() => {
    void route.screen;
    if (!refocus) return;
    refocus = false;
    tick().then(() => strip?.querySelector<HTMLElement>('a.tab[aria-current="page"]')?.focus());
  });
</script>

{#snippet tab(i: number)}
  <a
    class="tab"
    class:active={route.screen === tabs[i]}
    href={tabHref(tabs[i], side)}
    title={label(tabs[i])}
    aria-current={route.screen === tabs[i] ? 'page' : undefined}>{label(tabs[i])}</a
  >
{/snippet}

{#if tabs.length >= 2}
  <div class="wrap">
    <div class="measure" aria-hidden="true" bind:this={measure}>
      {#each tabs as tab (tab)}
        <span class="tab" data-tab>{label(tab)}</span>
      {/each}
      <span class="tab more" bind:this={moreProbe}>{t('nav.more')}</span>
      <span class="divider" bind:this={dividerProbe}></span>
    </div>
    <div class="strip" class:stacked role="group" aria-label={t('nav.tabs')} bind:this={strip}>
      {#if hasSwitch}<div class="side" bind:this={switchBox}><SideSwitch /></div>{/if}
      <!-- One line of tabs: part of the row, or a line of its own under a stacked switch (where they shrink, not wrap). -->
      <div class="tabs">
        {#each shownTools as i (tabs[i])}{@render tab(i)}{/each}
        {#if folded.length}
          <div class="morewrap">
            <button
              type="button"
              class="tab more"
              aria-expanded={open}
              bind:this={moreBtn}
              onclick={() => (open = !open)}>{t('nav.more')}</button
            >
            {#if open}
              <div class="pop" use:dismiss={{ close: () => (open = false), trigger: moreBtn }}>
                {#each folded as i (tabs[i])}
                  <a
                    href={tabHref(tabs[i], side)}
                    aria-current={route.screen === tabs[i] ? 'page' : undefined}
                    onclick={() => {
                      open = false;
                      refocus = true;
                    }}>{label(tabs[i])}</a
                  >
                {/each}
              </div>
            {/if}
          </div>
        {/if}
        {#if shownShared.length}<span class="divider" aria-hidden="true"></span>{/if}
        {#each shownShared as i (tabs[i])}{@render tab(i)}{/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .wrap {
    position: relative;
    min-width: 0;
    border-bottom: 1px solid var(--line);
    background: var(--surface);
  }
  .strip {
    display: flex;
    align-items: flex-end;
    margin: 0 var(--s-3);
  }
  .measure {
    position: absolute;
    visibility: hidden;
    pointer-events: none;
    white-space: nowrap;
    font-weight: 600; /* the active tab is bold: measure every tab at that weight */
    height: 0;
    overflow: hidden;
  }
  .tab {
    display: inline-block;
    padding: var(--s-2) var(--s-3);
    color: var(--muted);
    text-decoration: none;
    white-space: nowrap;
    background: none;
    border: 0;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    height: auto; /* base.css gives every button a fixed control height; a tab sizes from its padding */
    font: inherit;
    cursor: pointer;
  }
  /* A lone active tab wider than the row shrinks (the strip itself must not clip the More popover). */
  .tabs > .tab {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .tab:hover {
    color: var(--fg);
  }
  .tab.active {
    color: var(--fg);
    font-weight: 600;
    border-bottom-color: var(--accent);
  }
  /* Step 3's side switch opens the row, centred on it; on a narrow row it takes a line of its own. */
  .side {
    flex: none;
    align-self: center;
    margin-right: var(--s-3);
  }
  .tabs {
    display: contents;
  }
  .strip.stacked {
    flex-direction: column;
    align-items: stretch;
  }
  .strip.stacked > .side {
    align-self: flex-start;
    margin-right: 0;
    padding-top: var(--s-2);
  }
  .strip.stacked > .tabs {
    display: flex;
    align-items: flex-end;
    min-width: 0;
  }
  /* Between the side's tools and the shared ones. */
  .divider {
    flex: none;
    align-self: stretch;
    display: inline-block;
    width: 1px;
    margin: var(--s-2) var(--s-2);
    background: var(--line);
  }
  /* Same box as a sibling tab: a flex item with no line box of its own, so the button gets no baseline gap. */
  .morewrap {
    position: relative;
    display: flex;
    align-items: flex-end;
  }
  .morewrap > .tab {
    display: block;
  }
  .pop {
    position: absolute;
    right: 0;
    top: 100%;
    z-index: 10;
    min-width: 160px;
    display: flex;
    flex-direction: column;
    padding: var(--s-1) 0;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-pop);
  }
  .pop a {
    padding: var(--s-1) var(--s-3);
    color: var(--fg);
    text-decoration: none;
    white-space: nowrap;
  }
  .pop a:hover {
    background: var(--surface);
  }
  .pop a[aria-current='page'] {
    font-weight: 600;
  }
</style>
