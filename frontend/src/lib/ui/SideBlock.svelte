<script lang="ts">
  import type { Snippet } from 'svelte';
  import { languageName } from '../context.svelte';
  import { t } from '../i18n';
  import type { Side } from '../types';

  /** The part of a panel that belongs to one side: its colour on the top edge, and its name and language. */
  let { side, lang, children }: { side: Side; lang: string; children: Snippet } = $props();
  const uid = $props.id();
</script>

<!-- A group, not a section: the panel around it is the section. -->
<div class="block" role="group" aria-labelledby="{uid}-side" data-side={side}>
  <p class="label" id="{uid}-side">{t(`side.${side}`)} · {languageName(lang)}</p>
  {@render children()}
</div>

<style>
  .block {
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
    min-width: 0;
    padding-top: var(--s-2);
    border-top: 3px solid var(--side-colour);
  }
  .block[data-side='source'] {
    --side-colour: var(--accent);
  }
  .block[data-side='target'] {
    --side-colour: var(--area-target);
  }
  .label {
    margin: 0;
    color: var(--side-colour);
    font-size: var(--fs-small);
    font-weight: 650;
  }
</style>
