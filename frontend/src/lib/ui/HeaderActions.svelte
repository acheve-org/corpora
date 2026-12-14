<script lang="ts">
  // The two icons at the header's right edge: Settings and the app menu.
  import { t } from '../i18n';
  import { stepOf } from '../nav';
  import { route, sideOfRoute, stepHref } from '../router.svelte';
  import AppMenu from './AppMenu.svelte';
  import NavIcon from './NavIcon.svelte';

  const onSettings = $derived(stepOf(route.screen, sideOfRoute(route.params)) === 'settings');
</script>

<div class="actions">
  <a
    class="settings"
    href={stepHref('settings')}
    aria-label={t('nav.step.settings')}
    title={t('nav.step.settings')}
    aria-current={onSettings ? 'page' : undefined}
  >
    <NavIcon name="settings" />
  </a>
  <AppMenu />
</div>

<style>
  .actions {
    display: flex;
    gap: var(--s-2);
  }
  .settings {
    display: grid;
    place-items: center;
    box-sizing: border-box;
    width: 30px;
    height: 30px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
    color: var(--muted);
  }
  .settings:hover {
    color: var(--fg);
  }
  .settings[aria-current='page'] {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
</style>
