<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { corpusStore, followRoute } from './lib/corpus.svelte';
  import { t } from './lib/i18n';
  import { startJobTracking } from './lib/jobs.svelte';
  import { messages } from './lib/messages.svelte';
  import { SIDED_SCREENS } from './lib/nav';
  import { go, route, sideOfRoute, sideParams } from './lib/router.svelte';
  import { registerShortcut } from './lib/shortcuts.svelte';
  import { redirectOnce } from './lib/setup.svelte';
  import AppShell from './lib/ui/AppShell.svelte';
  import CandidateForDialog from './lib/ui/CandidateForDialog.svelte';
  import SetupGate from './lib/ui/SetupGate.svelte';
  import ShortcutHelp from './lib/ui/ShortcutHelp.svelte';
  import type { Component } from 'svelte';
  import type { ScreenId } from './lib/router.svelte';
  import Languages from './screens/Languages.svelte';
  import Collocations from './screens/Collocations.svelte';
  import Concordance from './screens/Concordance.svelte';
  import Dispersion from './screens/Dispersion.svelte';
  import Equivalents from './screens/Equivalents.svelte';
  import Frequency from './screens/Frequency.svelte';
  import CheckText from './screens/CheckText.svelte';
  import Validate from './screens/Validate.svelte';
  import Keyness from './screens/Keyness.svelte';
  import Related from './screens/Related.svelte';
  import SegmentLookup from './screens/SegmentLookup.svelte';
  import Ngrams from './screens/Ngrams.svelte';
  import Sources from './screens/Sources.svelte';
  import Candidates from './screens/Candidates.svelte';
  import Dropped from './screens/Dropped.svelte';
  import Termbase from './screens/Termbase.svelte';
  import Trash from './screens/Trash.svelte';
  import Translations from './screens/Translations.svelte';
  import TermDialog from './screens/TermDialog.svelte';
  import WordCloud from './screens/WordCloud.svelte';
  import AddDocuments from './screens/AddDocuments.svelte';
  import DocumentReader from './screens/DocumentReader.svelte';
  import Projects from './screens/Projects.svelte';
  import Overview from './screens/Overview.svelte';

  // Screen outlet: every route has its screen.
  const SCREEN_COMPONENTS: Record<ScreenId, Component> = {
    overview: Overview,
    sources: Sources,
    'sources-add': AddDocuments,
    'sources-read': DocumentReader,
    languages: Languages,
    projects: Projects,
    concordance: Concordance,
    frequency: Frequency,
    dispersion: Dispersion,
    collocations: Collocations,
    ngrams: Ngrams,
    keyness: Keyness,
    equivalents: Equivalents,
    lookup: SegmentLookup,
    related: Related,
    cloud: WordCloud,
    termbase: Termbase,
    translations: Translations,
    candidates: Candidates,
    dropped: Dropped,
    check: CheckText,
    validate: Validate,
    trash: Trash,
  };
  const Screen = $derived(SCREEN_COMPONENTS[route.screen]);
  // A side-scoped screen is rebuilt from its URL on a side switch: its query and options are never carried over (the
  // other side is another language), and Back brings the search back through its autoRun.
  const screenKey = $derived(
    `${route.screen}|${SIDED_SCREENS.includes(route.screen) ? sideOfRoute(route.params) : ''}`,
  );

  let helpOpen = $state(false);

  // On a fresh load with no hash, open the first unfinished setup step (once, after the stores settle).
  const redirect = redirectOnce();
  $effect(() => {
    redirect();
  });

  // The working corpus follows the side in the URL: on a new address, and once the corpus list has loaded (a reload
  // first comes back to the remembered side, which the URL may not be on).
  $effect(() => {
    void route.screen;
    void route.params.side;
    void corpusStore.currentId;
    followRoute();
  });

  // Not from inside a modal (the term dialog, the shortcut help): it would navigate behind it.
  const noModal = (): boolean => !document.querySelector('dialog[open]');

  /** Go to the concordance and focus its query, filled with the selected text if there is a short one-line selection. */
  async function focusQuery(): Promise<void> {
    const sel = (window.getSelection()?.toString() ?? '').replace(/\s+/g, ' ').trim();
    const fill = sel && sel.length <= 120 ? sel : '';
    // Keep the current search params when already on the concordance.
    if (route.screen !== 'concordance') go('concordance', { ...sideParams(), ...(fill ? { q: fill } : {}) });
    await tick();
    requestAnimationFrame(() => {
      const input = document.getElementById('cc-query') as HTMLInputElement | null;
      if (fill && input && input.value !== fill) {
        input.value = fill;
        input.dispatchEvent(new Event('input', { bubbles: true }));
      }
      input?.focus();
    });
  }

  onMount(() => {
    // Background jobs of the current corpus are followed here, whatever screen is open.
    const stopJobs = startJobTracking();
    corpusStore.reload().catch((err) => {
      messages.say(err instanceof Error ? err.message : String(err), 'err');
    });
    const offs = [
      // `get label` so the help overlay follows the interface language.
      registerShortcut({
        id: 'search',
        keys: 'Mod+K',
        get label() {
          return t('shortcuts.search');
        },
        when: noModal,
        run: focusQuery,
      }),
      registerShortcut({
        id: 'search-slash',
        keys: '/',
        get label() {
          return t('shortcuts.search');
        },
        when: noModal,
        run: focusQuery,
      }),
      registerShortcut({
        id: 'help',
        keys: '?',
        get label() {
          return t('shortcuts.help');
        },
        run: () => (helpOpen = true),
      }),
    ];
    return () => {
      offs.forEach((f) => f());
      stopJobs();
    };
  });
</script>

<AppShell>
  <SetupGate>
    {#key screenKey}<Screen />{/key}
  </SetupGate>
</AppShell>
<ShortcutHelp bind:open={helpOpen} />
<TermDialog />
<CandidateForDialog />
