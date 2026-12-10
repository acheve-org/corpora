<script lang="ts">
  import type { Snippet } from 'svelte';
  import Rail from './Rail.svelte';
  import PageHeader from './PageHeader.svelte';
  import LoadBar from './LoadBar.svelte';
  import StatusBar from './StatusBar.svelte';

  let { children }: { children: Snippet } = $props();
</script>

<div class="shell">
  <Rail />
  <div class="main">
    <LoadBar />
    <PageHeader />
    <main id="main" tabindex="-1">{@render children()}</main>
    <StatusBar />
  </div>
</div>

<style>
  .shell {
    display: grid;
    grid-template-columns: 224px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr); /* the rail scrolls inside the window, it does not stretch the row */
    height: 100vh;
  }
  .main {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    position: relative;
  }
  main {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: auto;
  }
  main:focus {
    outline: none;
  }
</style>
