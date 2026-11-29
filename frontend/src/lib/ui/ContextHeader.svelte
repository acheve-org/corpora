<script lang="ts">
  import type { Snippet } from 'svelte';
  import { corpusStore } from '../corpus.svelte';
  import { languageName, workingContext } from '../context.svelte';
  import { t } from '../i18n';
  import { route, screenHref } from '../router.svelte';
  import NavIcon from './NavIcon.svelte';
  import SideSwitch from './SideSwitch.svelte';

  let { children }: { children?: Snippet } = $props();

  const ctx = $derived(workingContext());
  const onProjects = $derived(route.screen === 'projects');
</script>

<div class="band">
  <div class="working" role="group" aria-label={t('ctx.working')}>
    {#if ctx?.project}
      {@const p = ctx.project}
      <div class="text">
        <span class="label">{t('ctx.working')}</span>
        <div class="row">
          <span class="name" title={p.name}>{p.name}</span>
          <span class="pair" title="{languageName(p.src_lang)} → {languageName(p.tgt_lang)}">{p.src_lang} → {p.tgt_lang}</span>
          {#if corpusStore.aligned}<span class="badge aligned">{t('src.check.aligned')}</span>{/if}
        </div>
      </div>
      <SideSwitch />
      <a
        class="gear"
        href={screenHref('projects')}
        aria-label={t('ctx.change')}
        title={t('ctx.change')}
        aria-current={onProjects ? 'page' : undefined}><NavIcon name="gear" /></a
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

<style>
  .band {
    position: relative; /* anchors the scope panel */
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
    padding: 12px var(--page-pad);
    background: var(--panel);
    border-bottom: 1px solid var(--line);
    min-width: 0;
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
  .aligned::first-letter {
    text-transform: uppercase;
  }
  .gear,
  .choose {
    flex: none;
    box-sizing: border-box;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
    color: var(--muted);
  }
  .gear {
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
  .gear:hover,
  .choose:hover {
    color: var(--fg);
  }
  .gear[aria-current='page'],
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
</style>
