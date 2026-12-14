<script lang="ts">
  import { onMount } from 'svelte';
  import { get } from '../lib/api';
  import { corpusStore, scopeParams } from '../lib/corpus.svelte';
  import { csvUrl } from '../lib/csv';
  import { initialParams, keynessMemo, toInt, useRunner } from '../lib/explore.svelte';
  import { t, fmt } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { go } from '../lib/router.svelte';
  import { openTerm } from '../lib/term.svelte';
  import type { Corpus, KeynessRow } from '../lib/types';
  import type { Column } from '../lib/ui/DataTable.types';
  import ReadyHint from '../lib/ui/ReadyHint.svelte';
  import Field from '../lib/ui/Field.svelte';
  import Select from '../lib/ui/Select.svelte';
  import ExploreScreen from './ExploreScreen.svelte';
  import ExploreTable from './ExploreTable.svelte';

  /** '' = the language's base corpus (the API's default), a number = another corpus of the language. */
  const NONE = 'none';

  const initial = initialParams();
  let ref = $state(initial.ref ?? '');
  let minFreq = $state<number | null>(toInt(initial.min, 3));
  let pos = $state(initial.pos ?? '');
  /** over = studied corpus only (the API default); under / both ask the API for both directions. */
  let dir = $state(initial.dir === 'under' || initial.dir === 'both' ? initial.dir : 'over');
  const dirOptions = $derived([
    { value: 'over', label: t('ex.ky.dir.over') },
    { value: 'under', label: t('ex.ky.dir.under') },
    { value: 'both', label: t('ex.ky.dir.both') },
  ]);

  let refs = $state.raw<Corpus[]>([]);
  let refsLoaded = $state(false);

  interface Result {
    path: string;
    params: Record<string, string | number>;
  }
  let rows = $state.raw<KeynessRow[]>([]);
  let result = $state.raw<Result | null>(null);
  let shownDir = $state('over');
  const shown = $derived(shownDir === 'under' ? rows.filter((r) => r.ll < 0) : rows);

  const runner = useRunner({
    reset: () => {
      rows = [];
      result = null;
      ref = '';
    },
    // A restored route runs once the reference choices are known and `ref` is one of them.
    autoRun: Object.keys(initial).length > 0,
    ready: () => refsLoaded && refOptions.some((o) => o.value === ref),
    run: () => run(),
  });

  const current = $derived(corpusStore.current);
  const refOptions = $derived.by(() => {
    if (!current) return [];
    const base = refs.find((r) => r.lang === current.lang && r.tokens > 0);
    const words = (c: Corpus) => fmt(c.tokens);
    const opts = [
      ...(base ? [{ value: '', label: t('ex.ky.base', { name: base.name, words: words(base) }) }] : []),
      ...corpusStore.list
        .filter((c) => c.id !== current.id && c.lang === current.lang)
        .map((c) => ({ value: String(c.id), label: t('ex.ky.other', { name: c.name, words: words(c) }) })),
    ];
    return opts.length ? opts : [{ value: NONE, label: t('ex.ky.none') }];
  });

  // Keep the selection valid for the options (language changes with the corpus).
  $effect(() => {
    if (!refsLoaded || !corpusStore.loaded || !current) return;
    if (!refOptions.some((o) => o.value === ref)) ref = refOptions[0].value;
  });

  const csvHref = $derived(result ? csvUrl(result.path, result.params) : '');
  const columns = $derived.by<Column<KeynessRow>[]>(() => [
    { key: 'item', label: t('ex.col.lemma'), hint: t('colhelp.lemma'), width: 'minmax(12rem, 2fr)' },
    { key: 'pos', label: t('ex.col.pos'), hint: t('colhelp.pos'), width: '6rem' },
    // The two keyness measures come first, next to the word: they are what the list is read for.
    { key: 'll', label: t('ex.col.ll'), hint: t('colhelp.keyLl'), num: true },
    { key: 'log_ratio', label: t('ex.col.logRatio'), hint: t('colhelp.logRatio'), num: true },
    { key: 'freq', label: t('ex.col.freq'), hint: t('colhelp.freq'), num: true },
    { key: 'ref_freq', label: t('ex.col.refFreq'), hint: t('colhelp.refFreq'), num: true },
    { key: 'per_million', label: t('ex.col.perM'), hint: t('colhelp.perMillion'), num: true },
    { key: 'ref_per_million', label: t('ex.col.refPerM'), hint: t('colhelp.refPerM'), num: true },
    ...(shownDir === 'over'
      ? []
      : [{ key: 'direction', label: t('ex.col.direction'), hint: t('colhelp.direction'), width: '6rem' }]),
  ]);

  async function loadRefs(): Promise<void> {
    try {
      refs = await get<Corpus[]>('/api/references');
    } catch (err) {
      messages.say(err instanceof Error ? err.message : String(err), 'err');
    } finally {
      refsLoaded = true;
    }
  }

  function run(): void {
    if (ref === NONE) {
      messages.say(t('ex.ky.needRef'), 'err');
      return;
    }
    const min = toInt(minFreq, 3);
    minFreq = min;
    const memo = { ref, min_freq: min, pos: pos.trim() };
    const params = { ...memo, ...(dir === 'over' ? {} : { both_directions: 'true' }), ...scopeParams() };
    const runDir = dir;
    runner.exec(
      (id) => get<KeynessRow[]>(`/api/corpora/${id}/keyness`, params),
      (r, id) => {
        rows =
          runDir === 'over'
            ? r
            : (r.map((x) => ({
                ...x,
                direction: t(x.direction === 'under' ? 'ex.ky.dir.under' : 'ex.ky.dir.over'),
              })) as unknown as KeynessRow[]);
        shownDir = runDir;
        result = { path: `/api/corpora/${id}/keyness`, params };
        keynessMemo.last = memo;
        go('keyness', { ref, min: String(min), pos: pos.trim(), dir });
      },
    );
  }

  onMount(() => {
    loadRefs(); // the base corpora do not depend on the current corpus; refOptions filters by language
  });
</script>

<ExploreScreen
  label={t('ex.ky.toolbar')}
  runLabel={t('ex.run.compare')}
  onrun={run}
  pending={!result && runner.idle}
  {csvHref}
>
  {#snippet fields()}
    <Field label={t('ex.ky.ref')}><Select label={t('ex.ky.ref')} bind:value={ref} options={refOptions} /></Field>
    <Field label={t('ex.minFreq')}><input type="number" min="1" bind:value={minFreq} /></Field>
    <Field label={t('ex.ky.dir')}><Select label={t('ex.ky.dir')} bind:value={dir} options={dirOptions} /></Field>
    <Field label={t('ex.pos')}><input bind:value={pos} placeholder="NOUN,ADJ" size="10" /></Field>
  {/snippet}

  {#if result}
    <ExploreTable
      {columns}
      rows={shown}
      loading={runner.loading}
      summary={t('ex.freq.summary', { n: shown.length })}
      note={t('ex.ky.help') + (shownDir === 'over' ? '' : t('ex.ky.helpUnder'))}
      unit="lemma"
      review={{ origin: 'keyness', measure: 'log-likelihood', score: 'll' }}
      onterm={(r) => openTerm({ source: r.item, pos: r.pos, origin: 'keyness' })}
    />
  {:else if !runner.loading}
    <ReadyHint title={t('ex.ky.start')} hint={t('ex.ky.help')} />
  {/if}
</ExploreScreen>
