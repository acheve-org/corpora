<script lang="ts">
  import { t } from '../i18n';
  import { route, hrefFor, sideOfRoute, sideParams } from '../router.svelte';
  import { BACK_LINKS, SCOPE_SCREENS, stepOf } from '../nav';
  import { corpusStore } from '../corpus.svelte';
  import { languageName, workingContext } from '../context.svelte';
  import ContextHeader from './ContextHeader.svelte';
  import ScopeControl from './ScopeControl.svelte';
  import TabStrip from './TabStrip.svelte';

  const stepId = $derived(stepOf(route.screen, sideOfRoute(route.params)));
  const back = $derived(BACK_LINKS[route.screen]);
  // The documents screen is the Target side's *Documents* in step 3 (as in the rail's tree); step 2 keeps *Sources*.
  const title = $derived(
    route.screen === 'sources' && stepId === 'termbase' ? 'nav.documents' : 'nav.' + route.screen,
  );
  // Adding documents looks the same on both sides: say which side, and its language, they go to.
  const adding = $derived.by(() => {
    if (route.screen !== 'sources-add') return null;
    const p = workingContext()?.project;
    if (!p) return null;
    const side = sideOfRoute(route.params);
    return { side, lang: languageName(side === 'target' ? p.tgt_lang : p.src_lang) };
  });
  const showScope = $derived(SCOPE_SCREENS.includes(route.screen) && corpusStore.currentId !== null);
</script>

<header class="head">
  <ContextHeader>{#if showScope}<ScopeControl />{/if}</ContextHeader>
  <h1 class="sr-only">{t(title)}</h1>
  <!-- The back link takes the place of the tabs: the extras (Add documents, Read) are not screens of their own. -->
  {#if back}
    <div class="backrow">
      <a href={hrefFor(back, sideParams())}>← {t('src.backToDocuments')}</a>
      {#if adding}
        <span class="into" data-testid="add-into" data-side={adding.side}>
          <b>{t(`add.into.${adding.side}`)}</b>
          <span class="chip">{t(`side.${adding.side}`)} · {adding.lang}</span>
        </span>
      {/if}
    </div>
  {:else}<TabStrip step={stepId} />{/if}
</header>

<style>
  .head {
    background: var(--bg);
    border-bottom: 1px solid var(--line);
    min-width: 0;
  }
  .backrow {
    padding: var(--s-2) var(--page-pad);
    font-size: var(--fs-small);
  }
  .backrow {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2) var(--s-4);
  }
  .backrow a {
    color: var(--muted);
  }
  .into {
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
    font-size: var(--fs-base);
  }
  .chip {
    padding: 1px var(--s-2);
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
    font-size: var(--fs-small);
    font-weight: 600;
  }
</style>
