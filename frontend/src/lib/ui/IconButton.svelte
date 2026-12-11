<script lang="ts">
  import type { HTMLButtonAttributes } from 'svelte/elements';
  import Icon, { type IconName } from './Icon.svelte';

  /**
   * The button of a table or list row: an icon alone, to save width. `label` is its accessible name and `title` the
   * tooltip that says what it does. The click does not also select the row.
   */
  interface Props extends Omit<HTMLButtonAttributes, 'onclick'> {
    icon: IconName;
    label: string;
    title: string;
    /** Deletes for good. */
    danger?: boolean;
    onclick: (e: MouseEvent & { currentTarget: HTMLButtonElement }) => void;
  }
  let { icon, label, title, danger = false, onclick, ...rest }: Props = $props();
</script>

<button
  {...rest}
  type="button"
  class="iconbtn"
  class:danger
  {title}
  aria-label={label}
  onclick={(e) => {
    e.stopPropagation();
    onclick(e);
  }}
>
  <Icon name={icon} />
</button>
