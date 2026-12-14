<script lang="ts">
  import Icon from '../lib/ui/Icon.svelte';
  import { onMount, tick } from 'svelte';
  import { del, get, patch, post } from '../lib/api';
  import { languageName } from '../lib/context.svelte';
  import { corpusStore } from '../lib/corpus.svelte';
  import { sizeBand } from '../lib/corpusSize';
  import { fmt, t } from '../lib/i18n';
  import { messages } from '../lib/messages.svelte';
  import { go, replace, route } from '../lib/router.svelte';
  import { viewport } from '../lib/viewport.svelte';
  import { projectOf, projectStore, reloadProjects } from '../lib/projects.svelte';
  import type { Languages, Project, Side } from '../lib/types';
  import ActionMenu from '../lib/ui/ActionMenu.svelte';
  import Badge from '../lib/ui/Badge.svelte';
  import Button from '../lib/ui/Button.svelte';
  import Dialog from '../lib/ui/Dialog.svelte';
  import Field from '../lib/ui/Field.svelte';
  import ListPanel from '../lib/ui/ListPanel.svelte';
  import ReadyHint from '../lib/ui/ReadyHint.svelte';
  import Select from '../lib/ui/Select.svelte';

  const errMsg = (err: unknown) => (err instanceof Error ? err.message : String(err));
  const uid = $props.id();

  // undefined: not chosen yet, follow the working project.
  let picked = $state<number | undefined>(undefined);
  // The project name is renamed in place: ✎ swaps the heading for this draft.
  let renaming = $state(false);
  let draft = $state('');
  let pencil = $state<HTMLButtonElement | null>(null);
  let busy = $state(false);
  let delProject = $state.raw<Project | null>(null);
  let delProjectOpen = $state(false);
  // Stacked screens show the list or the chosen project's panel: choosing opens the panel, Back closes it.
  let panelOpen = $state(false);

  // The New project dialog.
  let newOpen = $state(false);
  let newName = $state('');
  let srcLang = $state('');
  let tgtLang = $state('');
  let languages = $state.raw<Languages>({});

  onMount(() => {
    reloadProjects().catch((err) => messages.say(errMsg(err), 'err'));
    // `#/projects?new=1` (the first-run checklist) opens the New project dialog once.
    if (route.params.new === '1') {
      newOpen = true;
      replace('projects');
    }
  });

  const working = $derived(projectOf(corpusStore.current));
  const projectIds = $derived(new Set(projectStore.list.map((p) => p.id)));
  const selectedId = $derived.by((): number | null => {
    if (picked !== undefined && projectIds.has(picked)) return picked;
    return working?.id ?? projectStore.list[0]?.id ?? null;
  });
  const selected = $derived(projectStore.list.find((p) => p.id === selectedId) ?? null);
  // The notes draft: the shown project's notes until the user types; saved on blur.
  let notes = $derived(selected?.notes ?? '');
  const firstRun = $derived(projectStore.loaded && !projectStore.list.length);

  const itemId = (id: number | null) => `proj-item-${id ?? 'none'}`;
  const focusItem = (id: number | null) => tick().then(() => document.getElementById(itemId(id))?.focus());
  // Any change of the shown project drops a rename in progress.
  $effect(() => {
    void selectedId;
    renaming = false;
    draft = '';
  });
  const choose = (id: number) => {
    picked = id;
    panelOpen = true;
  };
  // Stacked: the list comes back; put focus on the project the user had chosen.
  const back = () => {
    panelOpen = false;
    focusItem(selectedId);
  };

  async function run(fn: () => Promise<void>): Promise<void> {
    if (busy) return;
    busy = true;
    try {
      await fn();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    } finally {
      busy = false;
    }
  }

  const pair = (p: Project) => `${p.src_lang} → ${p.tgt_lang}`;
  const count = (n: number, many: string, one: string) => (n === 1 ? t(one) : t(many, { n: fmt(n) }));

  // ── New project ──
  // The languages can change on the Languages screen: read them again each time the dialog opens.
  $effect(() => {
    if (!newOpen) return;
    get<Languages>('/api/languages')
      .then((l) => {
        languages = l;
        const codes = Object.keys(l);
        if (!(srcLang in l)) srcLang = codes[0] ?? '';
        if (!(tgtLang in l)) tgtLang = codes.find((c) => c !== srcLang) ?? '';
      })
      .catch((err) => messages.say(errMsg(err), 'err'));
  });
  const langOptions = $derived(Object.entries(languages).map(([value, label]) => ({ value, label })));
  const samePair = $derived(srcLang !== '' && srcLang === tgtLang);
  const canCreate = $derived(newName.trim() !== '' && srcLang !== '' && tgtLang !== '' && !samePair && !busy);

  const createProject = (e: SubmitEvent) => {
    e.preventDefault();
    if (!canCreate) return;
    return run(async () => {
      const name = newName.trim();
      const made = await post<{ id: number; source_corpus_id: number; target_corpus_id: number }>('/api/projects', {
        name,
        notes: '',
        src_lang: srcLang,
        tgt_lang: tgtLang,
      });
      newName = '';
      newOpen = false;
      messages.say(t('proj.created'), 'ok');
      await reloadProjects();
      await corpusStore.reload();
      await corpusStore.select(made.source_corpus_id);
      // Step 1: the texts to translate come next.
      go('sources', { side: 'source' });
    });
  };

  // ── The shown project ──
  const focusPencil = () => tick().then(() => pencil?.focus());

  function startRenameProject(p: Project): void {
    draft = p.name;
    renaming = true;
  }

  function cancelRenameProject(): void {
    renaming = false;
    focusPencil();
  }

  // A failed PATCH keeps the input open with the draft, so the user can retry or press Escape.
  const renameProject = (p: Project) =>
    run(async () => {
      const name = draft.trim();
      if (name && name !== p.name) {
        await patch(`/api/projects/${p.id}`, { name });
        messages.say(t('proj.renamed'), 'ok');
        await reloadProjects();
      }
      renaming = false;
      focusPencil();
    });

  // Saved on blur without `run`: a busy screen would swallow the click that took the focus away.
  const saveNotes = async (p: Project) => {
    if (notes === p.notes) return;
    try {
      await patch(`/api/projects/${p.id}`, { notes });
      messages.say(t('proj.notesSaved'), 'ok');
      await reloadProjects();
    } catch (err) {
      messages.say(errMsg(err), 'err');
    }
  };

  // Works on one side of a project: its corpus becomes the working corpus.
  const openSide = (id: number) => run(() => corpusStore.select(id));
  const openInSources = (id: number, side: Side) =>
    run(async () => {
      if (id !== corpusStore.currentId) await corpusStore.select(id);
      go('sources', { side });
    });

  function askDeleteProject(p: Project): void {
    delProject = p;
    delProjectOpen = true;
  }

  async function confirmDeleteProject(): Promise<void> {
    const p = delProject;
    delProjectOpen = false;
    if (!p) return;
    let deleted = false;
    await run(async () => {
      try {
        await del(`/api/projects/${p.id}`);
        deleted = true;
        messages.say(t('proj.deleted'), 'ok');
      } finally {
        await reloadProjects();
        await corpusStore.reload();
      }
    });
    // Stacked, the panel showed the project that is gone: go back to the list, on the project now chosen.
    if (deleted && viewport.stacked) {
      panelOpen = false;
      focusItem(selectedId);
    }
  }

  // Rename mode is explicit: put the cursor in the field it opens.
  const focusOnMount = (node: HTMLInputElement) => {
    node.focus();
    node.select();
  };
