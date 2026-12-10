<script lang="ts">
  import { t } from '../i18n';

  /** A term as a chip marked with a translation status, in more than colour. */
  let { text, status }: { text: string; status: string } = $props();
</script>

<span class="chip {status}">
  {#if status === 'approved'}<span aria-hidden="true">✓&nbsp;</span>{/if}{text}
  {#if status === 'approved' || status === 'forbidden'}<span class="sr-only">{t(`badge.${status}`)}</span>{/if}
</span>

<style>
  .chip {
    display: inline-block;
    margin: 0 var(--s-1) var(--s-1) 0;
    padding: 1px var(--s-2);
    background: var(--accent-soft);
    border-radius: 999px; /* literal: a pill */
    overflow-wrap: anywhere;
  }
  .chip.approved {
    color: var(--panel);
    background: var(--status-approved);
  }
  .chip.forbidden {
    color: var(--hit-forbidden-fg);
    background: var(--hit-forbidden-bg);
    text-decoration: line-through;
  }
</style>
