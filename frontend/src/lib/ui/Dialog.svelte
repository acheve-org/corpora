<script lang="ts">
  import Icon from './Icon.svelte';
  import type { Snippet } from 'svelte';
  import { t } from '../i18n';

  interface Props {
    open: boolean;
    title: string;
    onclose?: () => void;
    children: Snippet;
    footer?: Snippet;
    /** A wide dialog, for reading text. */
    wide?: boolean;
  }
  let { open = $bindable(), title, onclose, children, footer, wide = false }: Props = $props();

  let el: HTMLDialogElement | undefined = $state();
  let opener: HTMLElement | null = null;
  const uid = $props.id();

  $effect(() => {
    if (!el) return;
    if (open && !el.open) {
      opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  });

  function handleClose(): void {
    open = false;
    opener?.focus();
    opener = null;
    onclose?.();
  }

  // Escape is handled natively: the browser fires `cancel` on the dialog.
  function oncancel(e: Event): void {
    e.preventDefault();
    el?.close();
  }
</script>

<dialog bind:this={el} class:wide aria-labelledby="{uid}-t" onclose={handleClose} {oncancel}>
  <header>
    <h2 id="{uid}-t">{title}</h2>
    <button type="button" class="x" aria-label={t('common.close')} onclick={() => el?.close()}>
      <Icon name="close" />
    </button>
  </header>
  <div class="body">{@render children()}</div>
  {#if footer}<footer>{@render footer()}</footer>{/if}
</dialog>

<style>
  dialog {
    min-width: 320px;
    max-width: min(560px, 92vw);
    padding: 0;
    color: var(--fg);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    /* Only the body scrolls: header and footer (the actions) stay visible. */
    max-height: 85vh;
    overflow: hidden;
  }
  dialog.wide {
    width: min(1100px, 94vw);
    max-width: min(1100px, 94vw);
  }
  dialog[open] {
    display: flex;
    flex-direction: column;
  }
  dialog::backdrop {
    background: var(--scrim);
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--s-2) var(--s-3);
    border-bottom: 1px solid var(--line);
  }
  .x {
    border: 0;
    background: none;
  }
  header,
  footer {
    flex: none;
  }
  .body {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    overflow-wrap: anywhere; /* a long unbroken name wraps instead of leaving the dialog */
    gap: var(--s-3);
    padding: var(--s-3);
  }
  footer {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-2);
    padding: var(--s-2) var(--s-3);
    border-top: 1px solid var(--line);
  }
</style>
