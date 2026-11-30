<script lang="ts">
  // Step 3's switch between the working project's two sides, Source and Target: two links that open the same tool
  // (or that side's last one) on the other side. The working corpus follows the URL (`followRoute`).
  import { corpusStore } from '../corpus.svelte';
  import { languageName } from '../context.svelte';
  import { t } from '../i18n';
  import { SHARED_TOOLS } from '../nav';
  import { projectOf } from '../projects.svelte';
  import { route, sideHref, sideOfRoute } from '../router.svelte';
  import type { Side } from '../types';

  const project = $derived(projectOf(corpusStore.current));
  // A shared tool (Termbase, Translations) covers both sides: neither is current there.
  const current = $derived(SHARED_TOOLS.includes(route.screen) ? null : sideOfRoute(route.params));
  const sides = $derived(
    project
      ? ([
          { side: 'source', lang: project.src_lang },
          { side: 'target', lang: project.tgt_lang },
        ] satisfies { side: Side; lang: string }[])
      : [],
  );
</script>

{#if project}
  <div class="switch" role="group" aria-label={t('side.group')}>
    {#each sides as s (s.side)}
      <a
        href={sideHref(s.side)}
        aria-current={s.side === current ? 'page' : undefined}
        title={languageName(s.lang)}>{t(`side.${s.side}`)} · {s.lang}</a
      >
    {/each}
  </div>
{/if}

<style>
  .switch {
    display: inline-flex;
    flex: none;
    padding: 2px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
  }
  a {
    display: inline-flex;
    align-items: center;
    height: 26px; /* literal: the switch's 30px height with the 2px track around it */
    padding: 0 var(--s-2);
    text-decoration: none;
    border: 0;
    border-radius: var(--radius);
    background: transparent;
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
    white-space: nowrap;
  }
  a:hover {
    color: var(--fg);
  }
  a[aria-current='page'] {
    background: var(--accent-soft);
    color: var(--accent);
  }
</style>
