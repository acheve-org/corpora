<script lang="ts">
  import type { StepId } from '../nav';

  let { name }: { name: StepId | 'menu' | 'swap' } = $props();
</script>

<svg
  width="20"
  height="20"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="1.7"
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
  focusable="false"
  data-icon={name}
>
  {#if name === 'project'}
    <rect x="4" y="7" width="16" height="12" rx="2" />
    <path d="M9 7V5h6v2M4 12h16" />
  {:else if name === 'texts'}
    <path d="M7 3h7l4 4v14H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" />
    <path d="M14 3v4h4M9 12h6M9 16h6" />
  {:else if name === 'termbase'}
    <path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z" />
    <path d="M9 9h6M9 13h6" />
  {:else if name === 'validate'}
    <circle cx="12" cy="12" r="8" />
    <path d="m8.5 12 2.5 2.5 4.5-5" />
  {:else if name === 'settings'}
    <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
    <circle cx="16" cy="7" r="2" />
    <circle cx="8" cy="17" r="2" />
  {:else if name === 'swap'}
    <path d="M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4" />
  {:else}
    <path d="M5 7h14M5 12h14M5 17h14" />
  {/if}
</svg>
