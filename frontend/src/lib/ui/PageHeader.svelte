<script lang="ts">
  import { t } from '../i18n';
  import { route, hrefFor, sideOfRoute, sideParams } from '../router.svelte';
  import { BACK_LINKS, SCOPE_SCREENS, stepOf } from '../nav';
  import { corpusStore } from '../corpus.svelte';
  import ContextHeader from './ContextHeader.svelte';
  import ScopeControl from './ScopeControl.svelte';
  import TabStrip from './TabStrip.svelte';

  const stepId = $derived(stepOf(route.screen, sideOfRoute(route.params)));
  const back = $derived(BACK_LINKS[route.screen]);
  // The documents screen is the Target side's *Documents* in step 3 (as its tab); step 2 keeps *Sources*.
  const title = $derived(
    route.screen === 'sources' && stepId === 'termbase' ? 'nav.documents' : 'nav.' + route.screen,
  );
  const showScope = $derived(SCOPE_SCREENS.includes(route.screen) && corpusStore.currentId !== null);
</script>

<header class="head">
  <ContextHeader>{#if showScope}<ScopeControl />{/if}</ContextHeader>
  <h1 class="sr-only">{t(title)}</h1>
  <!-- The back link takes the place of the tabs: the extras (Add documents, Read) are not tabs of their step. -->
  {#if back}<div class="backrow"><a href={hrefFor(back, sideParams())}>← {t('src.backToDocuments')}</a></div>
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
  .backrow a {
    color: var(--muted);
  }
</style>