</script>

<ListPanel label={t('nav.projects')} showPanel={panelOpen} onback={back}>
  {#snippet list()}
    <div class="lh">
      <span class="ltitle">{t('nav.projects')}</span>
      <Button pending={firstRun} onclick={() => (newOpen = true)}>
        <span aria-hidden="true">+</span>
        {t('proj.new')}
      </Button>
    </div>
    {#if firstRun}
      <div class="hint">
        <ReadyHint title={t('setup.project.title')} hint={t('setup.project.hint')} />
      </div>
    {/if}
    <ul class="plist">
      {#each projectStore.list as p (p.id)}
        <li>
          <button
            type="button"
            id={itemId(p.id)}
            class="pick"
            aria-pressed={p.id === selectedId}
            onclick={() => choose(p.id)}
          >
            <span class="pname">{p.name}</span>
            <span class="ppair">{pair(p)}</span>
          </button>
        </li>
      {/each}
    </ul>
  {/snippet}

  {#snippet panel()}
    <section class="right">
      {#if selected}
        {@const p = selected}
        <header>
          {#if renaming}
            <input
              class="rename"
              bind:value={draft}
              maxlength="120"
              use:focusOnMount
              aria-label={t('proj.nameOf', { name: p.name })}
              onkeydown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  renameProject(p);
                } else if (e.key === 'Escape') {
                  e.preventDefault();
                  cancelRenameProject();
                }
              }}
            />
          {:else}
            <h2>{p.name}</h2>
            <!-- Never disabled: focus comes back here right after a save, while busy is still set. -->
            <button
              type="button"
              class="pencil"
              aria-label={t('proj.renameProject')}
              bind:this={pencil}
              onclick={() => startRenameProject(p)}
            >
              <Icon name="edit" />
            </button>
          {/if}
          <div class="hactions">
            {#if working?.id === p.id}
              <Badge kind="intb" label={t('proj.working')} />
            {:else}
              <Button
                variant="primary"
                ariaLabel={t('proj.openNamed', { name: p.name })}
                disabled={busy}
                onclick={() => openSide(p.source_corpus_id)}
              >
                {t('proj.open')}
              </Button>
            {/if}
            <ActionMenu
              label={t('proj.projectMenu')}
              disabled={busy}
              items={[{ label: t('proj.deleteProject'), danger: true, onclick: () => askDeleteProject(p) }]}
            />
          </div>
        </header>

        <div class="cards">
          <button
            type="button"
            class="card"
            disabled={busy}
            onclick={() => openInSources(p.source_corpus_id, 'source')}
          >
            <span class="ctitle">{t('side.source')} · {languageName(p.src_lang)}</span>
            <span class="cfig">{count(p.source_docs, 'proj.texts', 'proj.texts1')}</span>
            <span class="cmeta">{count(p.source_tokens, 'src.words', 'src.word1')}</span>
          </button>
          <button
            type="button"
            class="card"
            disabled={busy}
            onclick={() => openInSources(p.target_corpus_id, 'target')}
          >
            <span class="ctitle">{t('side.target')} · {languageName(p.tgt_lang)}</span>
            <span class="cfig">{count(p.target_docs, 'proj.refDocs', 'proj.refDocs1')}</span>
            <span class="cmeta">
              {count(p.target_tokens, 'src.words', 'src.word1')}{#if p.target_tokens > 0}
                · {t(`size.band.${sizeBand(p.target_tokens)}`)}{/if}
            </span>
          </button>
          <section class="card" aria-labelledby="{uid}-tb">
            <span class="ctitle" id="{uid}-tb">{t('tree.termbase')}</span>
            <span class="cfig">{count(p.terms, 'tb.count', 'tb.count1')}</span>
            <span class="cmeta">
              {count(p.terms_approved, 'proj.approved', 'proj.approved1')} · {count(
                p.terms_candidate,
                'proj.candidates',
                'proj.candidates1',
              )}
            </span>
          </section>
        </div>

        <Field label={t('proj.notes')}>
          <textarea
            class="notes"
            rows="4"
            maxlength="5000"
            placeholder={t('proj.notesPlaceholder')}
            bind:value={notes}
            onblur={() => saveNotes(p)}></textarea>
        </Field>
      {/if}
    </section>
  {/snippet}
</ListPanel>

<Dialog bind:open={newOpen} title={t('proj.newTitle')}>
  <form id="{uid}-new" class="newform" onsubmit={createProject}>
    <Field label={t('proj.name')}>
      <input
        bind:value={newName}
        required
        maxlength="120"
        placeholder={firstRun ? t('proj.firstPlaceholder') : t('proj.newPlaceholder')}
      />
    </Field>
    <div class="pairrow">
      <Field label={t('proj.from')}>
        <Select label={t('proj.from')} bind:value={srcLang} options={langOptions} />
      </Field>
      <span class="arrow" aria-hidden="true">→</span>
      <Field label={t('proj.into')}>
        <Select label={t('proj.into')} bind:value={tgtLang} options={langOptions} />
      </Field>
    </div>
    {#if samePair}<p class="err" role="alert">{t('proj.samePair')}</p>{/if}
    <p class="muted">{t('proj.pairNote')}</p>
  </form>
  {#snippet footer()}
    <Button onclick={() => (newOpen = false)}>{t('common.cancel')}</Button>
    <button type="submit" form="{uid}-new" class="primary" disabled={!canCreate}>{t('proj.create')}</button>
  {/snippet}
</Dialog>

<Dialog bind:open={delProjectOpen} title={t('proj.confirmTitle')}>
  <p>{t('proj.confirmTrash', { name: delProject?.name ?? '' })}</p>
  {#snippet footer()}
    <Button onclick={() => (delProjectOpen = false)}>{t('common.cancel')}</Button>
    <Button variant="danger" onclick={confirmDeleteProject}>{t('proj.moveToTrash')}</Button>
  {/snippet}
</Dialog>

<style>
  .lh {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-2);
    padding: var(--s-4) var(--s-4) var(--s-2);
  }
  .ltitle {
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .hint {
    padding: 0 var(--s-4) var(--s-2);
  }
  .plist {
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    margin: 0;
    padding: 0 var(--s-2) var(--s-2);
    list-style: none;
  }
  .pick {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-2);
    width: 100%;
    height: auto; /* base.css gives every button a fixed control height; a long name wraps and the row grows */
    min-height: var(--row-h);
    padding: var(--s-2) var(--s-3);
    text-align: left;
    background: transparent;
    border: 1px solid transparent;
    border-radius: var(--radius-lg);
  }
  .pick[aria-pressed='true'] {
    background: var(--panel);
    border-color: var(--accent);
    box-shadow: inset 3px 0 0 var(--accent); /* literal: the selection bar width */
  }
  .pname {
    min-width: 0;
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .ppair {
    flex: none;
    color: var(--muted);
    font-size: var(--fs-small);
    white-space: nowrap;
  }
  .right {
    position: relative;
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: var(--s-4);
    min-width: 0;
    padding: var(--page-pad) var(--s-6);
    overflow-y: auto;
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-1);
  }
  header :global(button) {
    flex: none;
    white-space: nowrap;
  }
  h2 {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere; /* a long project name wraps instead of pushing the buttons out */
  }
  .rename {
    flex: 1;
    min-width: 0;
  }
  .pencil {
    padding: 0 var(--s-2);
    color: var(--muted);
    background: transparent;
    border-color: transparent;
  }
  .pencil:hover {
    color: var(--fg);
    border-color: var(--line);
  }
  .hactions {
    display: flex;
    align-items: center;
    gap: var(--s-2);
    margin-left: auto;
  }
  .cards {
    display: grid;
    grid-template-columns: repeat(
      auto-fit,
      minmax(200px, 1fr)
    ); /* literal: three across when there is room, stacked on phones */
    gap: var(--s-3);
  }
  .card {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--s-1);
    height: auto; /* base.css gives every button a fixed control height */
    padding: var(--s-3);
    text-align: left;
    color: var(--fg);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }
  button.card:hover:not(:disabled) {
    border-color: var(--accent);
  }
  .ctitle {
    color: var(--muted);
    font-size: var(--fs-small);
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .cfig {
    font-size: 17px; /* literal: the card's headline figure */
    font-weight: 650;
  }
  .cmeta {
    color: var(--muted);
    font-size: var(--fs-small);
  }
  .notes {
    width: 100%;
    resize: vertical;
  }
  .right :global(.field) {
    display: flex;
  }
  .newform {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .pairrow {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--s-2);
  }
  .arrow {
    padding-bottom: 6px; /* literal: lines the arrow up with the selects' text */
    color: var(--muted);
  }
  .err {
    margin: 0;
    color: var(--danger, inherit);
    font-size: var(--fs-small);
    font-weight: 600;
  }
  .muted {
    margin: 0;
    color: var(--muted);
    font-size: var(--fs-small);
  }
</style>
