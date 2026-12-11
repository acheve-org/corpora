<script lang="ts">
  import { t } from '../i18n';
  import { route, hrefFor, sideOfRoute, sideParams } from '../router.svelte';
  import { AREA_GROUPS, BACK_LINKS, SCOPE_SCREENS, areaOf, stepOf, type AreaId } from '../nav';
  import { corpusStore } from '../corpus.svelte';
  import { languageName, workingContext } from '../context.svelte';
  import ContextHeader from './ContextHeader.svelte';
  import HeaderActions from './HeaderActions.svelte';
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
  // Step 3 has no tab row: a line says which area, side and tool this is. Its group also colours the context band.
  const place = $derived.by(() => {
    const p = workingContext()?.project;
    const area = areaOf(route.screen, sideOfRoute(route.params));
    if (!p || !area) return null;
    const group = AREA_GROUPS.find((g) => g.areas.includes(area))!.id;
    return { group, ...lineOf(area, p.src_lang, p.tgt_lang) };
  });

  /** The line's parts: the area's name, what it covers, and the screen within it (where the area has several). */
  function lineOf(area: AreaId, src: string, tgt: string): { name: string; of: string; screen?: string } {
    const screen = t('nav.' + route.screen);
    const pair = `${src} → ${tgt}`;
    switch (area) {
      case 'source-analysis':
        return { name: t('where.source-analysis'), of: languageName(src), screen };
      case 'target-documents':
        return { name: t('where.target-documents'), of: languageName(tgt) };
      case 'target-analysis':
        return { name: t('where.target-analysis'), of: languageName(tgt), screen };
      case 'target-terms':
        return { name: t('nav.candidates'), of: languageName(tgt) };
      case 'source-dropped':
        return { name: t('where.source-dropped'), of: languageName(src) };
      case 'target-dropped':
        return { name: t('where.target-dropped'), of: languageName(tgt) };
      case 'entries':
        return { name: t('tree.termbase'), of: pair, screen };
    }
  }
  const showScope = $derived(SCOPE_SCREENS.includes(route.screen) && corpusStore.currentId !== null);
</script>

<header class="head">
  <ContextHeader group={place?.group}>
    {#if showScope}<ScopeControl />{/if}
    {#snippet actions()}<HeaderActions />{/snippet}
  </ContextHeader>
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
  {:else if place}
    <div class="where" data-testid="where" data-group={place.group}>
      <b>{place.name}</b> · {place.of}{#if place.screen}{' › ' + place.screen}{/if}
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
  .where {
    padding: var(--s-2) var(--page-pad);
    overflow-wrap: anywhere; /* wraps on a narrow screen, never scrolls sideways */
  }
  .where[data-group='source'] b {
    color: var(--accent);
  }
  .where[data-group='target'] b {
    color: var(--area-target);
  }
  .where[data-group='termbase'] b {
    color: var(--status-candidate);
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
