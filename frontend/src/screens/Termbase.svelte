<script lang="ts">
  import { bare } from '../lib/ui/label';
  import Icon from '../lib/ui/Icon.svelte';
  import { onMount, tick, untrack } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import { get, qs } from '../lib/api';
  import {
    byTranslation,
    filterConcepts,
    groupConcepts,
    sharedWith,
    sortConcepts,
    type SortKey,
    TERM_LIMIT,
  } from '../lib/concepts';
  import { CORPUS_CHANGED, corpusStore } from '../lib/corpus.svelte';
  import { fmt, t } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { noteWorklist } from '../lib/progress.svelte';
  import { projectOf } from '../lib/projects.svelte';
  import { hrefFor, replace, route } from '../lib/router.svelte';
  import { openTerm, TERM_POS, TERM_SAVED, termStore } from '../lib/term.svelte';
  import { candidateError, loadWorklist, restoreConcepts, TRANSLATION_STATUSES } from '../lib/translations.svelte';
  import type { JoinResult, Term } from '../lib/types';
  import Button from '../lib/ui/Button.svelte';
  import ConceptList from '../lib/ui/ConceptList.svelte';
  import ConceptPanel from '../lib/ui/ConceptPanel.svelte';
  import EmptyCard from '../lib/ui/EmptyCard.svelte';
  import Field from '../lib/ui/Field.svelte';
  import LinkButton from '../lib/ui/LinkButton.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';
  import Select from '../lib/ui/Select.svelte';
  import Toggle from '../lib/ui/Toggle.svelte';
  import Toolbar from '../lib/ui/Toolbar.svelte';
  import TranslationView from '../lib/ui/TranslationView.svelte';
  import { viewport } from '../lib/viewport.svelte';
  import TermImport from './TermImport.svelte';

  const SORTS: SortKey[] = ['hits', 'term', 'updated'];

  // The view, the filters, the order and what is open live in the address.
  const turned = $derived(route.params.view === 'translation');
  const openKey = $derived(route.params.translation ?? '');
  const q = $derived(route.params.q ?? '');
  const status = $derived(
    (TRANSLATION_STATUSES as readonly string[]).includes(route.params.status) ? route.params.status : '',
  );
  const domain = $derived(route.params.domain ?? '');
  const pos = $derived(route.params.pos ?? '');
  const since = $derived(route.params.since ?? '');
  const toSettle = $derived(route.params.open === '1');
  const sort = $derived(SORTS.find((s) => s === route.params.sort) ?? 'hits');
  const openId = $derived(Number.parseInt(route.params.concept ?? '', 10) || null);

  const set = (changes: Record<string, string>) => replace('termbase', { ...route.params, ...changes });

  let rows = $state.raw<Term[]>([]);
  let hits = $state.raw(new Map<number, { hits: number; docs: number }>());
  let loadedOnce = $state(false);
  const checked = new SvelteSet<number>();
  let includeCandidates = $state(false);
  let importOpen = $state(false);
  let panesEl: HTMLElement | undefined = $state();
  let seq = 0;
  // The last join of synonyms, offered to be undone until dismissed or replaced by the next one.
  let notice = $state.raw<{ project: number; result: JoinResult } | null>(null);
  let undoing = false;
  let gone = false;

  // Always the termbase of the current project (either side).
  const projectId = $derived(corpusStore.current?.project_id ?? null);
  const project = $derived(projectOf(corpusStore.current));

  const concepts = $derived(groupConcepts(rows, hits));
  const shared = $derived(sharedWith(concepts));
  const visible = $derived(sortConcepts(filterConcepts(concepts, { q, status, domain, pos, since, toSettle }), sort));
  const settled = $derived(concepts.filter((c) => c.settled).length);
  // A link to a concept that is gone opens nothing.
  const openConcept = $derived(concepts.find((c) => c.id === openId) ?? null);
  const translationRows = $derived(byTranslation(concepts));
  /** The translations of the concepts the filters keep, A to Z. */
  const visibleTranslations = $derived.by(() => {
    const keys = new Set(visible.flatMap((c) => c.translations.map((x) => x.key)));
    return translationRows.filter((r) => keys.has(r.key)).sort((a, b) => a.term.localeCompare(b.term));
  });
  const openTranslation = $derived(translationRows.find((r) => r.key === openKey) ?? null);
  const panelShown = $derived((turned ? openTranslation : openConcept) !== null && project !== null);
  const filtered = $derived(!!(status || domain || pos || since || q.trim()));

  const domains = $derived([...new Set(rows.map((r) => r.domain).filter(Boolean))].sort());
  const domainOptions = $derived([
    { value: '', label: t('tb.domain.all') },
    ...[...new Set([...domains, ...(domain ? [domain] : [])])].sort().map((d) => ({ value: d, label: d })),
  ]);
  const statusOptions = $derived([
    { value: '', label: t('tb.status.all') },
    ...TRANSLATION_STATUSES.map((s) => ({ value: s as string, label: t(`badge.${s}`) })),
  ]);
  const posOptions = $derived([
    { value: '', label: t('tb.pos.all') },
    ...TERM_POS.map((p) => ({ value: p, label: p })),
  ]);
  const sortOptions = $derived(SORTS.map((s) => ({ value: s as string, label: t(`tb.sort.${s}`) })));

  // The export ignores the filters.
  const exportHref = (format: string) =>
    `/api/terms/export?${qs({ project: projectId, status: includeCandidates ? 'approved,admitted,candidate' : 'approved,admitted', format })}`;
  const exports = $derived([
    { format: 'tbx', label: t('tb.tbx'), title: undefined },
    { format: 'tbx2', label: t('tb.tbx2'), title: t('tb.tbx2Hint') },
    { format: 'xlsx', label: t('tb.xlsx'), title: undefined },
    { format: 'csv', label: t('tb.csv'), title: undefined },
  ]);

  /** Reads the project's entries and their hits in the Source texts; the rows shown stay while it runs. */
  async function load(): Promise<void> {
    const pid = projectId;
    if (pid === null) return;
    const n = ++seq;
    try {
      const [found, worklist] = await Promise.all([
        get<Term[]>('/api/terms', { project: pid, limit: TERM_LIMIT }),
        loadWorklist(pid, 'all'),
      ]);
      if (n !== seq || pid !== projectId) return;
      rows = found;
      hits = new Map(worklist.items.map((i) => [i.concept_id, { hits: i.source_hits, docs: i.source_docs }]));
      noteWorklist(pid, worklist.total, found.map((r) => r.tgt_term).filter(Boolean));
      termStore.domains = domains;
      const ids = new Set(concepts.map((c) => c.id));
      for (const id of [...checked]) if (!ids.has(id)) checked.delete(id);
      loadedOnce = true;
    } catch (err) {
      if (n === seq) messages.say(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  // The project whose termbase is shown. Another one starts afresh, with the panel closed.
  let shown: number | null = null;
  $effect(() => {
    const pid = projectId;
    const ready = corpusStore.loaded;
    untrack(() => {
      if (shown !== null && pid !== shown) {
        shown = null;
        seq++;
        rows = [];
        hits = new Map();
        loadedOnce = false;
        checked.clear();
        notice = null;
        if (route.params.concept || openKey) set({ concept: '', translation: '' });
      }
      // The first load waits for the corpus store: the project comes from it.
      if (shown === null && pid !== null && ready) {
        shown = pid;
        void load();
      }
    });
  });

  function openPanel(id: number): void {
    set({ concept: String(id) });
  }

  const focusRow = (id: number | null | undefined) =>
    panesEl?.querySelector<HTMLElement>(`[data-concept="${id}"]`)?.focus();

  /** The row of a translation, or the first one when it is gone. */
  function focusTranslation(key: string): void {
    const found = [...(panesEl?.querySelectorAll<HTMLElement>('[data-translation]') ?? [])];
    (found.find((el) => el.dataset.translation === key) ?? found[0])?.focus();
  }

  /** The row to go back to: the open translation's, or the concept's. */
  const focusBack = (id: number | null | undefined) => (turned ? focusTranslation(openKey) : focusRow(id));

  /** Closes the panel and puts the focus back on its row. */
  async function closePanel(): Promise<void> {
    const id = openId;
    const key = openKey;
    set({ concept: '', translation: '' });
    await tick();
    if (turned) focusTranslation(key);
    else focusRow(id);
  }

  /** Reads again after a change made in the translation panel, which closes when its translation is gone. */
  async function translationChanged(): Promise<void> {
    await load();
    if (gone || !turned || !openKey || openTranslation) return;
    set({ translation: '' });
    await tick();
    focusTranslation('');
  }

  const showView = (view: string) => set({ view, concept: '', translation: '' });

  function onkeydown(e: KeyboardEvent): void {
    // An open dialog, or a control that used the key itself, comes first.
    if (e.key !== 'Escape' || e.defaultPrevented || !panelShown || document.querySelector('dialog[open]')) return;
    e.preventDefault();
    void closePanel();
  }

  // Bound to the project: a join answered after leaving it says nothing here.
  const onjoined = $derived.by(() => {
    const pid = projectId;
    return (r: JoinResult) => void joined(pid, r);
  });

  async function joined(pid: number | null, result: JoinResult): Promise<void> {
    if (gone || pid === null || pid !== projectId) return;
    notice = { project: pid, result };
    // The concept shown may be one that was taken into the other: show where it went.
    if (!turned && openId !== result.concept_id && result.undo.some((u) => u.concept_id === openId))
      openPanel(result.concept_id);
    await load();
    await tick();
    // The control used (the bulk bar's) may be gone with the join.
    if (document.activeElement === document.body) focusBack(result.concept_id);
  }

  /** Takes the notice away; the focus it held goes to the row of the joined concept. */
  async function dismissNotice(): Promise<void> {
    const id = notice?.result.concept_id;
    notice = null;
    await tick();
    if (document.activeElement === document.body) focusBack(id);
  }

  async function undo(): Promise<void> {
    const current = notice;
    if (!current || undoing) return;
    undoing = true;
    try {
      await restoreConcepts(current.project, current.result.undo);
      if (gone) return;
      if (notice === current) void dismissNotice();
      await load();
    } catch (err) {
      messages.say(candidateError(err), 'err');
    } finally {
      undoing = false;
    }
  }

  const clearFilters = () => set({ q: '', status: '', domain: '', pos: '', since: '' });

  const newTerm = () =>
    project && openTerm({ source: '', projectId: project.id, srcLang: project.src_lang, tgtLang: project.tgt_lang });

  onMount(() => {
    // The same project's documents or side changed: its hits may have. Another project is the effect's business.
    const onCorpusChanged = () => {
      if (projectId === shown) void load();
    };
    window.addEventListener(CORPUS_CHANGED, onCorpusChanged);
    window.addEventListener(TERM_SAVED, load);
    return () => {
      window.removeEventListener(CORPUS_CHANGED, onCorpusChanged);
      window.removeEventListener(TERM_SAVED, load);
      seq++;
      gone = true;
    };
  });
</script>

<svelte:window {onkeydown} />

<div class="tb">
  {#if projectId === null}
    {#if corpusStore.loaded}<NoCorpus />{/if}
  {:else}
    <!-- The bars belong to the list: stacked, an open panel takes their place too. -->
    {#if !(panelShown && viewport.stacked)}
      <Toolbar label={t('tb.toolbar')}>
        <div class="segments" role="group" aria-label={t('tb.view')}>
          <button type="button" aria-pressed={!turned} onclick={() => showView('')}>{t('tb.view.source')}</button>
          <button type="button" aria-pressed={turned} onclick={() => showView('translation')}>
            {t('tb.view.translation')}
          </button>
        </div>
        <div class="segments" role="group" aria-label={t('tr.filter')}>
          <button type="button" aria-pressed={!toSettle} onclick={() => set({ open: '' })}>{t('tr.filter.all')}</button>
          <button type="button" aria-pressed={toSettle} onclick={() => set({ open: '1' })}>
            {t('tb.toSettle', { n: fmt(concepts.length - settled) })}
          </button>
        </div>
        <Field label={t('tb.search')}>
          <input
            class="search"
            type="search"
            value={q}
            placeholder={t('tb.searchPlaceholder')}
            autocomplete="off"
            oninput={(e) => set({ q: e.currentTarget.value })}
          />
        </Field>
        <Field label={t('tb.status')}>
          <Select label={t('tb.status')} value={status} options={statusOptions} onchange={(v) => set({ status: v })} />
        </Field>
        <Field label={t('tb.domain')}>
          <Select label={t('tb.domain')} value={domain} options={domainOptions} onchange={(v) => set({ domain: v })} />
        </Field>
        <Field label={t('tb.pos')}>
          <Select label={t('tb.pos')} value={pos} options={posOptions} onchange={(v) => set({ pos: v })} />
        </Field>
        <Field label={t('tb.modified')}>
          <input
            type="date"
            aria-label={t('tb.modified')}
            value={since}
            onchange={(e) => set({ since: e.currentTarget.value })}
          />
        </Field>
        {#if !turned}
          <Field label={t('tb.sort')}>
            <Select
              label={t('tb.sort')}
              value={sort}
              options={sortOptions}
              onchange={(v) => set({ sort: v === 'hits' ? '' : v })}
            />
          </Field>
        {/if}
        {#if filtered}<Button onclick={clearFilters}>{t('tb.clearFilters')}</Button>{/if}
        {#if loadedOnce && concepts.length}
          <span class="progress">{t('tr.progress', { settled: fmt(settled), total: fmt(concepts.length) })}</span>
        {/if}
      </Toolbar>
      <div class="export" role="group" aria-label={t('tb.exportGroup')}>
        <Button icon="term" disabled={!project} ariaLabel={t('cc.addTerm')} onclick={newTerm}>
          {bare(t('cc.addTerm'))}
        </Button>
        <Button onclick={() => (importOpen = true)}>{t('imp.open')}</Button>
        <b>{t('tb.export')}</b>
        <span title={t('tb.includeHint')}>
          <Toggle bind:checked={includeCandidates} label={t('tb.includeCandidates')} />
        </span>
        {#each exports as e (e.format)}
          <a href={exportHref(e.format)} title={e.title} download>{e.label}</a>
        {/each}
      </div>
    {/if}

    <!-- Always there, so that what appears in it is announced. -->
    <div role="status">
      {#if notice}
        <div class="notice">
          <span><span aria-hidden="true">✓</span> {t('tb.joined')}</span>
          <Button onclick={() => void undo()}>{t('tb.undo')}</Button>
          {#each notice.result.clashes as c (c.translation)}
            <span>
              {t('tb.joinedClash', { translation: c.translation, status: t(`badge.${c.status}`).toLocaleLowerCase() })}
            </span>
          {/each}
          <button
            type="button"
            class="dismiss"
            title={t('status.dismiss')}
            aria-label={t('status.dismiss')}
            onclick={() => void dismissNotice()}
          >
            <Icon name="close" />
          </button>
        </div>
      {/if}
    </div>

    {#if loadedOnce}
      {#if !rows.length && !filtered}
        <div class="pane">
          <EmptyCard icon="book" title={t('tb.empty')} hint={t('tb.emptyHint')}>
            {#snippet actions()}
              <Button variant="primary" onclick={() => (importOpen = true)}>{t('empty.tb.import')}</Button>
              <!-- Terms come from the Source side. -->
              <LinkButton href={hrefFor('concordance', { side: 'source' })}>{t('empty.tb.concordance')}</LinkButton>
            {/snippet}
          </EmptyCard>
        </div>
      {:else}
        <!-- Wide: the list, with the panel beside it when open. Stacked: one or the other. -->
        <div class="panes" class:split={panelShown && !viewport.stacked} bind:this={panesEl}>
          {#if turned}
            {#if project}
              <TranslationView
                {project}
                rows={visibleTranslations}
                open={openTranslation}
                filtered={filtered || toSettle}
                onopen={(key) => set({ translation: key })}
                onconcept={(id) => set({ view: '', translation: '', concept: String(id) })}
                onclose={closePanel}
                onchanged={translationChanged}
                {onjoined}
              />
            {/if}
          {:else}
            <div class="pane" hidden={panelShown && viewport.stacked}>
              <ConceptList
                project={projectId}
                concepts={visible}
                {shared}
                all={concepts}
                {openId}
                {checked}
                onopen={openPanel}
                onchanged={() => void load()}
                {onjoined}
              />
            </div>
            {#if openConcept && project}
              <div class="pane side">
                {#if viewport.stacked}
                  <div class="back">
                    <Button onclick={closePanel}><span aria-hidden="true">←</span> {t('common.back')}</Button>
                  </div>
                {/if}
                {#key openConcept.id}
                  <ConceptPanel
                    {project}
                    concept={openConcept}
                    all={concepts}
                    {shared}
                    onchanged={load}
                    onopen={openPanel}
                    onclose={closePanel}
                    {onjoined}
                  />
                {/key}
              </div>
            {/if}
          {/if}
        </div>
      {/if}
    {/if}
  {/if}
</div>

<TermImport bind:open={importOpen} {project} onimported={() => void load()} />

<style>
  .tb {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
  }
  .search {
    width: 14rem;
  }
  .segments {
    display: inline-flex;
  }
  .segments button {
    border-radius: 0;
  }
  .segments button:first-child {
    border-radius: var(--radius) 0 0 var(--radius);
  }
  .segments button:last-child {
    border-radius: 0 var(--radius) var(--radius) 0;
  }
  .segments button[aria-pressed='true'] {
    color: var(--accent-fg);
    background: var(--accent);
    border-color: var(--accent);
  }
  .progress {
    align-self: center;
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .export {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
    padding: var(--s-1) var(--s-3);
    font-size: var(--fs-small);
    background: var(--surface);
    border-bottom: 1px solid var(--line);
  }
  .notice {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-1) var(--s-3);
    padding: var(--s-1) var(--s-3);
    font-size: var(--fs-small);
    background: var(--accent-soft);
    border-bottom: 1px solid var(--line);
  }
  .dismiss {
    margin-left: auto;
    padding: 0 var(--s-2);
    background: transparent;
    border-color: transparent;
  }
  .panes {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
  }
  .panes.split {
    grid-template-columns: minmax(0, 42fr) minmax(0, 58fr);
  }
  /* The empty card's pane, and the panes of either view (the translation view brings its own). */
  .pane,
  .panes > :global(.pane) {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .panes > :global(.pane[hidden]) {
    display: none;
  }
  .split > :global(.side) {
    border-left: 1px solid var(--line);
  }
  .back {
    padding: var(--s-2) var(--s-3) 0;
  }
</style>
