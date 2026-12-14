<script lang="ts">
  // Step 2's tree in the rail: its areas grouped by side, as nested lists of links. An *Analysis* area lists its tools
  // only while it is the current one.
  import { untrack } from 'svelte';
  import { waitingCount } from '../candidates.svelte';
  import { corpusStore, sideCorpusId } from '../corpus.svelte';
  import { droppedWords, loadDropped } from '../dropped.svelte';
  import { fmt, t } from '../i18n';
  import { AREA_GROUPS, analysisTools, areaOf, type AreaId, type GroupId } from '../nav';
  import { progressStore } from '../progress.svelte';
  import { projectOf } from '../projects.svelte';
  import { areaHref, route, sideOfRoute, tabHref } from '../router.svelte';

  const uid = $props.id();

  const project = $derived(projectOf(corpusStore.current));
  const here = $derived(areaOf(route.screen, sideOfRoute(route.params)));
  const tools = $derived(analysisTools(corpusStore.aligned));

  const LABELS: Record<AreaId, string> = {
    'source-analysis': 'tree.analysis',
    'target-documents': 'nav.documents',
    'target-analysis': 'tree.analysis',
    'target-terms': 'tree.terms',
    'source-dropped': 'nav.dropped',
    'target-dropped': 'nav.dropped',
    entries: 'nav.termbase',
  };

  const sourceId = $derived(sideCorpusId('source'));
  const targetId = $derived(sideCorpusId('target'));
  $effect(() => {
    const ids = [sourceId, targetId];
    untrack(() => {
      for (const id of ids) if (id !== null) void loadDropped(id);
    });
  });

  /** A group's heading: a side names its language, once there is a project. */
  function heading(group: GroupId): string {
    if (group === 'termbase') return t('tree.termbase');
    const name = t(`side.${group}`);
    if (!project) return name;
    return `${name} · ${group === 'source' ? project.src_lang : project.tgt_lang}`;
  }

  /** What an area holds, shown after its name; null for nothing to show. */
  function count(area: AreaId): string | null {
    if (area === 'entries') {
      return progressStore.total ? fmt(progressStore.total) : null;
    }
    if (area === 'source-dropped' || area === 'target-dropped') {
      const dropped = droppedWords(area === 'source-dropped' ? sourceId : targetId)?.length;
      return dropped ? fmt(dropped) : null;
    }
    if (!project) return null;
    if (area === 'target-documents') return fmt(project.target_docs);
    if (area !== 'target-terms') return null;
    const waiting = waitingCount(project.id, project.tgt_lang, progressStore.used);
    return waiting ? fmt(waiting) : null;
  }

  const isAnalysis = (area: AreaId): boolean => area === 'source-analysis' || area === 'target-analysis';

  /** The area's own link is the current page, unless one of its listed tools is. */
  const isPage = (area: AreaId): boolean => area === here && !(isAnalysis(area) && tools.includes(route.screen));
</script>

<div class="tree">
  {#each AREA_GROUPS as g (g.id)}
    <div class="group {g.id}" role="group" aria-labelledby="{uid}-{g.id}">
      <span class="heading" id="{uid}-{g.id}">{heading(g.id)}</span>
      <ul>
        {#each g.areas as area (area)}
          {@const n = count(area)}
          <li>
            <!-- `data-opens`: choosing it only shows its tools, so the rail open over a narrow page stays. -->
            <a
              href={areaHref(area)}
              class:open={area === here}
              aria-current={isPage(area) ? 'page' : undefined}
              data-opens={isAnalysis(area) && area !== here ? '' : undefined}
            >
              {t(LABELS[area])}
              {#if n !== null}<span class="count">{n}</span>{/if}
            </a>
            {#if isAnalysis(area) && area === here}
              <ul class="tools">
                {#each tools as tool (tool)}
                  <li>
                    <a
                      href={tabHref(tool, area === 'target-analysis' ? 'target' : 'source')}
                      aria-current={route.screen === tool ? 'page' : undefined}
                    >
                      {t('nav.' + tool)}
                    </a>
                  </li>
                {/each}
              </ul>
            {/if}
          </li>
        {/each}
      </ul>
    </div>
  {/each}
</div>

<style>
  .tree {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
    padding: var(--s-1) 0 var(--s-2);
    font-size: var(--fs-small);
  }
  /* Each group has its side's colour: its heading and the mark on its current link. */
  .group {
    --group: var(--rail-accent);
  }
  .group.target {
    --group: var(--rail-accent-2);
  }
  .group.termbase {
    --group: var(--rail-accent-3);
  }
  .heading {
    display: block;
    padding: var(--s-1) var(--s-3) var(--s-1) var(--s-6);
    color: var(--group);
    font-weight: 600;
    text-transform: uppercase;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  a {
    display: flex;
    align-items: baseline;
    gap: var(--s-2);
    padding: var(--s-1) var(--s-3) var(--s-1) var(--s-6);
    border-left: 3px solid transparent;
    color: var(--rail-muted);
    text-decoration: none;
  }
  .tools a {
    padding-left: calc(var(--s-6) + var(--s-3));
  }
  a:hover,
  a.open {
    color: var(--rail-fg);
  }
  a:hover {
    background: var(--rail-hover);
  }
  a[aria-current='page'] {
    color: var(--rail-fg);
    background: var(--rail-hover);
    border-left-color: var(--group);
    font-weight: 600;
  }
  a:focus-visible {
    outline-color: var(--rail-accent);
    outline-offset: -2px;
  }
  .count {
    margin-left: auto;
    font-variant-numeric: tabular-nums;
  }
  /* A laptop's window: tighter lines, so that the rail does not need a scrollbar of its own. */
  @media (max-height: 820px) {
    .tree {
      gap: var(--s-1);
      padding: 0 0 var(--s-1);
    }
    a,
    .heading {
      padding-top: 1px;
      padding-bottom: 1px;
    }
  }
</style>
