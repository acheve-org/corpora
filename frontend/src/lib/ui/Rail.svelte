<script lang="ts">
  import { onMount } from 'svelte';
  import { t } from '../i18n';
  import { go, hrefFor, lastSide, route, sideOfRoute, sideParams, stepHref, type ScreenId } from '../router.svelte';
  import { ALIGNED_ONLY, SIDED_SCREENS, STEPS, stepOf, stepTabs, type StepId } from '../nav';
  import { corpusStore } from '../corpus.svelte';
  import { loadSession } from '../session.svelte';
  import { ensureLanguageName, loadLanguageNames } from '../context.svelte';
  import { messages } from '../messages.svelte';
  import { reloadProjects } from '../projects.svelte';
  import Logo from './Logo.svelte';
  import NavIcon from './NavIcon.svelte';
  import RailMenu from './RailMenu.svelte';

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
</script>

<aside class="rail">
  <div class="brand" title={t('app.name')}>
    <Logo size={36} />
    <span class="sr">{t('app.name')}</span>
  </div>
  <nav aria-label={t('nav.label')}>
    {#each STEPS as s (s.id)}
      <a
        href={railHref(s.id)}
        class:bottom={s.bottom}
        class:active={active === s.id}
        title={t(s.label)}
        aria-current={active === s.id ? 'page' : undefined}
      >
        <span class="icon">
          {#if s.n}<span class="n" aria-hidden="true" data-step-n={s.n}>{s.n}</span>{/if}
          <NavIcon name={s.id} />
        </span>
        <span class="label">{t(s.label)}</span>
      </a>
    {/each}
  </nav>
  <RailMenu />
</aside>

<style>
  .rail {
    display: flex;
    flex-direction: column;
    width: 56px;
    background: var(--rail-bg);
    color: var(--rail-fg);
    overflow: visible;
  }
  /* The heart-hands mark in the rail's own colours carries the identity. */
  .brand {
    display: flex;
    justify-content: center;
    padding: var(--s-4) 0 var(--s-2);
    --logo-left: var(--rail-accent);
    --logo-right: var(--rail-accent-2);
  }
  nav {
    display: flex;
    flex-direction: column;
    flex: 1;
    padding: var(--s-2) 0;
  }
  a {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    padding: var(--s-2) 0;
    color: var(--rail-muted);
    text-decoration: none;
    border-left: 3px solid transparent;
  }
  a.bottom {
    margin-top: auto;
  }
  a:hover {
    color: var(--rail-fg);
    background: var(--rail-hover);
  }
  a.active {
    color: var(--rail-fg);
    background: var(--rail-hover);
    border-left-color: var(--rail-accent);
  }
  a:focus-visible {
    outline-color: var(--rail-accent);
  }
  /* The step number sits in a small circle at the icon's top left, so the label keeps the rail's full width. */
  .icon {
    position: relative;
    display: flex;
  }
  .n {
    position: absolute;
    top: -4px;
    left: -11px;
    width: 12px;
    height: 12px;
    border-radius: 50%;
    border: 1px solid currentColor;
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 8px; /* literal: fits the 12px circle */
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
  a.active .n {
    border-color: var(--rail-accent);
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
    font-size: 10px; /* literal: label must fit the fixed 56px rail */
    line-height: 1.2;
    max-width: 100%;
    padding: 0 2px;
    box-sizing: border-box;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
