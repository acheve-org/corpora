<script lang="ts" module>
  /** One drawing per action, so the same action looks the same on every screen. Add here, never a text glyph. */
  const PATHS = {
    term: 'M12 5v14M5 12h14',
    candidate: 'M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4',
    keep: 'M7 4h10v16l-5-4-5 4z',
    drop: 'M4 4l16 16M10 6.2A9.6 9.6 0 0 1 12 6c6 0 9 6 9 6a16 16 0 0 1-2.4 3.2M6.6 7.7C4.3 9.4 3 12 3 12s3 6 9 6a9 9 0 0 0 3.6-.7M10 10.2a2.8 2.8 0 0 0 3.9 3.9',
    restore: 'M9 6l-5 5 5 5M4 11h10a6 6 0 0 1 6 6v1',
    edit: 'M4 20l1-4L16 5l3 3L8 19zM14 7l3 3',
    remove: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v5M14 11v5',
    close: 'M6 6l12 12M18 6L6 18',
    'chevron-down': 'M6 9l6 6 6-6',
    'chevron-up': 'M6 15l6-6 6 6',
  };
  export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
  /** `lead`: the icon stands before a label. */
  let { name, lead = false }: { name: IconName; lead?: boolean } = $props();
</script>

<svg
  class="action-icon"
  class:lead
  width="14"
  height="14"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
  focusable="false"
  data-icon={name}
>
  <path d={PATHS[name]} />
</svg>
